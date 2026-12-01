#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic back-check that every node/edge anchor resolves to source text.

For every node anchor, edge evidence entry, query evidence, merge evidence and
conflict evidence this script verifies:
  1. source_id is a key in the paragraphs index (i.e. a real provided source);
  2. paragraph_id exists inside that source (JATS paragraph id, not a PDF page);
  3. the quote, after whitespace normalization, is a verbatim substring of the
     indexed paragraph text.

Normalization collapses all runs of whitespace (including non-breaking spaces)
to single spaces, which tolerates linearized inline formulas / sub/superscripts
without accepting paraphrases. Case is preserved: quotes must be verbatim.

Accepted index forms:
  {"P1": {"p-1": "text ..."}, "P2": {"p-3": "text ..."}}
  {"paragraphs": [{"source_id": "P1", "paragraph_id": "p-1", "text": "..."}]}

Exit codes: 0 = pass, 1 = unresolved anchors, 2 = input error.
"""
import argparse
import json
import sys

from graph_schema import load_document


def norm(s):
    if s is None:
        return ""
    s = str(s).replace("\u00a0", " ").replace("\t", " ").replace("\n", " ")
    return " ".join(s.split())


def load_index(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    index = {}
    if isinstance(data, dict) and "paragraphs" in data and isinstance(data["paragraphs"], list):
        for p in data["paragraphs"]:
            if not isinstance(p, dict):
                continue
            sid = p.get("source_id")
            pid = p.get("paragraph_id")
            text = p.get("text")
            if not sid or not pid or text is None:
                continue
            index.setdefault(sid, {})[pid] = text
    elif isinstance(data, dict):
        for sid, paras in data.items():
            if isinstance(paras, dict):
                for pid, text in paras.items():
                    index.setdefault(sid, {})[str(pid)] = text
    return index


def _evidence_iter(doc):
    """Yield (context, source_id, paragraph_id, quote) for every anchor."""
    for node in doc.get("nodes", []):
        for a in (node.get("anchors") or []):
            yield ("node %s" % node.get("id", "?"), a)
    for edge in doc.get("edges", []):
        for e in (edge.get("evidence") or []):
            yield ("edge %s" % edge.get("id", "?"), e)
    for q in (doc.get("queries") or []):
        for e in (q.get("evidence") or []):
            yield ("query %s" % q.get("query_id", "?"), e)
    for m in (doc.get("merges") or []):
        for e in (m.get("evidence") or []):
            yield ("merge %s" % m.get("canonical_id", "?"), e)
    for c in (doc.get("conflicts") or []):
        for e in (c.get("evidence") or []):
            yield ("conflict %s/%s" % (c.get("node_a", "?"), c.get("node_b", "?")), e)


def check(doc, index):
    problems = []
    checked = 0
    for ctx, ev in _evidence_iter(doc):
        if not isinstance(ev, dict):
            problems.append("%s: evidence entry is not an object" % ctx)
            continue
        sid = ev.get("source_id")
        pid = ev.get("paragraph_id")
        quote = ev.get("quote")
        checked += 1
        if not sid:
            problems.append("%s: missing source_id" % ctx)
            continue
        if not pid:
            problems.append("%s: missing paragraph_id" % ctx)
            continue
        if quote is None:
            problems.append("%s: missing quote" % ctx)
            continue
        if sid not in index:
            problems.append("%s: source_id %r not in paragraphs index" % (ctx, sid))
            continue
        if pid not in index[sid]:
            problems.append(
                "%s: paragraph_id %r not in source %r (known ids: %s)"
                % (ctx, pid, sid, sorted(index[sid].keys())[:8]))
            continue
        para = index[sid][pid]
        q = norm(quote)
        if not q:
            problems.append("%s: empty quote" % ctx)
            continue
        if q not in norm(para):
            problems.append(
                "%s: quote is not a verbatim substring of paragraph %r/%r"
                % (ctx, sid, pid))
    return problems, checked


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Back-check graph anchors against a source paragraphs index")
    ap.add_argument("result_json", nargs="?", help="path to result.json / graph.json")
    ap.add_argument("--paragraphs", help="path to paragraphs index json")
    ap.add_argument("--self-test", action="store_true", help="run built-in self test")
    args = ap.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)
    if not args.result_json or not args.paragraphs:
        ap.error("result_json and --paragraphs are required (or use --self-test)")
    try:
        doc = load_document(args.result_json)
        index = load_index(args.paragraphs)
    except Exception as exc:  # noqa: BLE001
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    problems, checked = check(doc, index)
    if problems:
        for p in problems:
            print("UNRESOLVED: %s" % p)
        print("FAIL: %d unresolved anchor(s) out of %d checked" % (len(problems), checked))
        return 1
    print("PASS: all %d anchor(s) resolve to source paragraphs verbatim" % checked)
    return 0


def self_test():
    index = {"P1": {"p-1": "We apply BERT  to the GLUE benchmark."}}
    doc = {
        "nodes": [
            {"id": "n1", "label": "BERT", "entity_type": "method",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-1",
                          "quote": "BERT", "surface": "BERT"}]},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n1", "relation": "uses",
             "polarity": "neutral", "evidence_level": "direct", "condition": None,
             "evidence": [{"source_id": "P1", "paragraph_id": "p-1",
                           "quote": "We apply BERT"}]},
        ],
        "queries": [], "merges": [], "conflicts": [],
    }
    problems, checked = check(doc, index)
    bad_doc = {
        "nodes": [
            {"id": "n1", "label": "X", "entity_type": "other",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-9", "quote": "BERT"}]},
        ],
        "edges": [], "queries": [], "merges": [], "conflicts": [],
    }
    bad_problems, _ = check(bad_doc, index)
    ok = (problems == [] and checked == 2 and
          any("p-9" in p for p in bad_problems))
    print("self-test anchor_backcheck: %s (good=%d problems, bad=%d detected)"
          % ("OK" if ok else "FAIL", len(problems), len(bad_problems)))
    return ok


if __name__ == "__main__":
    sys.exit(main())
