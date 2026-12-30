import { useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  Bot,
  Check,
  Copy,
  FileText,
  History,
  Menu,
  MoreHorizontal,
  Plus,
  RotateCcw,
  Sparkles,
} from 'lucide-react'
import type {
  FormEvent,
  KeyboardEvent as ReactKeyboardEvent,
} from 'react'
import type { ChatConversation, ChatMessage } from '../types'
import { Button } from './ui/Button'
import { Dialog } from './ui/Dialog'

interface AssistantPanelProps {
  activeConversationId: string
  conversations: ChatConversation[]
  isBusy: boolean
  isSending: boolean
  messages: ChatMessage[]
  profileInitials: string
  questionLimitReached: boolean
  serviceStatus: 'connecting' | 'ready' | 'error'
  onClearConversation: () => void
  onFeedback: (message: string, type: 'success' | 'error') => void
  onMobileNavigationToggle: () => void
  onNewConversation: () => void
  onOpenCitation: (documentId: string) => void
  onResetPanelWidth: () => void
  onSelectConversation: (conversationId: string) => void
  onSendMessage: (message: string) => void
}

function messageText(message: ChatMessage) {
  return [
    message.content,
    ...(message.insufficientEvidence ? ['Insufficient evidence'] : []),
    ...(message.bullets ?? []),
    ...(message.citations ?? []).map(
      (citation) =>
        `Source: ${citation.filename} (chunk ${citation.chunkNumber})`,
    ),
  ].join('\n')
}

function MessageBubble({
  isCopied,
  message,
  profileInitials,
  onCopy,
  onOpenCitation,
}: {
  isCopied: boolean
  message: ChatMessage
  profileInitials: string
  onCopy: (message: ChatMessage) => void
  onOpenCitation: (documentId: string) => void
}) {
  const isUser = message.role === 'user'

  return (
    <article className={`message-row${isUser ? ' message-row--user' : ''}`}>
      {!isUser && (
        <span className="message-avatar">
          <Sparkles aria-hidden="true" size={13} />
        </span>
      )}
      <div className={`message-content${isUser ? ' message-content--user' : ''}`}>
        <div className={`message-bubble${isUser ? ' message-bubble--user' : ''}`}>
          <p>{message.content}</p>
          {message.bullets && (
            <ul className="response-list">
              {message.bullets.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
          {message.insufficientEvidence && (
            <span className="insufficient-evidence-badge">
              Insufficient evidence
            </span>
          )}
          {message.citations && message.citations.length > 0 && (
            <div className="citation-list" aria-label="Document sources">
              {message.citations.map((citation) => (
                <button
                  className="citation-chip"
                  key={`${citation.sourceId}-${citation.chunkNumber}`}
                  onClick={() => onOpenCitation(citation.documentId)}
                  title={`Open source document ${citation.filename}`}
                  type="button"
                >
                  <FileText aria-hidden="true" size={11} />
                  {citation.filename} · chunk {citation.chunkNumber}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="message-meta">
          <time className="message-time">{message.time}</time>
          {!isUser && (
            <button
              aria-label={isCopied ? 'Response copied' : 'Copy response'}
              className="message-copy-button"
              onClick={() => onCopy(message)}
              title={isCopied ? 'Copied' : 'Copy response'}
              type="button"
            >
              {isCopied ? (
                <Check aria-hidden="true" size={12} />
              ) : (
                <Copy aria-hidden="true" size={12} />
              )}
            </button>
          )}
        </div>
      </div>
      {isUser && (
        <span aria-hidden="true" className="user-message-avatar">
          {profileInitials}
        </span>
      )}
    </article>
  )
}

export function AssistantPanel({
  activeConversationId,
  conversations,
  isBusy,
  isSending,
  messages,
  profileInitials,
  questionLimitReached,
  serviceStatus,
  onClearConversation,
  onFeedback,
  onMobileNavigationToggle,
  onNewConversation,
  onOpenCitation,
  onResetPanelWidth,
  onSelectConversation,
  onSendMessage,
}: AssistantPanelProps) {
  const [draft, setDraft] = useState('')
  const [openMenu, setOpenMenu] = useState<'history' | 'actions' | null>(null)
  const [showClearConfirmation, setShowClearConfirmation] = useState(false)
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null)
  const historyEnd = useRef<HTMLDivElement>(null)
  const headerActions = useRef<HTMLDivElement>(null)
  const copiedTimer = useRef<number | null>(null)

  useEffect(() => {
    historyEnd.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [isSending, messages])

  useEffect(() => {
    if (!openMenu) return
    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!headerActions.current?.contains(event.target as Node)) setOpenMenu(null)
    }
    const closeOnEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') setOpenMenu(null)
    }
    document.addEventListener('pointerdown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [openMenu])

  useEffect(
    () => () => {
      if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current)
    },
    [],
  )

  const submitMessage = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const message = draft.trim()
    if (!message || isBusy || questionLimitReached) return
    onSendMessage(message)
    setDraft('')
  }

  const handleComposerKeyDown = (
    event: ReactKeyboardEvent<HTMLTextAreaElement>,
  ) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  const copyResponse = async (message: ChatMessage) => {
    if (!navigator.clipboard?.writeText) {
      onFeedback('Clipboard access is unavailable in this browser context.', 'error')
      return
    }

    try {
      await navigator.clipboard.writeText(messageText(message))
      setCopiedMessageId(message.id)
      onFeedback('Assistant response copied.', 'success')
      if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current)
      copiedTimer.current = window.setTimeout(
        () => setCopiedMessageId(null),
        1800,
      )
    } catch {
      onFeedback('Could not copy the response. Check clipboard permissions.', 'error')
    }
  }

  return (
    <section aria-label="AI Assistant" className="assistant-panel">
      <header className="assistant-header">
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
        <div className="assistant-mark">
          <Bot aria-hidden="true" size={17} />
        </div>
        <div className="assistant-heading-copy">
          <h2>AI Assistant</h2>
          <span className={`assistant-service-status assistant-service-status--${serviceStatus}`}>
            <i aria-hidden="true" />
            {serviceStatus === 'connecting'
              ? 'Connecting to demo API…'
              : serviceStatus === 'error'
                ? 'Demo API unavailable'
                : isBusy
                  ? 'Demo API · answering'
                  : 'Demo API · ready'}
          </span>
        </div>
        <div className="assistant-header-actions" ref={headerActions}>
          <Button
            aria-label="Reset assistant panel width"
            className="assistant-width-reset"
            onClick={onResetPanelWidth}
            size="icon"
            title="Reset panel width"
            type="button"
          >
            <RotateCcw aria-hidden="true" size={14} />
          </Button>
          <Button
            aria-label="Start a new chat"
            className="new-chat-button"
            onClick={() => {
              setDraft('')
              setOpenMenu(null)
              onNewConversation()
            }}
            size="icon"
            title="New chat"
            type="button"
          >
            <Plus aria-hidden="true" size={16} />
          </Button>
          <Button
            aria-expanded={openMenu === 'history'}
            aria-label="Conversation history"
            className="new-chat-button"
            onClick={() =>
              setOpenMenu((current) =>
                current === 'history' ? null : 'history',
              )
            }
            size="icon"
            title="Conversation history"
            type="button"
          >
            <History aria-hidden="true" size={15} />
          </Button>
          <Button
            aria-expanded={openMenu === 'actions'}
            aria-label="Chat options"
            className="new-chat-button"
            onClick={() =>
              setOpenMenu((current) =>
                current === 'actions' ? null : 'actions',
              )
            }
            size="icon"
            title="Chat options"
            type="button"
          >
            <MoreHorizontal aria-hidden="true" size={16} />
          </Button>
          {openMenu === 'history' && (
            <div className="chat-header-menu chat-history-menu" role="menu">
              <strong>Recent conversations</strong>
              {conversations.length === 0 && (
                <span className="menu-empty">No saved conversations.</span>
              )}
              {conversations
                .slice()
                .sort((left, right) => right.updatedAt - left.updatedAt)
                .map((conversation) => (
                  <button
                    aria-current={
                      conversation.id === activeConversationId ? 'page' : undefined
                    }
                    className={
                      conversation.id === activeConversationId
                        ? 'is-selected'
                        : ''
                    }
                    key={conversation.id}
                    onClick={() => {
                      onSelectConversation(conversation.id)
                      setDraft('')
                      setOpenMenu(null)
                    }}
                    role="menuitem"
                    title={conversation.title}
                    type="button"
                  >
                    {conversation.title}
                  </button>
                ))}
            </div>
          )}
          {openMenu === 'actions' && (
            <div className="chat-header-menu" role="menu">
              <button
                disabled={messages.length === 0 || isSending}
                onClick={() => {
                  setOpenMenu(null)
                  setShowClearConfirmation(true)
                }}
                role="menuitem"
                type="button"
              >
                Clear current conversation
              </button>
            </div>
          )}
        </div>
      </header>

      <div aria-live="polite" className="chat-history" role="log">
        {messages.length === 0 ? (
          <div className="chat-empty-state">
            <span className="empty-state-icon">
              <Bot aria-hidden="true" size={21} />
            </span>
            <strong>Ask your knowledge base</strong>
            <p>
              Ask about the shared sample documents or PDFs indexed in this session.
              Answers include source citations when evidence is available.
            </p>
          </div>
        ) : (
          messages.map((message) => (
            <MessageBubble
              isCopied={copiedMessageId === message.id}
              key={message.id}
              message={message}
              onCopy={copyResponse}
              onOpenCitation={onOpenCitation}
              profileInitials={profileInitials}
            />
          ))
        )}
        {isSending && (
          <div
            aria-label="Waiting for a grounded answer"
            className="message-row"
            role="status"
          >
            <span className="message-avatar">
              <Sparkles aria-hidden="true" size={13} />
            </span>
            <div className="message-content">
              <div className="message-bubble typing-bubble" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <span className="visually-hidden">Waiting for the demo API response</span>
            </div>
          </div>
        )}
        <div ref={historyEnd} />
      </div>

      <div className="chat-compose-area">
        <form className="chat-composer" onSubmit={submitMessage}>
          <label className="visually-hidden" htmlFor="assistant-message">
            Ask a question about your documents. Enter sends; Shift plus Enter adds a line.
          </label>
          <textarea
            autoComplete="off"
            disabled={isBusy || questionLimitReached}
            id="assistant-message"
            onChange={(event) => setDraft(event.currentTarget.value)}
            onKeyDown={handleComposerKeyDown}
            placeholder={
              questionLimitReached
                ? 'Question limit reached for this session'
                : 'Ask a question about your documents...'
            }
            rows={1}
            value={draft}
          />
          <Button
            aria-label="Send message"
            className="send-button"
            disabled={!draft.trim() || isBusy || questionLimitReached}
            size="icon"
            title="Send message"
            type="submit"
            variant="primary"
          >
            <ArrowUp aria-hidden="true" size={16} strokeWidth={2.3} />
          </Button>
        </form>
        <p className="ai-disclaimer">
          {questionLimitReached
            ? 'The question allowance for this session has been used.'
            : 'Answers are grounded in the shared samples and PDFs uploaded to this session.'}
        </p>
      </div>

      {showClearConfirmation && (
        <Dialog
          description="This clears the messages in this conversation. Your other local conversations will remain available."
          onClose={() => setShowClearConfirmation(false)}
          title="Clear conversation?"
        >
          <div className="dialog-actions">
            <Button
              onClick={() => setShowClearConfirmation(false)}
              size="small"
              variant="subtle"
              type="button"
            >
              Cancel
            </Button>
            <Button
              onClick={() => {
                onClearConversation()
                setShowClearConfirmation(false)
              }}
              size="small"
              variant="danger"
              type="button"
            >
              Clear conversation
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  )
}
