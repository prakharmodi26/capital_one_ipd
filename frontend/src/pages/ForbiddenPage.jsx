import { Link } from "react-router";

export function ForbiddenPage() {
  return (
    <section className="page status-page">
      <p className="status-code">403</p>
      <h1>You don't have access to this page</h1>
      <p className="muted">It is only available to administrators.</p>
      <Link to="/" className="button button-primary">
        Back to overview
      </Link>
    </section>
  );
}
