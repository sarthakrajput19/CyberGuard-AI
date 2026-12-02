"""Central configuration for CyberGuard AI.

Every setting has a safe default and can be overridden with an environment
variable, so the same code runs on a laptop, in tests and in a demo.

The feature list lives here and only here. The API schema, the model, the
dataset validator and the dashboard all import it, which guarantees that the
feature names and their order are identical everywhere.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

#: Model input features. The order is part of the contract.
FEATURE_COLUMNS: tuple[str, ...] = (
    "port",
    "connections",
    "bytes_sent",
    "bytes_received",
    "failed_connections",
)

#: Inclusive limits used by both the API schema and the CSV validator.
PORT_MIN, PORT_MAX = 1, 65_535
COUNT_MAX = 1_000_000_000  # sanity ceiling for connection counters
BYTES_MAX = 1_000_000_000_000_000  # 1e15 bytes, sanity ceiling

FEATURE_LIMITS: dict[str, tuple[int, int]] = {
    "port": (PORT_MIN, PORT_MAX),
    "connections": (0, COUNT_MAX),
    "bytes_sent": (0, BYTES_MAX),
    "bytes_received": (0, BYTES_MAX),
    "failed_connections": (0, COUNT_MAX),
}

#: Rule-based severity thresholds on failed_connections (heuristic, not calibrated).
SEVERITY_HIGH_FAILED = 10
SEVERITY_MEDIUM_FAILED = 5


def _read_int(name: str, default: int, minimum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {value}")
    return value


def _read_contamination(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if not 0.0 < value <= 0.5:
        raise ValueError(f"{name} must be in (0, 0.5], got {value}")
    return value


def _read_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True)
class Settings:
    """Runtime settings. Build with :meth:`from_env` or construct directly in tests."""

    dataset_path: Path
    model_path: Path
    contamination: float = 0.10
    n_estimators: int = 100
    random_state: int = 42
    min_training_rows: int = 10
    max_batch_size: int = 5_000
    max_evaluation_rows: int = 100_000
    preprocessing: str = "none"
    log_level: str = "INFO"
    api_url: str = "http://127.0.0.1:8000"

    @classmethod
    def from_env(cls) -> "Settings":
        level = os.environ.get("CYBERGUARD_LOG_LEVEL", "INFO").strip().upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            level = "INFO"
        preprocessing = os.environ.get("CYBERGUARD_PREPROCESSING", "none").strip().lower() or "none"
        if preprocessing not in {"none", "log1p"}:
            raise ValueError(
                f"CYBERGUARD_PREPROCESSING must be 'none' or 'log1p', got {preprocessing!r}"
            )
        return cls(
            dataset_path=_read_path(
                "CYBERGUARD_DATASET_PATH", PROJECT_ROOT / "data" / "network_traffic.csv"
            ),
            model_path=_read_path(
                "CYBERGUARD_MODEL_PATH", PROJECT_ROOT / "models" / "isolation_forest.joblib"
            ),
            contamination=_read_contamination("CYBERGUARD_CONTAMINATION", 0.10),
            n_estimators=_read_int("CYBERGUARD_N_ESTIMATORS", 100, 10),
            random_state=_read_int("CYBERGUARD_RANDOM_STATE", 42, 0),
            min_training_rows=_read_int("CYBERGUARD_MIN_TRAINING_ROWS", 10, 2),
            max_batch_size=_read_int("CYBERGUARD_MAX_BATCH_SIZE", 5_000, 1),
            max_evaluation_rows=_read_int("CYBERGUARD_MAX_EVAL_ROWS", 100_000, 100),
            preprocessing=preprocessing,
            log_level=level,
            api_url=os.environ.get("CYBERGUARD_API_URL", "http://127.0.0.1:8000").strip().rstrip("/"),
        )


def configure_logging(level: str = "INFO") -> None:
    """Configure process-wide logging once (no-op if handlers already exist)."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
