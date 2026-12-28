"""Local web server for the GUI. JSON API plus three static files; no build step, nothing loaded from other sites.

Meant for one person on their own machine. It has no login, so it binds to 127.0.0.1 by default, refuses
unknown Host headers, and refuses state-changing calls that do not carry the X-DataGuard header (a web page
from another site cannot add it).
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import yaml
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..ai import registry
from ..ai.errors import AdvisorUnavailable
from ..ai.fusion import AI_MODES
from ..core.utils import read_json
from ..enforcement.gate import MODES as GATE_MODES
from ..evidence.records import replay_evidence
from ..ingestion.input_loader import DEFAULT_MAX_BYTES, SUPPORTED_FORMATS, InputFormatError
from ..lineage import new_run_id
from ..policy.manifest import load_bundle
from ..workspace.bundles import default_input, list_bundles
from ..workspace.policy_lab import PolicyEditError, what_if
from ..workspace.runs import (_RUN_ID, delete_run, execute_run, list_runs, load_run, preflight, preflight_blocked,
                              prepare_input, run_markdown, save_review)

STATIC = Path(__file__).with_name("static")
REVIEW_STATUSES = ("pending", "confirmed", "false_positive", "needs_more_info")
HEADERS = {"Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                      "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Workspace:
    """Everything the routes need: folders, and one lazily loaded AI reviewer."""

    def __init__(self, root: Path, outputs: Path | None = None, reviewer=None):
        self.root, self.outputs = Path(root), Path(outputs or Path(root) / "outputs")
        self._reviewer, self._lock = reviewer, threading.Lock()

    def reviewer(self):
        with self._lock:
            if self._reviewer is None:
                from ..ai.reviewer import default_reviewer
                self._reviewer = default_reviewer()
            return self._reviewer

    def bundle(self, name: str) -> dict:
        if name not in list_bundles(self.root):
            raise ApiError(f"unknown bundle '{name}'", 404)
        return load_bundle(self.root / "config" / "bundles" / name)

    def run_dir(self, run_id: str) -> Path:
        if not _RUN_ID.match(run_id or ""):
            raise ApiError("invalid run ID")
        d = self.outputs / "runs" / run_id
        if not (d / "run.json").exists():
            raise ApiError(f"no run named {run_id}", 404)
        return d


def _guard(handler):
    """Uniform JSON errors and the anti-CSRF header check."""
    async def wrapped(request: Request) -> Response:
        if request.method not in ("GET", "HEAD") and request.headers.get("x-dataguard") != "1":
            return JSONResponse({"error": "missing X-DataGuard header"}, 403, headers=HEADERS)
        try:
            out = await handler(request, request.app.state.ws)
        except ApiError as exc:
            return JSONResponse({"error": str(exc)}, exc.status, headers=HEADERS)
        except (InputFormatError, PolicyEditError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, 400, headers=HEADERS)
        except FileNotFoundError as exc:
            return JSONResponse({"error": str(exc) if "no run named" in str(exc) else "not found"}, 404, headers=HEADERS)
        except FileExistsError as exc:
            return JSONResponse({"error": str(exc)}, 409, headers=HEADERS)
        except RuntimeError as exc:
            return JSONResponse({"error": f"Run failed: {exc}"}, 422, headers=HEADERS)
        if isinstance(out, Response):
            return out
        return JSONResponse(json.loads(json.dumps(out, default=str)), headers=HEADERS)
    return wrapped


# ------------------------------------------------------------------ reading
async def index(request: Request) -> Response:
    return FileResponse(STATIC / "index.html", headers=HEADERS)


@_guard
async def state(request, ws: Workspace):
    bundles = []
    for name in list_bundles(ws.root):
        b = ws.bundle(name)
        bundles.append({"name": name, "manifest": b["manifest"], "policy": b["policy"], "operations": b["operations"],
                        "input": default_input(ws.root, name).name})
    models = await run_in_threadpool(registry.status)
    return {"bundles": bundles, "runs": list_runs(ws.outputs), "models": models,
            "limits": {"max_bytes": DEFAULT_MAX_BYTES, "formats": list(SUPPORTED_FORMATS)}}


@_guard
async def get_run(request, ws: Workspace):
    run_dir = ws.run_dir(request.path_params["run_id"])

    def load():
        run = load_run(run_dir)
        replays = {}
        for op_id, ev in run["evidence"].items():
            rep = replay_evidence(ev)
            replays[op_id] = {"evidence_id": ev["evidence_id"], "sha256": ev["evidence_sha256"],
                              "integrity_ok": rep["integrity_ok"], "match": rep["match"], "diffs": rep["diffs"]}
        opt = {n: (read_json(run_dir / p) if (run_dir / p).exists() else None)
               for n, p in (("trace", "trace.json"), ("lineage", "graphs/lineage.json"), ("operations", "config/operations.json"),
                            ("manifest", "config/manifest.json"), ("policy", "config/policy.json"))}
        return {"summary": run["summary"], "results": run["results"], "review": run["review"], "replays": replays,
                "observations": len(run["observations"]), "warnings": run["observation_warnings"], **opt}
    return await run_in_threadpool(load)


@_guard
async def evaluation(request, ws: Workspace):
    def pick(*paths):
        return next((read_json(p) for p in paths if p.exists()), None)
    heldout = pick(ws.outputs / "journal_evaluation" / "metrics.json",
                   ws.root / "results" / "journal_evaluation_gen1.1" / "metrics.json")
    ai = pick(ws.outputs / "ai_evaluation" / "metrics.json", ws.root / "results" / "ai_evaluation" / "metrics.json")
    return {"heldout": heldout and {"manifest_sha256": heldout["manifest_sha256"], "disclaimer": heldout["disclaimer"],
                                    "final": heldout["metrics"]["final_heldout"]}, "ai": ai}


@_guard
async def download(request, ws: Workspace):
    run_dir, kind = ws.run_dir(request.path_params["run_id"]), request.path_params["kind"]
    run = load_run(run_dir)
    if kind == "evidence":
        body, ext, media = json.dumps(run["evidence"], indent=2, sort_keys=True), "json", "application/json"
    elif kind == "observations":
        body = "\n".join(json.dumps(o, sort_keys=True) for o in run["observations"]) + "\n"
        ext, media = "jsonl", "application/x-ndjson"
    elif kind == "review":
        body, ext, media = run_markdown(run), "md", "text/markdown"
    else:
        raise ApiError("unknown download", 404)
    name = f"{run_dir.name}_{kind}.{ext}"
    return Response(body, media_type=media, headers={**HEADERS, "Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ running
async def _prepare(request: Request, ws: Workspace):
    if int(request.headers.get("content-length") or 0) > DEFAULT_MAX_BYTES + 1_000_000:
        raise ApiError(f"The file is larger than {DEFAULT_MAX_BYTES // (1024 * 1024)} MB.", 413)
    form = await request.form(max_files=2, max_fields=20)
    bundle = ws.bundle(str(form.get("bundle") or ""))
    up, ops_up = form.get("file"), form.get("operations")
    if getattr(up, "filename", None):
        data, name = await up.read(DEFAULT_MAX_BYTES + 1), Path(up.filename).name
    else:
        src = default_input(ws.root, bundle["name"])
        if not src.exists():
            raise ApiError("sample data not found; run: python app.py generate")
        data, name = src.read_bytes(), src.name
    operations = bundle["operations"]
    if getattr(ops_up, "filename", None):
        try:
            loaded = yaml.safe_load(await ops_up.read(1_000_000)) or {}
            operations = loaded["operations"]
            if not isinstance(operations, list) or not all(isinstance(o, dict) for o in operations):
                raise TypeError
        except (yaml.YAMLError, KeyError, TypeError) as exc:
            raise ApiError("The operations file must be YAML with a top-level list named 'operations'.") from exc
    prep = await run_in_threadpool(prepare_input, data, name, sensitive_fields=bundle["manifest"]["sensitive_fields"])
    checks = preflight(prep, bundle["manifest"], bundle["policy"], operations)
    return form, bundle, prep, operations, checks


@_guard
async def check(request, ws: Workspace):
    _, _, prep, operations, checks = await _prepare(request, ws)
    return {"input": prep["meta"], "operations": operations, "checks": checks, "blocked": preflight_blocked(checks)}


@_guard
async def start_run(request, ws: Workspace):
    form, bundle, prep, operations, checks = await _prepare(request, ws)
    if preflight_blocked(checks):
        raise ApiError("Preflight failed: " + "; ".join(c["detail"] for c in checks if c["status"] == "FAIL"), 422)
    run_id = str(form.get("run_id") or "").strip() or new_run_id()
    if not _RUN_ID.match(run_id):
        raise ApiError("A run ID may use letters, digits, dot, dash and underscore.")
    gate, ai = str(form.get("gate") or "audit"), str(form.get("ai") or "off")
    if gate not in GATE_MODES or ai not in ("off", *AI_MODES):
        raise ApiError("unknown gate or AI mode")

    def go():
        reviewer, note = None, None
        if ai != "off":
            try:
                reviewer = ws.reviewer()
            except AdvisorUnavailable as exc:
                note = f"AI review not used: {exc}"
        summary = execute_run(prep, bundle["manifest"], bundle["policy"], operations, outputs_root=ws.outputs,
                              run_id=run_id, gate=gate, retain_data=form.get("keep_rows") == "on", reviewer=reviewer,
                              ai_mode=ai if ai in AI_MODES else "advisory")
        return {"run_id": run_id, "decisions": summary["decisions"], "note": note}
    return await run_in_threadpool(go)


# ------------------------------------------------------------------ changing
@_guard
async def remove_run(request, ws: Workspace):
    run_dir = ws.run_dir(request.path_params["run_id"])
    delete_run(ws.outputs, run_dir.name)
    return {"deleted": run_dir.name}


@_guard
async def review(request, ws: Workspace):
    run_dir = ws.run_dir(request.path_params["run_id"])
    body = await request.json()
    run = load_run(run_dir)
    if body.get("operation_id") not in {r["operation_id"] for r in run["results"]}:
        raise ApiError("unknown operation", 404)
    if body.get("status") not in REVIEW_STATUSES:
        raise ApiError(f"status must be one of {', '.join(REVIEW_STATUSES)}")
    run["review"][body["operation_id"]] = {"status": body["status"], "note": str(body.get("note") or "")[:4000]}
    save_review(run_dir, run["review"])
    return run["review"]


@_guard
async def whatif(request, ws: Workspace):
    run_dir = ws.run_dir(request.path_params["run_id"])
    body = await request.json()
    return await run_in_threadpool(what_if, run_dir, body.get("action"), body.get("value"), body.get("use"))


def create_app(root, outputs=None, reviewer=None, hosts=("localhost", "127.0.0.1")) -> Starlette:
    app = Starlette(routes=[
        Route("/", index), Route("/api/state", state), Route("/api/evaluation", evaluation),
        Route("/api/preflight", check, methods=["POST"]), Route("/api/runs", start_run, methods=["POST"]),
        Route("/api/runs/{run_id}", get_run, methods=["GET"]), Route("/api/runs/{run_id}", remove_run, methods=["DELETE"]),
        Route("/api/runs/{run_id}/review", review, methods=["POST"]),
        Route("/api/runs/{run_id}/whatif", whatif, methods=["POST"]),
        Route("/api/runs/{run_id}/download/{kind}", download),
        Mount("/static", StaticFiles(directory=STATIC))],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=list(hosts))])
    app.state.ws = Workspace(root, outputs, reviewer)
    return app


def serve(root, host: str = "127.0.0.1", port: int = 8600) -> None:
    import uvicorn
    print(f"DataGuard GUI: http://{host}:{port}  (Ctrl+C to stop)")
    if host not in ("127.0.0.1", "localhost"):
        print("Warning: this interface has no login. Anyone who can reach this address can read and delete runs.")
    uvicorn.run(create_app(root, hosts=("localhost", "127.0.0.1", host)), host=host, port=port, log_level="warning")
