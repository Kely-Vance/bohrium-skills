#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic, stdlib-only export of a literature knowledge graph.

Writes into --out-dir:
  graph.json   clean normalized copy of the graph (nodes/edges/sources/...)
  nodes.csv    one row per node with its primary anchor
  edges.csv    one row per edge with evidence_level/polarity/condition
  graph.md     human-readable report (nodes, edges, queries, merges, conflicts)
Then re-parses graph.json and verifies node/edge counts round-trip.

Exit codes: 0 = success, 1 = round-trip mismatch, 2 = input error.
"""
import argparse
import csv
import json
import os
import sys

from graph_schema import load_document


def export(doc, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    nodes = doc.get("nodes", [])
    edges = doc.get("edges", [])

    graph_copy = {
        "case_id": doc.get("case_id"),
        "status": doc.get("status"),
        "nodes": nodes,
        "edges": edges,
    }
    for key in ("queries", "merges", "conflicts", "sources", "uncertainty",
                "change_records", "custom_relations"):
        if key in doc:
            graph_copy[key] = doc[key]
    graph_path = os.path.join(out_dir, "graph.json")
    with open(graph_path, "w", encoding="utf-8") as fh:
        json.dump(graph_copy, fh, ensure_ascii=False, indent=2)

    nodes_path = os.path.join(out_dir, "nodes.csv")
    with open(nodes_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "label", "entity_type", "primary_source_id",
                    "primary_paragraph_id", "primary_quote"])
        for n in nodes:
            anchor = (n.get("anchors") or [{}])[0]
            w.writerow([n.get("id"), n.get("label"), n.get("entity_type"),
                        anchor.get("source_id"), anchor.get("paragraph_id"),
                        anchor.get("quote")])

    edges_path = os.path.join(out_dir, "edges.csv")
    with open(edges_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "source", "target", "relation", "polarity",
                    "evidence_level", "condition"])
        for e in edges:
            w.writerow([e.get("id"), e.get("source"), e.get("target"),
                        e.get("relation"), e.get("polarity"),
                        e.get("evidence_level"), e.get("condition")])

    md_path = os.path.join(out_dir, "graph.md")
    lines = ["# Literature knowledge graph", ""]
    lines.append("- case_id: `%s`" % doc.get("case_id"))
    lines.append("- status: `%s`" % doc.get("status"))
    lines.append("- nodes: %d; edges: %d" % (len(nodes), len(edges)))
    lines.append("")
    lines.append("## Nodes")
    lines.append("")
    lines.append("| id | label | entity_type | source_id | paragraph_id | quote |")
    lines.append("|---|---|---|---|---|---|")
    for n in nodes:
        for a in (n.get("anchors") or []):
            lines.append("| %s | %s | %s | %s | %s | %s |" %
                         (n.get("id"), n.get("label"), n.get("entity_type"),
                          a.get("source_id"), a.get("paragraph_id"),
                          (a.get("quote") or "").replace("|", "\\|")))
    lines.append("")
    lines.append("## Edges")
    lines.append("")
    lines.append("| id | source | target | relation | polarity | evidence_level | condition |")
    lines.append("|---|---|---|---|---|---|---|")
    for e in edges:
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" %
                     (e.get("id"), e.get("source"), e.get("target"),
                      e.get("relation"), e.get("polarity"), e.get("evidence_level"),
                      (e.get("condition") or "").replace("|", "\\|")))
    for key, title in (("queries", "Queries"), ("merges", "Cross-paper merges"),
                       ("conflicts", "Conflicts / non-merges"), ("sources", "Sources")):
        lines.append("")
        lines.append("## %s" % title)
        lines.append("")
        value = doc.get(key)
        if isinstance(value, list) and value:
            for item in value:
                lines.append("- %s" % json.dumps(item, ensure_ascii=False).replace("\n", " "))
        else:
            lines.append("(none)")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    # round-trip verify
    with open(graph_path, "r", encoding="utf-8") as fh:
        back = json.load(fh)
    if len(back.get("nodes", [])) != len(nodes) or len(back.get("edges", [])) != len(edges):
        return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Deterministic graph export (json/csv/md) with round-trip check")
    ap.add_argument("--graph", help="path to result.json / graph.json")
    ap.add_argument("--out-dir", help="directory to write export files")
    ap.add_argument("--self-test", action="store_true", help="run built-in self test")
    args = ap.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)
    if not args.graph or not args.out_dir:
        ap.error("--graph and --out-dir are required (or use --self-test)")
    try:
        doc = load_document(args.graph)
    except Exception as exc:  # noqa: BLE001
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    ok = export(doc, args.out_dir)
    if not ok:
        print("FAIL: exported graph.json round-trip mismatch")
        return 1
    print("EXPORT OK: graph.json, nodes.csv, edges.csv, graph.md written to %s"
          % args.out_dir)
    return 0


def self_test():
    import tempfile
    doc = {
        "case_id": "st-1", "status": "success",
        "nodes": [{"id": "n1", "label": "BERT", "entity_type": "method",
                   "anchors": [{"source_id": "P1", "paragraph_id": "p-1",
                                "quote": "BERT", "surface": "BERT"}]}],
        "edges": [{"id": "e1", "source": "n1", "target": "n1", "relation": "uses",
                   "polarity": "neutral", "evidence_level": "direct", "condition": None,
                   "evidence": [{"source_id": "P1", "paragraph_id": "p-1",
                                 "quote": "apply BERT"}]}],
        "queries": [], "merges": [], "conflicts": [],
        "sources": [{"source_id": "P1", "title": "t", "authors": [], "doi": "10/x"}],
    }
    with tempfile.TemporaryDirectory() as td:
        ok = export(doc, td)
        files = sorted(os.listdir(td))
    good = ok and files == ["edges.csv", "graph.json", "graph.md", "nodes.csv"]
    print("self-test graph_export: %s (files=%s)" % ("OK" if good else "FAIL", files))
    return good


if __name__ == "__main__":
    sys.exit(main())
