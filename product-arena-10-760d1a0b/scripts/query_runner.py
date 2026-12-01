#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic query runner over a literature knowledge graph.

Each query returns a result subgraph AND the evidence (source_id /
paragraph_id / verbatim quote) for every returned node and edge, so answers
remain "查得到、回得去".

Supported query types:
  nodes_by_type    args: entity_type=<type>
  node_lookup      args: text=<substring>  (label/surface/quote, case-insensitive)
  neighbors        args: node_id=<id>
  edges_by_relation args: relation=<relation>
  path             args: from=<id>,to=<id>  (undirected BFS)
  weak_edges       args: (none)  -> edges with evidence_level inferred/co_occurrence
  cross_paper      args: (none)  -> merged nodes, merges, conflicts, and a warning
                   for any edge whose evidence spans more than one source.

CLI query syntax:  --query "nodes_by_type:entity_type=method"
                   --query-file queries.json   (array of {query_id, type, args})

Exit codes: 0 = success, 2 = input error. A query that finds nothing is a
valid answer (empty results) and is reported, not an error.
"""
import argparse
import json
import sys
from collections import deque

from graph_schema import load_document

QUERY_TYPES = {"nodes_by_type", "node_lookup", "neighbors", "edges_by_relation",
               "path", "weak_edges", "cross_paper"}


def _parse_query(text):
    if ":" not in text:
        raise ValueError("query must be TYPE:key=value[,key=value...]")
    qtype, rest = text.split(":", 1)
    qtype = qtype.strip()
    if qtype not in QUERY_TYPES:
        raise ValueError("unknown query type %r" % qtype)
    args = {}
    for part in rest.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError("query arg %r lacks '='" % part)
        k, v = part.split("=", 1)
        args[k.strip()] = v.strip()
    return qtype, args


def _node_evidence(node):
    out = []
    for a in (node.get("anchors") or []):
        out.append({"source_id": a.get("source_id"),
                    "paragraph_id": a.get("paragraph_id"),
                    "quote": a.get("quote")})
    return out


def _edge_evidence(edge):
    out = []
    for e in (edge.get("evidence") or []):
        out.append({"source_id": e.get("source_id"),
                    "paragraph_id": e.get("paragraph_id"),
                    "quote": e.get("quote")})
    return out


def _dedup(items):
    seen = set()
    out = []
    for it in items:
        key = json.dumps(it, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


def _run_one(qtype, args, doc):
    nodes = doc.get("nodes", [])
    edges = doc.get("edges", [])
    node_by_id = {n.get("id"): n for n in nodes if n.get("id")}

    if qtype == "nodes_by_type":
        et = args.get("entity_type", "")
        hits = [n for n in nodes if n.get("entity_type") == et]
        results = [{"type": "node", "node": n, "evidence": _node_evidence(n)} for n in hits]
        return results, []

    if qtype == "node_lookup":
        text = (args.get("text", "") or "").casefold()
        hits = []
        for n in nodes:
            blob = (n.get("label", "") + " " + " ".join(
                a.get("surface", "") or "" for a in (n.get("anchors") or []))).casefold()
            if text in blob or any(text in (a.get("quote") or "").casefold()
                                   for a in (n.get("anchors") or [])):
                hits.append(n)
        results = [{"type": "node", "node": n, "evidence": _node_evidence(n)} for n in hits]
        return results, []

    if qtype == "neighbors":
        nid = args.get("node_id", "")
        if nid not in node_by_id:
            return [], ["node_id %r not found" % nid]
        results = []
        for e in edges:
            if e.get("source") == nid or e.get("target") == nid:
                other = e.get("target") if e.get("source") == nid else e.get("source")
                results.append({"type": "edge", "edge": e, "evidence": _edge_evidence(e)})
                if other in node_by_id:
                    results.append({"type": "node", "node": node_by_id[other],
                                    "evidence": _node_evidence(node_by_id[other])})
        return results, []

    if qtype == "edges_by_relation":
        rel = args.get("relation", "")
        hits = [e for e in edges if e.get("relation") == rel]
        results = [{"type": "edge", "edge": e, "evidence": _edge_evidence(e)} for e in hits]
        return results, []

    if qtype == "path":
        src = args.get("from", "")
        dst = args.get("to", "")
        if src not in node_by_id:
            return [], ["from node %r not found" % src]
        if dst not in node_by_id:
            return [], ["to node %r not found" % dst]
        adj = {}
        for e in edges:
            s, t = e.get("source"), e.get("target")
            if s not in node_by_id or t not in node_by_id:
                continue
            adj.setdefault(s, []).append((t, e))
            adj.setdefault(t, []).append((s, e))
        prev = {src: None}
        q = deque([src])
        while q:
            cur = q.popleft()
            if cur == dst:
                break
            for nxt, _e in adj.get(cur, []):
                if nxt not in prev:
                    prev[nxt] = (cur, _e)
                    q.append(nxt)
        if dst not in prev:
            return [], ["no path between %r and %r" % (src, dst)]
        path_nodes, path_edges = [], []
        cur = dst
        while cur is not None:
            path_nodes.append(node_by_id[cur])
            step = prev[cur]
            if step is None:
                break
            path_edges.append(step[1])
            cur = step[0]
        path_nodes.reverse()
        path_edges.reverse()
        results = [{"type": "node", "node": n, "evidence": _node_evidence(n)}
                   for n in path_nodes]
        results += [{"type": "edge", "edge": e, "evidence": _edge_evidence(e)}
                    for e in path_edges]
        return results, []

    if qtype == "weak_edges":
        hits = [e for e in edges if e.get("evidence_level") in ("inferred", "co_occurrence")]
        results = [{"type": "edge", "edge": e, "evidence": _edge_evidence(e)} for e in hits]
        return results, []

    if qtype == "cross_paper":
        results = []
        warns = []
        for n in nodes:
            srcs = {a.get("source_id") for a in (n.get("anchors") or []) if a.get("source_id")}
            if len(srcs) >= 2:
                results.append({"type": "node", "node": n, "evidence": _node_evidence(n),
                                "note": "merged node spanning sources %s" % sorted(srcs)})
        for m in (doc.get("merges") or []):
            results.append({"type": "merge", "merge": m,
                            "evidence": m.get("evidence") or []})
        for c in (doc.get("conflicts") or []):
            results.append({"type": "conflict", "conflict": c,
                            "evidence": c.get("evidence") or []})
        for e in edges:
            srcs = {ev.get("source_id") for ev in (e.get("evidence") or []) if ev.get("source_id")}
            if len(srcs) >= 2:
                warns.append("edge %s has evidence spanning %s: a single claim should "
                             "belong to one source; cross-paper alignment belongs in "
                             "merges/conflicts" % (e.get("id"), sorted(srcs)))
        return results, warns

    return [], ["unknown query type %r" % qtype]


def run_queries(doc, specs):
    out = []
    for i, spec in enumerate(specs):
        if isinstance(spec, str):
            qtype, args = _parse_query(spec)
            qid = "q%d" % (i + 1)
        else:
            qtype = spec.get("type")
            args = spec.get("args") or {}
            qid = spec.get("query_id", "q%d" % (i + 1))
        try:
            results, warns = _run_one(qtype, args, doc)
        except Exception as exc:  # noqa: BLE001
            results, warns = [], [str(exc)]
        evidence = _dedup([e for r in results for e in (r.get("evidence") or [])])
        out.append({
            "query_id": qid,
            "text": " ".join(["%s %s" % (qtype, args)]).strip(),
            "type": qtype,
            "args": args,
            "results": results,
            "evidence": evidence,
            "uncertain": warns,
        })
    return {"queries": out}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Deterministic query runner for a literature knowledge graph")
    ap.add_argument("--graph", help="path to result.json / graph.json")
    ap.add_argument("--query", action="append", default=[],
                    help="query spec TYPE:key=value[,key=value]; repeatable")
    ap.add_argument("--query-file", help="json array of {query_id, type, args}")
    ap.add_argument("--out", help="optional output json path (default stdout)")
    ap.add_argument("--self-test", action="store_true", help="run built-in self test")
    args = ap.parse_args(argv)

    if args.self_test:
        ok = self_test()
        sys.exit(0 if ok else 1)
    if not args.graph:
        ap.error("--graph is required (or use --self-test)")
    try:
        doc = load_document(args.graph)
        specs = list(args.query)
        if args.query_file:
            with open(args.query_file, "r", encoding="utf-8") as fh:
                more = json.load(fh)
            if not isinstance(more, list):
                raise ValueError("query-file must contain a JSON array")
            specs.extend(more)
        if not specs:
            raise ValueError("no queries given: use --query or --query-file")
    except Exception as exc:  # noqa: BLE001
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    result = run_queries(doc, specs)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("wrote %d query result(s) to %s" % (len(result["queries"]), args.out))
    else:
        print(text)
    return 0


def self_test():
    doc = {
        "nodes": [
            {"id": "n1", "label": "BERT", "entity_type": "method",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "BERT",
                          "surface": "BERT"}]},
            {"id": "n2", "label": "GLUE benchmark", "entity_type": "task",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-1",
                          "quote": "GLUE benchmark", "surface": "GLUE benchmark"}]},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n2", "relation": "applies",
             "polarity": "neutral", "evidence_level": "direct", "condition": None,
             "evidence": [{"source_id": "P1", "paragraph_id": "p-1",
                           "quote": "apply BERT to the GLUE benchmark"}]},
        ],
        "queries": [], "merges": [], "conflicts": [],
    }
    out = run_queries(doc, ["nodes_by_type:entity_type=method",
                            "neighbors:node_id=n1",
                            "path:from=n1,to=n2"])
    ok = (len(out["queries"]) == 3 and
          len(out["queries"][0]["results"]) == 1 and
          len(out["queries"][1]["results"]) >= 2 and
          len(out["queries"][2]["results"]) >= 3 and
          all(q["evidence"] for q in out["queries"]))
    print("self-test query_runner: %s (%d queries, evidence sizes=%s)"
          % ("OK" if ok else "FAIL", len(out["queries"]),
             [len(q["evidence"]) for q in out["queries"]]))
    return ok


if __name__ == "__main__":
    sys.exit(main())
