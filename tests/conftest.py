"""Shared fixtures.

Tests never read the real ``data/`` folder or write the real ``models/`` folder:
every test gets its own small synthetic dataset and model path in a temp folder.
"""

from __future__ import annotations

import os

# Tests talk to their own API stubs; never start the real API inside the dashboard.
os.environ.setdefault("CYBERGUARD_EMBED_API", "0")

import numpy as np
import pandas as pd
import pytest

from backend.config import FEATURE_COLUMNS, Settings


@pytest.fixture(scope="session")
def training_frame() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    rows = 120
    return pd.DataFrame(
        {
            "port": rng.choice([80, 443, 53, 22], size=rows),
            "connections": rng.integers(5, 40, size=rows),
            "bytes_sent": rng.integers(1_000, 60_000, size=rows),
            "bytes_received": rng.integers(2_000, 90_000, size=rows),
            "failed_connections": rng.integers(0, 4, size=rows),
        }
    )[list(FEATURE_COLUMNS)]


@pytest.fixture(scope="session")
def dataset_file(tmp_path_factory, training_frame):
    path = tmp_path_factory.mktemp("data") / "network_traffic.csv"
    training_frame.to_csv(path, index=False)
    return path


@pytest.fixture
def settings(dataset_file, tmp_path) -> Settings:
    return Settings(
        dataset_path=dataset_file,
        model_path=tmp_path / "model.joblib",
        log_level="WARNING",
        max_batch_size=50,
    )


@pytest.fixture
def typical_record() -> dict:
    return {"port": 443, "connections": 20, "bytes_sent": 30_000, "bytes_received": 45_000, "failed_connections": 1}


@pytest.fixture
def extreme_record() -> dict:
    return {"port": 4444, "connections": 5_000, "bytes_sent": 10, "bytes_received": 5, "failed_connections": 900}


def make_labelled_data(normal: int = 300, anomalous: int = 60, seed: int = 11):
    """Synthetic traffic with clearly different anomalies and a label column (0 / 1)."""
    rng = np.random.default_rng(seed)
    ordinary = pd.DataFrame(
        {
            "port": rng.choice([80, 443, 53], size=normal),
            "connections": rng.integers(5, 40, size=normal),
            "bytes_sent": rng.integers(500, 9_000, size=normal),
            "bytes_received": rng.integers(800, 12_000, size=normal),
            "failed_connections": rng.integers(0, 3, size=normal),
        }
    )
    odd = pd.DataFrame(
        {
            "port": rng.choice([22, 23, 3389], size=anomalous),
            "connections": rng.integers(150, 400, size=anomalous),
            "bytes_sent": rng.integers(10, 300, size=anomalous),
            "bytes_received": rng.integers(10, 300, size=anomalous),
            "failed_connections": rng.integers(60, 200, size=anomalous),
        }
    )
    frame = pd.concat([ordinary, odd], ignore_index=True)[list(FEATURE_COLUMNS)].astype("int64")
    labels = pd.Series([0] * normal + [1] * anomalous, dtype="Int8")
    order = rng.permutation(len(frame))
    return frame.iloc[order].reset_index(drop=True), labels.iloc[order].reset_index(drop=True)


@pytest.fixture(scope="session")
def labelled_data():
    return make_labelled_data()


@pytest.fixture(scope="session")
def make_labelled():
    """Factory: ``make_labelled(normal=..., anomalous=...)`` returns ``(frame, labels)``."""
    return make_labelled_data
