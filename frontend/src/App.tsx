import { useCallback, useEffect, useRef, useState } from 'react'
import { CheckCircle2, X, XCircle } from 'lucide-react'
import { AssistantPanel } from './components/AssistantPanel'
import { DocumentWorkspace } from './components/DocumentWorkspace'
import { SettingsPage } from './components/SettingsPage'
import { Sidebar } from './components/Sidebar'
import { TeamPage } from './components/SectionPage'
import { ReferencePage } from './components/ReferencePages'
import {
  askDemoQuestion,
  createDemoSession,
  DemoApiError,
  listDemoDocuments,
  uploadDemoDocument,
} from './services/demoApi'
import type {
  DemoDocument,
  DemoDocumentListResponse,
  DemoSessionSnapshot,
} from './services/demoApi'
import {
  defaultPreferences,
  initialConversations,
  initialProfile,
} from './data/mockData'
import { usePersistentState } from './hooks/usePersistentState'
import type {
  ChatConversation,
  ChatMessage,
  DocumentRecord,
  NavigationItem,
  SettingsSection,
  UserPreferences,
  UserProfile,
} from './types'
import './App.css'

const storageKeys = {
  activeConversation: 'eda.activeConversation.v2',
  assistantPanelWidth: 'eda.assistantPanelWidth',
  conversations: 'eda.conversations.v2',
  preferences: 'eda.preferences',
  profile: 'eda.profile',
  sidebarCollapsed: 'eda.sidebarCollapsed',
}
const defaultAssistantWidth = 440
const minAssistantWidth = 360
const maxAssistantWidth = 760
const minWorkspaceWidth = 420
const resizeHandleWidth = 8

type ToastState = { message: string; type: 'success' | 'error' } | null

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isProfile(value: unknown): value is UserProfile {
  return (
    isObject(value) &&
    typeof value.displayName === 'string' &&
    value.displayName.trim().length > 0 &&
    typeof value.initials === 'string' &&
    value.initials.trim().length > 0 &&
    value.initials.trim().length <= 3 &&
    typeof value.email === 'string' &&
    value.email.trim().length > 0 &&
    typeof value.role === 'string' &&
    value.role.trim().length > 0
  )
}

function isPreferences(value: unknown): value is UserPreferences {
  return (
    isObject(value) &&
    (value.theme === 'dark' || value.theme === 'light') &&
    ['English', 'French', 'German', 'Spanish'].includes(
      String(value.language),
    ) &&
    [
      'UTC',
      'America/New_York',
      'America/Los_Angeles',
      'Europe/London',
      'Asia/Kolkata',
    ].includes(String(value.timeZone)) &&
    typeof value.documentNotifications === 'boolean' &&
    typeof value.assistantNotifications === 'boolean'
  )
}

function isConversationArray(value: unknown): value is ChatConversation[] {
  return (
    Array.isArray(value) &&
    value.every(
      (conversation) =>
        isObject(conversation) &&
        typeof conversation.id === 'string' &&
        typeof conversation.title === 'string' &&
        typeof conversation.updatedAt === 'number' &&
        Array.isArray(conversation.messages) &&
        conversation.messages.every(
          (message: unknown) =>
            isObject(message) &&
            typeof message.id === 'string' &&
            (message.role === 'assistant' || message.role === 'user') &&
            typeof message.content === 'string' &&
            typeof message.time === 'string' &&
            (message.insufficientEvidence === undefined ||
              typeof message.insufficientEvidence === 'boolean') &&
            (message.bullets === undefined ||
              (Array.isArray(message.bullets) &&
                message.bullets.every(
                  (bullet: unknown) => typeof bullet === 'string',
                ))) &&
            (message.citations === undefined ||
              (Array.isArray(message.citations) &&
                message.citations.every(
                  (citation: unknown) =>
                    isObject(citation) &&
                    typeof citation.sourceId === 'string' &&
                    typeof citation.filename === 'string' &&
                    typeof citation.documentId === 'string' &&
                    isNonNegativeInteger(citation.chunkNumber),
                ))),
        ),
    )
  )
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isNonNegativeInteger(value: unknown): value is number {
  return Number.isInteger(value) && Number(value) >= 0
}

function isBoolean(value: unknown): value is boolean {
  return typeof value === 'boolean'
}

function isAssistantWidth(value: unknown): value is number {
  return (
    typeof value === 'number' &&
    Number.isFinite(value) &&
    value >= minAssistantWidth &&
    value <= maxAssistantWidth
  )
}

function makeId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

function getExtension(fileName: string) {
  return fileName.split('.').pop()?.toLowerCase() ?? ''
}

function toDocumentRecord(document: DemoDocument): DocumentRecord {
  const uploadedAt =
    document.uploaded_at === null ? null : Date.parse(document.uploaded_at)
  return {
    id: document.document_id,
    name: document.filename,
    extension: getExtension(document.filename).toUpperCase() || 'PDF',
    status: 'Indexed',
    addedAt: uploadedAt !== null && Number.isFinite(uploadedAt) ? uploadedAt : null,
    pageCount: document.page_count,
    chunkCount: document.chunk_count,
    category: 'Documentation',
    tags: [],
    progress: 100,
    source: document.source,
  }
}

function getErrorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback
}

function getNavigationForCategory(category: string): NavigationItem {
  const knownCategories: NavigationItem[] = [
    'Documentation',
    'Components',
    'Tokens',
    'Design System',
    'Marketing',
    'Q3_Assets',
  ]
  return knownCategories.includes(category as NavigationItem)
    ? (category as NavigationItem)
    : 'Home'
}

function App() {
  const [toast, setToast] = useState<ToastState>(null)
  const showToast = useCallback(
    (message: string, type: 'success' | 'error' = 'success') => {
      setToast({ message, type })
    },
    [],
  )
  const handleStorageError = useCallback(() => {
    showToast(
      'Could not save this change in browser storage. Check your browser storage settings.',
      'error',
    )
  }, [showToast])

  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [isLoadingDocuments, setIsLoadingDocuments] = useState(true)
  const [isUploading, setIsUploading] = useState(false)
  const [workspaceError, setWorkspaceError] = useState('')
  const [demoSnapshot, setDemoSnapshot] =
    useState<DemoSessionSnapshot | null>(null)
  const [profile, setProfile] = usePersistentState(
    storageKeys.profile,
    initialProfile,
    isProfile,
    handleStorageError,
  )
  const [preferences, setPreferences] = usePersistentState(
    storageKeys.preferences,
    defaultPreferences,
    isPreferences,
    handleStorageError,
  )
  const [sidebarCollapsed, setSidebarCollapsed] = usePersistentState(
    storageKeys.sidebarCollapsed,
    false,
    isBoolean,
    handleStorageError,
  )
  const [savedAssistantWidth, setSavedAssistantWidth] = usePersistentState(
    storageKeys.assistantPanelWidth,
    defaultAssistantWidth,
    isAssistantWidth,
    handleStorageError,
  )
  const [assistantWidth, setAssistantWidth] = useState(savedAssistantWidth)
  const [isResizingAssistant, setIsResizingAssistant] = useState(false)
  const [conversations, setConversations] = usePersistentState(
    storageKeys.conversations,
    initialConversations,
    isConversationArray,
    handleStorageError,
  )
  const [savedActiveConversationId, setActiveConversationId] =
    usePersistentState(
      storageKeys.activeConversation,
      initialConversations[0].id,
      isString,
      handleStorageError,
    )
  const [activeNavigation, setActiveNavigation] = useState<NavigationItem>('Home')
  const [settingsSection, setSettingsSection] =
    useState<SettingsSection>('General')
  const [uploadError, setUploadError] = useState('')
  const [sendingConversationId, setSendingConversationId] = useState<string | null>(
    null,
  )
  const [mobileNavigationOpen, setMobileNavigationOpen] = useState(false)
  const [requestedDocumentId, setRequestedDocumentId] = useState<string | null>(
    null,
  )
  const isSendingRef = useRef(false)
  const didInitializeDemo = useRef(false)
  const demoSnapshotRevision = useRef(0)
  const demoChannel = useRef<BroadcastChannel | null>(null)
  const assistantWidthDraft = useRef(assistantWidth)

  const activeConversation =
    conversations.find(
      (conversation) => conversation.id === savedActiveConversationId,
    ) ?? conversations[0]
  const activeConversationId = activeConversation?.id ?? ''
  const messages = activeConversation?.messages ?? []
  const isSending = sendingConversationId !== null

  const broadcastUsageChanged = useCallback(() => {
    demoChannel.current?.postMessage({ type: 'usage-changed' })
  }, [])

  const applyDemoSnapshot = useCallback((snapshot: DemoSessionSnapshot) => {
    demoSnapshotRevision.current += 1
    setDemoSnapshot(snapshot)
  }, [])

  const applyDocumentListing = useCallback(
    (listing: DemoDocumentListResponse) => {
      setDocuments(listing.documents.map(toDocumentRecord))
      applyDemoSnapshot(listing)
    },
    [applyDemoSnapshot],
  )

  const refreshDemoState = useCallback(async () => {
    const requestRevision = ++demoSnapshotRevision.current
    try {
      const listing = await listDemoDocuments()
      if (requestRevision === demoSnapshotRevision.current) {
        applyDocumentListing(listing)
      }
      return listing
    } catch (error) {
      if (requestRevision === demoSnapshotRevision.current) {
        demoSnapshotRevision.current += 1
        setDemoSnapshot(null)
      }
      throw error
    }
  }, [applyDocumentListing])

  const initializeDemo = useCallback(async () => {
    setIsLoadingDocuments(true)
    setWorkspaceError('')
    try {
      try {
        await refreshDemoState()
      } catch (error) {
        if (!(error instanceof DemoApiError) || error.status !== 401) {
          throw error
        }
        const requestRevision = demoSnapshotRevision.current
        const session = await createDemoSession()
        if (requestRevision === demoSnapshotRevision.current) {
          applyDemoSnapshot(session)
        }
        broadcastUsageChanged()
        await refreshDemoState()
      }
    } catch (error) {
      setWorkspaceError(
        getErrorMessage(error, 'Could not load public demo documents.'),
      )
    } finally {
      setIsLoadingDocuments(false)
    }
  }, [
    applyDemoSnapshot,
    broadcastUsageChanged,
    refreshDemoState,
  ])

  useEffect(() => {
    if (typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel('eda-demo-usage')
      demoChannel.current = channel
      channel.addEventListener('message', (event: MessageEvent<unknown>) => {
        if (
          !isObject(event.data) ||
          event.data.type !== 'usage-changed'
        ) {
          return
        }
        void refreshDemoState().catch((error: unknown) => {
          if (error instanceof DemoApiError && error.status === 401) {
            void initializeDemo()
            return
          }
          setWorkspaceError(
            getErrorMessage(error, 'Could not refresh demo session usage.'),
          )
        })
      })
    }

    const refreshWhenFocused = () => {
      void initializeDemo()
    }
    window.addEventListener('focus', refreshWhenFocused)
    return () => {
      window.removeEventListener('focus', refreshWhenFocused)
      demoChannel.current?.close()
      demoChannel.current = null
    }
  }, [initializeDemo, refreshDemoState])

  useEffect(() => {
    if (didInitializeDemo.current) return
    didInitializeDemo.current = true
    void initializeDemo()
  }, [initializeDemo])

  useEffect(() => {
    document.documentElement.dataset.theme = preferences.theme
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', preferences.theme === 'dark' ? '#111214' : '#f7f8fa')
  }, [preferences.theme])

  useEffect(() => {
    if (!isResizingAssistant) return

    const handlePointerMove = (event: PointerEvent) => {
      const sidebarWidth = sidebarCollapsed ? 68 : 230
      const maxWidth = Math.min(
        maxAssistantWidth,
        window.innerWidth -
          sidebarWidth -
          minWorkspaceWidth -
          resizeHandleWidth,
      )
      const nextWidth = Math.max(
        minAssistantWidth,
        Math.min(maxWidth, window.innerWidth - event.clientX),
      )
      assistantWidthDraft.current = nextWidth
      setAssistantWidth(nextWidth)
    }

    const finishResize = () => {
      setIsResizingAssistant(false)
      setSavedAssistantWidth(assistantWidthDraft.current)
    }

    window.addEventListener('pointermove', handlePointerMove)
    window.addEventListener('pointerup', finishResize)
    window.addEventListener('pointercancel', finishResize)
    return () => {
      window.removeEventListener('pointermove', handlePointerMove)
      window.removeEventListener('pointerup', finishResize)
      window.removeEventListener('pointercancel', finishResize)
    }
  }, [isResizingAssistant, setSavedAssistantWidth, sidebarCollapsed])

  useEffect(() => {
    if (!toast) return
    const timeout = window.setTimeout(() => setToast(null), 4200)
    return () => window.clearTimeout(timeout)
  }, [toast])

  const handleUpload = async (files: File[], _category: string) => {
    if (!files.length || isUploading) return
    const failures: string[] = []
    const validFiles = files.filter((file) => {
      if (getExtension(file.name) !== 'pdf') {
        failures.push(`${file.name}: Only PDF files are supported.`)
        return false
      }
      if (
        demoSnapshot &&
        file.size > demoSnapshot.limits.max_file_size_bytes
      ) {
        const megabytes = (
          demoSnapshot.limits.max_file_size_bytes /
          (1024 * 1024)
        ).toFixed(1)
        failures.push(`${file.name}: File exceeds the ${megabytes} MB limit.`)
        return false
      }
      return true
    })
    if (validFiles.length === 0) {
      setUploadError(failures.join(' '))
      showToast('No valid PDFs were selected.', 'error')
      return
    }

    setUploadError('')
    setIsUploading(true)
    let uploadedCount = 0
    for (const file of validFiles) {
      try {
        const requestRevision = demoSnapshotRevision.current
        const result = await uploadDemoDocument(file)
        if (requestRevision === demoSnapshotRevision.current) {
          applyDemoSnapshot(result)
        }
        broadcastUsageChanged()
        const uploadedDocument: DocumentRecord = {
          id: result.document_id,
          name: result.filename,
          extension: 'PDF',
          status: 'Indexed',
          addedAt: Date.now(),
          pageCount: result.page_count,
          chunkCount: result.chunk_count,
          category: 'Documentation',
          tags: [],
          progress: 100,
          source: 'upload',
        }
        setDocuments((current) => [
          uploadedDocument,
          ...current.filter((document) => document.id !== uploadedDocument.id),
        ])
        uploadedCount += 1
      } catch (error) {
        failures.push(
          `${file.name}: ${getErrorMessage(error, 'Upload failed.')}`,
        )
        if (error instanceof DemoApiError && error.status === 401) {
          try {
            const requestRevision = demoSnapshotRevision.current
            const session = await createDemoSession()
            if (requestRevision === demoSnapshotRevision.current) {
              applyDemoSnapshot(session)
            }
            broadcastUsageChanged()
            failures.push(
              'A new demo session started; previous session uploads are no longer available.',
            )
          } catch (sessionError) {
            failures.push(
              getErrorMessage(sessionError, 'Could not start a new demo session.'),
            )
          }
          break
        }
        if (error instanceof DemoApiError && error.status === 429) break
      }
    }

    try {
      await refreshDemoState()
      setWorkspaceError('')
    } catch (error) {
      setWorkspaceError(
        getErrorMessage(error, 'The upload completed, but documents could not be refreshed.'),
      )
    }
    broadcastUsageChanged()
    setIsUploading(false)
    setUploadError(failures.join(' '))
    if (uploadedCount > 0) {
      showToast(
        `${uploadedCount} PDF${uploadedCount === 1 ? '' : 's'} uploaded and indexed.`,
      )
    }
    if (failures.length > 0) {
      showToast(
        `${failures.length} upload${failures.length === 1 ? '' : 's'} need attention.`,
        'error',
      )
    }
  }

  const handleNewConversation = () => {
    const conversation: ChatConversation = {
      id: makeId(),
      title: 'New conversation',
      updatedAt: Date.now(),
      messages: [],
    }
    setConversations((current) => [conversation, ...current])
    setActiveConversationId(conversation.id)
    showToast('New conversation created.')
  }

  const handleClearConversation = () => {
    if (
      !activeConversation ||
      sendingConversationId === activeConversation.id
    ) return
    setConversations((current) =>
      current.map((conversation) =>
        conversation.id === activeConversation.id
          ? {
              ...conversation,
              title: 'New conversation',
              updatedAt: Date.now(),
              messages: [],
            }
          : conversation,
      ),
    )
    showToast('Conversation cleared.')
  }

  const handleSelectConversation = (conversationId: string) => {
    setActiveConversationId(conversationId)
  }

  const appendAssistantMessage = (
    conversationId: string,
    message: ChatMessage,
  ) => {
    setConversations((current) =>
      current.map((conversation) =>
        conversation.id === conversationId
          ? {
              ...conversation,
              updatedAt: Date.now(),
              messages: [...conversation.messages, message],
            }
          : conversation,
      ),
    )
  }

  const handleSendMessage = async (text: string) => {
    if (isSendingRef.current || !activeConversation) return
    const userMessage: ChatMessage = {
      id: makeId(),
      role: 'user',
      content: text,
      time: 'Just now',
    }
    const conversationId = activeConversation.id
    setConversations((current) =>
      current.map((conversation) => {
        if (conversation.id !== conversationId) return conversation
        const title =
          conversation.messages.length === 0
            ? text.slice(0, 38) || 'New conversation'
            : conversation.title
        return {
          ...conversation,
          title,
          updatedAt: Date.now(),
          messages: [...conversation.messages, userMessage],
        }
      }),
    )
    isSendingRef.current = true
    setSendingConversationId(conversationId)
    const requestRevision = demoSnapshotRevision.current

    try {
      const answer = await askDemoQuestion(text)
      if (requestRevision === demoSnapshotRevision.current) {
        applyDemoSnapshot(answer)
      }
      appendAssistantMessage(conversationId, {
        id: makeId(),
        role: 'assistant',
        content: answer.answer,
        insufficientEvidence: answer.insufficient_evidence,
        citations: answer.citations.map((citation) => ({
          sourceId: citation.source_id,
          filename: citation.filename,
          documentId: citation.document_id,
          chunkNumber: citation.chunk_number,
        })),
        time: 'Just now',
      })
      if (preferences.assistantNotifications) {
        showToast('Grounded answer ready.')
      }
    } catch (error) {
      let message = getErrorMessage(
        error,
        'The question could not be answered by the public demo API.',
      )
      if (error instanceof DemoApiError && error.status === 401) {
        try {
          const sessionRevision = demoSnapshotRevision.current
          const session = await createDemoSession()
          if (sessionRevision === demoSnapshotRevision.current) {
            applyDemoSnapshot(session)
          }
          broadcastUsageChanged()
          message += ' A new demo session has started; previous session uploads are no longer available.'
        } catch (sessionError) {
          message += ` ${getErrorMessage(sessionError, 'Could not restart the demo session.')}`
        }
      }
      appendAssistantMessage(conversationId, {
        id: makeId(),
        role: 'assistant',
        content: message,
        time: 'Just now',
      })
    } finally {
      try {
        await refreshDemoState()
        setWorkspaceError('')
      } catch (error) {
        setWorkspaceError(
          getErrorMessage(error, 'Could not refresh demo session usage.'),
        )
      }
      broadcastUsageChanged()
      isSendingRef.current = false
      setSendingConversationId(null)
    }
  }

  const handleOpenSettings = (section: SettingsSection) => {
    setSettingsSection(section)
    setActiveNavigation('Settings')
    setMobileNavigationOpen(false)
  }

  const handleOpenCitation = (documentId: string) => {
    const citation = documents.find((item) => item.id === documentId)
    if (!citation) {
      showToast(
        'The cited document is not in the current session document list.',
        'error',
      )
      return
    }
    setActiveNavigation(getNavigationForCategory(citation.category))
    setRequestedDocumentId(citation.id)
    showToast(`Opening source: ${citation.name}`)
  }

  const handleProfileSave = (nextProfile: UserProfile) => {
    setProfile(nextProfile)
    showToast('Profile saved in this browser.')
  }

  const handlePreferencesSave = (nextPreferences: UserPreferences) => {
    setPreferences(nextPreferences)
    showToast('Preferences saved in this browser.')
  }

  const resetAssistantWidth = () => {
    assistantWidthDraft.current = defaultAssistantWidth
    setAssistantWidth(defaultAssistantWidth)
    setSavedAssistantWidth(defaultAssistantWidth)
  }

  const isReferencePage =
    activeNavigation === 'Documentation' ||
    activeNavigation === 'Components' ||
    activeNavigation === 'Tokens'
  const isDocumentPage =
    activeNavigation !== 'Team' &&
    activeNavigation !== 'Settings' &&
    !isReferencePage
  const usage = demoSnapshot
    ? {
        uploadsUsed: demoSnapshot.usage.uploads,
        uploadLimit: demoSnapshot.limits.max_uploads_per_session,
        pagesUsed: demoSnapshot.usage.uploaded_pages,
        pageLimit: demoSnapshot.limits.max_pages_per_session,
        questionsRemaining: demoSnapshot.remaining.questions,
        questionLimit: demoSnapshot.limits.max_questions_per_session,
        maxFileSizeBytes: demoSnapshot.limits.max_file_size_bytes,
        maxPagesPerFile: demoSnapshot.limits.max_pages_per_file,
      }
    : null
  const sidebarWidth = sidebarCollapsed ? 68 : 230
  const maxAvailableAssistantWidth = Math.max(
    minAssistantWidth,
    Math.min(
      maxAssistantWidth,
      window.innerWidth -
        sidebarWidth -
        minWorkspaceWidth -
        resizeHandleWidth,
    ),
  )

  return (
    <main
      className={`app-shell${isResizingAssistant ? ' is-resizing-panels' : ''}`}
      style={{
        gridTemplateColumns: `${sidebarWidth}px minmax(${minWorkspaceWidth}px, 1fr) ${resizeHandleWidth}px minmax(${minAssistantWidth}px, min(${assistantWidth}px, calc(100vw - ${sidebarWidth + minWorkspaceWidth + resizeHandleWidth}px)))`,
      }}
    >
      <Sidebar
        activeNavigation={activeNavigation}
        isCollapsed={sidebarCollapsed}
        isMobileOpen={mobileNavigationOpen}
        onToggleCollapsed={() => setSidebarCollapsed((collapsed) => !collapsed)}
        onClose={() => setMobileNavigationOpen(false)}
        onNavigate={(navigationItem) => {
          setActiveNavigation(navigationItem)
          if (navigationItem === 'Settings') setSettingsSection('General')
          setMobileNavigationOpen(false)
        }}
        onOpenSettings={handleOpenSettings}
        profile={profile}
      />
      {mobileNavigationOpen && (
        <button
          aria-label="Close navigation"
          className="sidebar-backdrop"
          onClick={() => setMobileNavigationOpen(false)}
          type="button"
        />
      )}
      {isDocumentPage ? (
        <DocumentWorkspace
          activeNavigation={activeNavigation}
          documents={documents}
          error={[workspaceError, uploadError].filter(Boolean).join(' ')}
          canRetry={Boolean(workspaceError)}
          isLoadingDocuments={isLoadingDocuments}
          isUploading={isUploading}
          language={preferences.language}
          onClearRequestedDocument={() => setRequestedDocumentId(null)}
          onDismissError={() => {
            setWorkspaceError('')
            setUploadError('')
          }}
          onMobileNavigationToggle={() =>
            setMobileNavigationOpen((isOpen) => !isOpen)
          }
          onRetry={() => void initializeDemo()}
          onUpload={handleUpload}
          requestedDocumentId={requestedDocumentId}
          timeZone={preferences.timeZone}
          usage={usage}
        />
      ) : activeNavigation === 'Team' ? (
        <TeamPage
          onMobileNavigationToggle={() =>
            setMobileNavigationOpen((isOpen) => !isOpen)
          }
        />
      ) : isReferencePage ? (
        <ReferencePage
          activeNavigation={activeNavigation}
          onMobileNavigationToggle={() =>
            setMobileNavigationOpen((isOpen) => !isOpen)
          }
        />
      ) : (
        <SettingsPage
          onMobileNavigationToggle={() =>
            setMobileNavigationOpen((isOpen) => !isOpen)
          }
          onPreferencesSave={handlePreferencesSave}
          onProfileSave={handleProfileSave}
          onSectionChange={setSettingsSection}
          preferences={preferences}
          profile={profile}
          section={settingsSection}
        />
      )}
      <div
        aria-label="Resize AI Assistant panel"
        aria-orientation="vertical"
        aria-valuemax={maxAvailableAssistantWidth}
        aria-valuemin={minAssistantWidth}
        aria-valuenow={Math.min(assistantWidth, maxAvailableAssistantWidth)}
        className="panel-resizer"
        onKeyDown={(event) => {
          if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
            event.preventDefault()
            const delta = event.key === 'ArrowLeft' ? 20 : -20
            const nextWidth = Math.max(
              minAssistantWidth,
              Math.min(
                maxAvailableAssistantWidth,
                assistantWidth + delta,
              ),
            )
            assistantWidthDraft.current = nextWidth
            setAssistantWidth(nextWidth)
            setSavedAssistantWidth(nextWidth)
          } else if (event.key === 'Home') {
            event.preventDefault()
            resetAssistantWidth()
          }
        }}
        onPointerDown={(event) => {
          event.preventDefault()
          assistantWidthDraft.current = assistantWidth
          setIsResizingAssistant(true)
        }}
        role="separator"
        tabIndex={0}
        title="Drag to resize the AI Assistant panel"
      />
      <AssistantPanel
        activeConversationId={activeConversationId}
        conversations={conversations}
        isSending={sendingConversationId === activeConversationId}
        isBusy={isSending || isLoadingDocuments}
        questionLimitReached={demoSnapshot?.remaining.questions === 0}
        messages={messages}
        serviceStatus={
          isLoadingDocuments
            ? 'connecting'
            : workspaceError
              ? 'error'
              : 'ready'
        }
        onClearConversation={handleClearConversation}
        onFeedback={showToast}
        onMobileNavigationToggle={() =>
          setMobileNavigationOpen((isOpen) => !isOpen)
        }
        onNewConversation={handleNewConversation}
        onOpenCitation={handleOpenCitation}
        onResetPanelWidth={resetAssistantWidth}
        onSelectConversation={handleSelectConversation}
        onSendMessage={handleSendMessage}
        profileInitials={profile.initials}
      />
      {toast && (
        <div
          className={`app-toast app-toast--${toast.type}`}
          role={toast.type === 'error' ? 'alert' : 'status'}
        >
          {toast.type === 'success' ? (
            <CheckCircle2 aria-hidden="true" size={16} />
          ) : (
            <XCircle aria-hidden="true" size={16} />
          )}
          <span>{toast.message}</span>
          <button
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
            title="Dismiss notification"
            type="button"
          >
            <X aria-hidden="true" size={14} />
          </button>
        </div>
      )}
    </main>
  )
}

export default App
