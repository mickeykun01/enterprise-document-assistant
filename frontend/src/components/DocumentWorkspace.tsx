import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  Check,
  ChevronRight,
  FileText,
  LoaderCircle,
  Menu,
  MoreHorizontal,
  Plus,
  Search,
  Upload,
  X,
} from 'lucide-react'
import type { ChangeEvent, DragEvent } from 'react'
import type { DocumentRecord, NavigationItem } from '../types'
import { Button } from './ui/Button'
import { Dialog } from './ui/Dialog'

interface DocumentWorkspaceProps {
  activeNavigation: NavigationItem
  documents: DocumentRecord[]
  error: string
  canRetry: boolean
  isLoadingDocuments: boolean
  isUploading: boolean
  language: string
  requestedDocumentId: string | null
  timeZone: string
  usage: {
    uploadsUsed: number
    uploadLimit: number
    pagesUsed: number
    pageLimit: number
    questionsRemaining: number
    questionLimit: number
    maxFileSizeBytes: number
    maxPagesPerFile: number
  } | null
  onClearRequestedDocument: () => void
  onDismissError: () => void
  onMobileNavigationToggle: () => void
  onRetry: () => void
  onUpload: (files: File[], category: string) => void
}

type StatusFilter = 'All statuses' | DocumentRecord['status']
type SortOrder =
  | 'Newest first'
  | 'Oldest first'
  | 'Name A–Z'
  | 'Name Z–A'
  | 'Most pages'
  | 'Fewest pages'

function formatAddedDate(timestamp: number | null, language: string, timeZone: string) {
  if (timestamp === null) return 'Shared'
  const localeByLanguage: Record<string, string> = {
    English: 'en',
    French: 'fr',
    German: 'de',
    Spanish: 'es',
  }
  const relativeDateLabels: Record<string, { today: string; yesterday: string }> = {
    English: { today: 'Today', yesterday: 'Yesterday' },
    French: { today: "Aujourd'hui", yesterday: 'Hier' },
    German: { today: 'Heute', yesterday: 'Gestern' },
    Spanish: { today: 'Hoy', yesterday: 'Ayer' },
  }
  const locale = localeByLanguage[language] ?? 'en'
  const relativeLabels = relativeDateLabels[language] ?? relativeDateLabels.English
  const dayFormatter = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
  const keyFor = (value: number) => dayFormatter.format(value)
  const todayKey = keyFor(Date.now())
  const yesterdayKey = keyFor(Date.now() - 24 * 60 * 60 * 1000)

  if (keyFor(timestamp) === todayKey) return relativeLabels.today
  if (keyFor(timestamp) === yesterdayKey) return relativeLabels.yesterday
  return new Intl.DateTimeFormat(locale, {
    timeZone,
    month: 'short',
    day: 'numeric',
    year:
      new Date(timestamp).getFullYear() === new Date().getFullYear()
        ? undefined
        : 'numeric',
  }).format(new Date(timestamp))
}

function DocumentIcon({ extension }: { extension: string }) {
  return (
    <span className={`document-icon document-icon--${extension.toLowerCase()}`}>
      <FileText aria-hidden="true" size={16} strokeWidth={1.8} />
    </span>
  )
}

function DocumentStatus({ document }: { document: DocumentRecord }) {
  const statusClass = document.status.toLowerCase()
  const label =
    document.status === 'Indexed'
      ? 'Indexed'
      : document.status === 'Processing'
        ? 'Processing'
        : 'Failed'

  return (
    <div className="document-status-wrap">
      <span className={`status-pill status-pill--${statusClass}`}>
        {document.status === 'Indexed' ? (
          <Check aria-hidden="true" size={10} strokeWidth={2.5} />
        ) : document.status === 'Processing' ? (
          <LoaderCircle aria-hidden="true" className="spin" size={10} />
        ) : (
          <AlertCircle aria-hidden="true" size={10} />
        )}
        {label}
      </span>
      {document.status === 'Processing' && (
        <span
          aria-label={`Simulated processing ${document.progress}%`}
          className="document-progress-track"
        >
          <span style={{ width: `${document.progress}%` }} />
        </span>
      )}
    </div>
  )
}

function categoryForNavigation(activeNavigation: NavigationItem) {
  return activeNavigation === 'Home' || activeNavigation === 'Settings' || activeNavigation === 'Team'
    ? 'Documentation'
    : activeNavigation
}

export function DocumentWorkspace({
  activeNavigation,
  documents,
  error,
  canRetry,
  isLoadingDocuments,
  isUploading,
  language,
  requestedDocumentId,
  timeZone,
  usage,
  onClearRequestedDocument,
  onDismissError,
  onMobileNavigationToggle,
  onRetry,
  onUpload,
}: DocumentWorkspaceProps) {
  const fileInput = useRef<HTMLInputElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [searchText, setSearchText] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('All statuses')
  const [sortOrder, setSortOrder] = useState<SortOrder>('Newest first')
  const [actionMenuId, setActionMenuId] = useState<string | null>(null)
  const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null)

  useEffect(() => {
    if (!actionMenuId) return
    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setActionMenuId(null)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setActionMenuId(null)
    }
    document.addEventListener('pointerdown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [actionMenuId])

  const filteredDocuments = useMemo(() => {
    const category = categoryForNavigation(activeNavigation)
    const filtered = documents.filter((document) => {
      const matchesCategory =
        activeNavigation === 'Home' ||
        activeNavigation === 'Settings' ||
        activeNavigation === 'Team' ||
        activeNavigation === 'Urgent' ||
        activeNavigation === 'Reviewed' ||
        document.category.toLowerCase() === category.toLowerCase()
      const matchesTag =
        activeNavigation !== 'Urgent' &&
        activeNavigation !== 'Reviewed'
          ? true
          : document.tags.some(
              (tag) => tag.toLowerCase() === activeNavigation.toLowerCase(),
            )
      const matchesStatus =
        statusFilter === 'All statuses' || document.status === statusFilter
      const query = searchText.trim().toLowerCase()
      const matchesSearch =
        !query ||
        document.name.toLowerCase().includes(query) ||
        document.category.toLowerCase().includes(query)
      return matchesCategory && matchesTag && matchesStatus && matchesSearch
    })

    return filtered.sort((left, right) => {
      switch (sortOrder) {
        case 'Oldest first':
          return (left.addedAt ?? 0) - (right.addedAt ?? 0)
        case 'Name A–Z':
          return left.name.localeCompare(right.name)
        case 'Name Z–A':
          return right.name.localeCompare(left.name)
        case 'Most pages':
          return (right.pageCount ?? 0) - (left.pageCount ?? 0)
        case 'Fewest pages':
          return (left.pageCount ?? 0) - (right.pageCount ?? 0)
        default:
          return (right.addedAt ?? 0) - (left.addedAt ?? 0)
      }
    })
  }, [activeNavigation, documents, searchText, sortOrder, statusFilter])

  const selectFiles = (event: ChangeEvent<HTMLInputElement>) => {
    onUpload(
      Array.from(event.currentTarget.files ?? []),
      categoryForNavigation(activeNavigation),
    )
    event.currentTarget.value = ''
  }

  const dropFiles = (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault()
    setIsDragging(false)
    onUpload(Array.from(event.dataTransfer.files), categoryForNavigation(activeNavigation))
  }

  const title =
    activeNavigation === 'Home'
      ? 'Upload Knowledge'
      : activeNavigation === 'Urgent' || activeNavigation === 'Reviewed'
        ? `${activeNavigation} documents`
        : activeNavigation === 'Q3_Assets'
          ? 'Q3 Assets'
          : activeNavigation

  const activeDocument =
    documents.find((document) => document.id === selectedDocumentId) ??
    documents.find((document) => document.id === requestedDocumentId) ??
    null
  const closeDetails = () => {
    setSelectedDocumentId(null)
    if (requestedDocumentId) onClearRequestedDocument()
  }

  return (
    <section aria-label="Document workspace" className="workspace-panel">
      <header className="workspace-heading">
        <Button
          aria-label="Open navigation"
          className="mobile-menu-button"
          onClick={onMobileNavigationToggle}
          size="icon"
          title="Open navigation"
          type="button"
        >
          <Menu aria-hidden="true" size={17} />
        </Button>
        <div>
          <h1>{title}</h1>
          <p>Manage your team's documents and knowledge.</p>
        </div>
      </header>

      <div className="demo-notice">
        <span aria-hidden="true" />
        Public demo connected · PDFs are indexed to this temporary session.
      </div>

      <input
        aria-label="Choose PDF documents"
        accept=".pdf,application/pdf"
        className="visually-hidden"
        disabled={isUploading}
        multiple
        onChange={selectFiles}
        ref={fileInput}
        type="file"
      />
      <button
        className={`upload-dropzone${isDragging ? ' upload-dropzone--active' : ''}`}
        disabled={isUploading}
        onClick={() => fileInput.current?.click()}
        onDragEnter={(event) => {
          event.preventDefault()
          setIsDragging(true)
        }}
        onDragLeave={(event) => {
          event.preventDefault()
          if (
            !event.currentTarget.contains(event.relatedTarget as Node | null)
          ) {
            setIsDragging(false)
          }
        }}
        onDragOver={(event) => event.preventDefault()}
        onDrop={dropFiles}
        type="button"
      >
        <span className="upload-icon">
          {isUploading ? (
            <LoaderCircle aria-hidden="true" className="spin" size={16} />
          ) : (
            <Upload aria-hidden="true" size={16} />
          )}
        </span>
        <strong>
          {isUploading
            ? 'Uploading and indexing PDF…'
            : 'Click to upload or drag and drop'}
        </strong>
        <span>
          {usage
            ? `PDF only · Max ${(usage.maxFileSizeBytes / (1024 * 1024)).toFixed(1)} MB, ${usage.maxPagesPerFile} pages per file`
            : 'PDF only · Checking server limits…'}
        </span>
      </button>

      {error && (
        <div className="upload-error" role="alert">
          <AlertCircle aria-hidden="true" size={15} />
          <span>{error}</span>
          {canRetry && (
            <button
              className="upload-retry-button"
              onClick={onRetry}
              title="Retry loading demo documents"
              type="button"
            >
              Retry
            </button>
          )}
          <button
            aria-label="Dismiss upload error"
            onClick={onDismissError}
            title="Dismiss error"
            type="button"
          >
            <X aria-hidden="true" size={14} />
          </button>
        </div>
      )}

      <div aria-label="Demo session usage" className="demo-usage">
        <span>
          <strong>
            {usage ? `${usage.uploadsUsed}/${usage.uploadLimit}` : '—'}
          </strong>{' '}
          uploads
        </span>
        <span>
          <strong>
            {usage ? `${usage.pagesUsed}/${usage.pageLimit}` : '—'}
          </strong>{' '}
          pages
        </span>
        <span>
          <strong>
            {usage
              ? `${usage.questionsRemaining}/${usage.questionLimit}`
              : '—'}
          </strong>{' '}
          questions left
        </span>
      </div>

      <div className="knowledge-heading">
        <div className="breadcrumb">
          <span>{activeNavigation === 'Home' ? 'Home' : activeNavigation}</span>
          <ChevronRight aria-hidden="true" size={13} />
          <strong>Knowledge Base</strong>
        </div>
        <div className="knowledge-actions">
          <Button
            className="add-document-button"
            onClick={() => fileInput.current?.click()}
            size="small"
            title="Add a document"
            variant="primary"
            disabled={isUploading}
            type="button"
          >
            <Plus aria-hidden="true" size={14} />
            Add New
          </Button>
        </div>
      </div>

      <div className="document-toolbar">
        <label className="document-search">
          <Search aria-hidden="true" size={14} />
          <span className="visually-hidden">Search documents</span>
          <input
            onChange={(event) => setSearchText(event.currentTarget.value)}
            placeholder="Search documents"
            type="search"
            value={searchText}
          />
          {searchText && (
            <button
              aria-label="Clear document search"
              onClick={() => setSearchText('')}
              title="Clear search"
              type="button"
            >
              <X aria-hidden="true" size={13} />
            </button>
          )}
        </label>
        <label className="toolbar-select">
          <span className="visually-hidden">Filter by status</span>
          <select
            onChange={(event) =>
              setStatusFilter(event.currentTarget.value as StatusFilter)
            }
            value={statusFilter}
          >
            <option>All statuses</option>
            <option>Processing</option>
            <option>Indexed</option>
            <option>Failed</option>
          </select>
        </label>
        <label className="toolbar-select toolbar-sort">
          <span className="visually-hidden">Sort documents</span>
          <select
            onChange={(event) => setSortOrder(event.currentTarget.value as SortOrder)}
            value={sortOrder}
          >
            <option>Newest first</option>
            <option>Oldest first</option>
            <option>Name A–Z</option>
            <option>Name Z–A</option>
            <option>Most pages</option>
            <option>Fewest pages</option>
          </select>
        </label>
      </div>

      <div className="document-table-wrap">
        <table className="document-table">
          <thead>
            <tr>
              <th scope="col">File Name</th>
              <th scope="col">Status</th>
              <th scope="col">Added</th>
              <th scope="col">Pages</th>
              <th aria-label="Document actions" scope="col" />
            </tr>
          </thead>
          <tbody>
            {isLoadingDocuments && (
              <tr>
                <td className="empty-documents" colSpan={5}>
                  <LoaderCircle aria-hidden="true" className="spin" size={17} />
                  <span>Loading demo documents…</span>
                </td>
              </tr>
            )}
            {!isLoadingDocuments && filteredDocuments.map((document) => (
              <tr key={document.id}>
                <td>
                  <button
                    className="document-open-button"
                    onClick={() => setSelectedDocumentId(document.id)}
                    title={`View details for ${document.name}`}
                    type="button"
                  >
                    <DocumentIcon extension={document.extension} />
                    <span className="document-name" title={document.name}>
                      {document.name}
                    </span>
                  </button>
                </td>
                <td>
                  <DocumentStatus document={document} />
                </td>
                <td className="document-meta">
                  {formatAddedDate(document.addedAt, language, timeZone)}
                </td>
                <td className="document-meta document-size">
                  {document.pageCount === null
                    ? '—'
                    : `${document.pageCount} ${document.pageCount === 1 ? 'page' : 'pages'}`}
                </td>
                <td className="document-action-cell">
                  <div className="document-action-wrap" ref={actionMenuId === document.id ? menuRef : null}>
                    <Button
                      aria-expanded={actionMenuId === document.id}
                      aria-label={`Actions for ${document.name}`}
                      className="document-action-button"
                      onClick={() =>
                        setActionMenuId((current) =>
                          current === document.id ? null : document.id,
                        )
                      }
                      size="icon"
                      title="Document actions"
                      type="button"
                    >
                      <MoreHorizontal aria-hidden="true" size={15} />
                    </Button>
                    {actionMenuId === document.id && (
                      <div className="document-action-menu" role="menu">
                        <button
                          onClick={() => {
                            setSelectedDocumentId(document.id)
                            setActionMenuId(null)
                          }}
                          role="menuitem"
                          type="button"
                        >
                          View details
                        </button>
                        <button
                          className="menu-item-danger"
                          disabled
                          role="menuitem"
                          title="Document deletion is not available in the public demo API."
                          type="button"
                        >
                          Remove unavailable
                        </button>
                      </div>
                    )}
                  </div>
                </td>
              </tr>
            ))}
            {!isLoadingDocuments && filteredDocuments.length === 0 && (
              <tr>
                <td className="empty-documents" colSpan={5}>
                  <FileText aria-hidden="true" size={19} />
                  <strong>
                    {documents.length === 0
                      ? 'No documents yet'
                      : 'No documents match these filters'}
                  </strong>
                  <span>
                    {documents.length === 0
                      ? 'Upload a PDF to add it to this session.'
                      : 'Try a different search or status filter.'}
                  </span>
                  {documents.length === 0 && (
                    <Button
                      onClick={() => fileInput.current?.click()}
                      size="small"
                      variant="subtle"
                      disabled={isUploading}
                      type="button"
                    >
                      <Plus aria-hidden="true" size={13} />
                      Add a document
                    </Button>
                  )}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {activeDocument && (
        <Dialog
          description="Metadata returned by the public demo API. Uploaded PDF content is indexed for this session."
          onClose={closeDetails}
          title={activeDocument.name}
        >
          <div className="document-detail-content">
            <DocumentIcon extension={activeDocument.extension} />
            <div className="document-detail-grid">
              <span>Type</span>
              <strong>{activeDocument.extension}</strong>
              <span>Pages</span>
              <strong>
                {activeDocument.pageCount === null
                  ? 'Not applicable'
                  : activeDocument.pageCount}
              </strong>
              <span>Chunks</span>
              <strong>{activeDocument.chunkCount}</strong>
              <span>Added</span>
              <strong>
                {formatAddedDate(activeDocument.addedAt, language, timeZone)}
              </strong>
              <span>Category</span>
              <strong>{activeDocument.category}</strong>
              <span>Source</span>
              <strong>
                {activeDocument.source === 'sample'
                  ? 'Shared sample'
                  : 'This session'}
              </strong>
              <span>Status</span>
              <strong>
                {activeDocument.status === 'Indexed'
                  ? 'Indexed'
                  : activeDocument.status}
              </strong>
            </div>
            <p className="document-preview-note">
              File size and content preview are not provided by the document-list API.
            </p>
          </div>
          <div className="dialog-actions">
            <Button onClick={closeDetails} size="small" variant="subtle" type="button">
              Close
            </Button>
          </div>
        </Dialog>
      )}

    </section>
  )
}
