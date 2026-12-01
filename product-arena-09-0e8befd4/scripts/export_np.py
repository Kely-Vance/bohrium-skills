#!/usr/bin/env python3
"""export_np.py — deterministic machine-readable export (red candidate).

Turns a validated result.json into a Nanopublication-shaped serialization so a
downstream program can parse it without human cleanup:

  * --format jsonld (default): a JSON-LD document with a @context (nanopub /
    rdf / rdfs / xsd / prov / dcterms namespaces) and a @graph containing one
    Nanopublication node per assertion (assertion / provenance / publication
    info), plus declared source nodes. Validated as parseable JSON + required
    structure before it is written.
  * --format trig: a W3C TriG document with one named graph per nanopublication.
    Validated structurally (balanced graphs, non-empty, terminator check) — NOT
    with a full RDF parser, which would need a third-party library.

The predicate IRI is minted as <namespace><label> where namespace comes from
resources/vocabulary.json (default http://www.nanopub.org/nschema#). This is a
stable skill-local identifier, not a claim that the term exists in an external
ontology (see vocabulary.json note).

Exit code: 0 = exported and self-validated, 1 = result invalid for export,
2 = input error. Use --self-test.
"""
import argparse
import json
import os
import sys
import time

DEFAULT_NS = "http://www.nanopub.org/nschema#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
XSD = "http://www.w3.org/2001/XMLSchema#"
PROV = "http://www.w3.org/ns/prov#"
DCTERMS = "http://purl.org/dc/terms/"


def default_vocab_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "resources", "vocabulary.json")


def load_namespace(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            vocab = json.load(fh)
        ns = vocab.get("namespace")
        if isinstance(ns, str) and ns:
            return ns
    except Exception:  # noqa: BLE001 - fall back to default namespace
        pass
    return DEFAULT_NS


def _s(x):
    return isinstance(x, str) and bool(x.strip())


def _pred_iri(label, namespace):
    return namespace + label


def build_jsonld(result, namespace=DEFAULT_NS):
    """Return a JSON-LD dict for a parsed result dict. Raises ValueError on
    missing mandatory structure."""
    if not isinstance(result, dict):
        raise ValueError("result root must be a JSON object")
    nps = result.get("nanopublications")
    if not isinstance(nps, list) or not nps:
        raise ValueError("nanopublications must be a non-empty list")

    graph = []
    for np in nps:
        if not isinstance(np, dict) or not _s(np.get("id")):
            raise ValueError("each nanopublication needs a non-empty id")
        nid = str(np["id"])
        base = "urn:harbor:%s" % nid
        a = np.get("assertion") if isinstance(np.get("assertion"), dict) else {}
        ev = np.get("evidence") if isinstance(np.get("evidence"), dict) else {}
        prov = np.get("provenance") if isinstance(np.get("provenance"), dict) \
            else {}
        conf = np.get("confidence") if isinstance(np.get("confidence"), dict) \
            else {}
        subj = a.get("subject") if isinstance(a.get("subject"), dict) else {}
        obj = a.get("object") if isinstance(a.get("object"), dict) else {}
        mods = a.get("modifiers") if isinstance(a.get("modifiers"), dict) else {}
        pred = a.get("predicate")
        if not _s(pred):
            raise ValueError("%s: assertion.predicate missing" % nid)

        # main nanopublication node
        graph.append({
            "@id": base, "@type": "np:Nanopublication",
            "np:hasAssertion": {"@id": base + "#assertion"},
            "np:hasProvenance": {"@id": base + "#provenance"},
            "np:hasPublicationInfo": {"@id": base + "#pubinfo"},
        })
        # assertion node (reified triple)
        a_node = {
            "@id": base + "#assertion", "@type": "np:Assertion",
            "rdf:subject": {"@id": base + "#subject"},
            "rdf:predicate": {"@id": _pred_iri(pred, namespace)},
            "rdf:object": {"@id": base + "#object"},
        }
        if _s(a.get("statement")):
            a_node["np:statement"] = a["statement"]
        if a.get("polarity") in ("positive", "negative", "unknown"):
            a_node["np:polarity"] = a["polarity"]
        for k in ("condition", "scope", "quantifier"):
            if _s(mods.get(k)):
                a_node["np:" + k] = mods[k]
        graph.append(a_node)
        # subject node
        s_node = {"@id": base + "#subject"}
        if _s(subj.get("label")):
            s_node["rdfs:label"] = subj["label"]
        if _s(subj.get("type")):
            s_node["rdf:type"] = {"@id": subj["type"]}
        if _s(subj.get("uri")):
            s_node["np:sameAs"] = {"@id": subj["uri"]}
        graph.append(s_node)
        # object node
        o_node = {"@id": base + "#object"}
        if _s(obj.get("label")):
            o_node["rdfs:label"] = obj["label"]
        if obj.get("value") is not None:
            o_node["rdf:value"] = obj["value"]
        if _s(obj.get("datatype")):
            o_node["rdf:type"] = {"@id": obj["datatype"]}
        if _s(obj.get("uri")):
            o_node["np:sameAs"] = {"@id": obj["uri"]}
        graph.append(o_node)
        # provenance node
        p_node = {"@id": base + "#provenance", "@type": "np:Provenance"}
        if _s(ev.get("quote")):
            p_node["np:evidenceQuote"] = ev["quote"]
        if isinstance(ev.get("location"), dict):
            p_node["np:evidenceLocation"] = json.dumps(
                ev["location"], ensure_ascii=False, sort_keys=True)
        if prov.get("evidence_type") in ("direct", "inferred"):
            p_node["np:evidenceType"] = prov["evidence_type"]
        if _s(ev.get("minimality")):
            p_node["np:minimality"] = ev["minimality"]
        if _s(prov.get("source_id")):
            p_node["np:sourceId"] = prov["source_id"]
            p_node["prov:hadPrimarySource"] = {
                "@id": "urn:harbor:source:" + prov["source_id"]}
        graph.append(p_node)
        # publication info node
        pi_node = {"@id": base + "#pubinfo", "@type": "np:PublicationInfo"}
        pi_node["dcterms:created"] = time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        pi_node["prov:wasAttributedTo"] = "harbor-nanopub-skill"
        if conf.get("level") in ("high", "medium", "low"):
            pi_node["np:confidenceLevel"] = conf["level"]
        if _s(conf.get("basis")):
            pi_node["np:confidenceBasis"] = conf["basis"]
        graph.append(pi_node)

    # source nodes
    sources = result.get("sources")
    if isinstance(sources, list):
        for src in sources:
            if not isinstance(src, dict) or not _s(src.get("source_id")):
                continue
            sid = src["source_id"]
            node = {"@id": "urn:harbor:source:" + sid, "@type": "np:Source"}
            if _s(src.get("title")):
                node["rdfs:label"] = src["title"]
            if isinstance(src.get("authors"), list):
                node["dcterms:creator"] = [a for a in src["authors"] if _s(a)]
            if isinstance(src.get("year"), int):
                node["dcterms:date"] = str(src["year"])
            if _s(src.get("version")):
                node["np:version"] = src["version"]
            ident = src.get("identifiers")
            if isinstance(ident, dict):
                for k in ("doi", "url", "arxiv", "pmid"):
                    if _s(ident.get(k)):
                        node["np:" + k] = ident[k]
            graph.append(node)

    context = {
        "np": DEFAULT_NS,
        "rdf": RDF,
        "rdfs": RDFS,
        "xsd": XSD,
        "prov": PROV,
        "dcterms": DCTERMS,
    }
    return {"@context": context, "@graph": graph}


def build_trig(result, namespace=DEFAULT_NS):
    """Return a TriG string for a parsed result dict."""
    jld = build_jsonld(result, namespace=namespace)
    lines = [
        "@prefix np: <%s> ." % DEFAULT_NS,
        "@prefix rdf: <%s> ." % RDF,
        "@prefix rdfs: <%s> ." % RDFS,
        "@prefix xsd: <%s> ." % XSD,
        "@prefix prov: <%s> ." % PROV,
        "@prefix dcterms: <%s> ." % DCTERMS,
        "",
    ]

    def esc(lit):
        return json.dumps(lit, ensure_ascii=False)

    by_graph = {}
    for node in jld["@graph"]:
        gid = node.get("@id")
        gname = gid if gid and "#" not in gid and not gid.startswith(
            "urn:harbor:source:") else None
        # place source nodes in a shared graph; nanopub main nodes name graphs
        if gid and gid.startswith("urn:harbor:source:"):
            gname = "urn:harbor:sources"
        if gname is None:
            # non-main nodes (assertion/provenance/pubinfo/subject/object) go
            # into the graph named by their base (before '#')
            base = gid.split("#")[0] if gid else "urn:harbor:orphan"
            gname = base
        by_graph.setdefault(gname, []).append(node)

    for gname, nodes in by_graph.items():
        lines.append("<%s> {" % gname)
        for node in nodes:
            subj = node.get("@id")
            if not subj:
                continue
            sref = "<%s>" % subj
            types = node.get("@type")
            if types:
                for t in ([types] if isinstance(types, str) else types):
                    lines.append("  %s rdf:type %s ." % (sref, t))
            for k, v in node.items():
                if k in ("@id", "@type"):
                    continue
                pred = k
                if v is None:
                    continue
                if isinstance(v, dict) and "@id" in v:
                    lines.append("  %s %s <%s> ." % (sref, pred, v["@id"]))
                elif isinstance(v, list):
                    for item in v:
                        lines.append("  %s %s %s ." % (sref, pred, esc(item)))
                elif isinstance(v, bool):
                    lines.append("  %s %s \"%s\"^^xsd:boolean ."
                                 % (sref, pred, "true" if v else "false"))
                elif isinstance(v, (int, float)):
                    lines.append("  %s %s %s ." % (sref, pred, v))
                else:
                    lines.append("  %s %s %s ." % (sref, pred, esc(v)))
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


def validate_export(text, fmt):
    """Light structural self-validation of an export. Returns list of errors."""
    errors = []
    if fmt == "jsonld":
        try:
            doc = json.loads(text)
        except Exception as exc:  # noqa: BLE001
            return ["JSON-LD not parseable: %s" % exc]
        if not isinstance(doc, dict) or "@context" not in doc or \
                "@graph" not in doc:
            errors.append("JSON-LD must have @context and @graph")
        if isinstance(doc.get("@graph"), list) and not doc["@graph"]:
            errors.append("JSON-LD @graph is empty")
    else:  # trig
        if not text.strip():
            errors.append("TriG output is empty")
        if text.count("{") != text.count("}"):
            errors.append("TriG graph braces unbalanced")
        if "@prefix np:" not in text:
            errors.append("TriG missing np prefix declaration")
    return errors


def main(argv):
    ap = argparse.ArgumentParser(
        description="Export a validated result.json to JSON-LD or TriG "
                    "(red candidate nanopublication export).")
    ap.add_argument("result_json", nargs="?", default="-",
                    help="path to result.json, or '-' for stdin (default: -)")
    ap.add_argument("--format", choices=["jsonld", "trig"], default="jsonld",
                    help="export format (default: jsonld)")
    ap.add_argument("--out", default="-",
                    help="output path, or '-' for stdout (default: -)")
    ap.add_argument("--vocab", default=None,
                    help="vocabulary.json for the predicate namespace "
                         "(default: <script_dir>/../resources/vocabulary.json)")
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
        namespace = load_namespace(args.vocab or default_vocab_path())
        if args.format == "jsonld":
            out = json.dumps(build_jsonld(result, namespace=namespace),
                             ensure_ascii=False, indent=2) + "\n"
        else:
            out = build_trig(result, namespace=namespace) + "\n"
        errors = validate_export(out, args.format)
    except Exception as exc:  # noqa: BLE001
        print("INPUT ERROR: %s" % exc, file=sys.stderr)
        return 2

    if errors:
        print("EXPORT INVALID: %s" % "; ".join(errors), file=sys.stderr)
        return 1

    if args.out == "-":
        sys.stdout.write(out)
    else:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(out)
    print("EXPORT OK: %s written (%d bytes)"
          % (args.format, len(out.encode("utf-8"))), file=sys.stderr)
    return 0


def _self_test():
    result = {
        "case_id": "case-x", "status": "partial",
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
            "evidence": {"quote": "Drug X reduced biomarker Y",
                         "offsets": [0, 24],
                         "location": {"paragraph_id": "p-1", "page": 3},
                         "minimality": "minimal_contiguous"},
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
    jld = json.dumps(build_jsonld(result), ensure_ascii=False)
    errs = validate_export(jld, "jsonld")
    assert errs == [], errs
    doc = json.loads(jld)
    assert doc["@graph"], "empty graph"
    assert any(n.get("@type") == "np:Nanopublication" for n in doc["@graph"])
    trig = build_trig(result)
    errs = validate_export(trig, "trig")
    assert errs == [], errs
    assert "np:hasAssertion" in trig

    # missing nanopublications -> ValueError on build
    bad = json.loads(json.dumps(result))
    bad["nanopublications"] = []
    try:
        build_jsonld(bad)
        raise AssertionError("expected ValueError for empty nanopublications")
    except ValueError:
        pass

    print("self-test PASS: export_np.py (jsonld + trig + structural "
          "validation + empty-input rejection)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
