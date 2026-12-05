from fastapi import APIRouter

from backend.app.api.v1 import (
    auth,
    dashboard,
    discoveries,
    health,
    ingestion,
    integrations,
    knowledge,
    search,
    timeline,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(ingestion.router)
api_router.include_router(knowledge.router)
api_router.include_router(search.router)
api_router.include_router(discoveries.router)
api_router.include_router(timeline.router)
api_router.include_router(dashboard.router)
api_router.include_router(integrations.router)
api_router.include_router(health.router)
