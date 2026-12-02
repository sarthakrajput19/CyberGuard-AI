"""CyberGuard AI REST API.

Run from the project root::

    uvicorn backend.main:app --host 127.0.0.1 --port 8000

Interactive documentation is served at ``/docs``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .config import Settings, configure_logging
from .dataset import DatasetError
from .model import AnomalyDetector
from .network_collector import CollectorError, NetworkCollector
from .schemas import (
    ApiResponse,
    BatchPredictionResult,
    BatchRequest,
    EvaluationRequest,
    HealthStatus,
    ModelEvaluation,
    ModelInfo,
    NetworkData,
    NetworkSnapshot,
    PredictionResult,
    ServiceInfo,
    TrainRequest,
)
from .service import EvaluationTooLarge, predict_batch, predict_records, run_evaluation

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Errors and response helpers
# ---------------------------------------------------------------------------


class ApiError(Exception):
    """An error that is reported to the client with a stable machine-readable code."""

    def __init__(self, status_code: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def ok(data: Any) -> dict[str, Any]:
    return {"success": True, "data": data, "error": None}


def error_response(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body = {
        "success": False,
        "data": None,
        "error": {"code": code, "message": message, "details": details},
    }
    return JSONResponse(status_code=status_code, content=body)


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


def get_detector(request: Request) -> AnomalyDetector:
    return request.app.state.detector


def get_ready_detector(detector: Annotated[AnomalyDetector, Depends(get_detector)]) -> AnomalyDetector:
    if not detector.is_ready:
        raise ApiError(
            503,
            "model_not_ready",
            detector.last_error or "The model is not trained yet. Check the dataset path.",
        )
    return detector


ReadyDetector = Annotated[AnomalyDetector, Depends(get_ready_detector)]
AnyDetector = Annotated[AnomalyDetector, Depends(get_detector)]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

router = APIRouter()


@router.get("/", response_model=ApiResponse[ServiceInfo], summary="Service information")
def root() -> dict[str, Any]:
    return ok({"name": "CyberGuard AI API", "version": __version__, "docs_url": "/docs"})


@router.get("/health", response_model=ApiResponse[HealthStatus], summary="Liveness and model status")
def health(request: Request, detector: AnyDetector) -> dict[str, Any]:
    """Always answers while the process is alive. ``model_ready`` tells whether it can predict."""
    state = request.app.state
    ready = detector.is_ready
    return ok(
        {
            "status": "ok" if ready else "degraded",
            "version": __version__,
            "model_ready": ready,
            "dataset_found": state.settings.dataset_path.is_file(),
            "detail": None if ready else (detector.last_error or "The model is not trained yet."),
            "uptime_seconds": round(time.monotonic() - state.started_at, 1),
            "server_time": datetime.now(timezone.utc),
            "max_batch_size": state.settings.max_batch_size,
        }
    )


@router.get("/ready", response_model=ApiResponse[ServiceInfo], summary="Readiness probe")
def ready(detector: ReadyDetector) -> dict[str, Any]:
    """Answers 200 only when predictions can be served, otherwise 503."""
    return ok({"name": "CyberGuard AI API", "version": __version__, "docs_url": "/docs"})


@router.get("/model/info", response_model=ApiResponse[ModelInfo], summary="Model metadata")
def model_info(detector: AnyDetector) -> dict[str, Any]:
    return ok(detector.info())


@router.post("/model/train", response_model=ApiResponse[ModelInfo], summary="Retrain on the dataset")
def train_model(request: Request, detector: AnyDetector, payload: TrainRequest | None = None) -> dict[str, Any]:
    """Retrain the Isolation Forest on the configured dataset, optionally with new hyperparameters."""
    overrides = payload or TrainRequest()
    try:
        detector.train_from_dataset(
            contamination=overrides.contamination,
            n_estimators=overrides.n_estimators,
            preprocessing=overrides.preprocessing,
        )
    except DatasetError as exc:
        raise ApiError(409, "dataset_error", str(exc)) from exc
    return ok(detector.info())


@router.post(
    "/model/evaluate",
    response_model=ApiResponse[ModelEvaluation],
    summary="Evaluate the model configuration (does not change the deployed model)",
)
def evaluate_model_endpoint(detector: AnyDetector, payload: EvaluationRequest | None = None) -> dict[str, Any]:
    """Data checks plus an honest evaluation.

    Without a body the server dataset is used. Metrics such as precision and recall appear only
    when the data carries enough trustworthy labels; otherwise the answer says that true accuracy
    cannot be established.
    """
    try:
        return ok(run_evaluation(detector, payload))
    except DatasetError as exc:
        raise ApiError(409, "dataset_error", str(exc)) from exc
    except EvaluationTooLarge as exc:
        raise ApiError(413, "evaluation_too_large", str(exc)) from exc


@router.post("/predict", response_model=ApiResponse[PredictionResult], summary="Score one record")
def predict(payload: NetworkData, detector: ReadyDetector) -> dict[str, Any]:
    """Returns the model output and, separately, the rule-based severity indicator."""
    return ok(predict_records(detector, [payload])[0])


@router.post(
    "/predict/batch", response_model=ApiResponse[BatchPredictionResult], summary="Score many records"
)
def predict_many(batch: BatchRequest, request: Request, detector: ReadyDetector) -> dict[str, Any]:
    limit = request.app.state.settings.max_batch_size
    if len(batch.records) > limit:
        raise ApiError(
            413,
            "batch_too_large",
            f"A batch may contain at most {limit} records; received {len(batch.records)}.",
        )
    return ok(predict_batch(detector, batch.records))


@router.get(
    "/network/snapshot",
    response_model=ApiResponse[NetworkSnapshot],
    summary="Read-only snapshot of local sockets and interface counters",
)
def network_snapshot(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=20_000)] = 2_000,
    resolve_processes: bool = True,
) -> dict[str, Any]:
    try:
        snapshot = request.app.state.collector.snapshot(limit=limit, resolve_processes=resolve_processes)
    except CollectorError as exc:
        raise ApiError(503, "collector_error", str(exc)) from exc
    return ok(snapshot)


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Tests pass their own ``Settings``."""
    settings = settings or Settings.from_env()
    configure_logging(settings.log_level)
    detector = AnomalyDetector(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            detector.load_or_train()
        except DatasetError as exc:
            detector.last_error = str(exc)
            logger.error("Model is not ready: %s", exc)
        except Exception as exc:  # noqa: BLE001 - keep the API up so /health can explain
            detector.last_error = f"Unexpected startup error: {exc}"
            logger.exception("Unexpected error while preparing the model")
        yield

    app = FastAPI(
        title="CyberGuard AI API",
        version=__version__,
        description=(
            "Unsupervised network anomaly detection with an Isolation Forest.\n\n"
            "Anomaly scores are relative rankings, not probabilities. The rule-based severity is "
            "a separate heuristic and does not come from the model."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.detector = detector
    app.state.collector = NetworkCollector()
    app.state.started_at = time.monotonic()
    app.include_router(router)

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        logger.info(
            "%s %s -> %d (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        return response

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in err["loc"] if part != "body"),
                "message": err["msg"],
                "type": err["type"],
            }
            for err in exc.errors()
        ]
        return error_response(422, "validation_error", "The request data is invalid.", details)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error_response(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return error_response(500, "internal_error", "Internal server error.")

    return app


app = create_app()
