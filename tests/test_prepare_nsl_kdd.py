"""Tests for scripts/prepare_nsl_kdd.py on a small stand-in in the NSL-KDD layout (not the real files)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "prepare_nsl_kdd.py"
sys.path.insert(0, str(ROOT))

from backend.dataset import load_labelled_dataset  # noqa: E402
from scripts.prepare_nsl_kdd import KDD_COLUMNS  # noqa: E402


def make_file(path: Path, rows: int, header: bool, seed: int = 1) -> None:
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(0, index=range(rows), columns=KDD_COLUMNS)
    attack = rng.random(rows) < 0.5
    frame["protocol_type"], frame["flag"] = "tcp", "SF"
    frame["service"] = rng.choice(["http", "ftp_data", "smtp", "domain_u", "private", "ecr_i", "ssh"], rows)
    frame["src_bytes"] = rng.integers(0, 5000, rows)
    frame["dst_bytes"] = np.where(attack, 0, rng.integers(0, 9000, rows))
    frame["count"] = np.where(attack, rng.integers(100, 511, rows), rng.integers(1, 30, rows))
    frame["serror_rate"] = np.where(attack, 1.0, 0.0)
    frame["label"] = np.where(attack, "neptune", "normal")
    frame["difficulty"] = 10
    frame.to_csv(path, header=header, index=False)


def run(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, check=False)


def test_converts_files_with_and_without_header(tmp_path):
    make_file(tmp_path / "KDDTrain+.txt", 3000, header=False)
    make_file(tmp_path / "KDDTest+.txt", 1500, header=True, seed=2)
    out = tmp_path / "prepared.csv"
    done = run(tmp_path / "KDDTrain+.txt", tmp_path / "KDDTest+.txt", "--out", out, "--rows", 1000)
    assert done.returncode == 0, done.stderr
    frame = pd.read_csv(out)
    assert list(frame.columns) == ["port", "connections", "bytes_sent", "bytes_received", "failed_connections", "label"]
    assert len(frame) == 1000 and frame["label"].sum() == 50  # exactly 5 % attacks
    assert set(frame["port"]) <= {80, 20, 25, 53, 22}  # private and ecr_i were dropped
    assert (frame["failed_connections"] <= frame["connections"]).all()


def test_output_is_accepted_by_the_project_loader(tmp_path):
    make_file(tmp_path / "train.txt", 3000, header=False)
    out = tmp_path / "prepared.csv"
    assert run(tmp_path / "train.txt", "--out", out, "--rows", 800).returncode == 0
    clean, labels, report = load_labelled_dataset(out, min_rows=10)
    assert len(clean) == 800 and report.label_column == "label"
    assert int((labels == 1).sum()) == 40


def test_placeholder_option_keeps_unmapped_rows_and_warns(tmp_path):
    make_file(tmp_path / "train.txt", 3000, header=False)
    out = tmp_path / "prepared.csv"
    done = run(tmp_path / "train.txt", "--out", out, "--rows", 800, "--unmapped", "placeholder")
    assert done.returncode == 0 and "placeholder" in done.stdout
    assert (pd.read_csv(out)["port"] >= 60000).any()


def test_bad_input_gives_a_clear_message(tmp_path):
    (tmp_path / "bad.txt").write_text("1,2,3\n4,5,6\n", encoding="utf-8")
    done = run(tmp_path / "bad.txt", "--out", tmp_path / "x.csv")
    assert done.returncode != 0 and "columns" in (done.stderr + done.stdout)
    assert run(tmp_path / "missing.txt").returncode != 0
