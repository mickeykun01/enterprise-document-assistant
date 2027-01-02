import { useState } from 'react'
import {
  ArrowRight,
  Bot,
  Boxes,
  FileText,
  Layers,
  Menu,
  Palette,
  ShieldCheck,
  Upload,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { NavigationItem } from '../types'
import { Button } from './ui/Button'
import { Dialog } from './ui/Dialog'

type ReferenceSection = Extract<
  NavigationItem,
  'Documentation' | 'Components' | 'Tokens'
>

const darkColors = [
  { name: '--surface-sidebar', value: '#151617' },
  { name: '--surface-workspace', value: '#0c0d0f' },
  { name: '--surface-assistant', value: '#111214' },
  { name: '--surface-raised', value: '#191a1d' },
  { name: '--surface-hover', value: '#202226' },
  { name: '--border-subtle', value: '#25272b' },
  { name: '--text-primary', value: '#e8e9ec' },
  { name: '--text-secondary', value: '#858991' },
  { name: '--text-muted', value: '#5e626a' },
  { name: '--accent-blue', value: '#2563eb' },
  { name: '--accent-blue-hover', value: '#3474fa' },
]

const lightColors = [
  { name: '--surface-sidebar', value: '#eef0f3' },
  { name: '--surface-workspace', value: '#ffffff' },
  { name: '--surface-assistant', value: '#f7f8fa' },
  { name: '--surface-raised', value: '#f0f1f4' },
  { name: '--surface-hover', value: '#e4e7ec' },
  { name: '--border-subtle', value: '#dfe2e7' },
  { name: '--text-primary', value: '#202228' },
  { name: '--text-secondary', value: '#616672' },
  { name: '--text-muted', value: '#777c86' },
  { name: '--accent-blue', value: '#2563eb' },
  { name: '--accent-blue-hover', value: '#3474fa' },
]

const componentDetails: {
  name: string
  file: string
  purpose: string
  icon: LucideIcon
}[] = [
  {
    name: 'Sidebar',
    file: 'components/Sidebar.tsx',
    purpose: 'Workspace navigation, collapsible sections, profile menu and settings entry.',
    icon: Layers,
  },
  {
    name: 'DocumentWorkspace',
    file: 'components/DocumentWorkspace.tsx',
    purpose: 'PDF upload, document list, search, status filtering, sorting and source selection.',
    icon: FileText,
  },
  {
    name: 'AssistantPanel',
    file: 'components/AssistantPanel.tsx',
    purpose: 'Question composer, conversation history, grounded answer display and citation actions.',
    icon: Bot,
  },
  {
    name: 'Button',
    file: 'components/ui/Button.tsx',
    purpose: 'Shared button with primary, subtle, quiet and danger variants plus regular, small and icon sizes.',
    icon: Boxes,
  },
  {
    name: 'Dialog',
    file: 'components/ui/Dialog.tsx',
    purpose: 'Accessible modal used for confirmation and detail flows; supports Escape, backdrop close and focus handling.',
    icon: ShieldCheck,
  },
  {
    name: 'SettingsPage',
    file: 'components/SettingsPage.tsx',
    purpose: 'Profile, appearance, notifications and application preferences stored in this browser.',
    icon: Palette,
  },
]

function PageHeading({
  title,
  description,
  onMobileNavigationToggle,
}: {
  title: string
  description: string
  onMobileNavigationToggle: () => void
}) {
  return (
    <header className="reference-heading">
      <button
        aria-label="Open navigation"
        className="mobile-menu-button ui-button ui-button--quiet ui-button--icon"
        onClick={onMobileNavigationToggle}
        title="Open navigation"
        type="button"
      >
        <Menu aria-hidden="true" size={17} />
      </button>
      <div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
    </header>
  )
}

function DocumentationContent() {
  const steps = [
    { title: 'Upload', text: 'Choose a PDF. The demo validates and extracts text in memory.', icon: Upload },
    { title: 'Index', text: 'Text is chunked, embedded and indexed in Qdrant for this session.', icon: Layers },
    { title: 'Retrieve', text: 'A question retrieves relevant chunks from shared samples and your session uploads.', icon: ArrowRight },
    { title: 'Answer', text: 'The configured LLM drafts claims; the backend validates source IDs and returns citations.', icon: Bot },
  ]

  return (
    <>
      <section className="reference-card">
        <span className="reference-eyebrow">OVERVIEW</span>
        <h2>Answers grounded in your documents</h2>
        <p>
          Enterprise Document Assistant extracts document text, retrieves
          relevant evidence and generates answers with citations. If retrieval
          does not find evidence, the answer service abstains rather than
          inventing support.
        </p>
      </section>

      <section className="reference-section">
        <h2>Use the demo</h2>
        <ol className="workflow-list">
          {steps.map(({ title, text, icon: Icon }, index) => (
            <li className="workflow-step" key={title}>
              <span className="workflow-icon">
                <Icon aria-hidden="true" size={15} />
              </span>
              <div>
                <span className="reference-eyebrow">STEP {index + 1}</span>
                <h3>{title}</h3>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ol>
        <p className="reference-note">
          The public demo accepts PDF uploads (up to 5 MiB and 25 pages each).
          Each browser session lasts two hours and is limited to five uploads,
          75 uploaded pages and 20 questions. Three fictional sample documents
          are available to all demo sessions.
        </p>
      </section>

      <section className="reference-section">
        <h2>How the pieces connect</h2>
        <div className="architecture-flow">
          <span>React dashboard</span>
          <ArrowRight aria-hidden="true" size={14} />
          <span>FastAPI demo API</span>
          <ArrowRight aria-hidden="true" size={14} />
          <span>Extraction · embeddings · Qdrant</span>
          <ArrowRight aria-hidden="true" size={14} />
          <span>Grounded answer service · LLM</span>
        </div>
        <p className="reference-note">
          The frontend sends same-origin <code>/demo</code> requests. Vite
          proxies these to the local API during development. For setup,
          environment variables and endpoint details, see the root README.
        </p>
      </section>

      <section className="reference-section">
        <h2>Local setup</h2>
        <p>
          Install Python 3.12+, uv, Node.js (Vite-compatible) and Docker. From
          the repository root, install the locked packages and start local
          Qdrant:
        </p>
        <pre className="reference-commands"><code>{`uv sync --group dev
cd frontend
npm.cmd ci
cd ..
docker run -d --name eda-qdrant -p 127.0.0.1:6333:6333 qdrant/qdrant`}</code></pre>
        <p>
          Configure <code>EDA_LLM_PROVIDER</code>, the required
          <code> EDA_LLM_MODEL_NAME</code> and the selected provider key in
          your local environment. Then run <code>uv run
          enterprise-document-assistant</code> and, in <code>frontend</code>,
          <code> npm.cmd run dev -- --host 127.0.0.1</code>. Never put keys in
          frontend code. The Netlify preview does not host these services.
        </p>
      </section>
    </>
  )
}

function ComponentsContent() {
  const [dialogOpen, setDialogOpen] = useState(false)

  return (
    <>
      <section className="reference-card">
        <span className="reference-eyebrow">FRONTEND INVENTORY</span>
        <h2>Components in use</h2>
        <p>
          These are project components imported into the dashboard—not a
          speculative design-system catalog.
        </p>
      </section>
      <div className="component-grid">
        {componentDetails.map(({ name, file, purpose, icon: Icon }) => (
          <article className="component-card" key={name}>
            <span className="component-icon">
              <Icon aria-hidden="true" size={16} />
            </span>
            <h3>{name}</h3>
            <code>{file}</code>
            <p>{purpose}</p>
          </article>
        ))}
      </div>
      <section className="reference-section">
        <h2>Live examples</h2>
        <div className="component-preview">
          <span className="reference-eyebrow">BUTTON VARIANTS</span>
          <div className="button-preview-row">
            <Button variant="primary" size="small" type="button">Primary</Button>
            <Button variant="subtle" size="small" type="button">Subtle</Button>
            <Button variant="quiet" size="small" type="button">Quiet</Button>
          </div>
          <span className="reference-eyebrow">DIALOG COMPONENT</span>
          <Button
            onClick={() => setDialogOpen(true)}
            size="small"
            type="button"
            variant="subtle"
          >
            Preview dialog
          </Button>
        </div>
      </section>
      {dialogOpen && (
        <Dialog
          description="This preview uses the same shared dialog component used by dashboard actions."
          onClose={() => setDialogOpen(false)}
          title="Dialog preview"
        >
          <div className="dialog-actions">
            <Button
              onClick={() => setDialogOpen(false)}
              size="small"
              type="button"
              variant="primary"
            >
              Close preview
            </Button>
          </div>
        </Dialog>
      )}
    </>
  )
}

function ColorSwatches({
  colors,
}: {
  colors: typeof darkColors
}) {
  return (
    <div className="token-color-grid">
      {colors.map(({ name, value }) => (
        <div className="token-color" key={name}>
          <span
            aria-label={`${name} color swatch`}
            className="token-swatch"
            style={{ backgroundColor: value }}
          />
          <code>{name}</code>
          <span>{value}</span>
        </div>
      ))}
    </div>
  )
}

function TokensContent() {
  return (
    <>
      <section className="reference-card">
        <span className="reference-eyebrow">AS IMPLEMENTED</span>
        <h2>Design tokens and styling values</h2>
        <p>
          Color variables are defined in <code>src/App.css</code>. Typography,
          spacing and border values are currently authored directly in the
          stylesheets rather than maintained as token variables.
        </p>
      </section>
      <section className="reference-section">
        <h2>Dark theme colors</h2>
        <ColorSwatches colors={darkColors} />
      </section>
      <section className="reference-section">
        <h2>Light theme overrides</h2>
        <ColorSwatches colors={lightColors} />
      </section>
      <section className="reference-section token-details">
        <h2>Other observed style values</h2>
        <div className="token-detail">
          <span>Font stack</span>
          <code>system-ui, 'Segoe UI', Roboto, sans-serif</code>
        </div>
        <div className="token-detail">
          <span>Navigation label</span>
          <code>10px · 4px border radius</code>
        </div>
        <div className="token-detail">
          <span>Workspace padding</span>
          <code>25px 22px 24px</code>
        </div>
        <div className="token-detail">
          <span>Initial assistant panel</span>
          <code>440px wide · 360px minimum</code>
        </div>
        <p className="reference-note">
          These are literal values used by the current UI, not a separate
          centralized spacing or type scale.
        </p>
      </section>
    </>
  )
}

export function ReferencePage({
  activeNavigation,
  onMobileNavigationToggle,
}: {
  activeNavigation: ReferenceSection
  onMobileNavigationToggle: () => void
}) {
  const pageCopy: Record<ReferenceSection, { title: string; description: string }> = {
    Documentation: {
      title: 'Documentation',
      description: 'What it does, how the demo works and how the services connect.',
    },
    Components: {
      title: 'Components',
      description: 'Reusable React components currently used by the application.',
    },
    Tokens: {
      title: 'Tokens',
      description: 'The actual color variables and styling values behind this UI.',
    },
  }
  const { title, description } = pageCopy[activeNavigation]

  return (
    <section aria-label={title} className="reference-page">
      <PageHeading
        description={description}
        onMobileNavigationToggle={onMobileNavigationToggle}
        title={title}
      />
      <div className="reference-content">
        {activeNavigation === 'Documentation' ? (
          <DocumentationContent />
        ) : activeNavigation === 'Components' ? (
          <ComponentsContent />
        ) : (
          <TokensContent />
        )}
      </div>
    </section>
  )
}
