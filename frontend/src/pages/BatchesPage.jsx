import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { createBatch, fetchBatches } from "../api/batches";
import { BATCH_STATUS_LABELS, actionErrorMessage, batchProgressText, batchStatusLabel, formatDate } from "../analysisStatus";
import { Pagination } from "./Pagination";

/** Bulk analysis: start a new batch, or open one that is already filled or running. */
export function BatchesPage() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState(null);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    fetchBatches({ status, page })
      .then((loaded) => {
        if (!cancelled) {
          setData(loaded);
          setLoadError(null);
        }
      })
      .catch(() => {
        if (!cancelled) setLoadError("We couldn't load the batches. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, [status, page]);

  async function create(event) {
    event.preventDefault();
    setCreating(true);
    setCreateError(null);
    try {
      const batch = await createBatch(name);
      navigate(`/batches/${batch.id}`);
    } catch (err) {
      setCreateError(actionErrorMessage(err));
      setCreating(false);
    }
  }

  return (
    <section className="page page-flow">
      <header className="page-header">
        <h1>Bulk analysis</h1>
        <p className="muted">Upload many images at once and track their progress.</p>
      </header>

      <form className="panel" onSubmit={create} aria-label="Start a new batch">
        <div className="panel-header">
          <h2>Start a new batch</h2>
        </div>
        <label className="field">
          <span>Batch name (optional)</span>
          <input type="text" name="batch-name" value={name} maxLength={120} onChange={(event) => setName(event.target.value)} />
          <span className="field-hint">You add the photos on the next screen. Without a name, the batch is named after today.</span>
        </label>
        {createError && (
          <p className="form-error" role="alert">
            {createError}
          </p>
        )}
        <div className="panel-actions">
          <button type="submit" className="button button-primary" disabled={creating}>
            {creating ? "Creating…" : "Create batch"}
          </button>
        </div>
      </form>

      <div className="panel-header">
        <h2>Batches</h2>
        <label className="field batch-filter">
          <span className="sr-only">Status</span>
          <select
            name="status"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
          >
            <option value="">Any status</option>
            {Object.entries(BATCH_STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {loadError && (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      )}
      {!data && !loadError && <p className="muted">Loading batches…</p>}
      {data && data.items.length === 0 && (
        <div className="empty-state">
          <p>{status ? "No batches have this status." : "No batches yet."}</p>
        </div>
      )}
      {data && data.items.length > 0 && (
        <div className="panel-stack">
          <div className="table-scroll">
            <table className="user-table" aria-label="Batches">
              <thead>
                <tr>
                  <th scope="col">Batch</th>
                  <th scope="col">Status</th>
                  <th scope="col">Progress</th>
                  <th scope="col">Created by</th>
                  <th scope="col">Created</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((batch) => (
                  <tr key={batch.id} aria-label={batch.name}>
                    <td>
                      <Link to={`/batches/${batch.id}`}>{batch.name}</Link>
                    </td>
                    <td>
                      <span className="status-badge">{batchStatusLabel(batch.status)}</span>
                    </td>
                    <td className="small">{batch.status === "draft" ? `${batch.progress.total} uploaded` : batchProgressText(batch.progress)}</td>
                    <td>{batch.created_by?.username}</td>
                    <td className="small nowrap">{formatDate(batch.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination pagination={data.pagination} noun="batch" plural="batches" onPage={setPage} />
        </div>
      )}
    </section>
  );
}
