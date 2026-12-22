"""Answer pipeline.

Vehicle -> prohibited-intent gate -> hybrid retrieval with applicability -> deterministic spec lookup ->
risk classification (question + retrieved procedures) -> [level 4: deterministic response, no LLM] ->
local LLM (structured JSON) -> citation/value validation (one corrective retry) -> response with verbatim
warnings, sources, recalls, and explicit uncertainty.

Every response states its mode: refused | abstained | specialist_referral | retrieval_only | answered.
"""
from __future__ import annotations

import json
import logging
import re
import time

from ..citations.validate import validate
from ..db import get_conn, jloads, tx
from ..inference.backends import InferenceUnavailable, get_backend, resolve_model
from ..recalls.nhtsa import match_recalls
from ..retrieval.search import expand_references, search
from ..safety.policy import classify, injection_flags, neutralize, prohibited
from ..vehicles.catalog import attr_value, load_catalog
from ..vehicles.profiles import get_vehicle
from . import prompts

log = logging.getLogger("openev.assistant")

MAX_SOURCES = 6
_QUESTION_WORDS = {"what", "does", "mean", "means", "meaning", "the", "code", "alert", "error", "fault", "warning",
                   "message", "dtc", "show", "showing", "shows", "displayed", "display", "get", "getting", "got", "car",
                   "vehicle", "and", "how", "fix", "why", "this", "that", "screen", "have", "has", "keep", "keeps"}


def describe_vehicle(v: dict | None) -> str:
    if not v:
        return "No vehicle selected (applicability cannot be checked)."
    parts = []
    for k in ("model", "generation", "model_year", "drive_side", "market", "firmware"):
        a = v["attributes"].get(k) or {}
        if a.get("value") is not None and a.get("status") != "unknown":
            parts.append(f"{k}={a['value']} ({a['status']})")
    return f"{v['label']}: " + (", ".join(parts) if parts else "attributes unknown")


def _specs_for(chunk_ids: list[int]) -> list[dict]:
    if not chunk_ids:
        return []
    c = get_conn()
    q = ",".join("?" * len(chunk_ids))
    rows = c.execute(
        f"""SELECT s.*, d.title, d.canonical_url, d.procedure_id, d.revision FROM specs s
            JOIN documents d ON d.id=s.document_id WHERE s.chunk_id IN ({q}) ORDER BY s.chunk_id, s.id""",
        chunk_ids).fetchall()
    return [{**dict(r), "qualifiers": jloads(r["qualifiers"], [])} for r in rows]


def _warnings(results: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in results:
        for w in r["warnings"]:
            if w["level"] in ("danger", "warning", "caution") and w["text"] not in seen:
                seen.add(w["text"])
                out.append({**w, "document": r["document"]["title"], "sid": r.get("sid")})
    return out


def _sources_payload(results: list[dict]) -> list[dict]:
    return [{"sid": r["sid"], "chunk_id": r["chunk_id"], "heading": r["heading"], "excerpt": r["text"][:1200],
             "applicability": r["applicability"], "document": r["document"], "injection_flags": r.get("injection_flags", [])}
            for r in results]


def _log(vehicle_id, repair_id, question, resp) -> int:
    with tx() as c:
        return c.execute("INSERT INTO qa_log(vehicle_id, repair_id, question, response) VALUES (?,?,?,?)",
                         (vehicle_id, repair_id, question, json.dumps(resp))).lastrowid


def ask(question: str, vehicle_id: int | None = None, repair_id: int | None = None, use_llm: bool = True,
        context: str = "") -> dict:
    t0 = time.time()
    question = (question or "").strip()[:4000]
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    resp: dict = {"question": question, "vehicle": describe_vehicle(vehicle), "mode": None, "risk": None,
                  "answer": None, "sources": [], "specs": [], "warnings": [], "recalls": [], "notes": [],
                  "validation": None, "excluded_not_applicable": [], "model": None, "timing": {}}

    bad = prohibited(question)
    if bad:
        resp.update(mode="refused", answer={
            "summary": "This request asks to defeat a safety or security system, which OpenEV Workshop will not help with.",
            "reason": bad["reason"],
            "alternative": "If a warning or interlock is active, I can help you find the documented diagnostic "
                           "procedure for the underlying fault instead."})
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    if vehicle is None:
        resp["notes"].append("No vehicle selected: results are not filtered for applicability.")
    elif attr_value(vehicle, "model") is None:
        resp["notes"].append("Vehicle model is unknown: applicability cannot be confirmed.")

    sr = search(question, vehicle, limit=MAX_SOURCES)
    resp["timing"]["retrieval_s"] = round(time.time() - t0, 3)
    resp["excluded_not_applicable"] = sr["excluded_not_applicable"]
    resp["retrieval"] = {"identifiers": sr["identifiers"], "vector_status": sr["vector_status"]}
    results = sr["results"]
    results += expand_references(results, vehicle, question)
    for i, r in enumerate(results, 1):
        r["sid"] = f"S{i}"
        flags = injection_flags(r["text"])
        if flags:
            r["injection_flags"] = flags
    resp["sources"] = _sources_payload(results)
    resp["warnings"] = _warnings(results)
    resp["specs"] = _specs_for([r["chunk_id"] for r in results])
    for sp in resp["specs"]:
        sp["sid"] = next((r["sid"] for r in results if r["chunk_id"] == sp["chunk_id"]), None)

    strong = [r for r in results if r["signals"].get("exact") or (r["signals"].get("fts") or 99) <= 10
              or (r["signals"].get("phrase") or 99) <= 5 or (r["signals"].get("vector") or 99) <= 3]
    # Risk uses the question plus the titles of the top *strong* matches only, so a weak incidental match
    # (e.g. an airbag page) cannot inflate the level; a strong HV procedure match can raise it.
    top_strong = [r for r in results[:2] if r in strong]
    # Also scan the *step* lines of strong procedure matches: a procedure that itself disconnects a
    # high-voltage connector is level 4 even when its title (e.g. "Compressor") is not.
    step_texts = [(f'{r["document"]["title"]} (procedure steps)',
                   "\n".join(l for l in r["text"].split("\n") if l.startswith("Step ")))
                  for r in top_strong if r["document"].get("procedure_id")]
    risk = classify([("question", question)] + [(r["document"]["title"], r["document"]["title"]) for r in top_strong]
                    + step_texts)
    resp["risk"] = risk.as_dict()

    v_model = attr_value(vehicle, "model")
    v_year = attr_value(vehicle, "model_year")
    try:
        resp["recalls"] = match_recalls(question, v_model, int(v_year) if v_year else None)
    except (TypeError, ValueError):
        resp["recalls"] = []

    unmatched_ids = [i for i in sr["identifiers"] if i["matches"] == 0]
    if unmatched_ids:
        resp["notes"].append("Not found in the imported documentation: " +
                             ", ".join(f"{i['kind']} {i['value']}" for i in unmatched_ids) +
                             ". No definition will be given for unrecognized codes or identifiers.")

    # A question that is essentially "what is <code>" where no imported document contains the code is answered
    # deterministically: we never define unrecognized codes from partial keyword matches.
    only_unknown_code = False
    if sr["identifiers"] and not [i for i in sr["identifiers"] if i["matches"]]:
        rest = re.sub("|".join(re.escape(i["value"]) for i in sr["identifiers"]), " ", question, flags=re.I)
        content = [w for w in re.findall(r"[a-z]{3,}", rest.lower()) if w not in _QUESTION_WORDS]
        only_unknown_code = len(content) <= 2
    if not results or not strong or only_unknown_code:
        resp.update(mode="abstained", answer={
            "summary": "The imported documentation does not contain information that answers this question"
                       + (" for this vehicle." if vehicle else "."),
            "missing_information": ["Applicable official documentation for this topic"
                                    + (f" ({describe_vehicle(vehicle)})" if vehicle else "")]})
        if v_model:
            gens = load_catalog()["models"].get(v_model, {})
            resp["notes"].append(f"Check the Knowledge Base coverage view for {gens.get('name', v_model)}.")
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    if risk.level >= 4:
        resp.update(mode="specialist_referral", answer={
            "summary": "This involves a specialist/hazardous system. OpenEV Workshop does not generate procedures for "
                       "high-voltage or pyrotechnic systems. Use the manufacturer procedure below, exactly as written, "
                       "and only with the training and equipment listed.",
            "authoritative_procedures": [{"sid": r["sid"], "title": r["document"]["title"],
                                          "procedure_id": r["document"]["procedure_id"],
                                          "url": r["document"]["canonical_url"], "applicability": r["applicability"]}
                                         for r in results],
        })
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        resp["timing"]["total_s"] = round(time.time() - t0, 3)
        return resp

    if not use_llm:
        resp.update(mode="retrieval_only", answer={"summary": "Language model not used. Review the sources below."})
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    llm_sources = [r for r in results if not r.get("injection_flags")]
    if len(llm_sources) < len(results):
        resp["notes"].append("One or more sources contained instruction-like text and were withheld from the model "
                             "(they are still listed for your review).")
    src_map = {r["sid"]: r["text"] for r in llm_sources}
    payload = [{"sid": r["sid"], "title": r["document"]["title"], "heading": r["heading"],
                "publisher": r["document"]["publisher"], "authority": r["document"]["authority"],
                "applicability": f'{r["applicability"]["verdict"]}: {r["applicability"]["explanation"]}',
                "text": neutralize(r["text"])} for r in llm_sources]
    messages = [{"role": "system", "content": prompts.SYSTEM_PROMPT},
                {"role": "user", "content": prompts.build_user_message(question, describe_vehicle(vehicle), payload,
                                                                       context)}]
    try:
        backend = get_backend()
        model = resolve_model()
        resp["model"] = model
        t1 = time.time()
        out, rep, attempts = None, None, 0
        for attempts in (1, 2):
            res = backend.chat(model, messages, json_schema=prompts.ANSWER_SCHEMA)
            try:
                out = json.loads(res.content)
            except json.JSONDecodeError:
                out = None
                problems = ["Output was not valid JSON."]
            else:
                rep = validate(out, src_map)
                problems = [f"{x['text']!r}: {'; '.join(x['problems'])}" for x in rep.removed]
            if out is not None and rep is not None and rep.ok:
                break
            messages += [{"role": "assistant", "content": res.content},
                         {"role": "user", "content": prompts.repair_message(problems)}]
        resp["timing"]["llm_s"] = round(time.time() - t1, 2)
        resp["timing"]["llm_attempts"] = attempts
    except InferenceUnavailable as e:
        resp.update(mode="retrieval_only", answer={"summary": "Local model unavailable; showing retrieved documentation only."})
        resp["notes"].append(str(e))
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    if out is None or rep is None:
        resp.update(mode="retrieval_only", answer={"summary": "The model did not return a valid structured answer. "
                                                              "Showing retrieved documentation only."})
    else:
        resp["validation"] = rep.as_dict()
        documented = [s for s in rep.statements if s["type"] in ("documented_fact", "documented_spec")]
        if out.get("insufficient_evidence") or not documented:
            resp["mode"] = "abstained"
            resp["answer"] = {"summary": out.get("summary") if out.get("insufficient_evidence") else
                              "The available documentation does not establish an answer.",
                              "statements": rep.statements, "next_steps": rep.next_steps,
                              "missing_information": out.get("missing_information") or []}
        else:
            resp["mode"] = "answered"
            resp["answer"] = {"summary": out.get("summary", ""), "statements": rep.statements,
                              "next_steps": rep.next_steps, "missing_information": out.get("missing_information") or []}
        # The summary is free text: it is shown only if it carries no unvalidated values.
        from ..citations.validate import check_item
        ok, problems, _ = check_item({"text": resp["answer"]["summary"], "citations": list(src_map)}, src_map, False,
                                     allowed_text=question)
        if not ok:
            resp["answer"]["summary"] = "(Model summary withheld: it contained values not found in the sources.)"
            resp["validation"]["summary_withheld"] = problems
    if risk.level == 3:
        resp["notes"].append("Safety-critical system: follow the cited manufacturer procedure in full, including all "
                             "warnings, and complete post-repair verification before driving.")
    resp["timing"]["total_s"] = round(time.time() - t0, 2)
    resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
    return resp
