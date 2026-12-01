import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { retryRun, thumbnailUrl } from "../api/analysis";
import { cancelBatch, fetchBatch, fetchBatchPhotos, retryBatchFailures, startBatch, uploadBatchPhoto } from "../api/batches";
import {
  BATCH_POLL_MS,
  MAX_CONTEXT_CHARS,
  actionErrorMessage,
  batchProgressText,
  batchStatusLabel,
  formatDate,
  rateLimitMessage,
  statusBadgeClass,
  statusLabel,
} from "../analysisStatus";
import { useAuth } from "../auth/context";
import { OUTDATED, OUTDATED_MESSAGE } from "../rulesCard";
import { Pagination } from "./Pagination";

const UPLOADS_AT_ONCE = 4;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * One batch: fill it while it is a draft, start it, then watch its photos run. Everyone can read
 * a batch; only its creator or an admin can add photos, start, cancel or retry it.
 */
export function BatchPage() {
  const { batchId } = useParams();
  const { user } = useAuth();
  const [batch, setBatch] = useState(null);
  const [photos, setPhotos] = useState(null);
  const [page, setPage] = useState(1);
  const [loadError, setLoadError] = useState(null);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirmingCancel, setConfirmingCancel] = useState(false);
  const [context, setContext] = useState("");
  const [uploading, setUploading] = useState(false);

  const read = useCallback(() => Promise.all([fetchBatch(batchId), fetchBatchPhotos(batchId, page)]), [batchId, page]);
  // Read again after an action or on a timer, without the loading screen.
  const load = useCallback(
    () =>
      read().then(([loadedBatch, loadedPhotos]) => {
        setBatch(loadedBatch);
        setPhotos(loadedPhotos);
        return loadedBatch;
      }),
    [read],
  );

  useEffect(() => {
    let cancelled = false;
    read()
      .then(([loadedBatch, loadedPhotos]) => {
        if (cancelled) return;
        setBatch(loadedBatch);
        setPhotos(loadedPhotos);
      })
      .catch((err) => {
        if (!cancelled) setLoadError(err.status === 404 ? "We couldn't find this batch." : "We couldn't load this batch. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, [read]);

  // While photos are still being worked on, refresh the counts and the photo list.
  const live = batch && ["queued", "processing", "cancelling"].includes(batch.status);
  useEffect(() => {
    if (!live) return undefined;
    const timer = setInterval(() => load().catch(() => {}), BATCH_POLL_MS);
    return () => clearInterval(timer);
  }, [live, load]);

  async function act(action, doneText) {
    setBusy(true);
    setMessage(null);
    try {
      await action();
      const after = await load();
      // Says what was set in motion, so it stops showing once the photos it started are done.
      if (doneText) setMessage({ kind: "progress", text: doneText, status: after.status });
    } catch (err) {
      setMessage(err.code === OUTDATED
        ? { kind: "notice", text: OUTDATED_MESSAGE }
        : { kind: "error", text: actionErrorMessage(err) });
    } finally {
      setBusy(false);
      setConfirmingCancel(false);
    }
  }

  if (loadError) {
    return (
      <section className="page">
        <header className="page-header">
          <h1>Batch</h1>
        </header>
        <p className="form-error" role="alert">
          {loadError}
        </p>
        <p>
          <Link to="/batches">Back to bulk analysis</Link>
        </p>
      </section>
    );
  }
  if (!batch || !photos) {
    return (
      <section className="page">
        <p className="muted">Loading batch…</p>
      </section>
    );
  }

  const { progress } = batch;
  const isAdmin = user.role === "admin";
  const canManage = isAdmin || batch.created_by?.id === user.id;
  const mayRetryPhoto = (photo) => isAdmin || photo.uploaded_by?.id === user.id;
  const done = progress.succeeded + progress.failed + progress.cancelled;
  const percent = progress.accepted ? Math.round((done / progress.accepted) * 100) : 0;

  return (
    <section className="page page-flow">
      <header className="page-header">
        <h1>{batch.name}</h1>
        <p className="muted">
          <span className="status-badge">{batchStatusLabel(batch.status)}</span> Created by {batch.created_by?.username} on {formatDate(batch.created_at)}
          {batch.guideline_sequence ? ` · guideline version ${batch.guideline_sequence}` : ""}
        </p>
      </header>

      {batch.waiting_for_model && (
        <p className="form-notice" role="status">
          The analysis model is not answering right now. Photos wait their turn without using up their tries and carry on by themselves when the
          model is back.
        </p>
      )}
      {message && !(message.kind === "progress" && message.status !== "completed" && batch.status === "completed") && (
        <p className={message.kind === "error" ? "form-error" : "form-notice"} role={message.kind === "error" ? "alert" : "status"}>
          {message.text}
        </p>
      )}
      {!canManage && (
        <p className="muted small">
          Only the person who created this batch ({batch.created_by?.username}) or an admin can add photos to it, start it, cancel it or retry its photos.
        </p>
      )}

      {batch.status === "draft" ? (
        <>
          {canManage && <BatchUploader batchId={batch.id} onFinished={() => load().catch(() => {})} onWorkingChange={setUploading} />}
          {canManage && (
            <form
              className="panel"
              aria-label="Start the batch"
              onSubmit={(event) => {
                event.preventDefault();
                act(() => startBatch(batch.id, context), "The batch has started.");
              }}
            >
              <div className="panel-header">
                <h2>Start analysis</h2>
                <span className="muted small">{progress.accepted} accepted · {progress.rejected} rejected</span>
              </div>
              <label className="field">
                <span>Context for every photo (optional)</span>
                <textarea
                  className="reason-input"
                  rows={2}
                  maxLength={MAX_CONTEXT_CHARS}
                  value={context}
                  onChange={(event) => setContext(event.target.value)}
                />
                <span className="field-hint">
                  {context.length} of {MAX_CONTEXT_CHARS} characters. Starting uses the active guideline and locks the batch.
                </span>
              </label>
              <div className="panel-actions">
                {uploading && <span className="muted small">Wait for the uploads to finish.</span>}
                <button type="submit" className="button button-primary" disabled={busy || uploading || progress.accepted === 0}>
                  {busy ? "Starting…" : "Start analysis"}
                </button>
              </div>
            </form>
          )}
        </>
      ) : (
        <div className="panel" aria-label="Progress">
          <div className="panel-header">
            <h2>Progress</h2>
            <span className="muted small">{batchProgressText(progress)}</span>
          </div>
          <div className="progress-bar" role="progressbar" aria-label="Photos finished" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
            <span style={{ width: `${percent}%` }} />
          </div>
          <p className="muted small">
            {progress.queued} waiting · {progress.processing} analyzing · {progress.succeeded} analyzed · {progress.failed} failed · {progress.cancelled}{" "}
            cancelled
          </p>
          {batch.context && (
            <p className="muted small">
              <strong>Context:</strong> {batch.context}
            </p>
          )}
          <div className="panel-actions">
            <Link to={`/history?batch_id=${batch.id}`} className="small">
              View in history
            </Link>
            {canManage && progress.failed > 0 && batch.status !== "cancelling" && (
              <button type="button" className="button button-ghost" disabled={busy} onClick={() => act(() => retryBatchFailures(batch.id), "Failed photos are queued to try again.")}>
                Retry failed photos
              </button>
            )}
            {canManage &&
              (batch.status === "queued" || batch.status === "processing") &&
              (confirmingCancel ? (
                <>
                  <button type="button" className="button button-danger" disabled={busy} onClick={() => act(() => cancelBatch(batch.id), "Waiting photos are cancelled. Running ones will finish.")}>
                    Confirm cancel
                  </button>
                  <button type="button" className="button button-ghost" disabled={busy} onClick={() => setConfirmingCancel(false)}>
                    Keep going
                  </button>
                </>
              ) : (
                <button type="button" className="button button-ghost" disabled={busy} onClick={() => setConfirmingCancel(true)}>
                  Cancel batch
                </button>
              ))}
          </div>
        </div>
      )}

      {photos.items.length > 0 && (
        <div className="panel-stack">
          <div className="table-scroll">
            <table className="user-table" aria-label="Photos in this batch">
              <thead>
                <tr>
                  <th scope="col">Photo</th>
                  <th scope="col">Uploaded by</th>
                  <th scope="col">Status</th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {photos.items.map((photo) => (
                  <PhotoRow
                    key={photo.id}
                    photo={photo}
                    draft={batch.status === "draft"}
                    canRetry={mayRetryPhoto(photo) && batch.status !== "cancelling"}
                    busy={busy}
                    onRetry={() => act(() => retryRun(photo.run_id), `${photo.filename} is queued to try again.`)}
                  />
                ))}
              </tbody>
            </table>
          </div>
          <Pagination pagination={photos.pagination} noun="photo" onPage={setPage} />
        </div>
      )}
    </section>
  );
}

function PhotoRow({ photo, draft, canRetry, busy, onRetry }) {
  const rejected = photo.state === "rejected";
  return (
    <tr aria-label={photo.filename}>
      <td>
        <div className="photo-cell">
          {!rejected && <img className="row-thumbnail" src={thumbnailUrl(photo.submission_id)} alt="" loading="lazy" />}
          {photo.run_id ? <Link to={`/analyze/${photo.run_id}`}>{photo.filename}</Link> : photo.filename}
        </div>
      </td>
      <td>{photo.uploaded_by?.username}</td>
      <td>
        {rejected ? (
          <>
            <span className="status-badge status-off">Rejected</span>
            <div className="muted small">{photo.rejection_message}</div>
          </>
        ) : (
          <>
            <span className={statusBadgeClass(photo.status)}>{draft ? "Uploaded" : statusLabel(photo.status)}</span>
            {photo.status === "queued" && photo.retry_at && <div className="muted small">Waiting to try again</div>}
            {photo.error_message && <div className="muted small">{photo.error_message}</div>}
          </>
        )}
      </td>
      <td>
        <div className="row-actions">
          {photo.status === "failed" && photo.can_retry && canRetry && (
            <button type="button" className="button button-ghost" disabled={busy} onClick={onRetry}>
              Retry
            </button>
          )}
        </div>
      </td>
    </tr>
  );
}

/**
 * Sends the chosen photos one per request through one queue, at most a few at a time across every
 * selection, waiting out a rate limit by itself.
 */
function BatchUploader({ batchId, onFinished, onWorkingChange }) {
  const [items, setItems] = useState([]);
  const [notice, setNotice] = useState(null);
  const mounted = useRef(true);
  const queue = useRef([]);
  const lanes = useRef(0);
  const nextKey = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  function update(key, patch) {
    setItems((old) => old.map((item) => (item.key === key ? { ...item, ...patch } : item)));
  }

  async function send(entry) {
    for (;;) {
      update(entry.key, { state: "uploading", message: null });
      try {
        const photo = await uploadBatchPhoto(batchId, entry.file);
        update(entry.key, { state: photo.state, message: photo.rejection_message });
        return;
      } catch (err) {
        if (err.code !== "RATE_LIMITED" || !mounted.current) {
          update(entry.key, { state: "error", message: actionErrorMessage(err) });
          return;
        }
        const wait = err.retryAfter ?? 5;
        setNotice(`${rateLimitMessage(err)} Uploading carries on by itself.`);
        update(entry.key, { state: "waiting", message: `Paused for ${wait} s` });
        await sleep(wait * 1000 + 250);
      }
    }
  }

  async function lane() {
    lanes.current += 1;
    while (queue.current.length > 0 && mounted.current) await send(queue.current.shift());
    lanes.current -= 1;
    if (lanes.current > 0) return;
    setNotice(null);
    if (mounted.current) onFinished();
  }

  function add(fileList) {
    const entries = [...fileList].map((file) => ({ key: nextKey.current++, file, name: file.name }));
    if (entries.length === 0) return;
    setItems((old) => [...old, ...entries.map((entry) => ({ key: entry.key, name: entry.name, state: "waiting", message: null }))]);
    queue.current.push(...entries);
    const idle = Math.min(UPLOADS_AT_ONCE - lanes.current, queue.current.length);
    for (let i = 0; i < idle; i += 1) lane();
  }

  const working = items.some((item) => item.state === "waiting" || item.state === "uploading");
  useEffect(() => onWorkingChange(working), [working, onWorkingChange]);
  return (
    <div className="panel" aria-label="Add photos">
      <div className="panel-header">
        <h2>Add photos</h2>
      </div>
      <label className="field">
        <span>Photos (JPEG or PNG, up to 20 MB each)</span>
        <input
          name="photos"
          type="file"
          multiple
          accept=".jpg,.jpeg,.png,image/jpeg,image/png"
          onChange={(event) => {
            add(event.target.files);
            event.target.value = "";
          }}
        />
        <span className="field-hint">Up to {UPLOADS_AT_ONCE} are sent at a time. A file the server cannot use is listed as rejected with the reason.</span>
      </label>
      {notice && (
        <p className="form-notice" role="status">
          {notice}
        </p>
      )}
      {items.length > 0 && (
        <ul className="upload-list" aria-label="Upload progress" aria-busy={working}>
          {items.map((item) => (
            <li key={item.key}>
              <span>{item.name}</span>
              <span className={item.state === "error" || item.state === "rejected" ? "status-badge status-off" : "status-badge"}>{UPLOAD_LABELS[item.state]}</span>
              {item.message && <span className="muted small">{item.message}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const UPLOAD_LABELS = { waiting: "Waiting", uploading: "Uploading", accepted: "Accepted", rejected: "Rejected", error: "Failed" };
