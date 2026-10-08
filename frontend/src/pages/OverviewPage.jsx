import { Link } from "react-router";
import { hasRole, useAuth } from "../auth/context";
import { NAV_ITEMS } from "../navigation";
import { Icon } from "../layout/Icon";

export function OverviewPage() {
  const { user } = useAuth();
  const shortcuts = NAV_ITEMS.filter((item) => item.path !== "/" && hasRole(user, item.roles));

  return (
    <section className="page">
      <header className="page-header">
        <h1>Welcome, {user.username}</h1>
        <p className="muted">
          You are signed in as <strong>{user.role}</strong>. Pick where to start.
        </p>
      </header>
      <ul className="card-grid">
        {shortcuts.map((item) => (
          <li key={item.path}>
            <Link to={item.path} className="card-link">
              <Icon name={item.icon} size={22} />
              <span>{item.label}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
