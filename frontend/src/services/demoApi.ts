export interface DemoUsage {
  uploads: number
  uploaded_pages: number
  questions: number
}

export interface DemoLimits {
  max_uploads_per_session: number
  max_file_size_bytes: number
  max_pages_per_file: number
  max_pages_per_session: number
  max_questions_per_session: number
}

export interface DemoRemaining {
  uploads: number
  pages: number
  questions: number
}

export interface DemoSessionSnapshot {
  limits: DemoLimits
  usage: DemoUsage
  remaining: DemoRemaining
}

export interface DemoSessionResponse extends DemoSessionSnapshot {
  expires_at: string
  expires_in_seconds: number
}

export interface DemoDocument {
  document_id: string
  filename: string
  page_count: number | null
  chunk_count: number
  uploaded_at: string | null
  source: 'sample' | 'upload'
}

export interface DemoDocumentListResponse extends DemoSessionSnapshot {
  documents: DemoDocument[]
}

export interface DemoDocumentUploadResponse extends DemoSessionSnapshot {
  document_id: string
  filename: string
  page_count: number
  chunk_count: number
}

export interface GroundedAnswer {
  answer: string
  insufficient_evidence: boolean
  citations: Array<{
    source_id: string
    filename: string
    document_id: string
    chunk_number: number
  }>
}

export type DemoQuestionResponse = GroundedAnswer & DemoSessionSnapshot

export class DemoApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(
    status: number,
    code: string,
    message: string,
  ) {
    super(message)
    this.status = status
    this.code = code
    this.name = 'DemoApiError'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function invalidResponse(): DemoApiError {
  return new DemoApiError(
    502,
    'invalid_demo_api_response',
    'The demo API returned an unexpected response.',
  )
}

function stringValue(value: unknown): string {
  if (typeof value !== 'string') throw invalidResponse()
  return value
}

function numberValue(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw invalidResponse()
  }
  return value
}

function nullableNumber(value: unknown): number | null {
  return value === null ? null : numberValue(value)
}

function nullableString(value: unknown): string | null {
  return value === null ? null : stringValue(value)
}

function parseUsage(value: unknown): DemoUsage {
  if (!isRecord(value)) throw invalidResponse()
  return {
    uploads: numberValue(value.uploads),
    uploaded_pages: numberValue(value.uploaded_pages),
    questions: numberValue(value.questions),
  }
}

function parseRemaining(value: unknown): DemoRemaining {
  if (!isRecord(value)) throw invalidResponse()
  return {
    uploads: numberValue(value.uploads),
    pages: numberValue(value.pages),
    questions: numberValue(value.questions),
  }
}

function parseLimits(value: unknown): DemoLimits {
  if (!isRecord(value)) throw invalidResponse()
  return {
    max_uploads_per_session: numberValue(value.max_uploads_per_session),
    max_file_size_bytes: numberValue(value.max_file_size_bytes),
    max_pages_per_file: numberValue(value.max_pages_per_file),
    max_pages_per_session: numberValue(value.max_pages_per_session),
    max_questions_per_session: numberValue(value.max_questions_per_session),
  }
}

function parseSnapshot(value: unknown): DemoSessionSnapshot {
  if (!isRecord(value)) throw invalidResponse()
  return {
    limits: parseLimits(value.limits),
    usage: parseUsage(value.usage),
    remaining: parseRemaining(value.remaining),
  }
}

function parseSession(value: unknown): DemoSessionResponse {
  if (!isRecord(value)) throw invalidResponse()
  return {
    ...parseSnapshot(value),
    expires_at: stringValue(value.expires_at),
    expires_in_seconds: numberValue(value.expires_in_seconds),
  }
}

function parseDocument(value: unknown): DemoDocument {
  if (!isRecord(value)) throw invalidResponse()
  if (value.source !== 'sample' && value.source !== 'upload') {
    throw invalidResponse()
  }
  return {
    document_id: stringValue(value.document_id),
    filename: stringValue(value.filename),
    page_count: nullableNumber(value.page_count),
    chunk_count: numberValue(value.chunk_count),
    uploaded_at: nullableString(value.uploaded_at),
    source: value.source,
  }
}

function parseDocumentList(value: unknown): DemoDocumentListResponse {
  if (!isRecord(value) || !Array.isArray(value.documents)) {
    throw invalidResponse()
  }
  return {
    ...parseSnapshot(value),
    documents: value.documents.map(parseDocument),
  }
}

function parseUpload(value: unknown): DemoDocumentUploadResponse {
  if (!isRecord(value)) throw invalidResponse()
  return {
    ...parseSnapshot(value),
    document_id: stringValue(value.document_id),
    filename: stringValue(value.filename),
    page_count: numberValue(value.page_count),
    chunk_count: numberValue(value.chunk_count),
  }
}

function parseAnswer(value: unknown): DemoQuestionResponse {
  if (
    !isRecord(value) ||
    typeof value.insufficient_evidence !== 'boolean' ||
    !Array.isArray(value.citations)
  ) {
    throw invalidResponse()
  }
  const citations = value.citations.map((citation) => {
    if (!isRecord(citation)) throw invalidResponse()
    return {
      source_id: stringValue(citation.source_id),
      filename: stringValue(citation.filename),
      document_id: stringValue(citation.document_id),
      chunk_number: numberValue(citation.chunk_number),
    }
  })
  return {
    ...parseSnapshot(value),
    answer: stringValue(value.answer),
    insufficient_evidence: value.insufficient_evidence,
    citations,
  }
}

function parseApiError(value: unknown, status: number): DemoApiError {
  if (isRecord(value) && isRecord(value.error)) {
    return new DemoApiError(
      status,
      typeof value.error.code === 'string'
        ? value.error.code
        : 'demo_api_error',
      typeof value.error.message === 'string'
        ? value.error.message
        : 'The demo API request failed.',
    )
  }
  return new DemoApiError(
    status,
    'demo_api_error',
    `The demo API request failed (${status}).`,
  )
}

async function requestJson<T>(
  path: string,
  init: RequestInit,
  parse: (value: unknown) => T,
): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { ...init, credentials: 'include' })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new DemoApiError(
      0,
      'network_error',
      'Could not reach the public demo API. Check the backend connection and try again.',
    )
  }

  let body: unknown
  try {
    body = await response.json()
  } catch {
    if (!response.ok) {
      throw new DemoApiError(
        response.status,
        'demo_api_error',
        `The demo API returned an unreadable error response (HTTP ${response.status}).`,
      )
    }
    throw invalidResponse()
  }
  if (!response.ok) throw parseApiError(body, response.status)
  return parse(body)
}

export function createDemoSession(): Promise<DemoSessionResponse> {
  return requestJson(
    '/demo/sessions',
    { method: 'POST' },
    parseSession,
  )
}

export function listDemoDocuments(): Promise<DemoDocumentListResponse> {
  return requestJson('/demo/documents', { method: 'GET' }, parseDocumentList)
}

export function uploadDemoDocument(
  file: File,
): Promise<DemoDocumentUploadResponse> {
  const formData = new FormData()
  formData.append('file', file)
  return requestJson(
    '/demo/documents',
    { method: 'POST', body: formData },
    parseUpload,
  )
}

export function askDemoQuestion(question: string): Promise<DemoQuestionResponse> {
  return requestJson(
    '/demo/questions',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    },
    parseAnswer,
  )
}
