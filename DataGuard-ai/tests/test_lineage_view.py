"""The Lineage Explorer view is built only from recorded lineage. These tests use hand-made graphs."""
from src.lineage_view import build_view, neighbourhood, summary

LIN = {"nodes": [{"id": "raw", "type": "raw_dataset", "source_kind": "observed", "status": "ok"},
                 {"id": "clean", "type": "asset", "source_kind": "observed", "status": "ok"},
                 {"id": "report", "type": "asset", "source_kind": "declared", "status": "ok"}],
       "edges": [{"source": "raw", "target": "clean", "operation": "clean_data", "source_kind": "observed", "status": "ok"},
                 {"source": "clean", "target": "report", "operation": "make_report", "source_kind": "declared", "status": "ok"}]}


def test_layers_follow_data_flow():
    v = build_view(LIN)
    layer = {n["id"]: n["layer"] for n in v["nodes"]}
    assert layer == {"raw": 0, "clean": 1, "report": 2}
    assert not v["has_cycle"]


def test_roles_source_intermediate_output():
    roles = {n["id"]: n["role"] for n in build_view(LIN)["nodes"]}
    assert roles == {"raw": "source", "clean": "intermediate", "report": "output"}


def test_edges_take_the_decision_of_their_operation():
    v = build_view(LIN, decisions={"make_report": "FAIL"})
    by_op = {e["operation"]: e["decision"] for e in v["edges"]}
    assert by_op == {"clean_data": None, "make_report": "FAIL"}


def test_neighbourhood_is_the_real_path():
    nb = neighbourhood(build_view(LIN), "clean")
    assert nb["upstream"] == ["raw"] and nb["downstream"] == ["report"]
    assert sorted(nb["edges"]) == [["clean", "report"], ["raw", "clean"]]


def test_unknown_node_gives_empty_neighbourhood():
    nb = neighbourhood(build_view(LIN), "nope")
    assert nb == {"upstream": [], "downstream": [], "nodes": [], "edges": []}


def test_edge_endpoint_without_node_record_is_shown_not_dropped():
    lin = {"nodes": [{"id": "a"}], "edges": [{"source": "a", "target": "ghost", "operation": "op"}]}
    v = build_view(lin)
    types = {n["id"]: n["type"] for n in v["nodes"]}
    assert types["ghost"] == "unrecorded"


def test_cycle_is_reported_not_hidden():
    lin = {"nodes": [{"id": "a"}, {"id": "b"}],
           "edges": [{"source": "a", "target": "b", "operation": "x"}, {"source": "b", "target": "a", "operation": "y"}]}
    v = build_view(lin)
    assert v["has_cycle"] is True
    assert len(v["nodes"]) == 2


def test_empty_lineage():
    v = build_view({"nodes": [], "edges": []})
    assert v["nodes"] == [] and v["edges"] == [] and v["layers"] == 0
    assert summary(v)["nodes"] == 0


def test_summary_counts_observed_and_declared():
    s = summary(build_view(LIN))
    assert s["observed_edges"] == 1 and s["declared_edges"] == 1
    assert s["roles"] == {"source": 1, "intermediate": 1, "output": 1}
