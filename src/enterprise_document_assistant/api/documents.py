from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import JsonValue, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from enterprise_document_assistant.api.authenticated_route import (
    AuthenticatedAPIRoute,
)
from enterprise_document_assistant.api.dependencies import (
    get_api_service_runtime,
    get_current_principal,
)
from enterprise_document_assistant.api.runtime import APIServiceRuntime
from enterprise_document_assistant.core.errors import APIError
from enterprise_document_assistant.models.api import IndexedDocumentResponse
from enterprise_document_assistant.models.auth import AuthenticatedPrincipal
from enterprise_document_assistant.models.document import (
    DocumentMetadata,
    ExtractedDocument,
    TrustedDocumentMetadata,
    UntrustedDocumentMetadata,
)
from enterprise_document_assistant.services.document_ingestion import (
    DocumentIngestionError,
    ingest_document,
)

router = APIRouter(tags=["documents"], route_class=AuthenticatedAPIRoute)
MAX_CLIENT_METADATA_LENGTH = 16_384
CLIENT_METADATA_ADAPTER = TypeAdapter(dict[str, JsonValue])


@router.post(
    "/documents/extract",
    response_model=ExtractedDocument,
    dependencies=[Depends(get_current_principal)],
)
async def extract_document(
    request: Request,
    file: Annotated[UploadFile, File()],
    client_metadata: Annotated[
        str, Form(max_length=MAX_CLIENT_METADATA_LENGTH)
    ] = "{}",
) -> ExtractedDocument:
    try:
        metadata = UntrustedDocumentMetadata(values={})
        if client_metadata != "{}":
            metadata = UntrustedDocumentMetadata(
                values=CLIENT_METADATA_ADAPTER.validate_json(client_metadata)
            )

        max_upload_size_bytes = request.app.state.settings.max_upload_size_bytes
        content = await file.read(max_upload_size_bytes + 1)
        return await run_in_threadpool(
            ingest_document,
            file.filename or "",
            content,
            max_upload_size_bytes=max_upload_size_bytes,
            untrusted_metadata=metadata,
        )
    except ValidationError as error:
        raise APIError(
            status_code=422,
            code="invalid_client_metadata",
            message="Client metadata must be a JSON object.",
        ) from error
    except DocumentIngestionError as error:
        raise APIError(
            status_code=error.status_code,
            code=error.code,
            message=error.message,
        ) from error
    finally:
        await file.close()


@router.post(
    "/documents",
    response_model=IndexedDocumentResponse,
    status_code=201,
)
async def index_document(
    request: Request,
    file: Annotated[UploadFile, File()],
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    runtime: Annotated[APIServiceRuntime, Depends(get_api_service_runtime)],
    client_metadata: Annotated[
        str, Form(max_length=MAX_CLIENT_METADATA_LENGTH)
    ] = "{}",
) -> IndexedDocumentResponse:
    try:
        metadata = UntrustedDocumentMetadata(values={})
        if client_metadata != "{}":
            metadata = UntrustedDocumentMetadata(
                values=CLIENT_METADATA_ADAPTER.validate_json(client_metadata)
            )

        max_upload_size_bytes = request.app.state.settings.max_upload_size_bytes
        content = await file.read(max_upload_size_bytes + 1)
        document = await run_in_threadpool(
            ingest_document,
            file.filename or "",
            content,
            max_upload_size_bytes=max_upload_size_bytes,
            untrusted_metadata=metadata,
        )
        indexed_document = ExtractedDocument(
            document_id=document.document_id,
            filename=document.filename,
            media_type=document.media_type,
            sha256=document.sha256,
            text=document.text,
            metadata=DocumentMetadata(
                untrusted=document.metadata.untrusted,
                trusted=TrustedDocumentMetadata(
                    tenant_id=principal.tenant_id,
                    subject_id=principal.subject_id,
                ),
            ),
        )
        rag = await runtime.get_rag_services()
        chunks = await run_in_threadpool(rag.indexer.index, indexed_document)
        return IndexedDocumentResponse(
            document_id=indexed_document.document_id,
            filename=indexed_document.filename,
            chunk_count=len(chunks),
        )
    except ValidationError as error:
        raise APIError(
            status_code=422,
            code="invalid_client_metadata",
            message="Client metadata must be a JSON object.",
        ) from error
    except DocumentIngestionError as error:
        raise APIError(
            status_code=error.status_code,
            code=error.code,
            message=error.message,
        ) from error
    finally:
        await file.close()
