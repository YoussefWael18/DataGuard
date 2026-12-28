import pytest

from dataguard.lineage.impact import attach_impact, get_affected_assets, impact_report
from dataguard.lineage.graph import LineageGraph
from dataguard.lineage.render import draw_lineage


@pytest.fixture()
def graph(make_graph, scenario_ops):
    return make_graph(list(scenario_ops.values()))


def test_node_and_edge_attributes(graph):
    node = graph.node_info("advertising_model")
    assert set(node) == {"type", "description", "timestamp", "operation_id"}
    assert node["operation_id"] == "advertising_model_training"
    assert graph.g.edges["customer_support_data", "cleaned_customer_support_data"]["operation"] == "clean_data"


def test_creation_from_pipeline_steps(graph):
    assert graph.get_lineage_path("customer_support_data", "advertising_dashboard") == [
        "customer_support_data", "cleaned_customer_support_data", "customer_features",
        "advertising_model", "advertising_dashboard"]


def test_upstream_traversal(graph):
    assert graph.get_upstream_assets("advertising_model") == [
        "customer_support_data", "cleaned_customer_support_data", "customer_features"]
    assert graph.get_upstream_assets("customer_support_data") == []
    assert graph.get_upstream_assets("nope") == []


def test_downstream_traversal(graph):
    assert graph.get_downstream_assets("customer_features") == ["advertising_model", "advertising_dashboard"]
    assert graph.get_downstream_assets("advertising_dashboard") == []
    assert "segment_export" in graph.get_downstream_assets("customer_support_data")
    assert graph.direct_downstream("advertising_model") == ["advertising_dashboard"]


def test_lineage_path_missing(graph):
    assert graph.get_lineage_path("advertising_model", "customer_support_data") is None
    assert graph.get_lineage_path("customer_features", "segment_export") is None
    assert graph.get_lineage_path("x", "y") is None


def test_graph_rejects_unknown_nodes_and_cycles(graph):
    with pytest.raises(KeyError):
        graph.add_edge("ghost", "advertising_model", "op")
    with pytest.raises(ValueError):
        graph.add_edge("advertising_dashboard", "customer_support_data", "op")


def test_affected_assets_exclude_other_operations(graph):
    affected = graph.get_affected_assets("advertising_model_training")
    assert affected == ["customer_features", "advertising_model", "advertising_dashboard"]
    assert "support_performance_report" not in affected
    assert graph.get_affected_assets("unknown_op") == []


def test_roundtrip_and_persistence(graph, tmp_path):
    clone = LineageGraph.from_dict(graph.to_dict())
    assert clone.to_dict() == graph.to_dict()
    no_ts = graph.to_dict(include_timestamps=False)
    assert all("timestamp" not in n for n in no_ts["nodes"])
    path = graph.save(tmp_path / "g.json")
    assert LineageGraph.load(path).to_dict() == graph.to_dict()


def test_multi_hop_chain_is_traversed(make_graph):
    op = {"operation_id": "o", "output_asset": "m", "kind": "model", "downstream_chain": ["d1", "d2", "d3"]}
    g = make_graph([op])
    assert g.get_affected_assets("o") == ["m_features", "m", "d1", "d2", "d3"]


def test_get_affected_assets_function(graph):
    finding = {"operation_id": "advertising_model_training", "classification": "INCOMPATIBLE", "output_asset": "advertising_model"}
    assert get_affected_assets(graph, finding) == ["customer_features", "advertising_model", "advertising_dashboard"]
    assert get_affected_assets(graph, dict(finding, classification="COMPATIBLE")) == []
    # no lineage recorded: fall back to the declared output asset
    assert get_affected_assets(None, finding) == ["advertising_model"]


def test_impact_report_content(graph):
    finding = {"operation_id": "advertising_model_training", "classification": "INCOMPATIBLE", "dataset_id": "customer_support_data",
               "output_asset": "advertising_model", "fields_used": ["age", "email"], "reason": "because"}
    attach_impact(graph, finding)
    imp = finding["impact"]
    assert imp["original_dataset"] == "customer_support_data"
    assert imp["intermediate_assets"] == ["customer_features"]
    assert imp["direct_output"] == "advertising_model"
    assert imp["additional_downstream"] == ["advertising_dashboard"]
    assert imp["full_lineage_paths"] == [["customer_support_data", "cleaned_customer_support_data", "customer_features",
                                          "advertising_model", "advertising_dashboard"]]
    assert imp["lineage_traced"] is True
    untraced = impact_report(None, dict(finding, affected_assets=["advertising_model"]))
    assert untraced["lineage_traced"] is False and untraced["full_lineage_paths"] == []


def test_draw_lineage_writes_png(graph, tmp_path):
    out = draw_lineage(graph, tmp_path / "g.png", {"advertising_model_training": "FAIL"})
    assert out.exists() and out.stat().st_size > 1000
