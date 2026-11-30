

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from starlette.responses import JSONResponse

from app.api.routes.actions import router as actions_router
from app.api.routes.answers import router as answers_router
from app.api.routes.audit import router as audit_router
from app.api.routes.connections import router as connections_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.directory import router as directory_router
from app.api.routes.documents import router as documents_router
from app.api.routes.google_oauth import router as google_oauth_router
from app.api.routes.history import router as history_router
from app.api.routes.search import router as search_router
from app.api.routes.tasks import alerts_router
from app.api.routes.tasks import router as tasks_router
from app.api.routes.uploads import router as uploads_router
from app.api.routes.uploads import sources_router as upload_source_router
from app.core.database_errors import database_error_handler
from app.core.errors import DomainError, domain_error_handler
from app.api.routes.invitations import (
    invitation_router,
    organization_router as organization_invitations_router,
)
from app.api.routes.organizations import router as organizations_router
from app.api.routes.users import router as users_router
from app.db.session import engine
from app.services.warmup import start_warm_up

from app.core.config import settings


# The application's own measurements (loggers eka.*) at INFO: they never
# hold a question, a passage, a query or a row, only counts, times, ids and
# error categories. The server shows only warnings without this.
_measurements = logging.getLogger("eka")
if not _measurements.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
    _measurements.addHandler(_handler)
    _measurements.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # The search models load in the background as the API starts, so the
    # first question does not wait for them (36 s measured in production).
    start_warm_up()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Enterprise Knowledge AI",
    description=(
        "Enterprise AI Knowledge Assistant powered by RAG, LLMs and AI Agents."
    ),
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(organizations_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(organization_invitations_router, prefix="/api/v1")
app.include_router(invitation_router, prefix="/api/v1")
app.include_router(directory_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(connections_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(uploads_router, prefix="/api/v1")
app.include_router(upload_source_router, prefix="/api/v1")
app.include_router(google_oauth_router, prefix="/api/v1")
app.include_router(search_router, prefix="/api/v1")
app.include_router(answers_router, prefix="/api/v1")
app.include_router(actions_router, prefix="/api/v1")
app.include_router(tasks_router, prefix="/api/v1")
app.include_router(alerts_router, prefix="/api/v1")
app.include_router(history_router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/api/v1")

app.add_exception_handler(DBAPIError, database_error_handler)
app.add_exception_handler(DomainError, domain_error_handler)


@app.get("/", tags=["General"])
async def root():
    return {
        "message": "Welcome to Enterprise Knowledge AI API",
        "version": "0.1.0",
        "status": "running",
    }


@app.get("/health", tags=["Health"])
async def health_check():
    """Legacy health endpoint retained for backward compatibility."""
    return {
        "status": "healthy",
        "service": "enterprise-knowledge-ai-api",
    }


@app.get("/health/live", tags=["Health"])
async def liveness_check():
    return {
        "status": "alive",
        "service": "enterprise-knowledge-ai-api",
    }


@app.get("/health/ready", tags=["Health"])
async def readiness_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        return {
            "status": "ready",
            "service": "enterprise-knowledge-ai-api",
            "database": "available",
        }

    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "service": "enterprise-knowledge-ai-api",
                "database": "unavailable",
            },
        )
