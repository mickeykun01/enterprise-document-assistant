import logging
import sqlite3
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, File, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.core.errors import APIError
from enterprise_document_assistant.api.runtime import AssistantNotConfigured
from enterprise_document_assistant.models.demo import (
    DemoDocumentListResponse,
    DemoDocumentSummary,
    DemoDocumentUploadResponse,
    DemoSessionCreatedResponse,
    DemoSessionLimits,
    DemoSessionRemaining,
    DemoSessionSnapshot,
    DemoSessionUsage,
    DemoQuestionResponse,
)
from enterprise_document_assistant.models.api import QuestionRequest
from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    TrustedDocumentMetadata,
)
from enterprise_document_assistant.services.demo_sessions import (
    MAX_PAGES_PER_FILE,
    MAX_PAGES_PER_SESSION,
    MAX_QUESTIONS_PER_SESSION,
    MAX_UPLOADS_PER_SESSION,
    SESSION_LIFETIME_SECONDS,
    DemoQuotaExceeded,
    DemoSession,
    DemoSessionStore,
    ExpiredDemoSession,
    InvalidDemoSession,
)
from enterprise_document_assistant.services.demo_samples import (
    DEMO_SAMPLE_GROUP,
    DEMO_SAMPLE_TENANT_ID,
)
from enterprise_document_assistant.services.document_ingestion import (
    DocumentIngestionError,
    ingest_pdf_document,
)
from enterprise_document_assistant.services.llm import (
    LLMServiceError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "eda_demo_session"

router = APIRouter(prefix="/demo", tags=["demo"])


def _session_snapshot(session: DemoSession, settings: Settings) -> DemoSessionSnapshot:
    return DemoSessionSnapshot(
        limits=DemoSessionLimits(
            max_uploads_per_session=MAX_UPLOADS_PER_SESSION,
            max_file_size_bytes=settings.demo_max_upload_size_bytes,
            max_pages_per_file=MAX_PAGES_PER_FILE,
            max_pages_per_session=MAX_PAGES_PER_SESSION,
            max_questions_per_session=MAX_QUESTIONS_PER_SESSION,
        ),
        usage=DemoSessionUsage(
            uploads=session.upload_count,
            uploaded_pages=session.uploaded_pages,
            questions=session.question_count,
        ),
        remaining=DemoSessionRemaining(
            uploads=MAX_UPLOADS_PER_SESSION - session.upload_count,
            pages=MAX_PAGES_PER_SESSION - session.uploaded_pages,
            questions=MAX_QUESTIONS_PER_SESSION - session.question_count,
        ),
    )


async def _require_demo_session(
    request: Request,
    store: DemoSessionStore,
) -> DemoSession:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise APIError(
            status_code=401,
            code="demo_session_required",
            message="A valid demo session is required.",
        )
    try:
        return await run_in_threadpool(store.get_session, token)
    except InvalidDemoSession as error:
        raise APIError(
            status_code=401,
            code="invalid_demo_session",
            message="The demo session is invalid.",
        ) from error
    except ExpiredDemoSession as error:
        raise APIError(
            status_code=401,
            code="expired_demo_session",
            message="The demo session has expired.",
        ) from error


@router.post(
    "/sessions",
    response_model=DemoSessionCreatedResponse,
    status_code=201,
)
def create_demo_session(
    request: Request,
    response: Response,
) -> DemoSessionCreatedResponse:
    store: DemoSessionStore = request.app.state.demo_session_store
    settings: Settings = request.app.state.settings
    try:
        created = store.create_session()
    except sqlite3.Error as error:
        logger.error(
            "demo_session_creation_failed",
            extra={"error_type": type(error).__name__},
        )
        raise APIError(
            status_code=503,
            code="demo_session_unavailable",
            message="A demo session could not be created.",
        ) from error

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=created.token,
        max_age=SESSION_LIFETIME_SECONDS,
        path="/demo",
        secure=settings.secure_demo_session_cookie,
        httponly=True,
        samesite="strict",
    )
    session = created.session
    snapshot = _session_snapshot(session, settings)
    return DemoSessionCreatedResponse(
        expires_at=datetime.fromtimestamp(session.expires_at, tz=timezone.utc),
        expires_in_seconds=SESSION_LIFETIME_SECONDS,
        limits=snapshot.limits,
        usage=snapshot.usage,
        remaining=snapshot.remaining,
    )


@router.post(
    "/documents",
    response_model=DemoDocumentUploadResponse,
    status_code=201,
)
async def upload_demo_document(
    request: Request,
    file: UploadFile = File(),
) -> DemoDocumentUploadResponse:
    store: DemoSessionStore = request.app.state.demo_session_store
    settings: Settings = request.app.state.settings
    reservation_id: UUID | None = None
    upload_committed = False

    try:
        session = await _require_demo_session(request, store)
        content = await file.read(settings.demo_max_upload_size_bytes + 1)
        document, page_count = await run_in_threadpool(
            ingest_pdf_document,
            file.filename or "",
            content,
            max_upload_size_bytes=settings.demo_max_upload_size_bytes,
            max_pages=MAX_PAGES_PER_FILE,
        )

        reservation_id = await run_in_threadpool(
            store.reserve_upload,
            session.session_id,
            page_count,
        )
        document = document.model_copy(
            update={
                "metadata": DocumentMetadata(
                    untrusted=document.metadata.untrusted,
                    trusted=TrustedDocumentMetadata(
                        tenant_id=DEMO_SAMPLE_TENANT_ID,
                        groups=(f"demo:session:{session.session_id}",),
                    ),
                )
            }
        )
        try:
            rag_services = await request.app.state.api_service_runtime.get_rag_services()
            chunks = await run_in_threadpool(rag_services.indexer.index, document)
        except Exception as error:
            logger.error(
                "demo_document_indexing_failed",
                extra={"error_type": type(error).__name__},
            )
            raise APIError(
                status_code=503,
                code="demo_document_indexing_unavailable",
                message="The demo document could not be indexed.",
            ) from error

        await run_in_threadpool(
            store.commit_upload,
            reservation_id,
            document_id=document.document_id,
            filename=document.filename,
            chunk_count=len(chunks),
        )
        upload_committed = True
        updated_session = await run_in_threadpool(
            store.get_session_by_id,
            session.session_id,
        )
        snapshot = _session_snapshot(updated_session, settings)
        return DemoDocumentUploadResponse(
            document_id=document.document_id,
            filename=document.filename,
            page_count=page_count,
            chunk_count=len(chunks),
            limits=snapshot.limits,
            usage=snapshot.usage,
            remaining=snapshot.remaining,
        )
    except DocumentIngestionError as error:
        raise APIError(
            status_code=error.status_code,
            code=error.code,
            message=error.message,
        ) from error
    except DemoQuotaExceeded as error:
        if error.quota == "pages_per_file":
            raise APIError(
                status_code=413,
                code="demo_page_limit_exceeded",
                message="The PDF exceeds the per-file page limit.",
            ) from error
        raise APIError(
            status_code=429,
            code="demo_upload_quota_exceeded",
            message="The demo session has reached its upload or page quota.",
        ) from error
    except InvalidDemoSession as error:
        raise APIError(
            status_code=401,
            code="invalid_demo_session",
            message="The demo session is no longer valid.",
        ) from error
    except ExpiredDemoSession as error:
        raise APIError(
            status_code=401,
            code="expired_demo_session",
            message="The demo session has expired.",
        ) from error
    except sqlite3.Error as error:
        logger.error(
            "demo_upload_session_store_failed",
            extra={"error_type": type(error).__name__},
        )
        raise APIError(
            status_code=503,
            code="demo_session_unavailable",
            message="The demo session is temporarily unavailable.",
        ) from error
    finally:
        try:
            if reservation_id is not None and not upload_committed:
                try:
                    await run_in_threadpool(store.rollback_upload, reservation_id)
                except sqlite3.Error as error:
                    logger.error(
                        "demo_upload_rollback_failed",
                        extra={"error_type": type(error).__name__},
                    )
                    raise APIError(
                        status_code=503,
                        code="demo_session_unavailable",
                        message="The demo upload reservation could not be released.",
                    ) from error
        finally:
            await file.close()


@router.get(
    "/documents",
    response_model=DemoDocumentListResponse,
)
async def list_demo_documents(request: Request) -> DemoDocumentListResponse:
    store: DemoSessionStore = request.app.state.demo_session_store
    settings: Settings = request.app.state.settings
    try:
        session = await _require_demo_session(request, store)
        documents = await run_in_threadpool(
            store.list_documents,
            session.session_id,
        )
        updated_session = await run_in_threadpool(
            store.get_session_by_id,
            session.session_id,
        )
    except sqlite3.Error as error:
        logger.error(
            "demo_document_registry_failed",
            extra={"error_type": type(error).__name__},
        )
        raise APIError(
            status_code=503,
            code="demo_document_registry_unavailable",
            message="The demo document list is temporarily unavailable.",
        ) from error
    except InvalidDemoSession as error:
        raise APIError(
            status_code=401,
            code="invalid_demo_session",
            message="The demo session is no longer valid.",
        ) from error
    except ExpiredDemoSession as error:
        raise APIError(
            status_code=401,
            code="expired_demo_session",
            message="The demo session has expired.",
        ) from error

    snapshot = _session_snapshot(updated_session, settings)
    return DemoDocumentListResponse(
        limits=snapshot.limits,
        usage=snapshot.usage,
        remaining=snapshot.remaining,
        documents=[
            DemoDocumentSummary(
                document_id=document.document_id,
                filename=document.filename,
                page_count=document.page_count,
                chunk_count=document.chunk_count,
                uploaded_at=(
                    datetime.fromtimestamp(document.uploaded_at, tz=timezone.utc)
                    if document.uploaded_at is not None
                    else None
                ),
                source=document.source,
            )
            for document in documents
        ]
    )


@router.post("/questions", response_model=DemoQuestionResponse)
async def answer_demo_question(
    request: Request,
    payload: QuestionRequest,
) -> DemoQuestionResponse:
    store: DemoSessionStore = request.app.state.demo_session_store
    settings: Settings = request.app.state.settings
    try:
        session = await _require_demo_session(request, store)
        await run_in_threadpool(store.reserve_question, session.session_id)
    except DemoQuotaExceeded as error:
        raise APIError(
            status_code=429,
            code="demo_question_quota_exceeded",
            message="The demo session has reached its question limit.",
        ) from error
    except InvalidDemoSession as error:
        raise APIError(
            status_code=401,
            code="invalid_demo_session",
            message="The demo session is no longer valid.",
        ) from error
    except ExpiredDemoSession as error:
        raise APIError(
            status_code=401,
            code="expired_demo_session",
            message="The demo session has expired.",
        ) from error
    except sqlite3.Error as error:
        logger.error(
            "demo_question_session_store_failed",
            extra={"error_type": type(error).__name__},
        )
        raise APIError(
            status_code=503,
            code="demo_session_unavailable",
            message="The demo session is temporarily unavailable.",
        ) from error

    trusted_filter = TrustedDocumentMetadata(
        tenant_id=DEMO_SAMPLE_TENANT_ID,
        groups=(
            DEMO_SAMPLE_GROUP,
            f"demo:session:{session.session_id}",
        ),
    )
    try:
        services = await request.app.state.api_service_runtime.get_assistant_services()
        answer = await services.answerer.answer(
            payload.question,
            trusted_filter=trusted_filter,
        )
    except AssistantNotConfigured as error:
        raise APIError(
            status_code=503,
            code="answering_not_configured",
            message="Question answering is not configured.",
        ) from error
    except LLMTimeoutError as error:
        raise APIError(
            status_code=504,
            code=error.code,
            message="The answer provider timed out.",
        ) from error
    except LLMServiceError as error:
        raise APIError(
            status_code=502,
            code=error.code,
            message="The answer provider could not complete the request.",
        ) from error

    try:
        updated_session = await run_in_threadpool(
            store.get_session_by_id,
            session.session_id,
        )
    except InvalidDemoSession as error:
        raise APIError(
            status_code=401,
            code="invalid_demo_session",
            message="The demo session is no longer valid.",
        ) from error
    except ExpiredDemoSession as error:
        raise APIError(
            status_code=401,
            code="expired_demo_session",
            message="The demo session has expired.",
        ) from error
    except sqlite3.Error as error:
        logger.error(
            "demo_question_usage_unavailable",
            extra={"error_type": type(error).__name__},
        )
        raise APIError(
            status_code=503,
            code="demo_usage_unavailable",
            message="The answer was generated, but session usage is temporarily unavailable.",
        ) from error

    snapshot = _session_snapshot(updated_session, settings)
    return DemoQuestionResponse(
        **answer.model_dump(),
        limits=snapshot.limits,
        usage=snapshot.usage,
        remaining=snapshot.remaining,
    )
