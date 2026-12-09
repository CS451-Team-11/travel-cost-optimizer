"""In-memory job store and runner.

Fine for a single-process dev server. Jobs vanish on restart and aren't shared
between workers; swap `JobStore` for Postgres/Redis (and the runner for a real
queue) before running more than one process.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from app.schemas.optimize import JobError, OptimizeJob, OptimizeRequest
from app.schemas.recommend import RecommendJob, RecommendJobError, RecommendRequest
from app.services.optimizer import OptimizationError, optimize
from app.services.recommender import RecommendationError, recommend

logger = logging.getLogger(__name__)

JOB_TTL = timedelta(hours=1)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class JobStore[J: (OptimizeJob, RecommendJob)]:
    """Jobs of one kind (optimization or recommendation), keyed by id."""

    def __init__(self, model: type[J]) -> None:
        self._model = model
        self._jobs: dict[str, J] = {}

    def create(self) -> J:
        self._prune()
        now = _now()
        job = self._model(
            id=uuid.uuid4().hex,
            status="queued",
            stage="queued",
            progress=0,
            created_at=now,
            updated_at=now,
        )
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> J | None:
        return self._jobs.get(job_id)

    def update(self, job_id: str, **fields) -> None:
        job = self._jobs[job_id]
        self._jobs[job_id] = job.model_copy(update={**fields, "updated_at": _now()})

    def _prune(self) -> None:
        cutoff = _now() - JOB_TTL
        for job_id in [j.id for j in self._jobs.values() if j.updated_at < cutoff]:
            del self._jobs[job_id]


store = JobStore(OptimizeJob)
recommend_store = JobStore(RecommendJob)


async def run_job(job_id: str, req: OptimizeRequest) -> None:
    store.update(job_id, status="running", stage="routing", progress=0.05)

    def report(stage: str, progress: float) -> None:
        store.update(job_id, stage=stage, progress=progress)

    try:
        result = await optimize(req, report)
    except OptimizationError as exc:
        store.update(
            job_id,
            status="failed",
            error=JobError(code=exc.code, message=exc.message),
        )
    except Exception:
        logger.exception("Optimization job %s crashed", job_id)
        store.update(
            job_id,
            status="failed",
            error=JobError(code="internal_error", message="Something went wrong."),
        )
    else:
        store.update(job_id, status="succeeded", stage="done", progress=1, result=result)


async def run_recommend_job(job_id: str, req: RecommendRequest) -> None:
    recommend_store.update(job_id, status="running", stage="searching", progress=0.05)

    def report(progress: float) -> None:
        recommend_store.update(job_id, progress=progress)

    try:
        result = await recommend(req, report)
    except RecommendationError as exc:
        recommend_store.update(
            job_id,
            status="failed",
            error=RecommendJobError(code=exc.code, message=exc.message),
        )
    except Exception:
        logger.exception("Recommendation job %s crashed", job_id)
        recommend_store.update(
            job_id,
            status="failed",
            error=RecommendJobError(code="internal_error", message="Something went wrong."),
        )
    else:
        recommend_store.update(
            job_id, status="succeeded", stage="done", progress=1, result=result
        )
