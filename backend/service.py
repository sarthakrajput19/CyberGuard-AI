"""Application service layer.

Combines the two independent signals, the Isolation Forest output and the
rule-based severity, into one response object. Kept free of any web framework
so it can be unit tested directly.
"""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from .config import FEATURE_COLUMNS
from .dataset import load_labelled_dataset, validate_labelled
from .evaluation import evaluate_model
from .model import LABEL_ANOMALY, LABEL_NORMAL, AnomalyDetector
from .rules import assess_severity
from .schemas import (
    BatchPredictionResult,
    BatchSummary,
    Detection,
    EvaluationRequest,
    ModelEvaluation,
    NetworkData,
    PredictionResult,
    RuleSeverity,
)


class EvaluationTooLarge(ValueError):
    """The dataset has more rows than ``Settings.max_evaluation_rows``."""


def predict_records(detector: AnomalyDetector, records: Sequence[NetworkData]) -> list[PredictionResult]:
    """Score validated records with the model and attach the rule-based severity."""
    frame = pd.DataFrame([r.model_dump() for r in records], columns=list(FEATURE_COLUMNS))
    scored = detector.score(frame)

    results: list[PredictionResult] = []
    for record, score, flagged in zip(records, scored["anomaly_score"], scored["is_anomaly"]):
        rule = assess_severity(record.failed_connections)
        results.append(
            PredictionResult(
                record=record,
                detection=Detection(
                    prediction=LABEL_ANOMALY if flagged else LABEL_NORMAL,
                    is_anomaly=bool(flagged),
                    anomaly_score=float(score),
                ),
                rule_based=RuleSeverity(level=rule.level, reason=rule.reason),
            )
        )
    return results


def predict_batch(detector: AnomalyDetector, records: Sequence[NetworkData]) -> BatchPredictionResult:
    results = predict_records(detector, records)
    anomalies = sum(1 for r in results if r.detection.is_anomaly)
    return BatchPredictionResult(
        summary=BatchSummary(total=len(results), anomalies=anomalies, normal=len(results) - anomalies),
        results=results,
    )


def run_evaluation(detector: AnomalyDetector, request: EvaluationRequest | None) -> ModelEvaluation:
    """Evaluate the model's current configuration on the server dataset or on uploaded records.

    The deployed model is not modified. If no model is loaded the configured defaults are used.
    """
    settings = detector.settings
    if request is not None and request.records is not None:
        raw = pd.DataFrame([r.model_dump() for r in request.records], columns=list(FEATURE_COLUMNS))
        if request.labels is not None:
            raw["label"] = pd.Series(list(request.labels), dtype="object")
        frame, labels, report = validate_labelled(raw)
        source = "uploaded dataset"
    else:
        frame, labels, report = load_labelled_dataset(settings.dataset_path, min_rows=settings.min_training_rows)
        source = f"server dataset: {settings.dataset_path.name}"
    if len(frame) > settings.max_evaluation_rows:
        raise EvaluationTooLarge(
            f"The dataset has {len(frame):,} rows; evaluation is limited to {settings.max_evaluation_rows:,}. "
            "Raise CYBERGUARD_MAX_EVAL_ROWS to allow more."
        )

    info = detector.info()
    configured_seed = info.get("random_state")
    result = evaluate_model(
        frame,
        labels,
        label_column=report.label_column,
        source=source,
        contamination=float(info.get("contamination") or settings.contamination),
        n_estimators=int(info.get("n_estimators") or settings.n_estimators),
        random_state=int(settings.random_state if configured_seed is None else configured_seed),
        preprocessing=str(info.get("preprocessing") or settings.preprocessing),
    )
    result["data_quality"] = report.to_dict()
    return ModelEvaluation.model_validate(result)
