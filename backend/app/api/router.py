from fastapi import APIRouter

from app.api.routes import ai, analyses, datasets, health, recipes, recommendations, transforms, workspaces

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(analyses.router)  # one-off analysis, nothing saved
api_router.include_router(workspaces.router)
api_router.include_router(datasets.router)
api_router.include_router(transforms.router)
api_router.include_router(recommendations.router)
api_router.include_router(ai.router)
api_router.include_router(recipes.router)
