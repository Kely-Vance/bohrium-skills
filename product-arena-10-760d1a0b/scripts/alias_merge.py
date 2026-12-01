#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic entity-normalization + merge/conflict decision support.

Addresses "对得齐": propose merges only when there is a deterministic,
evidence-shaped reason (exact normalized match, an explicitly supplied
abbreviation map, or a surface-form parenthetical abbreviation), and flag
namesake risk when the same surface maps to different entity types. It never
auto-merges; the Agent must confirm each proposal with evidence in result.json.

Output keys:
  merge_proposals: [{canonical_id, merged_ids, basis, matched_surface, note}]
  conflict_flags:  [{node_a, node_b, kind, reason}]
  unmatched:       [notes about abbreviations seen but not resolvable]

Exit codes: 0 = success (proposals computed), 2 = input error.
"""
import argparse
import json
import re
import sys

from graph_schema import load_document, ENTITY_TYPES

_PAREN_ABBR = re.compile(r"\(\s*([A-Za-z][A-Za-z0-9\-\.]{0,30})\s*\)")


def norm_key(s):
    if s is None:
        return ""
    s = str(s).replace("\u00a0", " ").replace("\t", " ").replace("\n", " ")
    s = " ".join(s.split())
    s = s.strip().strip(".,;:()[]\"'").strip()
    return s.casefold()


def _surfaces(node):
    out = []
    if isinstance(node.get("label"), str) and node["label"].strip():
        out.append(node["label"].strip())
    for a in (node.get("anchors") or []):
        if isinstance(a, dict) and isinstance(a.get("surface"), str) and a["surface"].strip():
            out.append(a["surface"].strip())
    return out


def run(doc, abbrev_map=None):
    abbrev_map = abbrev_map or {}
    # Build a normalized short<->long lookup from the supplied map.
    abbrev_lookup = {}
    for short, long in abbrev_map.items():
        abbrev_lookup.setdefault(norm_key(short), set()).add(norm_key(long))
        abbrev_lookup.setdefault(norm_key(long), set()).add(norm_key(short))

    nodes = doc.get("nodes", [])
    # node id -> set of normalized surface keys
    node_keys = {}
    node_types = {}
    node_labels = {}
    for node in nodes:
        nid = node.get("id")
        if not nid:
            continue
        keys = set()
        for s in _surfaces(node):
            keys.add(norm_key(s))
            m = _PAREN_ABBR.search(s)
            if m:
                abbr = norm_key(m.group(1))
                full = norm_key(s[:m.start()].strip())
                if abbr and full and full != abbr:
                    keys.add(abbr)
                    keys.add(full)
                    abbrev_lookup.setdefault(abbr, set()).add(full)
                    abbrev_lookup.setdefault(full, set()).add(abbr)
        node_keys[nid] = keys
        node_types[nid] = node.get("entity_type")
        node_labels[nid] = node.get("label", nid)

    # key -> set of node ids
    key_to_nodes = {}
    for nid, keys in node_keys.items():
        for k in keys:
            key_to_nodes.setdefault(k, set()).add(nid)

    merge_proposals = []
    conflict_flags = []
    seen_pairs = set()

    def pair_key(a, b):
        return tuple(sorted([a, b]))

    for key, ids in key_to_nodes.items():
        id_list = sorted(ids)
        for i in range(len(id_list)):
            for j in range(i + 1, len(id_list)):
                a, b = id_list[i], id_list[j]
                if a == b:
                    continue
                pk = pair_key(a, b)
                if pk in seen_pairs:
                    continue
                seen_pairs.add(pk)
                ta, tb = node_types.get(a), node_types.get(b)
                if ta == tb:
                    merge_proposals.append({
                        "canonical_id": a,
                        "merged_ids": [a, b],
                        "basis": "exact_normalized_match",
                        "matched_surface": key,
                        "note": "same entity_type=%s; Agent must confirm with anchored evidence" % ta,
                    })
                else:
                    conflict_flags.append({
                        "node_a": a, "node_b": b,
                        "kind": "namesake_risk",
                        "reason": ("identical normalized surface %r maps to different "
                                   "entity_type %r vs %r; keep separate unless explicit "
                                   "evidence says they are the same object" % (key, ta, tb)),
                    })

    # Abbreviation-based proposals (defined or parenthetical), restricted to
    # node ids not already pairwise proposed above.
    for short, longs in abbrev_lookup.items():
        short_ids = key_to_nodes.get(short, set())
        for long in longs:
            long_ids = key_to_nodes.get(long, set())
            for a in sorted(short_ids):
                for b in sorted(long_ids):
                    if a == b:
                        continue
                    pk = pair_key(a, b)
                    if pk in seen_pairs:
                        continue
                    seen_pairs.add(pk)
                    ta, tb = node_types.get(a), node_types.get(b)
                    if ta == tb:
                        merge_proposals.append({
                            "canonical_id": a,
                            "merged_ids": [a, b],
                            "basis": "defined_or_parenthetical_abbreviation",
                            "matched_surface": "%s <-> %s" % (short, long),
                            "note": ("abbreviation map/parenthetical; Agent must confirm "
                                     "the expansion is the one meant in BOTH papers"),
                        })
                    else:
                        conflict_flags.append({
                            "node_a": a, "node_b": b,
                            "kind": "namesake_risk",
                            "reason": ("abbreviation match %r vs %r crosses entity_type "
                                       "%r vs %r; do not merge blindly" % (short, long, ta, tb)),
                        })

    unmatched = []
    for short in sorted(abbrev_lookup.keys()):
        if short not in key_to_nodes:
            unmatched.append("abbreviation %r is defined in map but never appears" % short)
    return {
        "merge_proposals": merge_proposals,
        "conflict_flags": conflict_flags,
        "unmatched": unmatched,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Deterministic entity normalization / merge decision support")
    ap.add_argument("--graph", help="path to result.json / graph.json")
    ap.add_argument("--abbrev-map", help="optional json {short: long, ...}")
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
        abbrev_map = {}
        if args.abbrev_map:
            with open(args.abbrev_map, "r", encoding="utf-8") as fh:
                abbrev_map = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    result = run(doc, abbrev_map)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("wrote merge/conflict proposals to %s (%d merge, %d conflict)"
              % (args.out, len(result["merge_proposals"]), len(result["conflict_flags"])))
    else:
        print(text)
    return 0


def self_test():
    doc = {
        "nodes": [
            {"id": "n1", "label": "BERT", "entity_type": "method",
             "anchors": [{"source_id": "P1", "paragraph_id": "p-1", "quote": "BERT",
                          "surface": "BERT"}]},
            {"id": "n2", "label": "Bidirectional Encoder Representations from Transformers (BERT)",
             "entity_type": "method",
             "anchors": [{"source_id": "P2", "paragraph_id": "p-5",
                          "quote": "Bidirectional Encoder Representations from Transformers (BERT)",
                          "surface": "Bidirectional Encoder Representations from Transformers (BERT)"}]},
            {"id": "n3", "label": "BERT", "entity_type": "material",
             "anchors": [{"source_id": "P2", "paragraph_id": "p-6", "quote": "BERT",
                          "surface": "BERT"}]},
        ],
        "edges": [], "queries": [], "merges": [], "conflicts": [],
    }
    res = run(doc, {"BERT": "Bidirectional Encoder Representations from Transformers"})
    ok = (any("n1" in m["merged_ids"] and "n2" in m["merged_ids"]
              for m in res["merge_proposals"]) and
          any("namesake_risk" in c["kind"] for c in res["conflict_flags"]))
    print("self-test alias_merge: %s (%d merge proposals, %d conflict flags)"
          % ("OK" if ok else "FAIL", len(res["merge_proposals"]), len(res["conflict_flags"])))
    return ok


if __name__ == "__main__":
    sys.exit(main())
