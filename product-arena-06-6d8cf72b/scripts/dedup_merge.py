#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic deduplication/merge of knowledge entries (notes) in result.json.

Addresses the "用得上" requirement: notes must be reusable and must not repeat
or contradict themselves. Within each note `type`, this script clusters entries
whose normalized text is identical or near-identical (character 2-gram Jaccard
Dice similarity >= threshold) and merges each cluster into one representative entry:

  * representative = the note with the most anchors (tie-break: longest text)
  * anchors / conditions / conflicts_with / related_to are union-merged
    (duplicates removed)
  * references to a merged note_id are remapped to the representative
  * every merge is appended to change_records and summarized in merge_report

The output is a new result.json (same top-level keys, notes replaced). The
Agent must re-run note_validator.py after merging.

Normalization is string-based and deterministic; it does NOT understand
semantics, so it may over-merge a pair that uses identical wording for
different findings — review the merge_report before finalizing.

Python 3 standard library only.
Exit codes: 0 = success, 2 = input error.
"""
import argparse
import json
import os
import re
import sys
import unicodedata

DEFAULT_THRESHOLD = 0.8


def norm(text):
    if not isinstance(text, str):
        text = str(text)
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[^\w\u4e00-\u9fff]+", "", t)
    return t


def bigrams(s):
    s = norm(s)
    if len(s) <= 2:
        return {s}
    return {s[i:i + 2] for i in range(len(s) - 1)}


def dice(a, b):
    """Symmetric bigram Dice similarity; robust to small length differences."""
    sa, sb = bigrams(a), bigrams(b)
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return 2.0 * len(sa & sb) / (len(sa) + len(sb))


def _dedup_list(items):
    seen = set()
    out = []
    for it in items:
        key = json.dumps(it, ensure_ascii=False, sort_keys=True) if isinstance(it, (dict, list)) else str(it)
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


def _anchor_key(a):
    if not isinstance(a, dict):
        return json.dumps(a, ensure_ascii=False)
    return json.dumps({k: a.get(k) for k in ("section_id", "page", "paragraph", "figure", "table", "quote")}, ensure_ascii=False, sort_keys=True)


def pick_representative(cluster):
    def score(n):
        n_anchors = len(n.get("anchors") or [])
        text_len = len(str(n.get("text", "")))
        return (n_anchors, text_len)
    return max(cluster, key=score)


def merge_cluster(cluster):
    rep = pick_representative(cluster)
    merged = dict(rep)
    anchors = []
    conditions = []
    conflicts = []
    related = []
    for n in cluster:
        anchors.extend(n.get("anchors") or [])
        conditions.extend(n.get("conditions") or [])
        conflicts.extend(n.get("conflicts_with") or [])
        related.extend(n.get("related_to") or [])
    # dedup anchors by content
    seen = set()
    uniq_anchors = []
    for a in anchors:
        k = _anchor_key(a)
        if k not in seen:
            seen.add(k)
            uniq_anchors.append(a)
    merged["anchors"] = uniq_anchors
    merged["conditions"] = _dedup_list(conditions)
    merged["conflicts_with"] = _dedup_list(conflicts)
    merged["related_to"] = _dedup_list(related)
    return merged


def dedup(notes, threshold=DEFAULT_THRESHOLD):
    """Return (merged_notes, merge_report)."""
    notes = [dict(n) for n in notes if isinstance(n, dict)]
    by_type = {}
    order = []
    for n in notes:
        t = n.get("type", "other")
        if t not in by_type:
            by_type[t] = []
            order.append(t)
        by_type[t].append(n)

    # union-find within each type
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for t in order:
        group = by_type[t]
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if norm(a.get("text", "")) == norm(b.get("text", "")):
                    union(id(a), id(b))
                elif dice(a.get("text", ""), b.get("text", "")) >= threshold:
                    union(id(a), id(b))

    clusters = {}
    for t in order:
        for n in by_type[t]:
            clusters.setdefault(find(id(n)), []).append(n)

    merged_notes = []
    id_map = {}
    merge_report = []
    for root, cluster in clusters.items():
        rep = pick_representative(cluster)
        merged = merge_cluster(cluster)
        kept_id = merged["note_id"]
        for n in cluster:
            id_map[n["note_id"]] = kept_id
        merged_notes.append(merged)
        if len(cluster) > 1:
            merged_ids = [n["note_id"] for n in cluster if n["note_id"] != kept_id]
            merge_report.append({
                "kept_note_id": kept_id,
                "merged_note_ids": merged_ids,
                "type": merged.get("type"),
                "reason": "identical" if all(norm(n.get("text", "")) == norm(rep.get("text", "")) for n in cluster) else "near_duplicate",
            })

    # remap cross references
    for n in merged_notes:
        for key in ("conflicts_with", "related_to"):
            vals = n.get(key)
            if isinstance(vals, list):
                remapped = []
                for v in vals:
                    remapped.append(id_map.get(v, v))
                n[key] = _dedup_list([r for r in remapped if r != n["note_id"]])

    # keep deterministic order: original order of first appearance
    first_pos = {n["note_id"]: i for i, n in enumerate(notes)}
    merged_notes.sort(key=lambda n: (min(first_pos.get(x, 0) for x in [n["note_id"]] + [m for m in id_map if id_map[m] == n["note_id"]] or [0]), n["note_id"]))

    return merged_notes, merge_report


def _sample_notes():
    return [
        {"note_id": "N1", "type": "finding", "text": "X raises Y by 3% in the synthetic sample.",
         "anchors": [{"section_id": "S3", "page": "3", "quote": "X raises Y"}],
         "conditions": [], "certainty": "reported", "status": "confirmed",
         "conflicts_with": [], "related_to": ["N2"]},
        {"note_id": "N2", "type": "finding", "text": "X raises Y by 3% in the synthetic sample",
         "anchors": [{"section_id": "S3", "page": "3", "table": "Table 1"}],
         "conditions": ["stationarity"], "certainty": "reported", "status": "confirmed",
         "conflicts_with": [], "related_to": []},
        {"note_id": "N3", "type": "finding", "text": "X raises Y by 3% in the synthetic dataset.",
         "anchors": [{"section_id": "S3", "page": "4"}],
         "conditions": [], "certainty": "reported", "status": "confirmed",
         "conflicts_with": [], "related_to": []},
        {"note_id": "N4", "type": "method", "text": "ordinary least squares regression",
         "anchors": [{"section_id": "S2", "page": "2"}],
         "conditions": [], "certainty": "reported", "status": "confirmed",
         "conflicts_with": [], "related_to": []},
    ]


def self_test():
    ok = True
    notes = _sample_notes()
    merged, report = dedup(notes, threshold=0.75)
    if len(merged) != 2:
        ok = False
        print("FAIL expected 2 merged notes, got %d" % len(merged))
    else:
        print("PASS 4 notes -> 2 merged notes (finding cluster of 3 + method)")
    if len(report) != 1:
        ok = False
        print("FAIL expected 1 merge report entry, got %d" % len(report))
    else:
        print("PASS merge_report entries=%d kept=%s merged=%s" % (
            len(report), report[0]["kept_note_id"], report[0]["merged_note_ids"]))
    merged_finding = [n for n in merged if n["type"] == "finding"][0]
    if len(merged_finding["anchors"]) != 3:
        ok = False
        print("FAIL merged finding should union 3 anchors, got %d" % len(merged_finding["anchors"]))
    else:
        print("PASS merged finding unioned %d anchors" % len(merged_finding["anchors"]))

    # 过合并防护：默认阈值下，"synthetic sample" vs "synthetic dataset"
    # （Dice≈0.776，落入旧 0.7 会误合并的区间）应保持分离。
    a = {"note_id": "A", "type": "finding", "text": "X raises Y by 3% in the synthetic sample",
         "anchors": [], "conditions": [], "certainty": "reported", "status": "confirmed",
         "conflicts_with": [], "related_to": []}
    b = {"note_id": "B", "type": "finding", "text": "X raises Y by 3% in the synthetic dataset",
         "anchors": [], "conditions": [], "certainty": "reported", "status": "confirmed",
         "conflicts_with": [], "related_to": []}
    m2, r2 = dedup([a, b], threshold=DEFAULT_THRESHOLD)
    if len(m2) != 2:
        ok = False
        print("FAIL default threshold should NOT merge sample vs dataset, got %d" % len(m2))
    else:
        print("PASS default threshold keeps semantically-different sample/dataset separate")
    return ok


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="dedup_merge.py",
        description="Deduplicate and merge near-identical knowledge entries (notes) in result.json.",
    )
    p.add_argument("input", nargs="?", help="path to result.json (default: /app/output/result.json then ./result.json)")
    p.add_argument("--out", metavar="FILE", help="write merged result.json to FILE instead of stdout")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="bigram Dice threshold for near-duplicates (default 0.8)")
    p.add_argument("--self-test", action="store_true", help="run self-contained checks and exit")
    args = p.parse_args(argv)

    if args.self_test:
        sys.exit(0 if self_test() else 1)

    path = args.input
    if not path:
        for cand in ("/app/output/result.json", "result.json"):
            if os.path.exists(cand):
                path = cand
                break
    if not path or not os.path.exists(path):
        print("error: result.json not found (pass path explicitly)", file=sys.stderr)
        return 2

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print("error: cannot read/parse JSON: %s" % exc, file=sys.stderr)
        return 2

    if not isinstance(data, dict) or not isinstance(data.get("notes"), list):
        print("error: input must be a result.json object with a 'notes' list", file=sys.stderr)
        return 2

    merged, report = dedup(data["notes"], threshold=args.threshold)
    out_data = dict(data)
    out_data["notes"] = merged
    out_data["merge_report"] = report
    cr = out_data.get("change_records")
    if not isinstance(cr, list):
        cr = []
        out_data["change_records"] = cr
    for entry in report:
        cr.append({"step": "dedup_merge", "action": "merged %s into %s" % (", ".join(entry["merged_note_ids"]), entry["kept_note_id"]), "basis": entry["reason"]})
    out = json.dumps(out_data, ensure_ascii=False, indent=2)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(out + "\n")
        except OSError as exc:
            print("error: cannot write output: %s" % exc, file=sys.stderr)
            return 2
        print("merged %d -> %d notes; %d clusters merged; wrote %s" % (len(data["notes"]), len(merged), len(report), args.out))
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
