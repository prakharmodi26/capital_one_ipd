import { useEffect, useState } from "react";
import { approveAccessRequest, fetchPendingAccessRequests, rejectAccessRequest } from "../api/accessRequests";
import { ApiError } from "../api/client";

export function AccessRequestsPage() {
  const [requests, setRequests] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    let cancelled = false;
    fetchPendingAccessRequests()
      .then((pending) => {
        if (!cancelled) setRequests(pending);
      })
      .catch(() => {
        if (!cancelled) setLoadError("We couldn't load access requests. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function decide(request, action) {
    setBusyId(request.id);
    setMessage(null);
    try {
      if (action === "approve") {
        await approveAccessRequest(request.id);
        setMessage({ kind: "notice", text: `Approved. ${request.email} can sign in with the password they chose.` });
      } else {
        await rejectAccessRequest(request.id);
        setMessage({ kind: "notice", text: `Rejected the request from ${request.email}.` });
      }
      removeFromList(request.id);
    } catch (err) {
      setMessage({ kind: "error", text: decideErrorMessage(err) });
      // Another admin already handled it, so it doesn't belong in the list anymore.
      if (err instanceof ApiError && err.code === "REQUEST_DECIDED") removeFromList(request.id);
    } finally {
      setBusyId(null);
    }
  }

  function removeFromList(id) {
    setRequests((old) => old.filter((r) => r.id !== id));
  }

  return (
    <section className="page">
      <header className="page-header">
        <h1>Access requests</h1>
        <p className="muted">People asking for an account. Approving creates it with the password they chose.</p>
      </header>

      {message && (
        <p className={message.kind === "error" ? "form-error" : "form-notice"} role={message.kind === "error" ? "alert" : "status"}>
          {message.text}
        </p>
      )}
      {loadError && (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      )}
      {!requests && !loadError && <p className="muted">Loading requests…</p>}
      {requests?.length === 0 && <p className="muted">No requests waiting.</p>}

      {requests?.length > 0 && (
        <ul className="request-list" aria-label="Pending access requests">
          {requests.map((r) => (
            <li key={r.id} className="panel">
              <div className="panel-header">
                <h2>{r.email}</h2>
                <span className="muted small">
                  {r.username} · asked {formatDate(r.created_at)}
                </span>
              </div>
              <p className="request-reason">{r.reason}</p>
              <div className="panel-actions">
                <button type="button" className="button button-ghost" disabled={busyId !== null} onClick={() => decide(r, "reject")}>
                  Reject
                </button>
                <button type="button" className="button button-primary" disabled={busyId !== null} onClick={() => decide(r, "approve")}>
                  {busyId === r.id ? "Working…" : "Approve"}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function decideErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.code === "REQUEST_DECIDED") return "Another admin already handled this request.";
    if (error.code === "ACCOUNT_EXISTS") return "An account with this email or username already exists. Reject this request.";
    if (error.code === "FORBIDDEN") return "Only admins can approve access requests.";
  }
  return "We couldn't save that decision. Try again in a moment.";
}

function formatDate(iso) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}