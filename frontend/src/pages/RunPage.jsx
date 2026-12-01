import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { fetchRun, fetchRunAttempts, fetchRunStatus, fetchSubmission, retryRun, thumbnailUrl, downloadUrl } from "../api/analysis";
import { RUN_POLL_MS, actionErrorMessage, formatDate, isFinished, progressText, statusBadgeClass, statusLabel } from "../analysisStatus";
import { useAuth } from "../auth/context";
import { AttemptsPanel, RunResult } from "./RunResult";

/**
 * One photo's analysis: live status while it runs, the validated result once it succeeded, and the
 * failure with a Retry button when it failed. Reached from Analyze image, History, Bulk analysis
 * and the Overview.
 */
export function RunPage() {
  const { runId } = useParams();
  const { user } = useAuth();
  const [run, setRun] = useState(null);
  const [submission, setSubmission] = useState(null);
  const [status, setStatus] = useState(null);
  const [attempts, setAttempts] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [retry, setRetry] = useState({ busy: false, error: null });
  const [finishFailed, setFinishFailed] = useState(false);
  const [finishReads, setFinishReads] = useState(0);

  useEffect(() => {
    let cancelled = false;
    fetchRun(runId)
      .then(async (loaded) => {
        const photo = await fetchSubmission(loaded.submission_id);
        if (cancelled) return;
        setRun(loaded);
        setSubmission(photo);
        setStatus(loaded);
      })
      .catch((err) => {
        if (!cancelled) setLoadError(err.status === 404 ? "We couldn't find this analysis." : "We couldn't load this analysis. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, [runId]);

  // Poll the light status while the run is waiting or working.
  const state = status?.status;
  useEffect(() => {
    if (!state || isFinished(state)) return undefined;
    let cancelled = false;
    let timer;
    async function tick() {
      try {
        const next = await fetchRunStatus(runId);
        if (cancelled) return;
        setStatus(next);
        if (!isFinished(next.status)) timer = setTimeout(tick, RUN_POLL_MS);
      } catch {
        // A blip (the server restarting, say) must not stop the live view; the banner already says so.
        if (!cancelled) timer = setTimeout(tick, RUN_POLL_MS * 2);
      }
    }
    timer = setTimeout(tick, RUN_POLL_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [runId, state]);

  // Once it has finished, read the full run (the result) and every try, each on its own.
  useEffect(() => {
    if (!state || !isFinished(state)) return undefined;
    let cancelled = false;
    Promise.allSettled([fetchRun(runId), fetchRunAttempts(runId)]).then(([full, tries]) => {
      if (cancelled) return;
      if (full.status === "fulfilled") setRun(full.value);
      if (tries.status === "fulfilled") setAttempts(tries.value);
      setFinishFailed(full.status === "rejected" || tries.status === "rejected");
    });
    return () => {
      cancelled = true;
    };
  }, [runId, state, finishReads]);

  async function pressRetry() {
    setRetry({ busy: true, error: null });
    try {
      setStatus(await retryRun(runId));
      setAttempts(null);
      setFinishFailed(false);
      setRetry({ busy: false, error: null });
    } catch (err) {
      setRetry({ busy: false, error: actionErrorMessage(err) });
      // Someone else already retried it: show where it is now.
      if (err.code === "RUN_NOT_FAILED") fetchRunStatus(runId).then(setStatus).catch(() => {});
    }
  }

  if (loadError) {
    return (
      <section className="page">
        <header className="page-header">
          <h1>Analysis</h1>
        </header>
        <p className="form-error" role="alert">
          {loadError}
        </p>
        <p>
          <Link to="/history">Back to history</Link>
        </p>
      </section>
    );
  }
  if (!run || !submission || !status) {
    return (
      <section className="page">
        <p className="muted">Loading analysis…</p>
      </section>
    );
  }

  const mayRetry = user.role === "admin" || submission.uploaded_by?.id === user.id;
  return (
    <section className="page page-flow">
      <header className="page-header">
        <h1>{submission.original_filename}</h1>
        <p className="muted">
          Uploaded by {submission.uploaded_by?.username} on {formatDate(submission.created_at)} ·{" "}
          {submission.batch_id ? <Link to={`/batches/${submission.batch_id}`}>part of a batch</Link> : "live upload"}
        </p>
      </header>

      <div className="run-header panel">
        <img className="run-thumbnail" src={thumbnailUrl(submission.id)} alt={`Thumbnail of ${submission.original_filename}`} />
        <div className="run-status">
          <div className="panel-header">
            <h2>Status</h2>
            <span className={statusBadgeClass(status.status)}>{statusLabel(status.status)}</span>
          </div>
          {(status.status === "queued" || status.status === "processing") && (
            <p className="card-progress" role="status">
              <span className="spinner spinner-small" aria-hidden="true" />
              {progressText(status)}
            </p>
          )}
          {status.status === "succeeded" && (
            <p className="muted small">
              Analyzed {formatDate(status.finished_at)} (try {status.try_count} of {status.max_tries}).
            </p>
          )}
          {status.status === "cancelled" && <p className="muted">This photo was cancelled before it was analyzed.</p>}
          {status.status === "failed" && (
            <>
              <p className="form-error" role="alert">
                {status.error_message} <span className="small">({status.error_code})</span>
              </p>
              {status.can_retry && mayRetry && (
                <div className="panel-actions">
                  <button type="button" className="button button-primary" disabled={retry.busy} onClick={pressRetry}>
                    {retry.busy ? "Retrying…" : "Retry"}
                  </button>
                </div>
              )}
              {status.can_retry && !mayRetry && (
                <p className="muted small">Only the person who uploaded this photo ({submission.uploaded_by?.username}) or an admin can retry it.</p>
              )}
              {!status.can_retry && <p className="muted small">Trying again will not help with this failure.</p>}
            </>
          )}
          {retry.error && (
            <p className="form-error" role="alert">
              {retry.error}
            </p>
          )}
          {finishFailed && (
            <>
              <p className="form-error" role="alert">
                We couldn't load all of this analysis.
              </p>
              <div className="panel-actions">
                <button type="button" className="button button-ghost" onClick={() => setFinishReads((count) => count + 1)}>
                  Try again
                </button>
              </div>
            </>
          )}
          {run.context && (
            <p className="muted small">
              <strong>Your context:</strong> {run.context}
            </p>
          )}
          <a className="small" href={downloadUrl(submission.id)}>
            Download the original
          </a>
        </div>
      </div>

      {status.status === "succeeded" && (run.result || run.older_result) && <RunResult run={run} />}
      <AttemptsPanel attempts={attempts} isAdmin={user.role === "admin"} />
    </section>
  );
}
