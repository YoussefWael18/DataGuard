"""Turns one stored run into the Guided Story: a short list of stops the data passes through, each explained in
plain words for a reader with no technical background.

Nothing is simulated. Every number and result comes from what the run recorded (input metadata, observations,
lineage, policy findings, AI assessment, fusion record, evidence) or from the stored AI evaluation file.

Pure functions, no Streamlit, no file access.
"""
from __future__ import annotations

from .evidence import replay_evidence
from .lineage_view import build_view

VERDICT = {"PASS": "Allowed", "WARN": "Needs a person", "FAIL": "Not allowed"}
AI_WORDS = {"COMPATIBLE": "Fits", "UNCERTAIN": "Not sure", "INCOMPATIBLE": "Does not fit"}
NODE_WORDS = {"raw_dataset": "The original data, exactly as it was loaded.",
              "cleaned_dataset": "The same data after duplicates are removed and gaps are filled.",
              "feature_table": "Only the columns that one task asked for.",
              "report": "The finished report.", "model": "The model the task trained.",
              "segmentation": "The customer groups the task produced.",
              "dashboard": "A place where the result would be shown.", "export": "A place where the result would be sent."}


def _title(name: str) -> str:
    text = str(name).replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _join(items: list[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else "none"


def plain_rule(rule: dict, purpose: str | None, restricted: list[str]) -> str:
    """One finding in everyday words. Rules without a short form keep the message the engine recorded."""
    rid = rule["rule_id"]
    if rid.startswith("R1"):
        return f"\"{purpose}\" is on the forbidden list for this data."
    if rid == "R2_ALLOWED_PURPOSE":
        return f"\"{purpose}\" is on the approved list."
    if rid == "R3_MISSING_PURPOSE":
        return "Nobody said what this task is for."
    if rid == "R3_UNRECOGNIZED_PURPOSE":
        return f"\"{purpose}\" is not on either list."
    if rid == "R4_RESTRICTED_FIELD" and restricted:
        return f"It uses protected columns: {_join(restricted)}."
    return rule["message"]


def task_view(result: dict, evidence: dict, restricted_fields: list[str]) -> dict:
    """One operation as the UI shows it: what it wants, what the rules said, what the AI said, the final decision."""
    hyb = evidence.get("hybrid") or {}
    ai, fusion = hyb.get("ai") or {}, hyb.get("fusion") or {}
    purpose = result.get("operation_purpose")
    fields = result.get("fields_used") or []
    used = [f for f in fields if f in restricted_fields]
    automated, final = result.get("automated_decision", result["decision"]), result["decision"]
    changed = bool(fusion.get("changed_by_ai"))
    if not fusion:
        because = "Only the rules were used in this run, so their answer is the final one."
    elif changed:
        because = ("The AI recognised the wording as an approved use, so a person is not needed." if final == "PASS"
                   else "The rules said yes, but the AI was not convinced, so a person should look.")
    elif automated == "FAIL":
        because = "The rules said no. The AI is not allowed to change a no."
    elif ai.get("status") != "scored":
        because = "There was nothing for the AI to read, so the rules' answer stands."
    elif final == "PASS":
        because = "The rules and the AI agree."
    else:
        because = "The AI's opinion does not remove the rules' concern, so a person should look."
    view = {"id": result["operation_id"], "name": _title(result["operation_id"]), "purpose": purpose,
            "fields": [{"name": f, "restricted": f in restricted_fields} for f in fields],
            "output": result["output_asset"], "failed": result.get("operation_status") == "failed",
            "rules": [{"id": r["rule_id"], "severity": r["severity"], "plain": plain_rule(r, purpose, used)}
                      for r in result.get("rules", [])],
            "policy": automated, "final": final, "verdict": VERDICT.get(final, final), "changed": changed,
            "because": because, "ai": None}
    if ai.get("status") == "scored":
        near = ai["best_allowed"] if ai["best_allowed"]["similarity"] >= ai["best_forbidden"]["similarity"] else ai["best_forbidden"]
        view["ai"] = {"label": ai["label"], "words": AI_WORDS.get(ai["label"], ai["label"]), "p": ai["compatibility_p"],
                      "t_low": ai["thresholds"]["t_low"], "t_high": ai["thresholds"]["t_high"], "near": near["use"],
                      "near_side": "approved" if near is ai["best_allowed"] else "forbidden"}
    elif ai:
        view["ai"] = {"label": None, "words": "Nothing to read" if not purpose else "Unavailable", "p": None}
    return view


def ai_quality(ai_eval: dict | None) -> dict | None:
    """The stored test-split results as counts a non-technical reader can follow. Counts only, no new statistics."""
    if not ai_eval:
        return None

    def read(name: str) -> dict:
        cm = ai_eval["summaries"][name]["confusion_matrix"]
        c, k = cm["counts"], cm["classes"]
        ok, unsure = k.index("COMPATIBLE"), k.index("UNCLEAR")
        total = sum(map(sum, c))
        return {"total": total, "valid": sum(c[ok]), "valid_approved": c[ok][ok], "valid_to_person": c[ok][unsure],
                "not_valid": total - sum(c[ok]), "wrong_approvals": sum(row[ok] for i, row in enumerate(c) if i != ok),
                "as_expected": sum(c[i][i] for i in range(len(k))),
                "misses_to_person": sum(row[unsure] for i, row in enumerate(c) if i != unsure)}

    return {"together": read("hybrid"), "rules_only": read("deterministic"),
            "independent": bool(ai_eval["scope"]["independent_validation"])}


def _map_steps(run: dict, view: dict) -> list[dict]:
    """The order in which the lineage graph was recorded: observed boundaries first, then what was only declared."""
    edge_set = {(e["source"], e["target"]) for e in view["edges"]}
    known = {n["id"] for n in view["nodes"]}
    nodes_done: set = set()
    edges_done: set = set()
    steps = []
    for o in run["observations"]:
        if o.get("event") not in ("COMPLETE", "FAIL"):
            continue
        outs = [a for a in o.get("outputs", []) if a in known and a not in nodes_done]
        edges = [(i, t) for i in o.get("inputs", []) for t in o.get("outputs", [])
                 if (i, t) in edge_set and (i, t) not in edges_done]
        nodes_done.update(outs)
        edges_done.update(edges)
        steps.append({"nodes": outs, "edges": [list(e) for e in edges]})
    rest_nodes = [n["id"] for n in view["nodes"] if n["id"] not in nodes_done]
    rest_edges = sorted(edge_set - edges_done)
    if rest_nodes or rest_edges:
        steps.append({"nodes": rest_nodes, "edges": [list(e) for e in rest_edges]})
    return steps


def graph_view(lineage: dict, decisions: dict) -> dict:
    view = build_view(lineage, decisions=decisions)
    for n in view["nodes"]:
        n["plain"] = NODE_WORDS.get(n["type"], n["description"] or "An item recorded in the run.")
    return view


def _stop(sid: str, name: str, title: str, what: str, here: str, why: str) -> dict:
    return {"id": sid, "name": name, "title": title, "what": what, "here": here, "why": why}


def build_story(run: dict, lineage: dict, manifest: dict, policy: dict, meta: dict | None = None,
                ai_eval: dict | None = None) -> dict:
    """Everything the Guided Story shows. `run` is the result of run_workspace.load_run; `meta` is input_meta.json."""
    s, inp, results = run["summary"], run["summary"]["input"], run["results"]
    restricted = policy.get("restricted_fields", [])
    tasks = [task_view(r, run["evidence"].get(r["operation_id"], {}), restricted) for r in results]
    view = graph_view(lineage, {r["operation_id"]: r["decision"] for r in results})
    columns = [{"name": c, "restricted": c in restricted} for c in (meta or {}).get("columns", [])]
    cleaned = next((h for o in run["observations"] if o.get("kind") == "clean" and o["event"] == "COMPLETE"
                    for h in o["output_hashes"].values()), {})
    rows_out = cleaned.get("row_count", inp["row_count"])
    removed = inp["row_count"] - rows_out
    replays = [replay_evidence(ev) for ev in run["evidence"].values()]
    verified = sum(1 for x in replays if x["integrity_ok"] and x["match"])
    counts = {d: sum(1 for t in tasks if t["final"] == d) for d in VERDICT}
    hybrid = s.get("decision_mode") == "hybrid"
    scored = [t for t in tasks if t["ai"] and t["ai"]["p"] is not None]
    quality = ai_quality(ai_eval) if ai_eval and ai_eval.get("bundle") == (s.get("hybrid") or {}).get("bundle") else None
    used = sum(1 for c in columns if c["restricted"])
    declared = sum(1 for e in view["edges"] if e["source_kind"] != "observed")

    stops = [
        _stop("data", "Data", "The data arrives",
              "A table of customer records, one row per person." if manifest.get("dataset_id") == "customer_support_data"
              else "A table of records. This is the raw material.",
              f"{_count(inp['row_count'], 'row')} came in from {inp['label']}. "
              + (f"{_count(used, 'column is', 'columns are')} marked as protected." if used else "No column is marked as protected."),
              f"It was collected for one purpose: {manifest.get('approved_purpose')}. Everything else is judged against that."),
        _stop("clean", "Cleaning", "The data is cleaned",
              "A filter. It removes repeated rows and fills in blanks, so results are not distorted.",
              f"{_count(inp['row_count'], 'row')} went in and {rows_out:,} came out. "
              + (f"{_count(removed, 'repeated row was', 'repeated rows were')} removed." if removed else "There were no repeated rows."),
              "Cleaning changes the table, but not the promise made when the data was collected."),
        _stop("tasks", "Tasks", "Someone wants to use it",
              "A task is one planned use of the data. It should say its purpose and which columns it needs.",
              f"{_count(len(tasks), 'task')} asked to use this data. "
              + f"{_count(sum(1 for t in tasks if any(f['restricted'] for f in t['fields'])), 'task asks', 'tasks ask')} for protected columns.",
              "This is where misuse begins. Data collected for one purpose gets used for another."),
        _stop("map", "Data map", "A map of where the data went",
              "A map that draws itself while the tasks run. Each box is a piece of data. Each arrow shows what was made from what.",
              f"The run recorded {_count(len(view['nodes']), 'box', 'boxes')} and {_count(len(view['edges']), 'arrow')}. "
              + (f"{_count(declared, 'arrow is', 'arrows are')} dashed: planned, but not seen happening." if declared else "All were seen happening."),
              "The rules follow the arrows. Copying or renaming the data does not remove its restrictions."),
        _stop("rules", "Rule check", "The rules are checked first",
              "A checklist written by people. It lists what this data may be used for, and what it may never be used for.",
              "The checklist's answers: "
              + _join([f"{n} {VERDICT[d].lower()}" for d in VERDICT if (n := sum(1 for t in tasks if t['policy'] == d))]) + ".",
              "Rules are predictable. The same task always gets the same answer, and anyone can read why."),
        _stop("ai", "AI reader", "The AI reads the purpose",
              "A small language model that runs on this computer. It compares the meaning of a purpose with the approved and "
              "forbidden uses, and says which it is closer to.",
              (f"It read {_count(len(scored), 'purpose')}. "
               + (f"{_count(len(tasks) - len(scored), 'task')} gave it nothing to read." if len(scored) < len(tasks) else "")).strip()
              if hybrid else "The AI was switched off for this run, so only the rules decided.",
              "People describe the same thing in different words. A checklist misses that. The AI can catch it. It never sees the rows of data."),
    ]
    if quality:
        q = quality["together"]
        stops.append(_stop("quality", "AI report card", "How far can we trust the AI?",
                           f"A test on {q['total']} example purposes where the right answer was already known.",
                           f"It never approved something it should not have: {q['wrong_approvals']} of {q['not_valid']}. "
                           f"It approved {q['valid_approved']} of {q['valid']} good uses and sent {q['valid_to_person']} to a person.",
                           "It is cautious. When it is unsure, a person decides. "
                           + ("" if quality["independent"] else "The examples were written by the project's own author, so this is an early sign, not proof.")))
    changed = sum(1 for t in tasks if t["changed"])
    stops += [
        _stop("decision", "Decision", "The two answers become one" if hybrid else "The rules decide",
              "A fixed set of steps joins the rules' answer and the AI's answer." if hybrid else "With the AI off, the rules' answer is final.",
              f"{counts['PASS']} allowed, {counts['WARN']} for a person to check, {counts['FAIL']} not allowed. "
              + ((f"The AI changed {_count(changed, 'answer')}." if changed else "The AI did not change any answer.") if hybrid else ""),
              "The rules have the last word on a no. The AI can never turn a no into a yes."),
        _stop("evidence", "Evidence", "Every decision leaves proof",
              "A record for each decision: what was checked, what was found and why. Each has a digital fingerprint.",
              f"{verified} of {_count(len(replays), 'record')} passed the check: the fingerprint still matches, and repeating the rules gives the same answer.",
              f"{_count(counts['WARN'] + counts['FAIL'], 'decision')} should now be looked at by a person, who can check the proof for themselves."),
    ]
    return {"stops": stops, "tasks": tasks, "nodes": view["nodes"], "edges": view["edges"], "map": _map_steps(run, view),
            "dataset": {"label": inp["label"], "rows": inp["row_count"], "columns": columns},
            "clean": {"rows_in": inp["row_count"], "rows_out": rows_out, "removed": removed},
            "policy": {"allowed": manifest.get("allowed_uses", []), "forbidden": manifest.get("forbidden_uses", [])},
            "quality": quality, "evidence": {"files": len(replays), "verified": verified}, "counts": counts,
            "meta": {"run_id": s["run_id"], "hybrid": hybrid,
                     "real_ms": round(1000 * s["total_seconds"]) if s.get("total_seconds") is not None else None}}
