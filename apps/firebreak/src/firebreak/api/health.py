from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness only. Dependency checks are added when the service starts using them."""
    return {"status": "ok"}
