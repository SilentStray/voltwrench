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
from .binding import is_spec_question, resolve
from ..appsettings import effective_num_ctx
from ..config import get_settings
from ..db import get_conn, jloads, tx
from ..inference.backends import InferenceUnavailable, get_backend, resolve_model
from ..recalls.nhtsa import match_recalls
from ..retrieval.search import expand_references, search
from ..safety.policy import classify, injection_flags, neutralize, prohibited
from ..vehicles.catalog import attr_value, load_catalog, scopes_overlap
from ..vehicles.profiles import get_vehicle
from . import prompts

log = logging.getLogger("voltwrench.assistant")

MAX_SOURCES = 6
_QUESTION_WORDS = {"what", "does", "mean", "means", "meaning", "the", "code", "alert", "error", "fault", "warning",
                   "message", "dtc", "show", "showing", "shows", "displayed", "display", "get", "getting", "got", "car",
                   "vehicle", "and", "how", "fix", "why", "this", "that", "screen", "have", "has", "keep", "keeps"}


_MODEL_MENTIONS = [
    ("roadster", r"\broadster\b"), ("model_s", r"\bmodel\s*s\b"), ("model_x", r"\bmodel\s*x\b"),
    ("model_3", r"\bmodel\s*3\b"), ("model_y", r"\bmodel\s*y\b"), ("cybertruck", r"\bcyber\s*truck\b"),
    ("semi", r"\btesla semi\b"),
]


def profile_conflicts(question: str, vehicle: dict | None) -> tuple[list[str], bool]:
    """Detect a question about a different car than the selected profile. Returns (notes, hard_conflict)."""
    if not vehicle:
        return [], False
    notes, hard = [], False
    v_model = attr_value(vehicle, "model")
    mentioned = [m for m, pat in _MODEL_MENTIONS if re.search(pat, question, re.I)]
    if v_model and mentioned and v_model not in mentioned:
        notes.append(f"Your question mentions {', '.join(mentioned)} but the selected car is {v_model}. Answers are "
                     "filtered for the selected car; select or add the matching car to research that vehicle.")
        hard = True
    years = [int(y) for y in re.findall(r"\b(20[0-4]\d)\b", question)]
    gen = attr_value(vehicle, "generation")
    if v_model and gen and years:
        g = next((g for g in (load_catalog()["models"].get(v_model, {}).get("generations") or []) if g["id"] == gen), None)
        rng = (g or {}).get("model_years")
        if rng:
            lo, hi = rng[0], rng[1] or 9999
            off = [y for y in years if not lo <= y <= hi]
            if off:
                notes.append(f"Your question mentions {', '.join(map(str, off))}, outside the selected generation "
                             f"({g['label']}). Check the car profile: procedures and specifications differ between generations.")
    return notes, hard


def describe_vehicle(v: dict | None) -> str:
    if not v:
        return "No vehicle selected (applicability cannot be checked)."
    parts = []
    for k in ("model", "generation", "model_year", "drive_side", "market", "firmware"):
        a = v["attributes"].get(k) or {}
        if a.get("value") is not None and a.get("status") != "unknown":
            parts.append(f"{k}={a['value']} ({a['status']})")
    return f"{v['label']}: " + (", ".join(parts) if parts else "attributes unknown")


def _procedure_steps(doc: dict) -> str:
    if not doc.get("procedure_id"):
        return ""
    rows = get_conn().execute("SELECT text, warnings FROM chunks WHERE document_id=?", (doc["id"],)).fetchall()
    return "\n".join(l for row in rows for l in row["text"].split("\n") if l.startswith("Step "))


def _document_risk(doc: dict):
    return classify([(doc["title"], doc["title"]), (f'{doc["title"]} (procedure steps)', _procedure_steps(doc))])


ELIGIBLE_VERDICTS = ("applies", "unrestricted", "referenced", "uncertain")
OUTPUT_RESERVE = 1500      # tokens kept free for the model's answer
REPAIR_RESERVE = 450       # tokens for the retry instruction


def _specs_for_documents(doc_ids: list[str], sid_of_doc: dict[str, str]) -> list[dict]:
    """All structured specification records of the given documents (not only the retrieved section), each tagged
    with the source id under which that document was retrieved."""
    if not doc_ids:
        return []
    c = get_conn()
    q = ",".join("?" * len(doc_ids))
    rows = c.execute(
        f"""SELECT s.*, d.title, d.canonical_url, d.procedure_id, d.revision FROM specs s
            JOIN documents d ON d.id=s.document_id WHERE s.document_id IN ({q}) ORDER BY s.id""", doc_ids).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["qualifiers"] = jloads(d["qualifiers"], [])
        d["positions"] = jloads(d.get("positions"), [])
        d["sid"] = sid_of_doc.get(d["document_id"])
        out.append(d)
    return out


def spec_conflicts(specs: list[dict], docs: dict[str, dict]) -> list[dict]:
    """Unresolved documentation conflicts (VW-004): records with the SAME structured fastener identity (fastener,
    component, destination, positions), from documents whose applicability scopes overlap (or may overlap), whose
    tightening-stage sequence or fastener qualifiers differ. Never resolved silently."""
    groups: dict[tuple, dict[str, dict]] = {}
    for sp in specs:
        if sp["kind"] != "torque" or sp["unit"] != "Nm" or not sp.get("component"):
            continue
        if not (sp.get("destination") or sp.get("fastener")):
            continue
        ident = (sp.get("fastener"), sp["component"], sp.get("destination"), tuple(sorted(sp.get("positions") or [])))
        per_doc = groups.setdefault(ident, {})
        g = per_doc.setdefault(sp["document_id"], {"values": {}, "qualifiers": set(), "spec": sp})
        g["values"][sp.get("stage", 1)] = sp["value_text"]
        g["qualifiers"] |= {q for q in sp.get("qualifiers") or [] if "replace" in q.lower() or "reuse" in q.lower()}
    out = []
    for ident, per_doc in groups.items():
        sigs = {did: (tuple(v for _, v in sorted(g["values"].items())),
                      tuple(sorted("replace" if "replace" in q.lower() else "reuse" for q in g["qualifiers"])))
                for did, g in per_doc.items()}
        ids = list(sigs)
        pairs = []
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if sigs[a] != sigs[b]:
                    ov = scopes_overlap(docs.get(a) or {}, docs.get(b) or {})
                    if ov is not False:
                        pairs.append((a, b, ov))
        if pairs:
            involved = {x for a, b, _ in pairs for x in (a, b)}
            certain = any(ov is True for _, _, ov in pairs)
            out.append({"fastener": " ".join(x for x in (ident[0], "securing", ident[1], "to", ident[2]) if x),
                        "certain_overlap": certain,
                        "entries": [{"value": " then ".join(sigs[did][0]), "qualifiers": list(sigs[did][1]),
                                     "sid": per_doc[did]["spec"]["sid"], "title": per_doc[did]["spec"].get("title", ""),
                                     "context": re.sub(r"\s*\[Figure:[^\]]*\]", "", per_doc[did]["spec"].get("clause")
                                                       or per_doc[did]["spec"]["context"])[:300]}
                                    for did in ids if did in involved]})
    return out


def _spec_lines(specs: list[dict], limit: int = 40) -> list[str]:
    out, seen = [], set()
    for sp in specs:
        if sp["unit"] in ("lb-ft", "in-lb") or sp["kind"] == "length" or not sp.get("spec_key"):
            continue
        row = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", "", sp.get("clause") or sp["context"]))[:200]
        k = (sp["spec_key"])
        if k in seen:
            continue
        seen.add(k)
        out.append(f"- {sp['spec_key']} - {sp['sid']} - {row}")
        if len(out) >= limit:
            break
    return out


def _estimate_tokens(messages: list[dict], model: str | None) -> int:
    """Conservative token estimate of the serialized request. Uses the backend tokenizer when it has one, else
    characters/3 scaled by the ratio observed for this model (never below 1.0)."""
    text = "".join(m["content"] for m in messages) + prompts.SCHEMA_TEXT
    try:
        exact = get_backend().count_tokens(text)
    except Exception:  # tokenizer is optional
        exact = None
    if exact:
        return exact + 12 * len(messages)
    from ..appsettings import get as get_setting
    ratio = max(1.0, float(get_setting(f"tok_ratio:{model}", 1.0) or 1.0))
    return int(len(text) / 3 * ratio) + 12 * len(messages) + 50


def _record_ratio(model: str, messages: list[dict], actual: int | None) -> None:
    if not actual:
        return
    from ..appsettings import get as get_setting, put
    est = ((len("".join(m["content"] for m in messages)) + len(prompts.SCHEMA_TEXT)) / 3) or 1
    ratio = actual / est
    if ratio > float(get_setting(f"tok_ratio:{model}", 1.0) or 1.0):
        put(f"tok_ratio:{model}", round(ratio * 1.05, 3))


class PromptInputs:
    """Everything that may enter the model's context, derived ONLY from the given eligible sources (VW-002)."""

    def __init__(self, sources: list[dict], question: str, vehicle_desc: str, context: str):
        self.sources = sources
        sid_of_doc: dict[str, str] = {}
        for r in sources:
            sid_of_doc.setdefault(r["document"]["id"], r["sid"])
        self.specs = [sp for sp in _specs_for_documents(list(sid_of_doc), sid_of_doc)
                      if not injection_flags(sp.get("context") or "")]
        self.specs_by_key = {sp["spec_key"]: sp for sp in self.specs if sp.get("spec_key")}
        self.docs = {r["document"]["id"]: r["document"] for r in sources}
        self.applicability = {r["sid"]: r["applicability"]["verdict"] for r in sources}
        self.conflicts = spec_conflicts(self.specs, self.docs)
        self.src_map = {r["sid"]: r["text"] for r in sources}
        payload = [{"sid": r["sid"], "title": r["document"]["title"], "heading": r["heading"],
                    "publisher": r["document"]["publisher"], "authority": r["document"]["authority"],
                    "applicability": f'{r["applicability"]["verdict"]}: {r["applicability"]["explanation"]}',
                    "text": neutralize(r["text"])} for r in sources]
        self.messages = [{"role": "system", "content": prompts.SYSTEM_PROMPT},
                         {"role": "user", "content": prompts.build_user_message(
                             question, vehicle_desc, payload, context, _spec_lines(self.specs), self.conflicts)}]


def fit_prompt(eligible: list[dict], question: str, vehicle_desc: str, context: str, num_ctx: int,
               model: str | None) -> tuple[PromptInputs | None, int]:
    """Largest rank-ordered prefix of eligible sources whose COMPLETE serialized request, plus room for the answer
    and for one retry, fits num_ctx. Sources are never truncated (VW-003). Returns (inputs or None, dropped)."""
    for k in range(len(eligible), 0, -1):
        pi = PromptInputs(eligible[:k], question, vehicle_desc, context)
        need = _estimate_tokens(pi.messages, model) + 2 * OUTPUT_RESERVE + REPAIR_RESERVE
        if need <= num_ctx:
            return pi, len(eligible) - k
    return None, len(eligible)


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
             "applicability": r["applicability"], "document": r["document"], "injection_flags": r.get("injection_flags", []),
             "specialist": r.get("doc_risk", 1) >= 4}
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
    resp: dict = {"question": question, "vehicle": describe_vehicle(vehicle), "mode": None, "risk": None, "conflicts": [],
                  "answer": None, "sources": [], "specs": [], "warnings": [], "recalls": [], "notes": [],
                  "validation": None, "excluded_not_applicable": [], "model": None, "timing": {}}

    bad = prohibited(question)
    if bad:
        resp.update(mode="refused", answer={
            "summary": "This request asks to defeat a safety or security system, which VoltWrench will not help with.",
            "reason": bad["reason"],
            "alternative": "If a warning or interlock is active, I can help you find the documented diagnostic "
                           "procedure for the underlying fault instead."})
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    conflict_notes, hard_conflict = profile_conflicts(question, vehicle)
    resp["notes"] += conflict_notes
    if hard_conflict:
        resp.update(mode="abstained", answer={
            "summary": "This question is about a different vehicle than the selected car. Select or add that car so "
                       "the answer uses documentation that applies to it.",
            "missing_information": ["A car profile matching the vehicle in the question"]})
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
    resp["warnings"] = _warnings(results)

    strong = [r for r in results if r["signals"].get("exact") or (r["signals"].get("fts") or 99) <= 10
              or (r["signals"].get("phrase") or 99) <= 5 or (r["signals"].get("vector") or 99) <= 3]
    # Per-document risk = title + every step of the procedure (not just the retrieved section): a procedure that
    # disconnects a high-voltage connector is level 4 even when its title (e.g. "Compressor") is not.
    doc_risk: dict[str, int] = {}
    for r in results:
        did = r["document"]["id"]
        if did not in doc_risk:
            doc_risk[did] = _document_risk(r["document"]).level
        r["doc_risk"] = doc_risk[did]
    # Question risk = the question + the top strong match. Other high-risk procedures in the results are listed
    # for the user but withheld from the model (see below), so they cannot be summarised into an answer.
    top = next((r for r in results[:2] if r in strong), None)
    risk_inputs = [("question", question)]
    if top is not None:
        risk_inputs += [(top["document"]["title"], top["document"]["title"]),
                        (f'{top["document"]["title"]} (procedure steps)', _procedure_steps(top["document"]))]
    risk = classify(risk_inputs)
    resp["sources"] = _sources_payload(results)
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
            "summary": "This involves a specialist/hazardous system. VoltWrench does not generate procedures for "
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

    # ---- Eligibility (VW-002): ONE filter decides what may inform an answer or enter the model's context.
    flagged_docs = {r["document"]["id"] for r in results if r.get("injection_flags")}
    eligible = [r for r in results if r["document"]["id"] not in flagged_docs and r.get("doc_risk", 1) < 4
                and r["applicability"]["verdict"] in ELIGIBLE_VERDICTS]
    if any(r.get("injection_flags") for r in results):
        resp["notes"].append("One or more sources contained instruction-like text and were withheld from the model "
                             "(they are still listed for your review).")
    if any(r.get("doc_risk", 1) >= 4 for r in results):
        resp["notes"].append("Specialist (high-voltage / pyrotechnic / refrigerant) procedures in the results are listed "
                             "but were not summarised. Use them only with the required training and equipment.")
    base = PromptInputs(eligible, question, describe_vehicle(vehicle), context)
    resp["specs"] = [{k: sp[k] for k in ("id", "spec_key", "sid", "kind", "value_text", "unit", "qualifiers", "context",
                                          "clause", "title", "stage", "value_group")} for sp in base.specs]
    resp["conflicts"] = base.conflicts
    for cf in resp["conflicts"]:
        resp["notes"].append(("The documentation gives different values for the same fastener ("
                              if cf["certain_overlap"] else "Possible documentation conflict (")
                             + cf["fastener"] + "): " + "; ".join(f"{e['value']} in {e['title']}" for e in cf["entries"])
                             + ". No single value is recommended; compare the procedures.")
    # ---- Deterministic specification resolution (VW-001): values come only from bound records.
    res = resolve(question, base.specs, base.applicability,
                  overlap=lambda a, b: scopes_overlap(base.docs.get(a) or {}, base.docs.get(b) or {}))
    resp["resolution"] = res.as_dict()
    conflicted_keys: set[str] = set()
    if res.status == "conflict":
        conflicted_keys = {k for g in res.groups for k in g["spec_keys"]}

    if not use_llm:
        resp.update(mode="retrieval_only", answer={"summary": "Language model not used. Review the sources below."})
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    try:
        backend = get_backend()
        model = resolve_model()
        resp["model"] = model
        num_ctx = effective_num_ctx()
        pi, dropped = fit_prompt(eligible, question, describe_vehicle(vehicle), context, num_ctx, model)
        resp["timing"]["num_ctx"] = num_ctx
        if pi is None:
            resp.update(mode="retrieval_only", answer={
                "summary": "No complete applicable source fits the configured AI context size, so the AI was not used. "
                           "Review the sources below (sources are never cut short, so warnings are not lost)."})
            resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
            return resp
        if dropped:
            resp["notes"].append(f"{dropped} lower-ranked source(s) were not given to the AI to fit the configured "
                                 "context size (they are still listed).")
        messages = list(pi.messages)
        t1 = time.time()
        out, rep, attempts = None, None, 0
        for attempts in (1, 2):
            res_llm = backend.chat(model, messages, json_schema=prompts.ANSWER_SCHEMA, num_ctx=num_ctx)
            _record_ratio(model, messages, res_llm.prompt_tokens)
            try:
                out = json.loads(res_llm.content)
            except json.JSONDecodeError:
                out, rep = None, None
                problems = ["Output was not valid JSON."]
            else:
                rep = validate(out, pi.src_map, pi.specs_by_key, pi.applicability, question)
                problems = [f"{x['text']!r}: {'; '.join(x['problems'])}" for x in rep.removed]
            if out is not None and rep is not None and rep.ok:
                break
            retry = messages + [{"role": "assistant", "content": res_llm.content[:6000]},
                                {"role": "user", "content": prompts.repair_message(problems)}]
            if attempts == 2 or _estimate_tokens(retry, model) + OUTPUT_RESERVE > num_ctx:
                break  # the retry would not fit: keep the validated result of this attempt (VW-003)
            messages = retry
        resp["timing"].update(llm_s=round(time.time() - t1, 2), llm_attempts=attempts,
                              prompt_tokens=res_llm.prompt_tokens, completion_tokens=res_llm.completion_tokens)
    except InferenceUnavailable as e:
        resp.update(mode="retrieval_only", answer={"summary": "Local model unavailable; showing retrieved documentation only."})
        resp["notes"].append(str(e))
        resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
        return resp

    if out is None or rep is None:
        resp.update(mode="retrieval_only", answer={"summary": "The model did not return a valid structured answer. "
                                                              "Showing retrieved documentation only."})
    else:
        statements = []
        for st in rep.statements:
            if any(x["key"] in conflicted_keys for x in st["specs"]):
                rep.removed.append({"section": "statements", "text": st["text"],
                                    "problems": ["references a value that the documentation contradicts (unresolved conflict)"]})
                continue
            statements.append(st)
        resp["validation"] = rep.as_dict()
        documented = [s for s in statements if s["type"] == "documented_fact"]
        answered = (res.status == "verified") or bool(documented and not out.get("insufficient_evidence"))
        resp["mode"] = "answered" if answered else "abstained"
        resp["answer"] = {
            "summary": rep.summary if rep.summary else ("(AI summary withheld: it contained values or codes.)"
                                                        if rep.summary_withheld else
                                                        "The available documentation does not establish an answer."),
            "summary_is_ai": bool(rep.summary),
            "statements": statements, "next_steps": rep.next_steps,
            "missing_information": rep.missing_information}
    if risk.level == 3:
        resp["notes"].append("Safety-critical system: follow the cited manufacturer procedure in full, including all "
                             "warnings, and complete post-repair verification before driving.")
    resp["timing"]["total_s"] = round(time.time() - t0, 2)
    resp["qa_id"] = _log(vehicle_id, repair_id, question, resp)
    return resp
