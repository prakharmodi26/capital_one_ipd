import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { hasRole, useAuth } from "../auth/context";
import { NAV_SECTIONS } from "../navigation";
import { Icon } from "./Icon";
import { Logo } from "./Logo";

export function AppShell() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const sections = NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter((item) => hasRole(user, item.roles)),
  })).filter((section) => section.items.length > 0);

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await signOut();
    } finally {
      navigate("/login", { replace: true });
    }
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button
          type="button"
          className="icon-button menu-toggle"
          aria-label="Toggle navigation"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Icon name="menu" />
        </button>
        <Logo />
      </header>

      <aside className={`sidebar${menuOpen ? " is-open" : ""}`}>
        <div className="sidebar-brand">
          <Logo />
        </div>

        <nav aria-label="Main" className="sidebar-nav">
          {sections.map((section) => (
            <div key={section.title} className="nav-section">
              <p className="nav-section-title">{section.title}</p>
              <ul>
                {section.items.map((item) => (
                  <li key={item.path}>
                    <NavLink
                      to={item.path}
                      end={item.path === "/"}
                      className="nav-link"
                      onClick={() => setMenuOpen(false)}
                    >
                      <Icon name={item.icon} />
                      <span>{item.label}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="user-card">
            <span className="avatar" aria-hidden="true">
              {user.username.slice(0, 1).toUpperCase()}
            </span>
            <span className="user-meta">
              <span className="user-name">{user.username}</span>
              <span className={`role-badge role-${user.role}`}>{user.role}</span>
            </span>
          </div>
          <button type="button" className="button button-ghost" onClick={handleSignOut} disabled={signingOut}>
            <Icon name="logout" />
            {signingOut ? "Signing out…" : "Sign out"}
          </button>
        </div>
      </aside>

      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} aria-hidden="true" />}

      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
