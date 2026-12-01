#!/usr/bin/env python3
"""assertion_schema.py — validate a Nanopublication-style result.json (red candidate).

This is a strict superset of the blue schema gate: same shape/cross-reference
checks, plus stricter source-traceability (version presence, identifier-key
allowlist) so the "追得回" chain is complete at the structural level.

This is the *structure* gate of the discipline workflow. It checks that the
Agent actually produced one nanopublication per single assertion (instead of
stuffing a whole paragraph into one field) and that every assertion carries the
fields the contract requires:

  * top-level: case_id, status, nanopublications, sources, uncertainty,
    change_records (+ optional custom_predicates)
  * each nanopublication: unique id + assertion (statement / subject / predicate
    / object / polarity) + evidence (quote / offsets / location) + provenance
    (source_id / evidence_type) + confidence (level / basis)
  * predicate is a controlled relation token (base vocabulary, extendable only
    via an explicit top-level custom_predicates override — never silently)
  * provenance.source_id points to a declared source entry
  * sources carry title + authors + year + version + identifiers for traceback
  * status enum and honest-status hints

This script intentionally validates *shape and cross-references*, not whether a
quote is a verbatim substring of the source paragraph; that is the job of the
companion script evidence_align.py (blue discipline step 4).

Exit code: 0 = valid, 1 = violations, 2 = input error. Use --self-test.
"""
import argparse
import json
import sys

# Controlled relation vocabulary (base). New relations must be declared in the
# result's top-level `custom_predicates` and their necessity justified in
# change_records — never added to this list ad hoc by the Agent.
BASE_PREDICATES = {
    "is_a", "instance_of", "part_of", "located_in", "expressed_in",
    "comprises", "consists_of",
    "increases", "decreases", "regulates", "inhibits", "activates",
    "promotes", "prevents", "causes",
    "greater_than", "less_than", "equals", "differs_from", "compared_with",
    "associated_with", "correlates_with", "predicts", "independent_of",
    "binds", "interacts_with", "converts", "produces", "transports",
    "reports", "finds", "observes", "measures", "concludes", "proposes",
    "treats", "improves", "reduces", "reduces_risk", "follows", "precedes",
}

STATUSES = {"success", "partial", "failed"}
POLARITIES = {"positive", "negative", "unknown"}
CONFIDENCE_LEVELS = {"high", "medium", "low"}
EVIDENCE_TYPES = {"direct", "inferred"}
SUPPORT_TYPES = {"text_quote", "table_cell", "figure_region", "equation",
                 "cross_reference"}
MINIMALITIES = {"minimal_contiguous", "exact", "contextual", "paraphrase"}
LOCATION_KINDS = {"text", "table", "figure", "caption", "equation"}
REQUIRED_TOP = ["case_id", "status", "nanopublications", "sources",
                "uncertainty", "change_records"]


def _s(x):
    return isinstance(x, str) and bool(x.strip())


def _str_or_null(x):
    return x is None or (isinstance(x, str) and bool(x.strip()))


def _node_ok(node, errors, where):
    if not isinstance(node, dict):
        errors.append("%s: must be an object" % where)
        return False
    if not _s(node.get("label")):
        errors.append("%s: label must be a non-empty string" % where)
    for k in ("uri", "type"):
        if k in node and not _str_or_null(node.get(k)):
            errors.append("%s: %s must be a string or null" % (where, k))
    return True


def validate(result):
    """Return (errors, warnings) for a parsed result dict."""
    errors, warnings = [], []
    if not isinstance(result, dict):
        return ["result root must be a JSON object"], []

    for k in REQUIRED_TOP:
        if k not in result:
            errors.append("missing top-level field: %s" % k)

    if "case_id" in result and not _s(result.get("case_id")):
        errors.append("case_id must be a non-empty string")
    if "status" in result and result.get("status") not in STATUSES:
        errors.append("status must be one of %s (got %r)"
                      % (sorted(STATUSES), result.get("status")))

    # controlled-vocabulary overrides must be a list of non-empty strings
    overrides = set()
    if "custom_predicates" in result:
        cps = result.get("custom_predicates")
        if not isinstance(cps, list):
            errors.append("custom_predicates must be a list of strings")
        else:
            for i, cp in enumerate(cps):
                if not _s(cp):
                    errors.append("custom_predicates[%d]: empty/invalid" % i)
                else:
                    overrides.add(cp)
    allowed_predicates = BASE_PREDICATES | overrides

    for lst in ("uncertainty", "change_records"):
        if lst in result and not isinstance(result[lst], list):
            errors.append("%s must be a list" % lst)

    # ---- sources ----
    sources = result.get("sources")
    source_ids = set()
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty list")
    else:
        for i, src in enumerate(sources):
            where = "sources[%d]" % i
            if not isinstance(src, dict):
                errors.append("%s: must be an object" % where)
                continue
            sid = src.get("source_id")
            if not _s(sid):
                errors.append("%s: missing source_id" % where)
            elif sid in source_ids:
                errors.append("%s: duplicate source_id %r" % (where, sid))
            else:
                source_ids.add(sid)
            if not _s(src.get("title")):
                errors.append("%s: title must be a non-empty string" % where)
            authors = src.get("authors")
            if not isinstance(authors, list) or not all(_s(a) for a in authors):
                errors.append("%s: authors must be a list of non-empty strings"
                              % where)
            if "year" in src and src.get("year") is not None and \
                    not isinstance(src.get("year"), int):
                errors.append("%s: year must be an int or null" % where)
            for k in ("version", "venue"):
                if k in src and not _str_or_null(src.get(k)):
                    errors.append("%s: %s must be a string or null" % (where, k))
            ident = src.get("identifiers")
            if ident is not None:
                if not isinstance(ident, dict):
                    errors.append("%s: identifiers must be an object" % where)
                else:
                    for k, v in ident.items():
                        if not _str_or_null(v):
                            errors.append("%s: identifiers.%s must be a string "
                                          "or null" % (where, k))
                        if k not in ("doi", "url", "arxiv", "pmid"):
                            warnings.append("%s: identifiers has unknown key "
                                            "%r (expected doi/url/arxiv/pmid)"
                                            % (where, k))
            # traceability signals (warnings, not blockers)
            if isinstance(authors, list) and not authors:
                warnings.append("%s: authors empty (traceback gap)" % where)
            if src.get("year") is None:
                warnings.append("%s: year null (traceback gap)" % where)
            if not _s(src.get("version")):
                warnings.append("%s: version missing/empty (traceback gap — "
                                "record material version or 'n/a' in "
                                "uncertainty)" % where)
            if isinstance(ident, dict) and not any(
                    v for v in ident.values() if isinstance(v, str) and v.strip()):
                warnings.append("%s: no identifiers (doi/url/arxiv/pmid) — "
                                "traceback gap" % where)

    # ---- nanopublications ----
    nps = result.get("nanopublications")
    np_ids = set()
    if not isinstance(nps, list) or not nps:
        errors.append("nanopublications must be a non-empty list "
                      "(one entry per single assertion)")
    else:
        for i, np in enumerate(nps):
            where = "nanopublications[%d]" % i
            if not isinstance(np, dict):
                errors.append("%s: must be an object" % where)
                continue
            nid = np.get("id")
            if not _s(nid):
                errors.append("%s: missing id" % where)
            elif nid in np_ids:
                errors.append("%s: duplicate id %r" % (where, nid))
            else:
                np_ids.add(nid)

            # assertion
            a = np.get("assertion")
            if not isinstance(a, dict):
                errors.append("%s: assertion must be an object" % where)
            else:
                if not _s(a.get("statement")):
                    errors.append("%s: assertion.statement must be non-empty "
                                  "(one single claim)" % where)
                if not _node_ok(a.get("subject"), errors,
                                "%s.assertion.subject" % where):
                    pass
                pred = a.get("predicate")
                if not _s(pred):
                    errors.append("%s: assertion.predicate missing" % where)
                elif pred not in allowed_predicates:
                    errors.append("%s: uncontrolled predicate %r — use the "
                                  "controlled vocabulary or declare it in "
                                  "top-level custom_predicates" % (where, pred))
                obj = a.get("object")
                if not isinstance(obj, dict):
                    errors.append("%s: assertion.object must be an object"
                                  % where)
                else:
                    if not (_s(obj.get("label")) or obj.get("value") is not None):
                        errors.append("%s: assertion.object needs label and/or "
                                      "value" % where)
                    for k in ("uri", "datatype"):
                        if k in obj and not _str_or_null(obj.get(k)):
                            errors.append("%s: assertion.object.%s must be a "
                                          "string or null" % (where, k))
                if "polarity" in a and a.get("polarity") not in POLARITIES:
                    errors.append("%s: assertion.polarity must be in %s"
                                  % (where, sorted(POLARITIES)))
                mods = a.get("modifiers")
                if mods is not None:
                    if not isinstance(mods, dict):
                        errors.append("%s: assertion.modifiers must be an object"
                                      % where)
                    else:
                        for k in ("condition", "scope", "quantifier"):
                            if k in mods and not _str_or_null(mods.get(k)):
                                errors.append("%s: assertion.modifiers.%s must "
                                              "be a string or null"
                                              % (where, k))
                if _s(a.get("statement")) and _s(pred) and pred in allowed_predicates:
                    if not (_s(a.get("subject", {}).get("label")) or
                            (isinstance(a.get("object"), dict) and
                             _s(a.get("object", {}).get("label")))):
                        warnings.append("%s: subject and/or object label is "
                                        "empty — hard to trace" % where)

            # evidence
            ev = np.get("evidence")
            if not isinstance(ev, dict):
                errors.append("%s: evidence must be an object" % where)
            else:
                if not _s(ev.get("quote")):
                    errors.append("%s: evidence.quote must be a non-empty "
                                  "verbatim fragment" % where)
                offs = ev.get("offsets")
                if offs is not None:
                    if (not isinstance(offs, (list, tuple)) or len(offs) != 2
                            or not all(isinstance(x, int) for x in offs)):
                        errors.append("%s: evidence.offsets must be [start, end] "
                                      "ints or null" % where)
                    elif offs[0] < 0 or offs[1] < offs[0]:
                        errors.append("%s: evidence.offsets inverted/negative %r"
                                      % (where, offs))
                loc = ev.get("location")
                if not isinstance(loc, dict):
                    errors.append("%s: evidence.location must be an object"
                                  % where)
                else:
                    if not _s(loc.get("paragraph_id")):
                        errors.append("%s: evidence.location.paragraph_id "
                                      "missing" % where)
                    if "page" in loc and loc.get("page") is not None and \
                            (not isinstance(loc.get("page"), int)
                             or loc.get("page") < 1):
                        errors.append("%s: evidence.location.page must be "
                                      "int >= 1 or null" % where)
                    for k in ("section",):
                        if k in loc and not _str_or_null(loc.get(k)):
                            errors.append("%s: evidence.location.%s must be a "
                                          "string or null" % (where, k))
                    if "kind" in loc and loc.get("kind") not in LOCATION_KINDS:
                        errors.append("%s: evidence.location.kind must be in %s"
                                      % (where, sorted(LOCATION_KINDS)))
                if "minimality" in ev and ev.get("minimality") not in MINIMALITIES:
                    errors.append("%s: evidence.minimality must be in %s"
                                  % (where, sorted(MINIMALITIES)))

            # provenance
            prov = np.get("provenance")
            if not isinstance(prov, dict):
                errors.append("%s: provenance must be an object" % where)
            else:
                psid = prov.get("source_id")
                if not _s(psid):
                    errors.append("%s: provenance.source_id missing" % where)
                elif isinstance(source_ids, set) and source_ids and \
                        psid not in source_ids:
                    errors.append("%s: provenance.source_id %r not declared in "
                                  "sources" % (where, psid))
                if "evidence_type" in prov and prov.get("evidence_type") not in \
                        EVIDENCE_TYPES:
                    errors.append("%s: provenance.evidence_type must be in %s"
                                  % (where, sorted(EVIDENCE_TYPES)))
                if "support_type" in prov and prov.get("support_type") not in \
                        SUPPORT_TYPES:
                    errors.append("%s: provenance.support_type must be in %s"
                                  % (where, sorted(SUPPORT_TYPES)))

            # confidence
            conf = np.get("confidence")
            if not isinstance(conf, dict):
                errors.append("%s: confidence must be an object" % where)
            else:
                if "level" in conf and conf.get("level") not in CONFIDENCE_LEVELS:
                    errors.append("%s: confidence.level must be in %s"
                                  % (where, sorted(CONFIDENCE_LEVELS)))
                if not _s(conf.get("basis")):
                    errors.append("%s: confidence.basis must be a non-empty "
                                  "string (why this level)" % where)

    # honest-status consistency
    if result.get("status") in ("partial", "failed") and \
            not result.get("uncertainty"):
        warnings.append("status=%s but uncertainty list is empty — describe "
                        "what is missing" % result.get("status"))

    return errors, warnings


def main(argv):
    ap = argparse.ArgumentParser(
        description="Validate a Nanopublication-style result.json structure "
                    "and cross-references (red candidate).")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        if args.result_json == "-":
            raw = sys.stdin.read()
        else:
            with open(args.result_json, "r", encoding="utf-8") as fh:
                raw = fh.read()
        result = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    errors, warnings = validate(result)
    for w in warnings:
        print("WARN: %s" % w)
    if errors:
        print("INVALID: %d violation(s)" % len(errors))
        for e in errors:
            print("  - %s" % e)
        return 1
    print("VALID: result.json satisfies the red nanopublication contract")
    return 0


def _min_result():
    return {
        "case_id": "case-x",
        "status": "partial",
        "custom_predicates": [],
        "nanopublications": [{
            "id": "np-1",
            "assertion": {
                "statement": "Drug X reduces biomarker Y in patients with Z.",
                "subject": {"label": "Drug X", "uri": None, "type": None},
                "predicate": "reduces",
                "object": {"label": "biomarker Y", "uri": None, "value": None,
                           "datatype": None},
                "polarity": "positive",
                "modifiers": {"condition": "in patients with Z",
                              "scope": None, "quantifier": None},
            },
            "evidence": {
                "quote": "Drug X significantly reduced biomarker Y",
                "offsets": [0, 34],
                "location": {"paragraph_id": "p-1", "section": "Results",
                             "page": 3, "kind": "text"},
                "minimality": "minimal_contiguous",
            },
            "provenance": {"source_id": "src-1",
                           "evidence_type": "direct",
                           "support_type": "text_quote"},
            "confidence": {"level": "high", "basis": "direct_quote_exact"},
        }],
        "sources": [{
            "source_id": "src-1",
            "title": "A test paper",
            "authors": ["A. Author", "B. Author"],
            "year": 2020,
            "version": "v1",
            "venue": "Journal of Tests",
            "identifiers": {"doi": "10.0000/example", "url": None,
                            "arxiv": None, "pmid": None},
        }],
        "uncertainty": [{"item": "np-1", "reason": "synthetic", "status": "ok"}],
        "change_records": [{"step": "decompose", "action": "split paragraph",
                            "basis": "coordination split"}],
    }


def _self_test():
    def ok(r, expect_errors=0):
        errors, _w = validate(r)
        assert len(errors) == expect_errors, \
            "expected %d errors, got %d: %s" % (expect_errors, len(errors), errors)

    good = _min_result()
    ok(good)

    # uncontrolled predicate -> 1 error
    bad = json.loads(json.dumps(good))
    bad["nanopublications"][0]["assertion"]["predicate"] = "makes_better"
    ok(bad, 1)

    # predicate restored via override -> valid again
    fixed = json.loads(json.dumps(good))
    fixed["nanopublications"][0]["assertion"]["predicate"] = "makes_better"
    fixed["custom_predicates"] = ["makes_better"]
    ok(fixed)

    # provenance.source_id dangling -> 1 error
    bad2 = json.loads(json.dumps(good))
    bad2["nanopublications"][0]["provenance"]["source_id"] = "src-ghost"
    ok(bad2, 1)

    # duplicate np id -> 1 error
    bad3 = json.loads(json.dumps(good))
    bad3["nanopublications"].append(json.loads(
        json.dumps(good["nanopublications"][0])))
    ok(bad3, 1)

    # missing evidence quote -> 1 error
    bad4 = json.loads(json.dumps(good))
    bad4["nanopublications"][0]["evidence"]["quote"] = ""
    ok(bad4, 1)

    # bad polarity enum -> 1 error
    bad5 = json.loads(json.dumps(good))
    bad5["nanopublications"][0]["assertion"]["polarity"] = "maybe"
    ok(bad5, 1)

    # no identifiers -> warning only, still 0 errors
    noid = json.loads(json.dumps(good))
    noid["sources"][0]["identifiers"] = {}
    errors, warnings = validate(noid)
    assert len(errors) == 0
    assert any("no identifiers" in w for w in warnings)

    # missing version -> red-specific warning, still 0 errors
    noversion = json.loads(json.dumps(good))
    noversion["sources"][0].pop("version", None)
    errors, warnings = validate(noversion)
    assert len(errors) == 0
    assert any("version missing" in w for w in warnings)

    # unknown identifier key -> red-specific warning
    unknown = json.loads(json.dumps(good))
    unknown["sources"][0]["identifiers"]["pubmed_id"] = "123"
    errors, warnings = validate(unknown)
    assert len(errors) == 0
    assert any("unknown key" in w for w in warnings)

    print("self-test PASS: assertion_schema.py (red superset: version/identifier "
          "traceability + schema/cross-ref/enum/override)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
