#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic structural gate for a literature knowledge graph.

Validates the machine-checkable part of the graph contract (structure, id
uniqueness, controlled vocabularies, node/edge cross references, source
declarations, and anchor non-emptiness). Semantic truth ("does this quote
really support this relation?") is NOT checkable here and remains a
discipline step in SKILL.md.

Exit codes: 0 = pass, 1 = violations found, 2 = input error (bad JSON / path).
"""
import argparse
import json
import sys

ENTITY_TYPES = {"researcher", "material", "method", "task", "metric", "finding", "other"}

RELATIONS = {
    "uses", "applies", "employs", "evaluates", "performs", "measures",
    "reports", "compares", "outperforms", "underperforms", "equals",
    "supports", "contradicts", "causes", "produces", "yields",
    "is_a", "part_of", "associated_with", "co_occurs_with",
}

EVIDENCE_LEVELS = {"direct", "reported", "inferred", "co_occurrence"}
POLARITIES = {"positive", "negative", "neutral"}
STATUSES = {"success", "partial", "failed"}


def load_document(path):
    """Load a result.json (with a `graph` key) or a bare graph document.

    Returns a dict that always carries `nodes` and `edges` at the top level.
    """
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("top-level JSON value must be an object")
    doc = dict(data)
    if "graph" in doc and isinstance(doc["graph"], dict):
        g = doc["graph"]
        doc["nodes"] = list(g.get("nodes", []))
        doc["edges"] = list(g.get("edges", []))
        if "sources" not in doc:
            doc["sources"] = g.get("sources", [])
        if "merges" not in doc:
            doc["merges"] = g.get("merges", [])
        if "conflicts" not in doc:
            doc["conflicts"] = g.get("conflicts", [])
    else:
        doc.setdefault("nodes", [])
        doc.setdefault("edges", [])
    return doc


def _nonempty(v):
    return isinstance(v, str) and bool(v.strip())


def check(doc):
    problems = []
    warnings = []

    if not isinstance(doc.get("case_id"), str) or not doc["case_id"].strip():
        problems.append("case_id is missing or empty")
    if doc.get("status") not in STATUSES:
        problems.append("status must be one of %s" % sorted(STATUSES))

    nodes = doc.get("nodes", [])
    edges = doc.get("edges", [])
    sources = doc.get("sources", [])
    custom_relations = set()
    for item in (doc.get("custom_relations") or []):
        if isinstance(item, dict) and isinstance(item.get("relation"), str):
            custom_relations.add(item["relation"])
        elif isinstance(item, str):
            custom_relations.add(item)
    allowed_relations = RELATIONS | custom_relations

    if not isinstance(nodes, list) or not isinstance(edges, list):
        problems.append("nodes and edges must be lists")
        return problems, warnings

    node_ids = set()
    seen_node = set()
    for node in nodes:
        if not isinstance(node, dict):
            problems.append("a node entry is not an object")
            continue
        nid = node.get("id")
        if not _nonempty(nid):
            problems.append("a node has empty/missing id")
            continue
        if nid in seen_node:
            problems.append("duplicate node id: %s" % nid)
        seen_node.add(nid)
        node_ids.add(nid)
        if node.get("entity_type") not in ENTITY_TYPES:
            problems.append("node %s: entity_type not in %s" % (nid, sorted(ENTITY_TYPES)))
        if not _nonempty(node.get("label")):
            problems.append("node %s: label is empty" % nid)
        anchors = node.get("anchors")
        if not isinstance(anchors, list) or len(anchors) == 0:
            problems.append(
                "node %s: anchors must be a non-empty list (every substantive "
                "node needs a source_id/paragraph_id/quote)" % nid)
            continue
        for i, a in enumerate(anchors):
            if not isinstance(a, dict):
                problems.append("node %s anchor[%d]: not an object" % (nid, i))
                continue
            if not _nonempty(a.get("source_id")):
                problems.append("node %s anchor[%d]: empty source_id" % (nid, i))
            if not _nonempty(a.get("paragraph_id")):
                problems.append("node %s anchor[%d]: empty paragraph_id" % (nid, i))
            if not _nonempty(a.get("quote")):
                problems.append("node %s anchor[%d]: empty quote" % (nid, i))

    seen_edge = set()
    for edge in edges:
        if not isinstance(edge, dict):
            problems.append("an edge entry is not an object")
            continue
        eid = edge.get("id")
        if not _nonempty(eid):
            problems.append("an edge has empty/missing id")
            continue
        if eid in seen_edge:
            problems.append("duplicate edge id: %s" % eid)
        seen_edge.add(eid)
        if edge.get("source") not in node_ids:
            problems.append("edge %s: source %r is not a declared node id" % (eid, edge.get("source")))
        if edge.get("target") not in node_ids:
            problems.append("edge %s: target %r is not a declared node id" % (eid, edge.get("target")))
        rel = edge.get("relation")
        if rel not in allowed_relations:
            problems.append(
                "edge %s: relation %r not in controlled vocabulary; add it to "
                "top-level custom_relations" % (eid, rel))
        if edge.get("evidence_level") not in EVIDENCE_LEVELS:
            problems.append("edge %s: evidence_level not in %s" % (eid, sorted(EVIDENCE_LEVELS)))
        if edge.get("polarity") not in POLARITIES:
            problems.append("edge %s: polarity not in %s" % (eid, sorted(POLARITIES)))
        ev = edge.get("evidence")
        if not isinstance(ev, list) or len(ev) == 0:
            problems.append("edge %s: evidence must be a non-empty list" % eid)
            continue
        for i, e in enumerate(ev):
            if not isinstance(e, dict):
                problems.append("edge %s evidence[%d]: not an object" % (eid, i))
                continue
            if not _nonempty(e.get("source_id")):
                problems.append("edge %s evidence[%d]: empty source_id" % (eid, i))
            if not _nonempty(e.get("paragraph_id")):
                problems.append("edge %s evidence[%d]: empty paragraph_id" % (eid, i))
            if not _nonempty(e.get("quote")):
                problems.append("edge %s evidence[%d]: empty quote" % (eid, i))

    source_ids = set()
    for s in sources:
        if not isinstance(s, dict):
            problems.append("a source entry is not an object")
            continue
        if _nonempty(s.get("source_id")):
            source_ids.add(s["source_id"])
        else:
            problems.append("a source entry has empty source_id")

    # Every referenced source_id must be declared in sources[].
    referenced = set()
    for node in nodes:
        for a in (node.get("anchors") or []):
            if isinstance(a, dict) and _nonempty(a.get("source_id")):
                referenced.add(a["source_id"])
    for edge in edges:
        for e in (edge.get("evidence") or []):
            if isinstance(e, dict) and _nonempty(e.get("source_id")):
                referenced.add(e["source_id"])
    for q in (doc.get("queries") or []):
        if isinstance(q, dict):
            for e in (q.get("evidence") or []):
                if isinstance(e, dict) and _nonempty(e.get("source_id")):
                    referenced.add(e["source_id"])
    for m in (doc.get("merges") or []):
        if isinstance(m, dict):
            for e in (m.get("evidence") or []):
                if isinstance(e, dict) and _nonempty(e.get("source_id")):
                    referenced.add(e["source_id"])
    for c in (doc.get("conflicts") or []):
        if isinstance(c, dict):
            for e in (c.get("evidence") or []):
                if isinstance(e, dict) and _nonempty(e.get("source_id")):
                    referenced.add(e["source_id"])

    dangling = referenced - source_ids
    if dangling:
        problems.append("referenced source_id not declared in sources[]: %s" % sorted(dangling))

    queries = doc.get("queries") or []
    if isinstance(queries, list):
        if len(queries) < 3:
            warnings.append("fewer than 3 executed queries (required by task contract): %d" % len(queries))
    else:
        warnings.append("queries must be a list; missing query evidence section")

    if doc.get("status") in ("partial", "failed"):
        if not isinstance(doc.get("uncertainty"), list) or len(doc.get("uncertainty", [])) == 0:
            problems.append("status is %s but uncertainty is empty" % doc["status"])

    return problems, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Structural gate for literature knowledge graph result.json")
    ap.add_argument("result_json", nargs="?", help="path to result.json / graph.json")
    ap.add_argument("--self-test", action="store_true", help="run built-in self test")
    ap.add_argument("--quiet", action="store_true", help="suppress per-problem output")
    args = ap.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)

    if not args.result_json:
        ap.error("result_json is required (or use --self-test)")
    try:
        doc = load_document(args.result_json)
    except Exception as exc:  # noqa: BLE001
        print("ERROR: cannot read document: %s" % exc, file=sys.stderr)
        return 2
    problems, warnings = check(doc)
    for w in warnings:
        print("WARN: %s" % w)
    if problems:
        for p in problems:
            print("VIOLATION: %s" % p)
        print("FAIL: %d violation(s)" % len(problems))
        return 1
    print("PASS: graph schema contract satisfied (%d nodes, %d edges)" %
          (len(doc.get("nodes", [])), len(doc.get("edges", []))))
    return 0


def self_test():
    good = {
        "case_id": "st-1", "status": "success",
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
        "queries": [
            {"query_id": "q1", "text": "q1", "results": [], "evidence": [], "uncertain": []},
            {"query_id": "q2", "text": "q2", "results": [], "evidence": [], "uncertain": []},
            {"query_id": "q3", "text": "q3", "results": [], "evidence": [], "uncertain": []},
        ],
        "merges": [], "conflicts": [],
        "sources": [{"source_id": "P1", "title": "t", "authors": ["a"], "doi": "10/x"}],
        "uncertainty": [], "change_records": [],
        "custom_relations": [],
    }
    problems, warnings = check(good)
    bad = dict(good)
    bad["nodes"][0]["anchors"] = []
    bad["edges"][0]["relation"] = "not_in_vocab"
    bad["edges"][0]["evidence"][0]["source_id"] = "P9"
    bad["queries"] = bad["queries"][:1]
    bad_problems, _ = check(bad)
    ok = (problems == [] and
          any("anchors" in p for p in bad_problems) and
          any("not_in_vocab" in p for p in bad_problems) and
          any("P9" in p for p in bad_problems))
    print("self-test graph_schema: %s (good=%d problems, bad detected=%s)" %
          ("OK" if ok else "FAIL", len(problems), len(bad_problems)))
    return ok


if __name__ == "__main__":
    sys.exit(main())
