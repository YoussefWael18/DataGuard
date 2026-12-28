"""GUI server: request guards, the run lifecycle and the policy lab. No browser and no models needed."""
import json
import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from dataguard.gui.server import STATIC, create_app
from dataguard.workspace.policy_lab import PolicyEditError, edit_policy, what_if

ROOT = Path(__file__).resolve().parents[1]
HDR = {"X-DataGuard": "1"}


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    out = tmp_path_factory.mktemp("gui")
    client = TestClient(create_app(ROOT, outputs=out), base_url="http://localhost")
    r = client.post("/api/runs", data={"bundle": "support_ai_demo", "run_id": "one", "gate": "gate", "ai": "off"}, headers=HDR)
    assert r.status_code == 200, r.text
    return client, out


def test_changes_need_the_header(ws):
    client, out = ws
    assert client.post("/api/runs", data={"bundle": "support_ai_demo"}).status_code == 403
    assert client.delete("/api/runs/one").status_code == 403
    assert (out / "runs" / "one").exists()


def test_unknown_host_is_refused(ws):
    assert ws[0].get("/api/state", headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize("path", ["/api/runs/nope", "/api/runs/..%2f..%2fetc", "/static/..%2fserver.py", "/api/runs/one/download/secrets"])
def test_bad_paths_do_not_resolve(ws, path):
    assert ws[0].get(path).status_code in (400, 404)


def test_run_payload_has_every_stage_and_replays(ws):
    run = ws[0].get("/api/runs/one").json()
    assert [s["id"] for s in run["trace"]["stages"]] == [
        "ingest", "register", "clean", "features", "execute", "lineage", "propagate", "decide", "ai_review", "gate", "evidence"]
    assert run["replays"] and all(r["match"] and r["integrity_ok"] for r in run["replays"].values())
    ids = {n["id"] for n in run["lineage"]["nodes"]}
    assert all({e["source"], e["target"]} <= ids for e in run["lineage"]["edges"])


def test_gate_withholds_the_failed_output(ws):
    client, out = ws
    gates = {e["operation_id"]: e["detail"] for e in client.get("/api/runs/one").json()["trace"]["events"] if e["stage"] == "gate"}
    blocked = [op for op, d in gates.items() if d["blocked"]]
    assert blocked == ["ad_model"]


def test_run_id_is_checked_and_not_overwritten(ws):
    client, _ = ws
    form = {"bundle": "support_ai_demo", "ai": "off"}
    assert client.post("/api/runs", data={**form, "run_id": "../x"}, headers=HDR).status_code == 400
    assert client.post("/api/runs", data={**form, "run_id": "one"}, headers=HDR).status_code == 409


def test_operations_file_must_be_a_list(ws):
    r = ws[0].post("/api/preflight", data={"bundle": "support_ai_demo"}, headers=HDR, files={"operations": ("o.yaml", b"operations: 3")})
    assert r.status_code == 400 and "operations" in r.json()["error"]


def test_review_is_stored_with_the_run(ws):
    client, _ = ws
    body = {"operation_id": "ad_model", "status": "confirmed", "note": "checked"}
    assert client.post("/api/runs/one/review", json=body, headers=HDR).status_code == 200
    assert client.get("/api/runs/one").json()["review"]["ad_model"] == {"status": "confirmed", "note": "checked"}
    assert client.post("/api/runs/one/review", json={**body, "status": "fine"}, headers=HDR).status_code == 400
    assert client.post("/api/runs/one/review", json={**body, "operation_id": "zzz"}, headers=HDR).status_code == 404


def test_delete_removes_only_that_run(ws):
    client, out = ws
    client.post("/api/runs", data={"bundle": "support_ai_demo", "run_id": "two", "ai": "off"}, headers=HDR)
    assert client.delete("/api/runs/two", headers=HDR).status_code == 200
    assert not (out / "runs" / "two").exists() and (out / "runs" / "one").exists()


def test_what_if_changes_nothing_on_disk(ws):
    client, out = ws
    files = {p: p.read_bytes() for p in (out / "runs" / "one").rglob("*") if p.is_file()}
    r = client.post("/api/runs/one/whatif", json={"action": "forbid", "value": "support analytics"}, headers=HDR)
    assert r.status_code == 200, r.text
    assert files == {p: p.read_bytes() for p in (out / "runs" / "one").rglob("*") if p.is_file()}


def test_what_if_can_tighten_and_can_accept_a_wording(ws):
    run = ws[1] / "runs" / "one"
    def after(res): return {o["operation_id"]: (o["before"], o["after"]) for o in res["operations"]}
    assert after(what_if(run, "forbid", "support analytics"))["campaign_audience"] == ("PASS", "FAIL")
    phrase = "summarise how happy customers are after contacting us"
    assert after(what_if(run, "alias", phrase, "customer-satisfaction reporting"))["happiness_summary"] == ("WARN", "PASS")


def test_policy_edit_rejects_unknown_actions():
    with pytest.raises(PolicyEditError):
        edit_policy({"allowed_uses": [], "forbidden_uses": []}, {}, "explode", "x")


def test_page_loads_nothing_from_other_sites():
    for p in STATIC.glob("*"):
        if p.suffix in (".js", ".css", ".html"):
            urls = [u for u in re.findall(r"https?://[^\s\"')]+", p.read_text("utf-8")) if "www.w3.org" not in u]
            assert not urls, (p.name, urls)


def test_only_the_model_registry_may_download():
    users = [p.relative_to(ROOT).as_posix() for p in (ROOT / "dataguard").rglob("*.py") if re.search(r"^\s*(from|import) huggingface_hub", p.read_text("utf-8"), re.M)]
    assert users == ["dataguard/ai/registry.py"]
