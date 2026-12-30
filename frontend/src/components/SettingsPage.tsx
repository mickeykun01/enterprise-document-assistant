import { useEffect, useState } from 'react'
import {
  Bell,
  Info,
  Menu,
  Palette,
  SlidersHorizontal,
  UserRound,
} from 'lucide-react'
import type { FormEvent } from 'react'
import {
  defaultPreferences,
  initialProfile,
} from '../data/mockData'
import type {
  SettingsSection,
  UserPreferences,
  UserProfile,
} from '../types'
import { Button } from './ui/Button'

interface SettingsPageProps {
  onMobileNavigationToggle: () => void
  profile?: Partial<UserProfile> | null
  preferences: UserPreferences
  section: SettingsSection
  onProfileSave: (profile: UserProfile) => void
  onPreferencesSave: (preferences: UserPreferences) => void
  onSectionChange: (section: SettingsSection) => void
}

const settingSections: {
  id: SettingsSection
  label: string
  icon: typeof SlidersHorizontal
}[] = [
  { id: 'General', label: 'General', icon: SlidersHorizontal },
  { id: 'Profile', label: 'Profile', icon: UserRound },
  { id: 'Appearance', label: 'Appearance', icon: Palette },
  { id: 'Notifications', label: 'Notifications', icon: Bell },
  { id: 'Account', label: 'Account information', icon: UserRound },
  { id: 'Application', label: 'Application info', icon: Info },
]

function initialsFromName(name: string) {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0] ?? '')
    .join('')
    .toUpperCase()
}

function normalizeProfile(profile?: Partial<UserProfile> | null): UserProfile {
  const displayName =
    typeof profile?.displayName === 'string' && profile.displayName.trim()
      ? profile.displayName.trim()
      : initialProfile.displayName
  const initials =
    typeof profile?.initials === 'string' && profile.initials.trim()
      ? profile.initials.trim().slice(0, 3).toUpperCase()
      : initialsFromName(displayName) || initialProfile.initials
  const email =
    typeof profile?.email === 'string' && profile.email.trim()
      ? profile.email.trim()
      : initialProfile.email
  const role =
    typeof profile?.role === 'string' && profile.role.trim()
      ? profile.role.trim()
      : initialProfile.role

  return { displayName, initials, email, role }
}

export function SettingsPage({
  onMobileNavigationToggle,
  profile,
  preferences,
  section,
  onProfileSave,
  onPreferencesSave,
  onSectionChange,
}: SettingsPageProps) {
  const safeProfile = normalizeProfile(profile)
  const [profileDraft, setProfileDraft] = useState(safeProfile)
  const [preferencesDraft, setPreferencesDraft] = useState(preferences)

  useEffect(() => {
    document.documentElement.dataset.theme = preferencesDraft.theme
    return () => {
      document.documentElement.dataset.theme = preferences.theme
    }
  }, [preferencesDraft.theme, preferences.theme])

  const saveProfile = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const displayName =
      profileDraft.displayName.trim() || safeProfile.displayName
    const savedProfile = {
      ...profileDraft,
      displayName,
      initials:
        (profileDraft.initials.trim() ||
          initialsFromName(displayName) ||
          safeProfile.initials)
          .slice(0, 3)
          .toUpperCase(),
      email: profileDraft.email.trim() || safeProfile.email,
    }
    setProfileDraft(savedProfile)
    onProfileSave(savedProfile)
  }

  const savePreferences = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    onPreferencesSave(preferencesDraft)
  }

  const cancelPreferences = () => setPreferencesDraft(preferences)
  const resetPreferences = () => setPreferencesDraft(defaultPreferences)

  return (
    <section aria-label="Settings" className="settings-page">
      <header className="settings-heading">
        <button
          aria-label="Open navigation"
          className="mobile-menu-button ui-button ui-button--quiet ui-button--icon"
          onClick={onMobileNavigationToggle}
          title="Open navigation"
          type="button"
        >
          <Menu aria-hidden="true" size={17} />
        </button>
        <h1>Settings</h1>
        <p>Manage your profile and workspace preferences.</p>
      </header>

      <div className="settings-layout">
        <nav aria-label="Settings sections" className="settings-nav">
          {settingSections.map(({ id, icon: Icon, label }) => (
            <button
              aria-current={section === id ? 'page' : undefined}
              className={`settings-nav-item${section === id ? ' is-active' : ''}`}
              key={id}
              onClick={() => onSectionChange(id)}
              type="button"
            >
              <Icon aria-hidden="true" size={15} />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="settings-content">
          {section === 'Profile' && (
            <form className="settings-form" onSubmit={saveProfile}>
              <div className="settings-section-title">
                <h2>Profile settings</h2>
                <p>These details are stored only in this browser.</p>
              </div>
              <div className="profile-edit-avatar">
                <span aria-hidden="true" className="profile-avatar profile-avatar--large">
                  {profileDraft.initials ||
                    initialsFromName(profileDraft.displayName) ||
                    safeProfile.initials}
                </span>
                <div>
                  <strong>Avatar initials</strong>
                  <p>Use up to three letters as your workspace avatar.</p>
                </div>
              </div>
              <label className="settings-field">
                <span>Display name</span>
                <input
                  maxLength={60}
                  onChange={(event) => {
                    const displayName = event.currentTarget.value
                    setProfileDraft((current) => ({
                      ...current,
                      displayName,
                      initials:
                        current.initials === initialsFromName(current.displayName)
                          ? initialsFromName(displayName)
                          : current.initials,
                    }))
                  }}
                  required
                  value={profileDraft.displayName}
                />
              </label>
              <label className="settings-field">
                <span>Avatar initials</span>
                <input
                  maxLength={3}
                  onChange={(event) => {
                    const initials = event.currentTarget.value.toUpperCase()
                    setProfileDraft((current) => ({
                      ...current,
                      initials,
                    }))
                  }}
                  required
                  value={profileDraft.initials}
                />
              </label>
              <label className="settings-field">
                <span>Email address</span>
                <input
                  autoComplete="email"
                  onChange={(event) => {
                    const email = event.currentTarget.value
                    setProfileDraft((current) => ({
                      ...current,
                      email,
                    }))
                  }}
                  required
                  type="email"
                  value={profileDraft.email}
                />
              </label>
              <div className="settings-readonly">
                <span>Workspace role</span>
                <strong>{safeProfile.role}</strong>
                <small>Role changes require a connected workspace service.</small>
              </div>
              <SettingsActions
                onCancel={() => setProfileDraft(safeProfile)}
                onReset={() => setProfileDraft(initialProfile)}
              />
            </form>
          )}

          {(section === 'General' ||
            section === 'Appearance' ||
            section === 'Notifications') && (
            <form className="settings-form" onSubmit={savePreferences}>
              <div className="settings-section-title">
                <h2>
                  {section === 'General'
                    ? 'General preferences'
                    : section === 'Appearance'
                      ? 'Appearance'
                      : 'Notification preferences'}
                </h2>
                <p>Preferences are saved locally on this device.</p>
              </div>

              {section === 'General' && (
                <>
                  <label className="settings-field">
                    <span>Language</span>
                    <select
                      onChange={(event) => {
                        const language = event.currentTarget.value
                        setPreferencesDraft((current) => ({
                          ...current,
                          language,
                        }))
                      }}
                      value={preferencesDraft.language}
                    >
                      <option>English</option>
                      <option>Spanish</option>
                      <option>French</option>
                      <option>German</option>
                    </select>
                  </label>
                  <label className="settings-field">
                    <span>Time zone</span>
                    <select
                      onChange={(event) => {
                        const timeZone = event.currentTarget.value
                        setPreferencesDraft((current) => ({
                          ...current,
                          timeZone,
                        }))
                      }}
                      value={preferencesDraft.timeZone}
                    >
                      <option>UTC</option>
                      <option>America/New_York</option>
                      <option>America/Los_Angeles</option>
                      <option>Europe/London</option>
                      <option>Asia/Kolkata</option>
                    </select>
                  </label>
                  <div className="settings-note">
                    Language and time zone adjust date labels in this demo. The
                    rest of the interface is currently English-only.
                  </div>
                </>
              )}

              {section === 'Appearance' && (
                <fieldset aria-label="Color theme" className="theme-options" role="radiogroup">
                  <legend>Color theme</legend>
                  <label
                    className={`theme-option theme-option--dark${preferencesDraft.theme === 'dark' ? ' is-selected' : ''}`}
                  >
                    <input
                      aria-label="Dark theme"
                      checked={preferencesDraft.theme === 'dark'}
                      name="color-theme"
                      onChange={() =>
                        setPreferencesDraft((current) => ({
                          ...current,
                          theme: 'dark',
                        }))
                      }
                      type="radio"
                      value="dark"
                    />
                    <span className="theme-preview theme-preview--dark" />
                    <span>
                      <strong>Dark</strong>
                      <small>Charcoal surfaces and blue accents</small>
                    </span>
                  </label>
                  <label
                    className={`theme-option theme-option--light${preferencesDraft.theme === 'light' ? ' is-selected' : ''}`}
                  >
                    <input
                      aria-label="Light theme"
                      checked={preferencesDraft.theme === 'light'}
                      name="color-theme"
                      onChange={() =>
                        setPreferencesDraft((current) => ({
                          ...current,
                          theme: 'light',
                        }))
                      }
                      type="radio"
                      value="light"
                    />
                    <span className="theme-preview theme-preview--light" />
                    <span>
                      <strong>Light</strong>
                      <small>Soft neutral surfaces and blue accents</small>
                    </span>
                  </label>
                </fieldset>
              )}

              {section === 'Notifications' && (
                <div className="notification-options">
                  <PreferenceToggle
                    checked={preferencesDraft.documentNotifications}
                    description="Show local feedback when a document's demo processing finishes."
                    label="Document processing"
                    onChange={(checked) =>
                      setPreferencesDraft((current) => ({
                        ...current,
                        documentNotifications: checked,
                      }))
                    }
                  />
                  <PreferenceToggle
                    checked={preferencesDraft.assistantNotifications}
                    description="Show local feedback when a sample assistant response is ready."
                    label="Assistant responses"
                    onChange={(checked) =>
                      setPreferencesDraft((current) => ({
                        ...current,
                        assistantNotifications: checked,
                      }))
                    }
                  />
                </div>
              )}

              <SettingsActions
                onCancel={cancelPreferences}
                onReset={resetPreferences}
              />
            </form>
          )}

          {section === 'Account' && (
            <div className="settings-form">
              <div className="settings-section-title">
                <h2>Account information</h2>
                <p>Account data is read-only until identity services are connected.</p>
              </div>
              <InfoRow label="Display name" value={safeProfile.displayName} />
              <InfoRow label="Email address" value={safeProfile.email} />
              <InfoRow label="Workspace role" value={safeProfile.role} />
              <InfoRow label="Authentication" value="Not connected (demo mode)" />
              <div className="settings-inline-action">
                <span>Update your local profile details.</span>
                <Button
                  onClick={() => onSectionChange('Profile')}
                  size="small"
                  variant="subtle"
                  type="button"
                >
                  Edit profile
                </Button>
              </div>
            </div>
          )}

          {section === 'Application' && (
            <div className="settings-form">
              <div className="settings-section-title">
                <h2>Application information</h2>
                <p>About this frontend environment.</p>
              </div>
              <InfoRow label="Application" value="Enterprise Document Assistant" />
              <InfoRow label="Environment" value="Public demo session" />
              <InfoRow label="Document service" value="FastAPI demo API" />
              <InfoRow label="AI service" value="Grounded answers with citations" />
              <div className="settings-note">
                Uploaded PDFs are scoped to a temporary anonymous session. Its HttpOnly cookie is inaccessible to frontend JavaScript.
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

function SettingsActions({
  onCancel,
  onReset,
}: {
  onCancel: () => void
  onReset: () => void
}) {
  return (
    <div className="settings-actions">
      <Button onClick={onReset} size="small" type="button" variant="quiet">
        Reset
      </Button>
      <span />
      <Button onClick={onCancel} size="small" type="button" variant="subtle">
        Cancel
      </Button>
      <Button size="small" type="submit" variant="primary">
        Save changes
      </Button>
    </div>
  )
}

function PreferenceToggle({
  checked,
  description,
  label,
  onChange,
}: {
  checked: boolean
  description: string
  label: string
  onChange: (checked: boolean) => void
}) {
  return (
    <label className="preference-toggle-row">
      <span>
        <strong>{label}</strong>
        <small>{description}</small>
      </span>
      <input
        checked={checked}
        onChange={(event) => onChange(event.currentTarget.checked)}
        type="checkbox"
      />
      <i aria-hidden="true" />
    </label>
  )
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="settings-info-row">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}
