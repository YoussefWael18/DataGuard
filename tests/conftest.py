from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def manifest_path():
    return ROOT / "config" / "bundles" / "customer_support" / "manifest.yaml"


@pytest.fixture(scope="session")
def policy_path():
    return ROOT / "config" / "bundles" / "customer_support" / "policy.yaml"


@pytest.fixture(scope="session")
def scenarios_path():
    return ROOT / "config" / "bundles" / "customer_support" / "operations.yaml"


@pytest.fixture()
def manifest(manifest_path):
    from dataguard.policy.manifest import load_manifest
    return load_manifest(manifest_path)


@pytest.fixture()
def policy(policy_path):
    from dataguard.policy.policy import load_policy
    return load_policy(policy_path)


@pytest.fixture()
def scenario_ops(scenarios_path):
    from dataguard.policy.manifest import load_yaml
    return {o["operation_id"]: o for o in load_yaml(scenarios_path)["operations"]}


@pytest.fixture()
def make_graph():
    """Build a lineage graph for the given operations using the real pipeline step builders."""
    from dataguard.pipeline import base_steps, build_lineage, operation_steps

    def _make(ops, dataset_id="customer_support_data"):
        steps = base_steps(dataset_id)
        for op in ops:
            steps += operation_steps(op, dataset_id)
        return build_lineage(steps)
    return _make


@pytest.fixture(scope="session")
def raw_csv(tmp_path_factory):
    from dataguard.ingestion.data_generator import generate_customer_support_data, save_raw
    path = tmp_path_factory.mktemp("raw") / "customer_support_data.csv"
    save_raw(generate_customer_support_data(300, seed=42), path)
    return path
