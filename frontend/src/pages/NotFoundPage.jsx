import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <section className="page status-page">
      <p className="status-code">404</p>
      <h1>Page not found</h1>
      <p className="muted">The page you're looking for doesn't exist.</p>
      <Link to="/" className="button button-primary">
        Back to overview
      </Link>
    </section>
  );
}
