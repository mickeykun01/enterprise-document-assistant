import { Menu, UsersRound } from 'lucide-react'

export function TeamPage({
  onMobileNavigationToggle,
}: {
  onMobileNavigationToggle: () => void
}) {
  return (
    <section aria-label="Team" className="section-page">
      <header className="workspace-heading">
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
          <h1>Team</h1>
          <p>Workspace members and access.</p>
        </div>
      </header>
      <div className="section-empty-state">
        <span className="empty-state-icon">
          <UsersRound aria-hidden="true" size={20} />
        </span>
        <h2>Team management is not connected</h2>
        <p>
          This frontend demo has no team service, so member invitations and access
          management are unavailable.
        </p>
      </div>
    </section>
  )
}
