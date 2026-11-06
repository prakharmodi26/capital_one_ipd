/** Previous / Next for a paginated list: `pagination` is the API's `{page, total_pages, total_items}`. */
export function Pagination({ pagination, noun, plural = `${noun}s`, onPage }) {
  const { page, total_pages: totalPages, total_items: total } = pagination;
  return (
    <nav className="panel-actions pagination" aria-label="Pages">
      <span className="muted small">
        {total} {total === 1 ? noun : plural} · page {page} of {Math.max(totalPages, 1)}
      </span>
      <button type="button" className="button button-ghost" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </button>
      <button type="button" className="button button-ghost" disabled={page >= totalPages} onClick={() => onPage(page + 1)}>
        Next
      </button>
    </nav>
  );
}
