import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from starlette.middleware.base import RequestResponseEndpoint
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from enterprise_document_assistant.api.demo import router as demo_router
from enterprise_document_assistant.api.documents import router as documents_router
from enterprise_document_assistant.api.health import router as health_router
from enterprise_document_assistant.api.questions import router as questions_router
from enterprise_document_assistant.api.runtime import APIServiceRuntime
from enterprise_document_assistant.core.auth import OIDCJWTVerifier
from enterprise_document_assistant.core.config import Settings, get_settings
from enterprise_document_assistant.core.errors import APIError, handle_api_error
from enterprise_document_assistant.core.logging import (
    configure_logging,
    request_id_context,
)
from enterprise_document_assistant.services.demo_sessions import DemoSessionStore
from enterprise_document_assistant.services.demo_samples import seed_demo_samples

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("application_starting")
        try:
            demo_session_store = DemoSessionStore(app_settings.demo_session_db_path)
            app.state.demo_session_store = demo_session_store
            rag_services = await app.state.api_service_runtime.get_rag_services()
            sample_metadata = await run_in_threadpool(
                seed_demo_samples,
                app_settings,
                rag_services,
            )
            for sample in sample_metadata:
                await run_in_threadpool(
                    demo_session_store.register_shared_document,
                    sample.document_id,
                    sample.filename,
                    sample.chunk_count,
                )
            yield
        finally:
            await app.state.api_service_runtime.close()
            logger.info("application_stopped")

    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.settings = app_settings
    app.state.api_service_runtime = APIServiceRuntime(app_settings)
    app.state.token_verifier = (
        OIDCJWTVerifier(
            issuer=app_settings.auth_issuer,
            audience=app_settings.auth_audience,
            jwks_url=app_settings.auth_jwks_url,
            tenant_claim=app_settings.auth_tenant_claim,
        )
        if app_settings.auth_issuer
        and app_settings.auth_audience
        and app_settings.auth_jwks_url
        else None
    )
    app.add_exception_handler(APIError, handle_api_error)

    @app.middleware("http")
    async def log_http_request(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        request_id = uuid4().hex
        context_token = request_id_context.set(request_id)
        started_at = perf_counter()
        status_code = 500
        route_path = "unmatched"
        try:
            response = await call_next(request)
            status_code = response.status_code
            route = request.scope.get("route")
            route_path = getattr(route, "path", "unmatched")
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            logger.info(
                "http_request_completed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "route": route_path,
                    "status_code": status_code,
                    "duration_ms": round((perf_counter() - started_at) * 1000, 2),
                },
            )
            request_id_context.reset(context_token)

    app.include_router(health_router)
    app.include_router(demo_router)
    app.include_router(documents_router)
    app.include_router(questions_router)
    return app


app = create_app()
