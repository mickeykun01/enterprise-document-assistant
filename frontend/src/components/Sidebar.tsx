import { useEffect, useRef, useState } from 'react'
import {
  Blocks,
  ChartColumn,
  ChevronDown,
  FileText,
  Folder,
  House,
  Layers,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Users,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { NavigationItem, SettingsSection, UserProfile } from '../types'

interface SidebarProps {
  activeNavigation: NavigationItem
  isCollapsed: boolean
  isMobileOpen: boolean
  profile: UserProfile
  onClose: () => void
  onNavigate: (navigationItem: NavigationItem) => void
  onOpenSettings: (section: SettingsSection) => void
  onToggleCollapsed: () => void
}

const knowledgeNavigation: { label: NavigationItem; icon: LucideIcon }[] = [
  { label: 'Documentation', icon: FileText },
  { label: 'Components', icon: Blocks },
  { label: 'Tokens', icon: Layers },
]

function NavigationButton({
  active,
  icon: Icon,
  label,
  onClick,
  nested = false,
}: {
  active: boolean
  icon: LucideIcon
  label: NavigationItem
  onClick: () => void
  nested?: boolean
}) {
  return (
    <button
      aria-current={active ? 'page' : undefined}
      aria-label={label === 'Q3_Assets' ? 'Q3 Assets' : label}
      className={`navigation-item${active ? ' is-active' : ''}${nested ? ' is-nested' : ''}`}
      onClick={onClick}
      title={label}
      type="button"
    >
      <Icon aria-hidden="true" size={15} strokeWidth={1.8} />
      <span>{label === 'Q3_Assets' ? 'Q3 Assets' : label}</span>
    </button>
  )
}

export function Sidebar({
  activeNavigation,
  isCollapsed,
  isMobileOpen,
  profile,
  onClose,
  onNavigate,
  onOpenSettings,
  onToggleCollapsed,
}: SidebarProps) {
  const [knowledgeExpanded, setKnowledgeExpanded] = useState(true)
  const [projectsExpanded, setProjectsExpanded] = useState(true)
  const [tagsExpanded, setTagsExpanded] = useState(true)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const profileMenu = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!profileMenuOpen) return

    const closeOnOutsideClick = (event: PointerEvent) => {
      if (!profileMenu.current?.contains(event.target as Node)) {
        setProfileMenuOpen(false)
      }
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setProfileMenuOpen(false)
    }
    document.addEventListener('pointerdown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [profileMenuOpen])

  const navigate = (label: NavigationItem) => {
    onNavigate(label)
    onClose()
  }

  const openSettings = (section: SettingsSection) => {
    setProfileMenuOpen(false)
    onOpenSettings(section)
    onClose()
  }

  return (
    <aside
      className={`sidebar${isCollapsed ? ' sidebar--collapsed' : ''}${isMobileOpen ? ' sidebar--mobile-open' : ''}`}
    >
      <div className="sidebar-brand">
        <div className="sidebar-brand-copy">
          <span aria-hidden="true" className="sidebar-brand-mark">
            <FileText size={15} strokeWidth={1.8} />
          </span>
          <span className="sidebar-brand-title">Document Assistant</span>
        </div>
        <button
          aria-controls="workspace-navigation"
          aria-expanded={!isCollapsed}
          aria-label={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className="sidebar-collapse-toggle"
          onClick={onToggleCollapsed}
          title={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          type="button"
        >
          {isCollapsed ? (
            <PanelLeftOpen aria-hidden="true" size={16} />
          ) : (
            <PanelLeftClose aria-hidden="true" size={16} />
          )}
        </button>
      </div>
      <div className="sidebar-profile-area" ref={profileMenu}>
        <button
          aria-expanded={profileMenuOpen}
          aria-haspopup="menu"
          className="sidebar-profile"
          onClick={() => setProfileMenuOpen((isOpen) => !isOpen)}
          title="Open account menu"
          type="button"
        >
          <span aria-hidden="true" className="profile-avatar">
            {profile.initials}
          </span>
          <span className="profile-copy">
            <strong>{profile.displayName}</strong>
            <span>{profile.role}</span>
          </span>
          <ChevronDown aria-hidden="true" className="profile-chevron" size={14} />
        </button>
        {profileMenuOpen && (
          <div className="profile-menu" role="menu">
            <div className="profile-menu-heading">
              <strong>{profile.displayName}</strong>
              <span>{profile.email}</span>
            </div>
            <button
              onClick={() => openSettings('Profile')}
              role="menuitem"
              type="button"
            >
              Edit profile
            </button>
            <button
              onClick={() => openSettings('Account')}
              role="menuitem"
              type="button"
            >
              Account information
            </button>
            <button
              onClick={() => openSettings('General')}
              role="menuitem"
              type="button"
            >
              Preferences
            </button>
          </div>
        )}
      </div>

      <nav
        aria-label="Workspace navigation"
        className="sidebar-navigation"
        id="workspace-navigation"
      >
        <div className="sidebar-section-label">Workspace</div>
        <NavigationButton
          active={activeNavigation === 'Home'}
          icon={House}
          label="Home"
          onClick={() => navigate('Home')}
        />
        <NavigationButton
          active={activeNavigation === 'Team'}
          icon={Users}
          label="Team"
          onClick={() => navigate('Team')}
        />

        <button
          aria-expanded={knowledgeExpanded}
          className="sidebar-section-heading"
          onClick={() => setKnowledgeExpanded((expanded) => !expanded)}
          type="button"
        >
          <span className="sidebar-section-label">Knowledge Base</span>
          <ChevronDown
            aria-hidden="true"
            className={knowledgeExpanded ? '' : 'chevron-collapsed'}
            size={13}
          />
        </button>
        {knowledgeExpanded && (
          <div className="sidebar-group">
            {knowledgeNavigation.map(({ icon, label }) => (
              <NavigationButton
                active={activeNavigation === label}
                icon={icon}
                key={label}
                label={label}
                onClick={() => navigate(label)}
              />
            ))}
          </div>
        )}

        <button
          aria-expanded={projectsExpanded}
          className="sidebar-section-heading"
          onClick={() => setProjectsExpanded((expanded) => !expanded)}
          type="button"
        >
          <span className="sidebar-section-label">Projects</span>
          <ChevronDown
            aria-hidden="true"
            className={projectsExpanded ? '' : 'chevron-collapsed'}
            size={13}
          />
        </button>
        {projectsExpanded && (
          <div className="sidebar-group">
            <NavigationButton
              active={activeNavigation === 'Design System'}
              icon={Folder}
              label="Design System"
              onClick={() => navigate('Design System')}
            />
            <NavigationButton
              active={activeNavigation === 'Marketing'}
              icon={ChartColumn}
              label="Marketing"
              onClick={() => navigate('Marketing')}
            />
            <NavigationButton
              active={activeNavigation === 'Q3_Assets'}
              icon={Folder}
              label="Q3_Assets"
              nested
              onClick={() => navigate('Q3_Assets')}
            />
          </div>
        )}

        <button
          aria-expanded={tagsExpanded}
          className="sidebar-section-heading sidebar-tags-heading"
          onClick={() => setTagsExpanded((expanded) => !expanded)}
          type="button"
        >
          <span className="sidebar-section-label">Tags</span>
          <ChevronDown
            aria-hidden="true"
            className={tagsExpanded ? '' : 'chevron-collapsed'}
            size={13}
          />
        </button>
        {tagsExpanded && (
          <div className="sidebar-group">
            <button
              aria-label="Urgent tag"
              aria-current={activeNavigation === 'Urgent' ? 'page' : undefined}
              className={`tag-navigation${activeNavigation === 'Urgent' ? ' is-active' : ''}`}
              onClick={() => navigate('Urgent')}
              title="Urgent"
              type="button"
            >
              <span className="tag-dot tag-dot--blue" />
              <span>Urgent</span>
            </button>
            <button
              aria-label="Reviewed tag"
              aria-current={activeNavigation === 'Reviewed' ? 'page' : undefined}
              className={`tag-navigation${activeNavigation === 'Reviewed' ? ' is-active' : ''}`}
              onClick={() => navigate('Reviewed')}
              title="Reviewed"
              type="button"
            >
              <span className="tag-dot tag-dot--muted" />
              <span>Reviewed</span>
            </button>
          </div>
        )}
      </nav>

      <div className="sidebar-bottom">
        <NavigationButton
          active={activeNavigation === 'Settings'}
          icon={Settings}
          label="Settings"
          onClick={() => navigate('Settings')}
        />
      </div>
    </aside>
  )
}
