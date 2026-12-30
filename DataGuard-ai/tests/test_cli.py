"""Stage 4/7: the CLI `run` command goes through the shared dataset interface.

The repository's own outputs/ folder is never touched: ROOT is redirected to a temporary folder,
while the shipped bundles and their operations are used unchanged.
"""
import argparse
import importlib
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def app(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT))
    module = importlib.import_module("app")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    return module


def _run_args(**overrides):
    base = dict(input=None, run_id=None, gate="audit", bundle="customer_support", keep_rows=False, advisor=False,
                schema=None)
    base.update(overrides)
    return argparse.Namespace(**base)


def _sample_json(tmp_path, rows=120):
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(rows)
    path = tmp_path / "sample.json"
    path.write_text(json.dumps(json.loads(df.to_json(orient="records"))), encoding="utf-8")
    return path


def test_cli_run_accepts_json_input(app, tmp_path, capsys):
    src = _sample_json(tmp_path)
    app.cmd_run(_run_args(input=str(src), run_id="run-cli-json-0001"))
    out = capsys.readouterr().out
    assert "run-cli-json-0001" in out and "no row values stored" in out
    run_json = json.loads((tmp_path / "outputs" / "runs" / "run-cli-json-0001" / "run.json").read_text())
    assert run_json["input"]["format"] == "json"
    assert run_json["input"]["raw_rows_stored"] is False


def test_cli_run_with_schema_file(app, tmp_path, capsys):
    src = tmp_path / "codes.csv"
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(80)
    df["customer_id"] = df["customer_id"].str.replace("C", "00", n=1)  # leading zeros in the identifier
    df.to_csv(src, index=False)
    schema = tmp_path / "schema.yaml"
    schema.write_text("columns:\n  customer_id: str\n  age: int\nrequired: [customer_id, age]\n", encoding="utf-8")
    app.cmd_run(_run_args(input=str(src), run_id="run-cli-schema-0001", schema=str(schema)))
    run_json = json.loads((tmp_path / "outputs" / "runs" / "run-cli-schema-0001" / "run.json").read_text())
    assert run_json["input"]["schema"]["declared"] == {"customer_id": "str", "age": "int"}
    assert run_json["input"]["schema"]["required"] == ["customer_id", "age"]
    assert "run-cli-schema-0001" in capsys.readouterr().out


def test_cli_refuses_input_that_breaks_the_schema_and_writes_nothing(app, tmp_path, capsys):
    src = tmp_path / "bad.csv"
    df = pd.read_csv(ROOT / "data" / "raw" / "customer_support_data.csv").head(20)
    df["age"] = df["age"].astype(object)
    df.loc[3, "age"] = "not-a-number"
    df.to_csv(src, index=False)
    schema = tmp_path / "schema.yaml"
    schema.write_text("columns:\n  age: int\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        app.cmd_run(_run_args(input=str(src), run_id="run-cli-bad-0001", schema=str(schema)))
    assert exc.value.code == 2
    out = capsys.readouterr().out
    assert "Not run:" in out and "not-a-number" not in out
    assert not (tmp_path / "outputs" / "runs" / "run-cli-bad-0001").exists()


def test_cli_refuses_missing_required_column(app, tmp_path, capsys):
    src = _sample_json(tmp_path)
    schema = tmp_path / "schema.yaml"
    schema.write_text("columns:\n  nonexistent_field: str\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        app.cmd_run(_run_args(input=str(src), run_id="run-cli-missing-0001", schema=str(schema)))
    assert "Missing required columns" in capsys.readouterr().out
    assert not (tmp_path / "outputs" / "runs" / "run-cli-missing-0001").exists()


def test_cli_refuses_unreadable_schema_file(app, tmp_path, capsys):
    src = _sample_json(tmp_path)
    with pytest.raises(SystemExit):
        app.cmd_run(_run_args(input=str(src), run_id="run-cli-noschema-0001", schema=str(tmp_path / "absent.yaml")))
    assert "could not read the schema file" in capsys.readouterr().out


def test_cli_refuses_unsupported_format(app, tmp_path, capsys):
    src = tmp_path / "notes.xlsx"
    src.write_bytes(b"PK\x03\x04 not a workbook")
    with pytest.raises(SystemExit):
        app.cmd_run(_run_args(input=str(src), run_id="run-cli-xlsx-0001"))
    assert "Unsupported format" in capsys.readouterr().out
