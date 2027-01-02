# Enterprise Document Assistant

**A grounded document Q&A demo built with FastAPI, React, Qdrant and configurable LLM providers.**

[Live frontend preview](https://enterprise-document-assistant.netlify.app)

> **Preview limitation:** Netlify hosts the frontend only. It does not host this
> repository's FastAPI backend, Qdrant, embedding model or LLM credentials.
> Document uploads and AI answers require the backend and supporting services
> to be running locally (or in a separately configured deployment). The live
> preview alone cannot provide end-to-end document processing.

![Enterprise Document Assistant dashboard](docs/screenshot/dashboard.png)

## What it does

Enterprise Document Assistant turns document text into a searchable evidence
source for question answering. The backend extracts and chunks text, creates
embeddings, retrieves relevant passages, and asks a configured language model
to draft claims supported by those passages. It validates citations against the
retrieved evidence and abstains when evidence is insufficient.

The browser demo connects to the backend's anonymous `/demo` API. A visitor can
try the included fictional sample documents or upload PDFs into an isolated
temporary session. The separate document and question APIs require a verified
OIDC access token.

## Features and workflow

- Upload PDF files to the public demo; list and search available documents.
- Extract document text, split it into overlapping chunks, embed the chunks
  with FastEmbed and index them in Qdrant.
- Ask questions about shared sample documents and the current session's
  uploads.
- Retrieve relevant evidence, generate a structured answer through OpenAI,
  Azure OpenAI or Google Gemini, then validate source IDs and build citations
  from retrieved document metadata.
- Abstain when no evidence is retrieved; reject unsupported citation IDs.
- Keep demo uploads and answers scoped to the visitor's server-side session.
- Use the existing dashboard's local browser preferences and conversation
  history; these are not an account-backed profile service.

Public demo limits are five PDF uploads, 5 MiB per file, 25 pages per file,
75 uploaded pages and 20 questions per session. A session expires after two
hours. Three fictional sample documents are seeded at backend startup.

## Dashboard navigation

The sidebar's **Documentation**, **Components** and **Tokens** pages describe
the actual backend workflow and frontend implementation. **Home** remains the
document workspace and assistant view. Team management is not connected to a
team service.

## Technology

| Technology | Role |
| --- | --- |
| Python 3.12+, FastAPI, Pydantic | API, request validation, configuration and typed service boundaries |
| PyJWT and OIDC JWKS | Validation of signed access tokens on protected endpoints |
| PyPDF and python-docx | PDF/DOCX text extraction; TXT and Markdown are decoded as UTF-8 |
| FastEmbed | Local text embeddings for semantic retrieval |
| Qdrant | Vector storage and similarity retrieval with trusted tenant/owner filters |
| OpenAI SDK, Google GenAI SDK | Structured answer generation through OpenAI-compatible/Azure OpenAI or Gemini providers |
| React 19, TypeScript, Vite | Dashboard and development server |
| Lucide React, Tailwind CSS 4 | Icons and utility-CSS integration; the dashboard also uses its own `App.css` styles |
| pytest, oxlint, TypeScript | Backend tests, frontend linting and frontend type/build checks |

This project composes its own extraction, RAG and answer services; it does not
use LangChain or LangGraph.

## Architecture

```mermaid
flowchart LR
    Browser["React + TypeScript dashboard"] -->|"/demo, same-origin"| API["FastAPI"]
    API --> Session["SQLite demo session registry"]
    API --> Extract["Document extraction"]
    Extract --> Chunk["Chunking"]
    Chunk --> Embed["FastEmbed"]
    Embed --> Qdrant["Qdrant vector store"]
    Question["Visitor question"] --> API
    API --> Retrieve["Semantic retrieval with trusted scope filters"]
    Retrieve <--> Qdrant
    Retrieve --> Answer["Grounded answer service"]
    Answer --> LLM["OpenAI / Azure OpenAI / Gemini"]
    LLM --> Validate["Validate claims and source IDs"]
    Validate -->|answer + citations| Browser
    OIDC["OIDC provider / JWKS"] -. protected API routes .-> API
```

In local development, Vite proxies `/demo` to `http://127.0.0.1:8000` by
default. The browser does not call Qdrant or the LLM provider directly.

## Project layout

```text
.
├── frontend/
│   ├── src/
│   │   ├── components/     # Dashboard, sidebar, assistant, settings and shared UI
│   │   ├── services/       # Typed same-origin demo API client
│   │   ├── hooks/          # Browser-persisted state helper
│   │   ├── App.tsx         # Navigation and application composition
│   │   └── App.css         # Dashboard styling and color variables
│   ├── server.js           # Optional loopback static server and /demo proxy
│   └── package.json
├── src/enterprise_document_assistant/
│   ├── api/                # FastAPI routes, runtime and lifecycle
│   ├── core/               # Settings, OIDC verification, errors and logging
│   ├── models/             # Pydantic API, document and answer models
│   ├── rag/                # Indexing, retrieval, citation validation and composition
│   ├── services/           # Ingestion, chunking, embeddings, LLM and demo sessions
│   └── data/demo_samples/  # Fictional sample document sources
├── tests/                  # Unit, API, end-to-end and offline RAG evaluation tests
├── docs/screenshot/        # Dashboard screenshot
├── pyproject.toml
└── uv.lock
```

## Prerequisites

- Windows 10/11 with PowerShell 5.1 or later.
- Python 3.12 or later and [uv](https://docs.astral.sh/uv/).
- Node.js `^20.19.0` or `>=22.12.0` (Vite requirement) and npm.
- Docker Desktop for local Qdrant, or a reachable Qdrant deployment.
- An API key and model name for the selected LLM provider to use answer
  generation.
- OIDC issuer, audience and JWKS endpoint only if using the protected
  document/question API or `/ready`.

## Local development (Windows PowerShell)

Clone the repository and install its locked dependencies:

```powershell
cd enterprise-document-assistant
uv sync --group dev
cd frontend
npm.cmd ci
cd ..
```

Start Qdrant in Docker. Its port is published to loopback only:

```powershell
docker volume create eda-qdrant-data
docker run -d --name eda-qdrant -p 127.0.0.1:6333:6333 -v eda-qdrant-data:/qdrant/storage qdrant/qdrant
```

In a second PowerShell window, configure the LLM and start the API. Select one
provider; set its key in your local environment or secret manager, never in
source code. `EDA_LLM_MODEL_NAME` is required and has **no default**. For
Gemini, use a model name available to your Gemini API account.

```powershell
$env:EDA_LLM_PROVIDER = "gemini"  # openai, azure_openai, or gemini
$env:EDA_LLM_MODEL_NAME = "<model name or Azure deployment name>"
$env:EDA_QDRANT_URL = "http://127.0.0.1:6333"
# Set EDA_GEMINI_API_KEY through your local secret manager/environment.
uv run enterprise-document-assistant
```

For OpenAI, provide `EDA_LLM_API_KEY`; for Gemini, provide
`EDA_GEMINI_API_KEY`. Azure OpenAI also requires `EDA_LLM_BASE_URL` pointing to
the resource's `/openai/v1/` endpoint. The app reads `EDA_` variables from the
process environment or a local `.env` file in the current working directory.
Keep `.env` untracked and do not put credentials in the README or frontend.

In a third PowerShell window, run the frontend:

```powershell
cd frontend
$env:VITE_DEMO_API_TARGET = "http://127.0.0.1:8000"
npm.cmd run dev -- --host 127.0.0.1
```

Open the Vite URL printed in the terminal (normally
`http://127.0.0.1:5173`). The Vite proxy target defaults to
`http://127.0.0.1:8000`; `VITE_DEMO_API_TARGET` overrides it for local setups.
The API listens on `http://127.0.0.1:8000` by default. Its startup seeds the
sample documents, so Qdrant must be reachable; FastEmbed may download its
embedding model on first use.

Stop Qdrant with `docker stop eda-qdrant`; restart it with
`docker start eda-qdrant`. The SQLite demo session database defaults to
`data/demo-sessions.sqlite3`.

## Environment configuration

All backend settings use the `EDA_` prefix. Defaults below come from
`core/config.py`; secret values are intentionally not included.

| Variable | Default | Purpose |
| --- | --- | --- |
| `EDA_APP_NAME` | `Enterprise Document Assistant` | API title and health response name |
| `EDA_ENVIRONMENT` | `development` | Runtime environment; demo cookies default Secure in staging/production |
| `EDA_LOG_LEVEL` | `INFO` | Application log level |
| `EDA_HOST` / `EDA_PORT` | `127.0.0.1` / `8000` | API bind address and port |
| `EDA_QDRANT_URL` | `http://127.0.0.1:6333` | Qdrant endpoint |
| `EDA_QDRANT_API_KEY` | unset | Optional Qdrant credential |
| `EDA_QDRANT_COLLECTION` | `enterprise_document_chunks` | Vector collection |
| `EDA_EMBEDDING_MODEL_NAME` | `BAAI/bge-small-en-v1.5` | FastEmbed model |
| `EDA_EMBEDDING_DIMENSIONS` | `384` | Vector dimension; changing it requires a collection migration |
| `EDA_RAG_CHUNK_SIZE_CHARS` / `EDA_RAG_CHUNK_OVERLAP_CHARS` | `1600` / `200` | Chunk size and overlap |
| `EDA_RAG_RETRIEVAL_TOP_K` | `5` | Maximum retrieved chunks |
| `EDA_LLM_PROVIDER` | `openai` | `openai`, `azure_openai` or `gemini` |
| `EDA_LLM_MODEL_NAME` | unset | Required model/deployment name for the selected provider; no application default |
| `EDA_LLM_API_KEY` | unset | OpenAI or Azure OpenAI secret |
| `EDA_GEMINI_API_KEY` | unset | Gemini secret, used when provider is `gemini` |
| `EDA_LLM_BASE_URL` | unset | Azure OpenAI `/openai/v1/` endpoint |
| `EDA_LLM_TIMEOUT_SECONDS` / `EDA_LLM_MAX_RETRIES` | `30` / `1` | Provider timeout and bounded retries |
| `EDA_LLM_MAX_CONTEXT_CHARS` / `EDA_LLM_MAX_OUTPUT_TOKENS` | `20000` / `1200` | Answer context and output limits |
| `EDA_MAX_UPLOAD_SIZE_BYTES` | `10485760` | Authenticated extraction/index upload limit (10 MiB) |
| `EDA_DEMO_MAX_UPLOAD_SIZE_BYTES` | `5242880` | Demo PDF upload limit (5 MiB) |
| `EDA_DEMO_SESSION_DB_PATH` | `data/demo-sessions.sqlite3` | Demo session and document registry |
| `EDA_DEMO_SESSION_COOKIE_SECURE` | environment-based | Demo cookie Secure attribute; cannot be disabled in staging/production |
| `EDA_AUTH_ISSUER` | unset | OIDC issuer |
| `EDA_AUTH_AUDIENCE` | unset | Expected API audience |
| `EDA_AUTH_JWKS_URL` | unset | OIDC signing-key endpoint |
| `EDA_AUTH_TENANT_CLAIM` | `tenant_id` | Verified token claim containing tenant ID |

Set all of `EDA_AUTH_ISSUER`, `EDA_AUTH_AUDIENCE` and `EDA_AUTH_JWKS_URL`
together to enable OIDC-protected routes. Issuer and JWKS URLs must use HTTPS
outside local development/test.

## API overview, authentication and isolation

FastAPI's interactive API documentation is available at
`http://127.0.0.1:8000/docs`.

| Method and path | Access | Purpose |
| --- | --- | --- |
| `GET /health` | Public | Liveness check |
| `GET /ready` | Configuration-dependent | Checks auth configuration, answer configuration, OIDC JWKS reachability and Qdrant connectivity; does not make an LLM request |
| `POST /documents/extract` | OIDC bearer token | Extract text from PDF, DOCX, TXT or Markdown without indexing |
| `POST /documents` | OIDC bearer token | Extract and index a document; trusted tenant and owner are derived from verified claims |
| `POST /questions` | OIDC bearer token | Ask a question against the caller's tenant/owner-scoped evidence |
| `POST /demo/sessions` | Public | Create a two-hour anonymous session and set an HttpOnly cookie |
| `GET /demo/documents` | Demo session cookie | List shared samples and that session's uploaded documents |
| `POST /demo/documents` | Demo session cookie | Upload and index a PDF for that session |
| `POST /demo/questions` | Demo session cookie | Ask a question against shared samples and that session's uploads |

The protected endpoints validate OIDC signature, issuer, audience, expiry,
subject and configured tenant claim. Retrieval applies trusted tenant and
owner filters; caller-provided metadata is not used as authorization.

The demo API is separate from OIDC. It uses a random, server-validated token in
an HttpOnly, SameSite=Strict cookie scoped to `/demo`; the token is not returned
in the response body. Demo uploads are indexed under a shared demo tenant with
a unique group for each session. Demo questions can retrieve only shared
samples and that session's group. Expired demo session metadata is stored in
SQLite, and indexed Qdrant vectors require separate operational cleanup.

## Checks and tests

From the repository root, run the complete backend suite:

```powershell
uv run pytest
```

Run the offline RAG evaluation and end-to-end API test separately:

```powershell
uv run pytest tests/test_rag_evaluation.py tests/test_end_to_end.py
```

Frontend checks:

```powershell
cd frontend
npm.cmd run lint
npm.cmd run build
```

Tests use synthetic documents, deterministic embeddings and mock providers;
they do not call live identity or LLM services. The RAG evaluation checks
retrieval, citation accuracy, evidence support and abstention, not live model
quality.

## Limitations and next steps

- The Netlify deployment is a frontend preview, not a hosted API or AI service.
- The public demo supports PDF uploads only; extraction is text-based and does
  not perform OCR.
- Demo quotas are per session, not a global abuse-control or rate-limit
  mechanism. Use non-sensitive demo documents.
- Session expiration does not itself remove indexed vectors from Qdrant.
- The demo uses fictional samples; it is not connected to a real enterprise
  identity, team directory or administrative ACL system.
- Browser conversation/profile/preferences state is local to that browser.
- The default embedding model is an English baseline. Evaluate language,
  retrieval quality, latency, cost and retention policies before production.

Potential follow-up work includes global abuse controls, a vector-retention
cleanup process, OCR for scanned files, production deployment automation,
representative retrieval evaluations and an integrated enterprise identity
and access-management experience.
