import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { fetchHistory, thumbnailUrl } from "../api/analysis";
import { fetchGuidelineVersions } from "../api/guidelines";
import { fetchUsers } from "../api/users";
import { formatDate, statusBadgeClass, statusLabel } from "../analysisStatus";
import { Pagination } from "./Pagination";

const FILTER_KEYS = ["filename", "status", "uploaded_by", "source", "guideline_version_id", "batch_id", "created_from", "created_to"];
const STATUSES = ["queued", "processing", "succeeded", "failed", "cancelled"];

/** The URL holds dates as plain days; the API wants times. A "to" day includes that whole day. */
function apiFilters(params) {
  const filters = Object.fromEntries(FILTER_KEYS.map((key) => [key, params.get(key) ?? ""]));
  if (filters.created_from) filters.created_from = new Date(`${filters.created_from}T00:00:00`).toISOString();
  if (filters.created_to) {
    const end = new Date(`${filters.created_to}T00:00:00`);
    end.setDate(end.getDate() + 1);
    filters.created_to = end.toISOString();
  }
  return filters;
}

/** Every photo that has been analyzed or is on its way, newest first, with the filters of D-28. */
export function HistoryPage() {
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [options, setOptions] = useState({ users: [], versions: [] });

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchUsers(), fetchGuidelineVersions()])
      .then(([users, versions]) => {
        if (!cancelled) setOptions({ users, versions });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const query = params.toString();
  useEffect(() => {
    let cancelled = false;
    const search = new URLSearchParams(query);
    fetchHistory(apiFilters(search), Number(search.get("page")) || 1)
      .then((loaded) => {
        if (!cancelled) {
          setData(loaded);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.status === 400 ? "Those filters are not valid. Clear them and try again." : "We couldn't load the history. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, [query]);

  function apply(next) {
    const merged = new URLSearchParams();
    for (const key of FILTER_KEYS) if (next[key]) merged.set(key, next[key]);
    setParams(merged);
  }

  const filtered = FILTER_KEYS.some((key) => params.get(key));
  return (
    <section className="page page-flow">
      <header className="page-header">
        <h1>History</h1>
        <p className="muted">Every submitted image and where its analysis stands.</p>
      </header>

      <HistoryFilters key={FILTER_KEYS.map((key) => params.get(key) ?? "").join("|")} params={params} options={options} onApply={apply} />

      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {!data && !error && <p className="muted">Loading history…</p>}
      {data && data.items.length === 0 && (
        <div className="empty-state">
          <p>{filtered ? "No photos match these filters." : "No analyses yet."}</p>
        </div>
      )}
      {data && data.items.length > 0 && (
        <div className="panel-stack">
          <div className="table-scroll">
            <table className="user-table" aria-label="History">
              <thead>
                <tr>
                  <th scope="col">Photo</th>
                  <th scope="col">Uploaded by</th>
                  <th scope="col">Source</th>
                  <th scope="col">Status</th>
                  <th scope="col">Uploaded</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => {
                  const runId = item.primary_run_id ?? item.latest_run_id;
                  return (
                    <tr key={item.id} aria-label={item.original_filename}>
                      <td>
                        <div className="photo-cell">
                          <img className="row-thumbnail" src={thumbnailUrl(item.id)} alt="" loading="lazy" />
                          {runId ? <Link to={`/analyze/${runId}`}>{item.original_filename}</Link> : item.original_filename}
                        </div>
                      </td>
                      <td>{item.uploaded_by?.username}</td>
                      <td>{item.source === "batch" ? <Link to={`/batches/${item.batch_id}`}>Batch</Link> : "Live"}</td>
                      <td>
                        <span className={statusBadgeClass(item.status)}>{statusLabel(item.status)}</span>
                        {item.error_message && <div className="muted small">{item.error_message}</div>}
                      </td>
                      <td className="small nowrap">{formatDate(item.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Pagination pagination={data.pagination} noun="photo" onPage={(page) => setParams({ ...Object.fromEntries(params), page })} />
        </div>
      )}
    </section>
  );
}

function HistoryFilters({ params, options, onApply }) {
  const [draft, setDraft] = useState(() => Object.fromEntries(FILTER_KEYS.map((key) => [key, params.get(key) ?? ""])));
  const set = (key) => (event) => setDraft((old) => ({ ...old, [key]: event.target.value }));
  const batch = params.get("batch_id");

  return (
    <form
      className="panel"
      aria-label="Filter history"
      onSubmit={(event) => {
        event.preventDefault();
        onApply(draft);
      }}
    >
      <div className="panel-header">
        <h2>Filters</h2>
        {batch && (
          <span className="badge">
            One batch only <Link to={`/batches/${batch}`}>(open it)</Link>
          </span>
        )}
      </div>
      <div className="form-grid">
        <label className="field">
          <span>File name contains</span>
          <input type="text" name="filename" value={draft.filename} onChange={set("filename")} />
        </label>
        <label className="field">
          <span>Status</span>
          <select name="status" value={draft.status} onChange={set("status")}>
            <option value="">Any</option>
            {STATUSES.map((status) => (
              <option key={status} value={status}>
                {statusLabel(status)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Uploaded by</span>
          <select name="uploaded_by" value={draft.uploaded_by} onChange={set("uploaded_by")}>
            <option value="">Anyone</option>
            {options.users.map((user) => (
              <option key={user.id} value={user.id}>
                {user.username}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Source</span>
          <select name="source" value={draft.source} onChange={set("source")}>
            <option value="">Live and batch</option>
            <option value="live">Live uploads</option>
            <option value="batch">Batches</option>
          </select>
        </label>
        <label className="field">
          <span>Guideline version</span>
          <select name="guideline_version_id" value={draft.guideline_version_id} onChange={set("guideline_version_id")}>
            <option value="">Any</option>
            {options.versions.map((version) => (
              <option key={version.id} value={version.id}>
                Version {version.sequence}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>From</span>
          <input type="date" name="created_from" value={draft.created_from} onChange={set("created_from")} />
        </label>
        <label className="field">
          <span>To</span>
          <input type="date" name="created_to" value={draft.created_to} onChange={set("created_to")} />
        </label>
      </div>
      <div className="panel-actions">
        <button
          type="button"
          className="button button-ghost"
          onClick={() => onApply({})}
        >
          Clear filters
        </button>
        <button type="submit" className="button button-primary">
          Apply filters
        </button>
      </div>
    </form>
  );
}
