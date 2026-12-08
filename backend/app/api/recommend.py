from fastapi import APIRouter, BackgroundTasks, HTTPException, Response

from app.core.config import settings
from app.schemas.recommend import RecommendJob, RecommendRequest
from app.services.jobs import recommend_store, run_recommend_job

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.post("", response_model=RecommendJob, status_code=202)
async def start_recommendations(
    req: RecommendRequest, background: BackgroundTasks, response: Response
):
    if not settings.anthropic_api_key:
        raise HTTPException(
            status_code=503,
            detail="Stop recommendations aren't set up on this server (ANTHROPIC_API_KEY is empty).",
        )
    job = recommend_store.create()
    background.add_task(run_recommend_job, job.id, req)
    response.headers["Location"] = f"{settings.api_v1_prefix}/recommendations/{job.id}"
    return job


@router.get("/{job_id}", response_model=RecommendJob)
async def get_recommendations(job_id: str):
    job = recommend_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Recommendation job not found")
    return job
