#!/usr/bin/env python3
"""verify_loop.py — the red closed verification loop (one command, full gate).

Runs the whole deterministic pipeline against a result.json and prints a single
verdict, so the Agent cannot hand over a result that failed a gate:

  1. assertion_schema.py  — structure + cross-references + source traceability
  2. vocab_check.py       — controlled relation vocabulary (+ override justify)
  3. evidence_align.py    — quote/offsets/paragraph + decomposition granularity
     + evidence minimality   (skipped, with a WARNING, if --paragraphs omitted)
  4. export_np.py         — JSON-LD export (machine-readable, parseable)

Exit code: 0 = all gates passed and export is parseable, 1 = at least one gate
failed, 2 = input error. Use --self-test (self-contained: builds a tempdir with
a minimal valid result and a defective result, then exercises the real
subprocess pipeline).

Stdlib-only; the loop calls the sibling scripts in this directory by absolute
path via subprocess, so it works regardless of the caller's cwd.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = {
    "schema": os.path.join(HERE, "assertion_schema.py"),
    "vocab": os.path.join(HERE, "vocab_check.py"),
    "align": os.path.join(HERE, "evidence_align.py"),
    "export": os.path.join(HERE, "export_np.py"),
}


def run(cmd, label):
    proc = subprocess.run(cmd, capture_output=True, text=True)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    return proc.returncode, out, err


def run_loop(result_path, paragraphs_path=None, vocab_path=None,
             out_dir=None, export_fmt="jsonld"):
    """Run all gates; returns (overall_exit_code, list_of_report_lines)."""
    report = []
    codes = {}

    codes["schema"], out, err = run(
        [sys.executable, SCRIPTS["schema"], result_path], "schema")
    report.append("[schema] %s%s" % (out or err,
                                     "" if codes["schema"] == 0 else
                                     " (exit %d)" % codes["schema"]))

    vocab_cmd = [sys.executable, SCRIPTS["vocab"]]
    if vocab_path:
        vocab_cmd += ["--vocab", vocab_path]
    vocab_cmd.append(result_path)
    codes["vocab"], out, err = run(vocab_cmd, "vocab")
    report.append("[vocab] %s%s" % (out or err,
                                    "" if codes["vocab"] == 0 else
                                    " (exit %d)" % codes["vocab"]))

    if paragraphs_path:
        codes["align"], out, err = run(
            [sys.executable, SCRIPTS["align"], result_path,
             "--paragraphs", paragraphs_path], "align")
        report.append("[align] %s%s" % (out or err,
                                        "" if codes["align"] == 0 else
                                        " (exit %d)" % codes["align"]))
    else:
        codes["align"] = 0
        report.append("[align] SKIPPED (no --paragraphs; evidence alignment "
                      "not checked)")

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        out_file = os.path.join(out_dir, "result.jsonld"
                                if export_fmt == "jsonld" else "result.trig")
    else:
        ext = ".jsonld" if export_fmt == "jsonld" else ".trig"
        out_file = result_path + ext
    codes["export"], out, err = run(
        [sys.executable, SCRIPTS["export"], result_path,
         "--format", export_fmt, "--out", out_file], "export")
    report.append("[export] %s -> %s%s"
                  % ((out or err).strip(), out_file,
                     "" if codes["export"] == 0 else
                     " (exit %d)" % codes["export"]))

    failed = {k: c for k, c in codes.items() if c not in (0,)}
    overall = 1 if failed else 0
    return overall, report, failed


def main(argv):
    ap = argparse.ArgumentParser(
        description="Red closed verification loop for nanopublication "
                    "result.json (schema + vocab + evidence + export).")
    ap.add_argument("result_json", nargs="?",
                    help="path to result.json")
    ap.add_argument("--paragraphs", default=None,
                    help="path to paragraphs.json source-text index")
    ap.add_argument("--vocab", default=None,
                    help="path to vocabulary.json (default: sibling "
                         "resources/vocabulary.json)")
    ap.add_argument("--out-dir", default=None,
                    help="directory for the exported JSON-LD (default: none)")
    ap.add_argument("--format", choices=["jsonld", "trig"], default="jsonld",
                    help="export format (default: jsonld)")
    ap.add_argument("--self-test", action="store_true",
                    help="run embedded self-test and exit")
    args = ap.parse_args(argv)

    if args.self_test:
        return _self_test()

    if not args.result_json:
        print("INPUT ERROR: result_json is required (unless --self-test)",
              file=sys.stderr)
        return 2
    if not os.path.exists(args.result_json):
        print("INPUT ERROR: result_json not found: %s" % args.result_json,
              file=sys.stderr)
        return 2

    overall, report, failed = run_loop(
        args.result_json, paragraphs_path=args.paragraphs,
        vocab_path=args.vocab, out_dir=args.out_dir,
        export_fmt=args.format)
    print("\n".join(report))
    if failed:
        print("VERDICT: FAIL (%s)" % ", ".join(sorted(failed)))
    else:
        print("VERDICT: PASS (schema + vocab + evidence + export)")
    return overall


def _write(d, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)


def _self_test():
    result = {
        "case_id": "case-x", "status": "partial", "custom_predicates": [],
        "nanopublications": [{
            "id": "np-1",
            "assertion": {
                "statement": "Drug X reduces biomarker Y.",
                "subject": {"label": "Drug X", "uri": None, "type": None},
                "predicate": "reduces",
                "object": {"label": "biomarker Y", "uri": None, "value": None,
                           "datatype": None},
                "polarity": "positive",
                "modifiers": {"condition": None, "scope": None,
                              "quantifier": None},
            },
            "evidence": {
                "quote": "Drug X significantly reduced biomarker Y in patients "
                         "with Z.",
                "offsets": None,
                "location": {"paragraph_id": "p-1", "section": "Results",
                             "page": 3, "kind": "text"},
                "minimality": "minimal_contiguous",
            },
            "provenance": {"source_id": "src-1", "evidence_type": "direct",
                           "support_type": "text_quote"},
            "confidence": {"level": "high", "basis": "direct_quote_exact"},
        }],
        "sources": [{
            "source_id": "src-1", "title": "A paper", "authors": ["A. Author"],
            "year": 2020, "version": "v1",
            "identifiers": {"doi": "10.0/example"},
        }],
        "uncertainty": [], "change_records": [],
    }
    para = {
        "source_id": "src-1", "title": "A paper", "authors": ["A. Author"],
        "year": 2020, "version": "v1", "identifiers": {"doi": "10.0/example"},
        "paragraphs": [{
            "paragraph_id": "p-1", "section": "Results", "page": 3,
            "text": "Drug X significantly reduced biomarker Y in patients "
                    "with Z. Mechanism M was also assessed.",
        }],
    }
    with tempfile.TemporaryDirectory() as td:
        rp = os.path.join(td, "result.json")
        pp = os.path.join(td, "paragraphs.json")
        od = os.path.join(td, "out")
        _write(result, rp)
        _write(para, pp)
        overall, report, failed = run_loop(rp, paragraphs_path=pp,
                                           out_dir=od)
        assert overall == 0, "expected PASS, got: %s" % report
        assert os.path.exists(os.path.join(od, "result.jsonld"))

        # defective result (uncontrolled predicate) -> schema/vocab fail
        bad = json.loads(json.dumps(result))
        bad["nanopublications"][0]["assertion"]["predicate"] = "makes_better"
        bp = os.path.join(td, "bad.json")
        _write(bad, bp)
        overall2, report2, failed2 = run_loop(bp, paragraphs_path=pp)
        assert overall2 == 1 and "vocab" in failed2, (overall2, failed2)

    print("self-test PASS: verify_loop.py (full pipeline pass + defective "
          "result caught via real subprocess calls)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
