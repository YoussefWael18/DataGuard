"""Tests for the v2 research modules: input loading, operations, runtime observation,
lineage provenance, purpose taint, evidence/replay, gate, and pipeline compatibility."""
import json

import pandas as pd
import pytest

from dataguard.evidence.records import build_propagated_evidence, replay_evidence, validate_replay
from dataguard.enforcement.gate import gate_outcome
from dataguard.ingestion.input_loader import InputFormatError, load_table
from dataguard.lineage.graph import LineageGraph
from dataguard.operations import KNOWN_KINDS, OperationSpec, OperationSpecError
from dataguard.pipeline import base_steps, build_lineage, operation_steps, run_pipeline
from dataguard.propagation import (TaintStore, build_taints, combine, detect_propagated, diff_policies,
                               effective_policy, policy_path, purpose_id, replay_policy_change,
                               restrictive_ancestor, root_record)
from dataguard.lineage import (RuntimeLineageRecorder, correlate, load_observations, observation_core_hash,
                                 observation_status)


# ---------------------------------------------------------------- input loader (A)
def test_csv_loads_with_hash_schema_and_privacy(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("a,b\n1,x\n2,y\n", encoding="utf-8")
    df, meta = load_table(p, sensitive_fields=["b"])
    assert list(df.columns) == ["a", "b"] and len(df) == 2
    assert meta["format"] == "csv" and meta["label"] == "t.csv"
    assert meta["sha256"] == __import__("hashlib").sha256(p.read_bytes()).hexdigest()
    assert meta["privacy"]["raw_rows_stored"] is False
    assert meta["privacy"]["contains_sensitive_fields"] == ["b"]
    assert "1" not in json.dumps(meta["dtypes"])  # no values in metadata


def test_json_flat_records_and_nested_rejected(tmp_path):
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"records": [{"a": 1}, {"a": 2}]}), encoding="utf-8")
    df, meta = load_table(ok)
    assert meta["format"] == "json" and len(df) == 2
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"a": {"nested": 1}}]), encoding="utf-8")
    with pytest.raises(InputFormatError, match="Nested"):
        load_table(bad)


@pytest.mark.parametrize("content,name,msg", [
    (b"", "e.csv", "empty"),
    (b"a,b\n1,2\n", "x.pkl", "Unsupported format"),
    (b"[1,2", "m.json", "Malformed JSON"),
    (b"a,a\n1,2\n", "d.csv", "Duplicate column"),
    (b"\xff\xfe\x00bad", "u.csv", "UTF-8"),
])
def test_malformed_inputs_raise_clear_error(tmp_path, content, name, msg):
    p = tmp_path / name
    p.write_bytes(content)
    with pytest.raises(InputFormatError, match=msg):
        load_table(p)


def test_oversized_input_rejected(tmp_path):
    p = tmp_path / "big.csv"
    p.write_text("a\n" + "1\n" * 100, encoding="utf-8")
    with pytest.raises(InputFormatError, match="limit"):
        load_table(p, max_bytes=10)


# ---------------------------------------------------------------- operation spec (A)
def test_operation_spec_unknown_kind_is_generic():
    spec = OperationSpec.from_dict({"operation_id": "o1", "output_asset": "out", "kind": "weird"})
    assert spec.kind == "unknown" and spec.is_generic
    assert spec.warnings
    assert spec.outputs_list() == ["out"]


def test_operation_spec_requires_id_and_output():
    with pytest.raises(OperationSpecError):
        OperationSpec.from_dict({"output_asset": "out"})
    with pytest.raises(OperationSpecError):
        OperationSpec.from_dict({"operation_id": "o1"})


def test_known_kinds_unchanged():
    assert set(KNOWN_KINDS) == {"report", "model", "segmentation"}


# ---------------------------------------------------------------- runtime observation (B)
def test_recorder_writes_start_complete_jsonl(tmp_path):
    rec = RuntimeLineageRecorder(tmp_path, run_id="run-t1")
    with rec.operation("op1", inputs=["d"], outputs=["o"], kind="report") as h:
        h.record_output("o", pd.DataFrame({"x": [1, 2]}))
    obs, warnings = load_observations(rec.run_dir)
    assert [o["event"] for o in obs] == ["START", "COMPLETE"]
    assert warnings == [] and all(o["integrity_ok"] for o in obs)
    assert obs[1]["output_hashes"]["o"]["row_count"] == 2
    assert obs[1]["privacy"] == {"raw_data_stored": False, "sql_stored": False}


def test_recorder_failure_is_recorded_and_reraised(tmp_path):
    rec = RuntimeLineageRecorder(tmp_path, run_id="run-t2")
    with pytest.raises(RuntimeError):
        with rec.operation("op1", outputs=["o"]):
            raise RuntimeError("boom")
    events = [o["event"] for o in rec.observations]
    assert events == ["START", "FAIL"]
    assert rec.observations[-1]["error_class"] == "RuntimeError"


def test_run_folder_never_overwritten(tmp_path):
    RuntimeLineageRecorder(tmp_path, run_id="run-same")
    with pytest.raises(FileExistsError):
        RuntimeLineageRecorder(tmp_path, run_id="run-same")


def test_persist_failure_does_not_corrupt_operation(tmp_path):
    rec = RuntimeLineageRecorder(tmp_path, run_id="run-t3")
    rec.path.unlink(missing_ok=True)
    rec.path.mkdir()  # make the JSONL path unwritable as a file
    out = []
    with rec.operation("op1", outputs=["o"]):
        out.append("work done")
    assert out == ["work done"]
    assert any("not persisted" in w for w in rec.warnings)
    assert len(rec.observations) == 2  # still kept in memory


def test_tampered_observation_detected(tmp_path):
    rec = RuntimeLineageRecorder(tmp_path, run_id="run-t4")
    with rec.operation("op1", outputs=["o"]):
        pass
    lines = rec.path.read_text().splitlines()
    tampered = json.loads(lines[-1]); tampered["status"] = "forged"
    rec.path.write_text(lines[0] + "\n" + json.dumps(tampered) + "\n")
    obs, warnings = load_observations(rec.run_dir)
    assert any(not o["integrity_ok"] for o in obs)
    assert any("failed its content hash" in w for w in warnings)


def test_correlation_is_conservative_never_fuzzy():
    a = {"event": "COMPLETE", "observation_id": "a", "operation_id": "op1", "job_name": "j1", "outputs": ["x"], "inputs": ["d"], "status": "ok"}
    b = {"event": "COMPLETE", "observation_id": "b", "operation_id": "op1", "job_name": "j2", "outputs": ["y"], "inputs": ["d"], "status": "ok"}
    corr = correlate([a, b], operation_id="op1")
    assert corr["status"] == "ambiguous" and corr["observation"] is None
    assert observation_status(corr) == "ambiguous"
    only_dataset = correlate([{"event": "COMPLETE", "observation_id": "c", "operation_id": "zz", "inputs": ["d"], "outputs": []}],
                             operation_id="op1", dataset_id="d")
    assert only_dataset["confidence"] == "low" and observation_status(only_dataset) == "ambiguous"
    assert observation_status(correlate([], operation_id="op1")) == "missing"


def test_observation_core_hash_ignores_timestamps():
    obs = {"observation_id": "x", "event": "START", "event_time": "1", "observed_at": "1", "observation_sha256": "h"}
    assert observation_core_hash(obs) == observation_core_hash({**obs, "event_time": "2", "observed_at": "2"})


# ---------------------------------------------------------------- lineage compatibility (B)
def test_legacy_lineage_edges_default_to_declared():
    g = LineageGraph()
    g.add_node("a", "t", "d", "op0")
    g.add_node("b", "t", "d", "op1")
    g.add_edge("a", "b", "op1")
    assert g.edge_source_kind("a", "b") == "declared"
    assert "source_kind" not in g.to_dict()["edges"][0]


def test_provenance_round_trips():
    g = LineageGraph()
    g.add_node("a", "t", "d", "op0", source_kind="observed", run_id="r")
    g.add_node("b", "t", "d", "op1")
    g.add_edge("a", "b", "op1", source_kind="observed", run_id="r", status="ok")
    g2 = LineageGraph.from_dict(g.to_dict())
    assert g2.edge_source_kind("a", "b") == "observed"
    assert g2.node_info("a")["run_id"] == "r"


# ---------------------------------------------------------------- purpose taint (D)
def _manifest(ds, purposes=()):
    return {"dataset_id": ds, "allowed_uses": list(purposes), "forbidden_uses": []}


def _policy(version, allowed=(), forbidden=(), keywords=(), restricted=(), decision="WARN", aliases=None):
    """Allowed/forbidden uses are added on top of the manifest lists (the policy's *_extra keys)."""
    return {"policy_version": version, "allowed_uses_extra": list(allowed),
            "forbidden_uses_extra": list(forbidden),
            "forbidden_keywords": list(keywords), "restricted_fields": list(restricted),
            "field_violation_decision": decision, "aliases": aliases or {}}


def test_purpose_ids_are_stable_and_normalised():
    assert purpose_id("Support Reporting") == purpose_id("  support   reporting ")
    assert purpose_id("a") != purpose_id("b")


def test_policy_hash_canonical_and_diff_flags_tightening():
    base = effective_policy(_manifest("d", []), _policy("1", allowed=["reporting"]))
    again = effective_policy(_manifest("d", []), _policy("1", allowed=["reporting"]))
    assert base["policy_hash"] == again["policy_hash"]
    tight = effective_policy(_manifest("d", []), _policy("2", allowed=["reporting"], forbidden=["marketing"]))
    d = diff_policies(base, tight)
    assert d["tightened"] is True and d["added_forbidden"] == ["marketing"]
    assert d["from_version"] == "1" and d["to_version"] == "2"


def test_combine_is_most_restrictive_and_unknown_without_parents():
    a = root_record("A", effective_policy(_manifest("A", []), _policy("1", allowed=["x", "y"], forbidden=["f1"])))
    b = root_record("B", effective_policy(_manifest("B", []), _policy("1", allowed=["y", "z"], restricted=["ssn"], decision="FAIL")))
    c = combine("C", [a, b], lineage_source="observed")
    assert c.allowed == ("y",)           # intersection
    assert "f1" in c.forbidden            # union
    assert "ssn" in c.restricted and c.field_decision == "FAIL"
    assert c.unknown is False
    assert combine("N", []).unknown is True


def test_taint_records_are_immutable():
    store = TaintStore()
    rec = root_record("A", effective_policy(_manifest("A", []), _policy("1", allowed=["x"])))
    store.put(rec)
    with pytest.raises(ValueError):
        store.put(rec)
    with pytest.raises(Exception):
        rec.allowed = ("tampered",)  # frozen dataclass


def _branch_graph():
    """A -> B (allowed), A -> C (restricted root D feeds C), B and C feed E. Branch isolation check."""
    g = LineageGraph()
    for n in ["A", "D", "B", "C", "E"]:
        g.add_node(n, "t", n, "op")
    g.add_edge("A", "B", "opB", source_kind="observed")
    g.add_edge("D", "C", "opC", source_kind="observed")
    g.add_edge("B", "E", "opE", source_kind="observed")
    g.add_edge("C", "E", "opE", source_kind="observed")
    roots = {
        "A": effective_policy(_manifest("A", []), _policy("1", allowed=["reporting"]), registered_source="observed"),
        "D": effective_policy(_manifest("D", []), _policy("1", allowed=["reporting"], forbidden=["marketing"]), registered_source="observed"),
    }
    return g, roots


def test_branch_isolation_and_restrictive_ancestor_path():
    g, roots = _branch_graph()
    ops = {"opB": {"operation_id": "opB", "kind": "report", "output_asset": "B", "operation_purpose": "reporting", "inputs": ["A"]},
           "opE": {"operation_id": "opE", "kind": "report", "output_asset": "E", "operation_purpose": "reporting", "inputs": ["B", "C"]}}
    # B only descends from A: must be unaffected by D's restriction
    res_b = detect_propagated(g, roots, ops["opB"], observation_status="observed_complete")
    assert res_b["decision"] == "PASS"
    res_e = detect_propagated(g, roots, ops["opE"], observation_status="observed_complete")
    assert res_e["decision"] == "PASS"  # reporting is allowed by both A and D, so the intersection keeps it
    store = build_taints(g, roots)
    anc = restrictive_ancestor(g, store, "E", "marketing")
    assert anc is not None and anc["source"] == "D" and anc["path"] == ["D", "C", "E"]
    assert policy_path(g, "E", roots) in (["A", "B", "E"], ["D", "C", "E"])


def test_inherited_forbidden_purpose_fails_through_lineage():
    g, roots = _branch_graph()
    op = {"operation_id": "opX", "kind": "report", "output_asset": "E", "operation_purpose": "marketing", "inputs": ["B", "C"]}
    res = detect_propagated(g, roots, op, observation_status="observed_complete")
    assert res["classification"] == "INCOMPATIBLE"
    assert res["triggered_rule"] == "R1P_INHERITED_FORBIDDEN"
    assert res["restrictive_ancestor"]["source"] == "D"
    assert res["policy_path"] == ["D", "C", "E"]


def test_missing_lineage_is_unknown_never_pass():
    g = LineageGraph()
    g.add_node("A", "t", "A", "op")
    g.add_node("Z", "t", "Z", "op")
    roots = {"A": effective_policy(_manifest("A", []), _policy("1", allowed=["reporting"]), registered_source="observed")}
    op = {"operation_id": "o", "kind": "report", "output_asset": "Z", "operation_purpose": "reporting", "inputs": []}
    res = detect_propagated(g, roots, op, observation_status="observed_complete")
    assert res["decision"] != "PASS"
    assert res["evidence_quality"] == "missing"


def test_declared_only_never_pass():
    g, roots = _branch_graph()
    g2 = LineageGraph.from_dict({**g.to_dict(), "edges": [{**e, "source_kind": "declared"} for e in g.to_dict()["edges"]]})
    op = {"operation_id": "opB", "kind": "report", "output_asset": "B", "operation_purpose": "reporting", "inputs": ["A"]}
    res = detect_propagated(g2, roots, op, observation_status="declared_only")
    assert res["decision"] != "PASS"
    assert any(r["rule_id"] == "R10_UNOBSERVED_OUTPUT" for r in res["rules"])


def test_unknown_operation_and_unobserved_output_flagged():
    g, roots = _branch_graph()
    op = {"operation_id": "w", "kind": "weird", "output_asset": "B", "operation_purpose": "reporting", "inputs": ["A"]}
    res = detect_propagated(g, roots, op, observation_status="observed_complete")
    assert res["decision"] == "WARN" and any(r["rule_id"] == "R9_UNKNOWN_OPERATION" for r in res["rules"])
    res2 = detect_propagated(g, roots, {"operation_id": "b", "kind": "report", "output_asset": "B", "operation_purpose": "reporting", "inputs": ["A"]},
                             observation_status="missing")
    assert any(r["rule_id"] == "R10_UNOBSERVED_OUTPUT" for r in res2["rules"])


def test_use_taint_ablation_misses_inherited_restriction():
    g, roots = _branch_graph()
    op = {"operation_id": "opX", "kind": "report", "output_asset": "E", "operation_purpose": "marketing", "inputs": ["B", "C"]}
    res = detect_propagated(g, roots, op, observation_status="observed_complete", flags={"use_taint": False})
    assert res["classification"] != "INCOMPATIBLE"


def test_revocation_replay_finds_newly_incompatible():
    g, roots = _branch_graph()
    after = dict(roots)
    after["A"] = effective_policy(_manifest("A", []), _policy("2", allowed=["reporting"], forbidden=["reporting"]), registered_source="observed")
    ops = [{"operation_id": "opB", "kind": "report", "output_asset": "B", "operation_purpose": "reporting", "inputs": ["A"]}]
    out = replay_policy_change(g, roots, after, ops, observation_status={"opB": "observed_complete"})
    assert out["opB"]["before"] == "COMPATIBLE" and out["opB"]["after"] == "INCOMPATIBLE"
    assert out["opB"]["newly_incompatible"] is True


# ---------------------------------------------------------------- evidence and replay (E)
def _evidence_fixture():
    g, roots = _branch_graph()
    op = {"operation_id": "opX", "kind": "report", "output_asset": "E", "operation_purpose": "marketing", "inputs": ["B", "C"],
          "fields_used": []}
    res = detect_propagated(g, roots, op, observation_status="observed_complete", columns=["a"])
    man = _manifest("A", []); pol = _policy("1", allowed=["reporting"])
    ev = build_propagated_evidence(res, manifest=man, policy=pol, operation=op, graph=g, columns=["a"],
                                   registered_columns=["a"], dataset_hash="h", roots=roots,
                                   observation_status="observed_complete", observations=[])
    return ev, g, op, pol, man


def test_propagated_evidence_replays_identically():
    ev, *_ = _evidence_fixture()
    rep = replay_evidence(ev)
    assert rep["integrity_ok"] and rep["match"] and rep["diffs"] == []


def test_tampered_result_detected():
    ev, *_ = _evidence_fixture()
    ev["result_core"]["decision"] = "PASS"
    rep = replay_evidence(ev)
    assert rep["integrity_ok"] is False


def test_validate_replay_reports_policy_lineage_operation_changes():
    ev, g, op, pol, man = _evidence_fixture()
    changed_pol = _policy("1", allowed=["reporting", "marketing"])
    vr = validate_replay(ev, current_policy=changed_pol, current_manifest=man)
    assert "policy_hash_mismatch" in vr["changed"]
    g2 = LineageGraph.from_dict(g.to_dict()); g2.g.nodes["E"]["description"] = "changed"
    assert "lineage_changed" in validate_replay(ev, current_graph=g2)["changed"]
    assert "operation_changed" in validate_replay(ev, current_operation={**op, "fields_used": ["x"]})["changed"]
    assert validate_replay(ev, current_policy=pol, current_manifest=man, current_graph=g, current_operation=op)["ok"]


def test_observation_change_detected():
    ev, *_ = _evidence_fixture()
    changed = [{"observation_id": "obs-x", "event": "COMPLETE", "status": "failed"}]
    assert "observation_changed" in validate_replay(ev, current_observations=changed)["changed"]


def test_legacy_evidence_still_replays(scenario_ops, manifest, policy, raw_csv, tmp_path):
    from dataguard.evidence.records import build_evidence, replay_evidence as rep
    from dataguard.detection.direct import check_operation, prepare_policy
    steps = base_steps(manifest["dataset_id"])
    ops = list(scenario_ops.values())
    for op in ops:
        steps += operation_steps(op, manifest["dataset_id"])
    g = build_lineage(steps)
    ctx = prepare_policy(manifest, policy)
    df = pd.read_csv(raw_csv)
    op = ops[0]
    res = check_operation(ctx, op, g, list(df.columns), list(df.columns))
    ev = build_evidence(res, ctx, op, g, list(df.columns), list(df.columns), "hash")
    assert "approach" not in ev
    r = rep(ev)
    assert r["integrity_ok"] and r["match"]


# ---------------------------------------------------------------- gate (F)
def test_gate_outcome_audit_and_gate():
    a = gate_outcome("FAIL", "audit")
    assert a["would_block"] is True and a["blocked"] is False and a["output_created"] is True
    g = gate_outcome("FAIL", "gate")
    assert g["blocked"] is True and g["output_created"] is False
    assert "not an access control" in g["boundary"]
    assert gate_outcome("PASS", "gate")["output_created"] is True


# ---------------------------------------------------------------- pipeline compatibility (B/F/E)
def test_pipeline_default_has_no_observations_and_declared_only_conservative(manifest, policy, scenario_ops, raw_csv, tmp_path):
    ops = list(scenario_ops.values())
    legacy = run_pipeline(raw_csv, manifest, policy, ops, tmp_path / "legacy", mode="full")
    assert legacy["observations"] == [] and legacy["gate"] == "audit" and legacy["evidence_mode"] == "legacy"
    assert all("would_block" in r for r in legacy["results"])
    cons = run_pipeline(raw_csv, manifest, policy, ops, tmp_path / "cons", mode="full", evidence_mode="conservative")
    for r in cons["results"]:
        assert r["decision"] != "PASS" or r["lineage_source"] == "observed"  # no recorder: nothing observed


def test_pipeline_recorder_observed_lineage_and_gate(manifest, policy, scenario_ops, raw_csv, tmp_path):
    ops = list(scenario_ops.values())
    rec = RuntimeLineageRecorder(tmp_path / "obs", run_id="run-test-gate")
    run = run_pipeline(raw_csv, manifest, policy, ops, tmp_path / "obs", mode="full", recorder=rec,
                       evidence_mode="conservative", gate="gate")
    by = {r["operation_id"]: r for r in run["results"]}
    assert by["advertising_model_training"]["blocked"] is True
    assert not (tmp_path / "obs" / "processed" / "advertising_model.json").exists()
    assert (tmp_path / "obs" / "processed" / "support_performance_report.json").exists()
    assert by["support_performance_report"]["decision"] == "PASS"
    assert run["run_id"] == "run-test-gate" and run["observations"]
    edges = run["graph"].to_dict()["edges"]
    assert any(e.get("source_kind") == "observed" for e in edges)


def test_unknown_kind_in_pipeline_takes_generic_path(manifest, policy, scenario_ops, raw_csv, tmp_path):
    odd = dict(list(scenario_ops.values())[0])
    odd.update({"operation_id": "weird_op", "kind": "weird", "output_asset": "weird_out"})
    run = run_pipeline(raw_csv, manifest, policy, [odd], tmp_path / "w", mode="full", evidence_mode="conservative")
    assert run["results"][0]["triggered_rule"] == "R9_UNKNOWN_OPERATION"
    out = json.loads((tmp_path / "w" / "processed" / "weird_out.json").read_text())
    assert out["status"] == "generic_not_computed"


def test_run_operation_work_still_rejects_unknown_kind():
    from dataguard.operations import run_operation_work
    with pytest.raises(ValueError):
        run_operation_work(pd.DataFrame({"a": [1]}), {"kind": "weird", "fields_used": ["a"]})


# ---------------------------------------------------------------- parquet and JSON parity (A)
def test_parquet_loads_with_metadata(tmp_path):
    pytest.importorskip("pyarrow")
    p = tmp_path / "t.parquet"
    pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]}).to_parquet(p)
    df, meta = load_table(p, sensitive_fields=["b"])
    assert meta["format"] == "parquet" and len(df) == 3
    assert meta["privacy"]["contains_sensitive_fields"] == ["b"]
    assert meta["sha256"] == __import__("hashlib").sha256(p.read_bytes()).hexdigest()


def test_corrupt_parquet_is_an_input_error(tmp_path):
    pytest.importorskip("pyarrow")
    p = tmp_path / "bad.parquet"
    p.write_bytes(b"PAR1 not really parquet")
    with pytest.raises(InputFormatError, match="Parquet"):
        load_table(p)


def test_same_table_same_schema_hash_across_formats(tmp_path):
    pytest.importorskip("pyarrow")
    base = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    base.to_csv(tmp_path / "t.csv", index=False)
    base.to_parquet(tmp_path / "t.parquet")
    _, m_csv = load_table(tmp_path / "t.csv")
    _, m_pq = load_table(tmp_path / "t.parquet")
    assert m_csv["schema_hash"] == m_pq["schema_hash"]  # same columns and dtypes
