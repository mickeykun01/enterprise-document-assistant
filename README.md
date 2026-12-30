# Enterprise Document Intelligence and Question Answering Assistant

A Python 3.12+ enterprise document assistant. The API supports authenticated
document extraction, indexing, tenant- and owner-scoped question answering,
and evidence citations.

## Run the API

Install the project and its development dependencies:

```powershell
uv sync --group dev
```

Start the local API:

```powershell
uv run enterprise-document-assistant
```

The health endpoint is available at `http://127.0.0.1:8000/health`.
`/health` is a liveness check; `/ready` checks configured authentication,
answering configuration, identity-provider JWKS availability, and Qdrant
connectivity.

Application logs are JSON and include a generated request ID, route template,
HTTP method, status, and request duration. The same request ID is returned in
`X-Request-ID`. Authorization headers, request bodies, document text, prompts,
and client metadata are not logged.

## Authentication and authorization

Document and question endpoints require an access token issued by an external
OIDC identity provider. The API validates its signature against the configured
JWKS endpoint and checks issuer, audience, and expiration. No login endpoint or
local token issuer is provided. Tokens must contain a `sub` claim and a tenant
claim; the tenant claim name is configurable for provider-specific claims such
as `tid`.

Configure these values through the environment or a secret manager:

| Variable | Purpose |
| --- | --- |
| `EDA_AUTH_ISSUER` | Expected token issuer |
| `EDA_AUTH_AUDIENCE` | This API's expected token audience |
| `EDA_AUTH_JWKS_URL` | Trusted identity-provider signing keys URL |
| `EDA_AUTH_TENANT_CLAIM` | Tenant claim name; defaults to `tenant_id` |

Issuer, audience, and JWKS URL must all be configured together. If auth is
unconfigured, protected endpoints fail closed with `503`; missing or invalid
tokens receive `401`. `/health` remains a public liveness endpoint.

The initial document policy is owner-only within a tenant. The server derives
tenant and subject from verified token claims when indexing and always applies
both as trusted retrieval filters. Client-supplied identity or permission
fields are never used for authorization; `client_metadata` remains untrusted
annotation only. Group sharing, document deletion, and administrative ACL
management are not implemented. Keep Qdrant private to the application.

## Public demo sessions

`POST /demo/sessions` creates an anonymous two-hour demo session. The response
sets an `HttpOnly`, `SameSite=Strict` cookie scoped to `/demo`; the session
token is not returned in the response body. Local development defaults the
cookie to non-Secure for HTTP. Staging and production default it to Secure.
Override `EDA_DEMO_SESSION_COOKIE_SECURE` for local HTTPS deployments; it cannot
be disabled in staging or production. This session endpoint is separate from
the OIDC-protected document and question APIs.

`POST /demo/documents` requires that session cookie and accepts one PDF in the
multipart `file` field. The API validates the PDF contents, caps each file at
5 MiB and 25 pages, and enforces five uploads and 75 uploaded pages per
session. It returns the indexed document ID, filename, page and chunk counts,
current usage, and remaining upload/page allowance. The request file bytes
are not saved as application documents, and the upload object is closed after
processing; extracted chunks are indexed in Qdrant under the server-assigned
`public-demo` tenant and the session's private group. The demo upload endpoint
does not use or change the Keycloak-protected document APIs.

`GET /demo/documents` uses the same session cookie and returns the three shared
sample documents plus only uploads registered to that session. Document
metadata is stored in the demo SQLite database, not discovered by scanning
Qdrant. Sample entries have `null` page-count and upload-time fields because
they are packaged TXT references rather than visitor uploads.

`POST /demo/questions` accepts the existing question JSON schema and returns a
grounded answer with citations. Retrieval is restricted to the shared
`public-demo` / `demo:sample` group and the current session's private group.
The session is limited to 20 accepted questions; provider failures still use
one question allowance. This endpoint reuses the configured answer service and
does not change authentication or filters on `POST /questions`.

The API seeds three fictional, read-only sample documents at startup using the
same ingestion, chunking, embedding, and Qdrant indexing pipeline as regular
documents. Samples use the trusted tenant `public-demo` and group
`demo:sample`; public demo retrieval combines that shared group with the
current session's private group. Stable document and chunk IDs make seeding
idempotent: existing chunks with matching content and trusted scope are left
untouched. The source TXT files are packaged with the application. Startup
therefore requires reachable Qdrant; the embedding model is loaded only when
missing or invalid sample chunks need indexing. The sample texts are fictional
and are not company policies.

## Extract a document

Authenticated `POST /documents/extract` accepts a multipart upload with a
`file` field and an optional `client_metadata` field containing a JSON object.
Supported formats are PDF, DOCX, TXT, and Markdown (`.md` or `.markdown`). TXT
and Markdown must be UTF-8 encoded.

The endpoint extracts and normalizes text in memory, then returns it to the
authenticated caller. It does not persist documents or perform OCR. Client
metadata remains explicitly untrusted.

The default maximum upload size is 10 MiB. Configure it using
`EDA_MAX_UPLOAD_SIZE_BYTES`.

Example:

```powershell
curl.exe -H "Authorization: Bearer $env:ACCESS_TOKEN" -F "file=@report.pdf" -F 'client_metadata={"department":"finance"}' http://127.0.0.1:8000/documents/extract
```

## RAG indexing and retrieval foundation

The service layer can chunk an `ExtractedDocument`, embed chunks, upsert them to
Qdrant, and retrieve semantically similar chunks. The flow is:

1. Use the existing extraction service to produce an `ExtractedDocument`.
2. `DocumentChunker` creates overlapping chunks while carrying document
   provenance and separate untrusted/trusted metadata.
3. `FastEmbedProvider` embeds passages and queries using the configured model.
4. `QdrantVectorStore` stores chunk text, vectors, and provenance payload.
5. `SemanticRetriever` returns ranked chunks and scores; it does not generate
   an LLM answer.

The indexing and retrieval services are exposed through the authenticated
upload and question endpoints below. Client metadata is stored separately and
must never be treated as trusted filter data. Qdrant's local development
container has no authentication or encryption by default; production
deployments must secure its network and credentials.

Use `create_rag_services(settings)` to compose the configured indexer and
retriever, and call `close()` on the returned service container when finished.

Install the Qdrant service separately for local development or use a secured
managed deployment. Configure the API URL and optional API key through
`EDA_QDRANT_URL` and `EDA_QDRANT_API_KEY`.

The default embedding model, `BAAI/bge-small-en-v1.5`, is an English local
baseline. Choose and evaluate a model for the actual document languages before
production; changing model or vector dimensions requires a collection migration.
Configure the model and vector dimensions with `EDA_EMBEDDING_MODEL_NAME` and
`EDA_EMBEDDING_DIMENSIONS`. The model is loaded lazily when the embedding
provider is first used.

## Grounded answer service

Stage 4 adds a service-only answer flow: the existing retriever supplies
evidence, the LLM returns structured claims with source IDs, and the service
validates those IDs before building citations from retrieved metadata. It
abstains without calling the LLM when retrieval returns no chunks. Each accepted
claim must cite at least one retrieved source. This reduces unsupported
responses, but an LLM can still misinterpret evidence; evaluate against
representative questions before production.

The default provider uses the OpenAI Responses API. Set `EDA_LLM_MODEL_NAME` to
the model/deployment you have access to and `EDA_LLM_API_KEY` from environment
configuration or a secret manager; never commit credentials. For Azure OpenAI,
set `EDA_LLM_PROVIDER=azure_openai` and `EDA_LLM_BASE_URL` to the resource's
`/openai/v1/` endpoint. To use Google Gemini, set
`EDA_LLM_PROVIDER=gemini`, `EDA_LLM_MODEL_NAME` to a Gemini model, and
`EDA_GEMINI_API_KEY` from environment configuration or a secret manager. The
Gemini key is separate from `EDA_LLM_API_KEY`. No LLM configuration is required
to start the existing health/extraction API.

Use `create_assistant_services(settings)` to compose the answerer with the RAG
services. Call `await services.close()` when finished.

## Upload, index, and ask

`POST /documents` accepts the same multipart fields as the extraction endpoint.
It extracts the document, assigns trusted tenant/owner metadata from the
verified token, indexes chunks, and returns `document_id`, `filename`, and
`chunk_count`. The answer endpoint is `POST /questions` with JSON containing a
`question` string. Its response is the grounded answer plus source citations.
Retrieval is always filtered by the caller's verified tenant and subject.

```powershell
curl.exe -H "Authorization: Bearer $env:ACCESS_TOKEN" -F "file=@report.pdf" -F 'client_metadata={"department":"finance"}' http://127.0.0.1:8000/documents

curl.exe -H "Authorization: Bearer $env:ACCESS_TOKEN" -H "Content-Type: application/json" -d '{"question":"What does the report say about expenses?"}' http://127.0.0.1:8000/questions
```

Indexing requires Qdrant and the configured embedding model. Question answering
also requires the LLM settings below. Service clients are created lazily and
closed with the FastAPI application.

## Configuration

Settings can be provided through environment variables or a `.env` file in the
working directory. Variables use the `EDA_` prefix:

| Variable | Default | Purpose |
| --- | --- | --- |
| `EDA_APP_NAME` | `Enterprise Document Assistant` | API title and health response name |
| `EDA_ENVIRONMENT` | `development` | Runtime environment (`development`, `test`, `staging`, or `production`) |
| `EDA_LOG_LEVEL` | `INFO` | Application log level |
| `EDA_HOST` | `127.0.0.1` | Address for the local server |
| `EDA_PORT` | `8000` | Port for the local server |
| `EDA_MAX_UPLOAD_SIZE_BYTES` | `10485760` | Maximum document upload size |
| `EDA_DEMO_MAX_UPLOAD_SIZE_BYTES` | `5242880` | Maximum public-demo upload size |
| `EDA_DEMO_SESSION_DB_PATH` | `data/demo-sessions.sqlite3` | SQLite database path for public demo sessions |
| `EDA_DEMO_SESSION_COOKIE_SECURE` | environment-based | Secure attribute for demo cookies; enabled by default in staging/production |
| `EDA_RAG_CHUNK_SIZE_CHARS` | `1600` | Maximum chunk size in characters |
| `EDA_RAG_CHUNK_OVERLAP_CHARS` | `200` | Character overlap between chunks |
| `EDA_RAG_RETRIEVAL_TOP_K` | `5` | Default number of retrieved chunks |
| `EDA_EMBEDDING_MODEL_NAME` | `BAAI/bge-small-en-v1.5` | FastEmbed model identifier |
| `EDA_EMBEDDING_DIMENSIONS` | `384` | Embedding vector dimensions |
| `EDA_QDRANT_URL` | `http://127.0.0.1:6333` | Qdrant server URL |
| `EDA_QDRANT_API_KEY` | unset | Optional Qdrant API key |
| `EDA_QDRANT_COLLECTION` | `enterprise_document_chunks` | Qdrant collection name |
| `EDA_LLM_PROVIDER` | `openai` | `openai`, `azure_openai`, or `gemini` |
| `EDA_LLM_MODEL_NAME` | unset | Model name or Azure deployment name for the selected provider |
| `EDA_LLM_BASE_URL` | unset | Optional API base URL; required for Azure OpenAI |
| `EDA_LLM_API_KEY` | unset | OpenAI or Azure OpenAI API key, loaded as a secret |
| `EDA_GEMINI_API_KEY` | unset | Google Gemini API key, loaded as a secret when `gemini` is selected |
| `EDA_LLM_TIMEOUT_SECONDS` | `30` | Provider request timeout |
| `EDA_LLM_MAX_RETRIES` | `1` | Bounded SDK retries |
| `EDA_LLM_MAX_CONTEXT_CHARS` | `20000` | Maximum retrieved evidence sent to the model |
| `EDA_LLM_MAX_OUTPUT_TOKENS` | `1200` | Maximum structured answer output |
| `EDA_AUTH_ISSUER` | unset | Required OIDC access-token issuer |
| `EDA_AUTH_AUDIENCE` | unset | Required API audience in access tokens |
| `EDA_AUTH_JWKS_URL` | unset | Trusted OIDC JSON Web Key Set URL |
| `EDA_AUTH_TENANT_CLAIM` | `tenant_id` | Verified token claim containing tenant ID |

Run the tests with:

```powershell
uv run pytest
```

The small offline RAG evaluation and authenticated API end-to-end test can be
run independently:

```powershell
uv run pytest tests/test_rag_evaluation.py tests/test_end_to_end.py
```

The evaluation uses synthetic documents, deterministic embeddings, and a mock
LLM. It checks retrieval recall, citation accuracy, evidence-supported claims,
and abstention against labeled cases; it does not measure live model quality.
Automated tests and CI never call an external identity provider or LLM. There
are no live-provider smoke tests in the default suite.

## Docker

Build the production image from the repository root:

```powershell
docker build --pull -t enterprise-document-assistant:local .
```

The multi-stage image installs from `uv.lock`, contains only production
dependencies, runs as a non-root user, and has a `/health` container
healthcheck. `.dockerignore` excludes local environments, tests, and `.env*`
files. No secret is passed during the build. Supply credentials at runtime
through an orchestrator secret store or a local, untracked `.env` file.

For local Docker testing, put Qdrant and the API on a user-defined Docker
network. Do not publish Qdrant's ports to the host:

```powershell
docker network create eda-private
docker volume create eda-qdrant-data
docker run -d --name eda-qdrant --network eda-private -v eda-qdrant-data:/qdrant/storage qdrant/qdrant:<APPROVED_VERSION>
docker run --rm --name eda-api --network eda-private -p 127.0.0.1:8000:8000 --env-file .env -e EDA_HOST=0.0.0.0 -e EDA_QDRANT_URL=http://eda-qdrant:6333 enterprise-document-assistant:local
```

Replace `<APPROVED_VERSION>` with the Qdrant release selected for your
deployment. The `.env` file is runtime-only and ignored by Git and Docker build
context; never put credentials in the Dockerfile or image. Keep the Qdrant
container on the private network without a `-p` option. Bind the local API port
to `127.0.0.1` as shown; production ingress and TLS belong at the deployment
platform.

For release builds, promote a verified base-image digest and rebuild regularly
to pick up security updates. Keep the uv and Python image references under the
same dependency-update and image-scanning process as application packages.

Use `/health` for liveness and `/ready` for orchestrator readiness probes.
Readiness checks JWKS and Qdrant connectivity plus required configuration, but
does not make a billable LLM request or guarantee that the configured model
provider will accept a request. FastEmbed may download its model on first use;
production deployments should prewarm or persist its model cache and allow
controlled outbound access.

## Continuous integration

`.github/workflows/ci.yml` runs on pushes, pull requests, and manual dispatch.
It installs the project Python with uv, validates `uv.lock`, installs locked
development dependencies, and runs the complete test suite. GitHub Actions
references are pinned, and CI requires no API keys or other repository
secrets. Live-provider smoke tests, if added later, must be opt-in and kept
outside this workflow and the default pytest run.