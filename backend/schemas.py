"""Pydantic models: request validation and the JSON response contract.

Every endpoint answers with the same envelope::

    {"success": true,  "data": {...}, "error": null}
    {"success": false, "data": null,  "error": {"code": "...", "message": "...", "details": ...}}
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import (
    BYTES_MAX,
    COUNT_MAX,
    FEATURE_COLUMNS,
    PORT_MAX,
    PORT_MIN,
)

# ---------------------------------------------------------------------------
# Model input
# ---------------------------------------------------------------------------


class NetworkData(BaseModel):
    """One traffic record. Field names and order equal ``config.FEATURE_COLUMNS``."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "port": 443,
                "connections": 15,
                "bytes_sent": 4500,
                "bytes_received": 8200,
                "failed_connections": 2,
            }
        },
    )

    port: int = Field(..., ge=PORT_MIN, le=PORT_MAX, description="Destination port (1-65535)")
    connections: int = Field(..., ge=0, le=COUNT_MAX, description="Number of connections")
    bytes_sent: int = Field(..., ge=0, le=BYTES_MAX, description="Bytes sent")
    bytes_received: int = Field(..., ge=0, le=BYTES_MAX, description="Bytes received")
    failed_connections: int = Field(..., ge=0, le=COUNT_MAX, description="Failed connection attempts")


if tuple(NetworkData.model_fields) != FEATURE_COLUMNS:  # fail fast on drift
    raise RuntimeError("NetworkData fields must match config.FEATURE_COLUMNS exactly.")


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    records: list[NetworkData] = Field(..., min_length=1, description="Records to score")


class TrainRequest(BaseModel):
    """Optional hyperparameter overrides for ``POST /model/train``."""

    model_config = ConfigDict(extra="forbid")

    contamination: float | None = Field(default=None, gt=0.0, le=0.5)
    n_estimators: int | None = Field(default=None, ge=10, le=1000)
    preprocessing: Literal["none", "log1p"] | None = None


class EvaluationRequest(BaseModel):
    """Body for ``POST /model/evaluate``.

    Send nothing to evaluate the server's own dataset file. Send ``records`` (and
    optionally ``labels``: 1 = anomalous, 0 = normal, null = unknown) to evaluate
    an uploaded dataset instead.
    """

    model_config = ConfigDict(extra="forbid")

    records: list[NetworkData] | None = Field(default=None, min_length=1)
    labels: list[Literal[0, 1] | None] | None = None

    @model_validator(mode="after")
    def _labels_match_records(self) -> "EvaluationRequest":
        if self.labels is not None:
            if self.records is None:
                raise ValueError("labels can only be sent together with records.")
            if len(self.labels) != len(self.records):
                raise ValueError("labels must contain exactly one entry per record.")
        return self


# ---------------------------------------------------------------------------
# Prediction output
# ---------------------------------------------------------------------------


class Detection(BaseModel):
    """Output of the Isolation Forest only."""

    prediction: Literal["Anomaly Detected", "Normal Traffic"]
    is_anomaly: bool
    anomaly_score: float = Field(
        ...,
        description=(
            "Isolation Forest decision function. Below 0 is flagged as anomalous, lower means "
            "more isolated. This is a relative score, not a probability."
        ),
    )


class RuleSeverity(BaseModel):
    """Output of the transparent threshold rule. Independent of the model."""

    level: Literal["High", "Medium", "Low"]
    reason: str


class PredictionResult(BaseModel):
    record: NetworkData
    detection: Detection
    rule_based: RuleSeverity


class BatchSummary(BaseModel):
    total: int
    anomalies: int
    normal: int


class BatchPredictionResult(BaseModel):
    summary: BatchSummary
    results: list[PredictionResult]


# ---------------------------------------------------------------------------
# Service and model status
# ---------------------------------------------------------------------------


class ServiceInfo(BaseModel):
    name: str
    version: str
    docs_url: str


class HealthStatus(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    model_ready: bool
    dataset_found: bool
    detail: str | None = None
    uptime_seconds: float
    server_time: datetime
    max_batch_size: int = Field(default=5000, ge=1, description="Largest batch POST /predict/batch accepts.")


class ModelInfo(BaseModel):
    ready: bool
    algorithm: str
    features: list[str]
    score_interpretation: str
    trained_at: str | None = None
    training_rows: int | None = None
    rows_rejected: int | None = None
    contamination: float | None = None
    n_estimators: int | None = None
    random_state: int | None = None
    dataset_path: str | None = None
    dataset_sha256: str | None = None
    sklearn_version: str | None = None
    preprocessing: str | None = None


# ---------------------------------------------------------------------------
# Model evaluation
# ---------------------------------------------------------------------------


class DataQuality(BaseModel):
    rows_in: int
    rows_valid: int
    rows_rejected: int
    rejected: dict[str, int]
    warnings: list[str]
    checks: dict[str, int]
    ignored_columns: list[str]
    label_column: str | None = None
    label_rows_excluded: int = 0


class FeatureSummary(BaseModel):
    feature: str
    min: float
    p25: float
    median: float
    p75: float
    p95: float
    max: float
    mean: float
    std: float
    zero_share: float


class LabelSummary(BaseModel):
    present: bool
    column: str | None = None
    labelled_rows: int
    normal: int
    anomalous: int
    anomaly_share: float | None = None
    excluded_rows: int
    usable: bool
    reason: str


class EvaluationConfiguration(BaseModel):
    contamination: float
    n_estimators: int
    random_state: int
    preprocessing: str


class UnsupervisedCheck(BaseModel):
    train_rows: int
    holdout_rows: int
    expected_flag_rate: float
    train_flag_rate: float
    holdout_flag_rate: float
    expected_range: list[float]
    within_expected_range: bool
    holdout_score_min: float
    holdout_score_median: float
    holdout_score_max: float
    note: str


class ConfusionMatrix(BaseModel):
    tn: int
    fp: int
    fn: int
    tp: int


class ClassSupport(BaseModel):
    normal: int
    anomalous: int


class MetricSet(BaseModel):
    """Metrics with anomaly as the positive class. ``null`` means undefined, not zero."""

    preprocessing: str
    contamination: float
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    accuracy: float | None = None
    balanced_accuracy: float | None = None
    roc_auc: float | None = None
    average_precision: float | None = None
    majority_baseline_accuracy: float | None = None
    flag_rate: float | None = None
    confusion_matrix: ConfusionMatrix
    support: ClassSupport


class TuningRow(BaseModel):
    preprocessing: str
    contamination: float
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    flag_rate: float | None = None


class ChosenConfiguration(BaseModel):
    preprocessing: str
    contamination: float
    validation_f1: float | None = None


class SplitSizes(BaseModel):
    train: int
    validation: int
    test: int


class SupervisedEvaluation(BaseModel):
    protocol: str
    split: SplitSizes
    grid: list[TuningRow]
    chosen: ChosenConfiguration
    test_tuned: MetricSet
    test_current: MetricSet
    f1_gain_over_current: float | None = None
    warnings: list[str] = Field(default_factory=list)


class ModelEvaluation(BaseModel):
    generated_at: str
    source: str
    rows: int
    configuration: EvaluationConfiguration
    data_quality: DataQuality
    distributions: list[FeatureSummary]
    labels: LabelSummary
    unsupervised_check: UnsupervisedCheck | None = None
    supervised: SupervisedEvaluation | None = None
    conclusion: str
    limitations: list[str]


# ---------------------------------------------------------------------------
# Network snapshot (read-only OS data)
# ---------------------------------------------------------------------------

ConnectionCategory = Literal["active", "listening", "transitional", "udp"]


class ConnectionRecord(BaseModel):
    protocol: Literal["TCP", "UDP"]
    ip_version: Literal["IPv4", "IPv6"]
    local_address: str
    local_port: int
    remote_address: str | None = None
    remote_port: int | None = None
    state: str
    category: ConnectionCategory
    pid: int | None = None
    process: str | None = None


class InterfaceCounters(BaseModel):
    interface: str
    bytes_sent: int
    bytes_received: int
    packets_sent: int
    packets_received: int
    errors_in: int
    errors_out: int
    drops_in: int
    drops_out: int


class MetricAvailability(BaseModel):
    metric: str
    available: bool
    source: str
    note: str


class SnapshotSummary(BaseModel):
    active_tcp: int
    listening_tcp: int
    transitional_tcp: int
    udp_sockets: int
    total_sockets: int


class NetworkSnapshot(BaseModel):
    collected_at: datetime
    platform: str
    source: str
    summary: SnapshotSummary
    tcp_state_counts: dict[str, int]
    connections: list[ConnectionRecord]
    truncated: bool
    interfaces: list[InterfaceCounters]
    interface_totals: InterfaceCounters | None = None
    metric_availability: list[MetricAvailability]
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Response envelope
# ---------------------------------------------------------------------------

T = TypeVar("T")


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ApiResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    error: ErrorBody | None = None
