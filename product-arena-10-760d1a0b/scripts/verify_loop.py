#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command verification closure for the literature knowledge graph.

Runs, in order:
  1. graph_schema.py      structure / vocab / cross-reference gate
  2. relation_schema.py   relation direction / evidence-level discipline
  3. anchor_backcheck.py  source_id / paragraph_id / verbatim quote back-check
  4. alias_merge.py       entity normalization + merge/conflict proposals
  5. graph_export.py      json/csv/md export with round-trip check
  6. query_runner.py      run the >=3 queries against the graph

Prints a VERDICT line and exits 0 only when every stage passes.

Exit codes: 0 = all stages pass, 1 = at least one stage failed, 2 = usage error.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def _run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def run_loop(graph, paragraphs, queries, abbrev_map=None, out_dir=None):
    stages = []
    out_dir = out_dir or tempfile.mkdtemp(prefix="graph_export_")

    rc, out, err = _run([sys.executable, os.path.join(HERE, "graph_schema.py"), graph])
    stages.append(("graph_schema", rc, (out + err).strip()))

    rc, out, err = _run([sys.executable, os.path.join(HERE, "relation_schema.py"), graph])
    stages.append(("relation_schema", rc, (out + err).strip()))

    rc, out, err = _run([sys.executable, os.path.join(HERE, "anchor_backcheck.py"),
                         graph, "--paragraphs", paragraphs])
    stages.append(("anchor_backcheck", rc, (out + err).strip()))

    am_cmd = [sys.executable, os.path.join(HERE, "alias_merge.py"), "--graph", graph]
    if abbrev_map:
        am_cmd += ["--abbrev-map", abbrev_map]
    rc, out, err = _run(am_cmd)
    stages.append(("alias_merge", rc, (out + err).strip()))

    rc, out, err = _run([sys.executable, os.path.join(HERE, "graph_export.py"),
                         "--graph", graph, "--out-dir", out_dir])
    stages.append(("graph_export", rc, (out + err).strip()))

    rc, out, err = _run([sys.executable, os.path.join(HERE, "query_runner.py"),
                         "--graph", graph, "--query-file", queries, "--out",
                         os.path.join(out_dir, "query_results.json")])
    stages.append(("query_runner", rc, (out + err).strip()))

    return stages, out_dir


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="One-command verification closure for a knowledge graph")
    ap.add_argument("--graph", help="path to result.json / graph.json")
    ap.add_argument("--paragraphs", help="path to paragraphs index json")
    ap.add_argument("--queries", help="path to query spec json (>=3 queries)")
    ap.add_argument("--abbrev-map", help="optional json {short: long}")
    ap.add_argument("--out-dir", help="export directory")
    ap.add_argument("--self-test", action="store_true", help="run built-in self test")
    args = ap.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)
    if not args.graph or not args.paragraphs or not args.queries:
        ap.error("--graph, --paragraphs and --queries are required (or use --self-test)")
    stages, out_dir = run_loop(args.graph, args.paragraphs, args.queries,
                               args.abbrev_map, args.out_dir)
    failed = [s for s in stages if s[1] != 0]
    for name, rc, text in stages:
        print("[%s] exit=%d" % (name, rc))
        if text:
            for line in text.splitlines():
                print("    " + line)
    if failed:
        print("VERDICT FAIL: %d stage(s) failed (%s); exported artifacts in %s"
              % (len(failed), ", ".join(s[0] for s in failed), out_dir))
        return 1
    print("VERDICT PASS: all %d stages passed; artifacts in %s" % (len(stages), out_dir))
    return 0


def self_test():
    graph = {
        "case_id": "st-loop", "status": "success",
        "nodes": [
            {"id": "n1", "label": "BERT", "entity_type": "method",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-1",
                          "quote": "BERT", "surface": "BERT"}]},
            {"id": "n2", "label": "GLUE", "entity_type": "task",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-1",
                          "quote": "GLUE", "surface": "GLUE"}]},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n2", "relation": "applies",
             "polarity": "neutral", "evidence_level": "direct", "condition": None,
             "evidence": [{"source_id": "P1", "paragraph_id": "p-1",
                           "quote": "apply BERT to GLUE"}]},
        ],
        "queries": [
            {"query_id": "q1", "text": "nodes", "results": [], "evidence": [], "uncertain": []},
            {"query_id": "q2", "text": "neighbors", "results": [], "evidence": [], "uncertain": []},
            {"query_id": "q3", "text": "path", "results": [], "evidence": [], "uncertain": []},
        ],
        "merges": [], "conflicts": [],
        "sources": [{"source_id": "P1", "title": "t", "authors": [], "doi": "10/x"}],
        "uncertainty": [], "change_records": [], "custom_relations": [],
    }
    paragraphs = {"P1": {"p-1": "We apply BERT to GLUE."}}
    queries = [
        {"query_id": "q1", "type": "nodes_by_type", "args": {"entity_type": "method"}},
        {"query_id": "q2", "type": "neighbors", "args": {"node_id": "n1"}},
        {"query_id": "q3", "type": "path", "args": {"from": "n1", "to": "n2"}},
    ]
    with tempfile.TemporaryDirectory() as td:
        g = os.path.join(td, "graph.json")
        p = os.path.join(td, "paragraphs.json")
        q = os.path.join(td, "queries.json")
        for path, obj in ((g, graph), (p, paragraphs), (q, queries)):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(obj, fh, ensure_ascii=False)
        stages, _ = run_loop(g, p, q, out_dir=os.path.join(td, "out"))
    ok = all(s[1] == 0 for s in stages)
    print("self-test verify_loop: %s (%s)" %
          ("OK" if ok else "FAIL", ", ".join("%s=%d" % (s[0], s[1]) for s in stages)))
    return ok


if __name__ == "__main__":
    sys.exit(main())
