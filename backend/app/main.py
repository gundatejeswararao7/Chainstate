from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.audit_monitor import router as audit_monitor_router
from backend.app.api.deploy import router as deploy_router
from backend.app.api.integrations import router as integrations_router
from backend.app.api.projects import router as projects_router
from backend.app.api.waf import router as waf_router
from backend.app.api.webhooks import router as webhooks_router
from backend.app.core.config import settings


def create_app() -> FastAPI:
    """Create and configure the ChainState FastAPI application."""
    app = FastAPI(
        title=settings.app_name,
        description="AI-powered security, ML WAF, and cloud deployment middleware",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(webhooks_router)
    app.include_router(waf_router)
    app.include_router(integrations_router)
    app.include_router(projects_router)
    app.include_router(deploy_router)
    app.include_router(audit_monitor_router)

    @app.get("/health")
    def health_check() -> dict[str, str]:
        return {"status": "ok", "app": settings.app_name, "env": settings.app_env}

    return app


app = create_app()
