"""Isolation Forest training, persistence and scoring.

Design notes
------------
* Unsupervised: the training data carries no attack labels, so this module can
  say "unusual compared with the training data", never "malicious".
* ``contamination`` fixes the score threshold so that roughly that share of the
  *training* data is flagged. Flagging ~10 % of the training set is therefore a
  property of the setting, not evidence of detections.
* Feature scaling is not applied: an Isolation Forest chooses split points
  uniformly between a feature's minimum and maximum, so affine scaling cannot change
  its output. A non-linear ``log1p`` mode exists (see :mod:`backend.features`); it is
  off by default and only worth enabling if labelled validation data supports it.
* The saved model file is a ``joblib`` pickle written by this application.
  Never load a model file from an untrusted source.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Literal

import joblib
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

from .config import FEATURE_COLUMNS, Settings
from .dataset import file_sha256, load_dataset
from .features import PREPROCESSING_MODES, prepare_features

logger = logging.getLogger(__name__)

LABEL_ANOMALY: Literal["Anomaly Detected"] = "Anomaly Detected"
LABEL_NORMAL: Literal["Normal Traffic"] = "Normal Traffic"

SCORE_NOTE = (
    "anomaly_score is the Isolation Forest decision function. Values below 0 are flagged as "
    "anomalies and lower means more isolated. It is a relative ranking, not a probability and "
    "not a confidence level."
)


class ModelNotReadyError(RuntimeError):
    """Raised when scoring is requested before a model has been trained or loaded."""


def fit_forest(
    frame: pd.DataFrame,
    *,
    contamination: float | Literal["auto"],
    n_estimators: int,
    random_state: int,
    preprocessing: str = "none",
) -> IsolationForest:
    """Fit an Isolation Forest on ``frame`` (the single place a forest is built)."""
    model = IsolationForest(
        n_estimators=n_estimators,
        contamination=contamination,
        random_state=random_state,
    )
    model.fit(prepare_features(frame, preprocessing))
    return model


@dataclass(frozen=True)
class ModelMetadata:
    trained_at: str
    training_rows: int
    rows_rejected: int
    contamination: float
    n_estimators: int
    random_state: int
    features: list[str]
    dataset_path: str
    dataset_sha256: str | None
    sklearn_version: str
    preprocessing: str = "none"  # default keeps model files saved by version 2 loadable


class AnomalyDetector:
    """Owns one Isolation Forest and the metadata describing how it was built."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model: IsolationForest | None = None
        self._meta: ModelMetadata | None = None
        self._swap_lock = threading.Lock()  # guards the (model, metadata) pair
        self._train_lock = threading.Lock()  # serialises concurrent trainings
        self.last_error: str | None = None

    # ------------------------------------------------------------------ state
    @property
    def is_ready(self) -> bool:
        return self._model is not None

    @property
    def settings(self) -> Settings:
        return self._settings

    def _current(self) -> tuple[IsolationForest, ModelMetadata]:
        with self._swap_lock:
            model, meta = self._model, self._meta
        if model is None or meta is None:
            raise ModelNotReadyError(self.last_error or "The model has not been trained yet.")
        return model, meta

    def info(self) -> dict[str, Any]:
        with self._swap_lock:
            meta = self._meta
        data: dict[str, Any] = {
            "ready": meta is not None,
            "algorithm": "IsolationForest",
            "features": list(FEATURE_COLUMNS),
            "score_interpretation": SCORE_NOTE,
        }
        if meta is not None:
            data.update(asdict(meta))
        return data

    # --------------------------------------------------------------- training
    def train_from_dataset(
        self,
        contamination: float | None = None,
        n_estimators: int | None = None,
        preprocessing: str | None = None,
    ) -> ModelMetadata:
        """Train on the configured dataset and make the new model current."""
        s = self._settings
        contamination = s.contamination if contamination is None else contamination
        n_estimators = s.n_estimators if n_estimators is None else n_estimators
        preprocessing = s.preprocessing if preprocessing is None else preprocessing
        if not 0.0 < contamination <= 0.5:
            raise ValueError("contamination must be in (0, 0.5].")
        if n_estimators < 1:
            raise ValueError("n_estimators must be positive.")
        if preprocessing not in PREPROCESSING_MODES:
            raise ValueError(f"preprocessing must be one of {PREPROCESSING_MODES}.")

        with self._train_lock:
            frame, report = load_dataset(s.dataset_path, min_rows=s.min_training_rows)
            model = fit_forest(
                frame,
                contamination=contamination,
                n_estimators=n_estimators,
                random_state=s.random_state,
                preprocessing=preprocessing,
            )
            meta = ModelMetadata(
                trained_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                training_rows=report.rows_valid,
                rows_rejected=report.rows_rejected,
                contamination=contamination,
                n_estimators=n_estimators,
                random_state=s.random_state,
                features=list(FEATURE_COLUMNS),
                dataset_path=str(s.dataset_path),
                dataset_sha256=file_sha256(s.dataset_path),
                sklearn_version=sklearn.__version__,
                preprocessing=preprocessing,
            )
            with self._swap_lock:
                self._model, self._meta = model, meta
            self.last_error = None
        logger.info(
            "Trained IsolationForest on %d rows (%d rejected), contamination=%s, trees=%d, preprocessing=%s",
            meta.training_rows,
            meta.rows_rejected,
            contamination,
            n_estimators,
            preprocessing,
        )
        self._save(model, meta)
        return meta

    def load_or_train(self) -> ModelMetadata:
        """Startup path: reuse a saved model if it is still valid, otherwise train."""
        s = self._settings
        dataset_hash = file_sha256(s.dataset_path) if s.dataset_path.is_file() else None
        saved = self._try_load()
        if saved is not None:
            model, meta = saved
            reason = self._stale_reason(meta, dataset_hash)
            if reason is None:
                with self._swap_lock:
                    self._model, self._meta = model, meta
                self.last_error = None
                if dataset_hash is None:
                    logger.warning("Dataset file not found; using the saved model as is.")
                logger.info("Loaded saved model from %s", s.model_path)
                return meta
            logger.info("Saved model not reused (%s); training a new one.", reason)
        return self.train_from_dataset()

    # ---------------------------------------------------------------- scoring
    def score(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Score records. Returns ``anomaly_score`` and ``is_anomaly`` per input row.

        Columns are selected by name and re-ordered to ``FEATURE_COLUMNS``, so the
        caller's column order can never change the result.
        """
        model, meta = self._current()
        features = prepare_features(frame, meta.preprocessing)
        scores = model.decision_function(features)
        return pd.DataFrame(
            {"anomaly_score": scores.astype("float64"), "is_anomaly": scores < 0.0},
            index=frame.index,
        )

    # ------------------------------------------------------------ persistence
    def _save(self, model: IsolationForest, meta: ModelMetadata) -> None:
        path = self._settings.model_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.name + ".tmp")
            joblib.dump({"model": model, "metadata": asdict(meta)}, temp)
            temp.replace(path)
        except OSError as exc:
            logger.warning("Could not save the model to %s: %s", path, exc)

    def _try_load(self) -> tuple[IsolationForest, ModelMetadata] | None:
        path = self._settings.model_path
        if not path.is_file():
            return None
        try:
            bundle = joblib.load(path)
            model = bundle["model"]
            meta = ModelMetadata(**bundle["metadata"])
        except Exception as exc:  # noqa: BLE001 - a pickle can fail in many ways
            logger.warning("Ignoring unreadable model file %s: %s", path, exc)
            return None
        if not isinstance(model, IsolationForest):
            logger.warning("Ignoring %s: it does not contain an IsolationForest.", path)
            return None
        return model, meta

    def _stale_reason(self, meta: ModelMetadata, dataset_hash: str | None) -> str | None:
        s = self._settings
        if list(meta.features) != list(FEATURE_COLUMNS):
            return "feature list changed"
        if meta.sklearn_version != sklearn.__version__:
            return "scikit-learn version changed"
        if (meta.contamination, meta.n_estimators, meta.random_state, meta.preprocessing) != (
            s.contamination,
            s.n_estimators,
            s.random_state,
            s.preprocessing,
        ):
            return "hyperparameters changed"
        if dataset_hash is not None and meta.dataset_sha256 != dataset_hash:
            return "dataset changed"
        return None


__all__ = [
    "AnomalyDetector",
    "LABEL_ANOMALY",
    "LABEL_NORMAL",
    "ModelMetadata",
    "ModelNotReadyError",
    "SCORE_NOTE",
    "fit_forest",
]
