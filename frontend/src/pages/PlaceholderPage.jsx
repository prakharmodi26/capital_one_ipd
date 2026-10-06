// Stand-in for views that later backlog items will build out.
export function PlaceholderPage({ title, description }) {
  return (
    <section className="page">
      <header className="page-header">
        <h1>{title}</h1>
        <p className="muted">{description}</p>
      </header>
      <div className="empty-state">
        <p>This view is coming in a later sprint.</p>
      </div>
    </section>
  );
}
