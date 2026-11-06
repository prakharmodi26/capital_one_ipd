import { useEffect, useState } from "react";
import { Link } from "react-router";
import { fetchRecentAnalyses, fetchReviewCount } from "../api/dashboard";
import { fetchActiveGuideline } from "../api/guidelines";
import { useAuth } from "../auth/context";

const VERDICT_LABELS = { aligned: "Aligned", not_aligned: "Not aligned", needs_review: "Needs review" };
const STATUS_LABELS = { queued: "Queued", processing: "Processing", failed: "Failed", cancelled: "Cancelled" };

function describe(item) {
  if (item.effective_verdict) return VERDICT_LABELS[item.effective_verdict] ?? item.effective_verdict;
  return STATUS_LABELS[item.status] ?? item.status;
}

export function OverviewPage() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchRecentAnalyses(), fetchReviewCount(), fetchActiveGuideline()])
      .then(([recent, reviewCount, guideline]) => {
        if (!cancelled) setData({ recent, reviewCount, guideline });
      })
      .catch(() => {
        if (!cancelled) setError("We couldn't load the dashboard. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="page">
      <header className="page-header">
        <h1>Welcome, {user.username}</h1>
        <p className="muted">
          You are signed in as <strong>{user.role}</strong>.
        </p>
      </header>

      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {!data && !error && <p className="muted">Loading dashboard…</p>}

      {data && (
        <div className="dashboard-grid">
          <div className="panel" aria-label="Recent analyses">
            <div className="panel-header">
              <h2>Recent analyses</h2>
              <Link to="/history">View all</Link>
            </div>
            {data.recent.length === 0 ? (
              <p className="muted small">No analyses yet.</p>
            ) : (
              <ul className="recent-list">
                {data.recent.map((item) => (
                  <li key={item.id}>
                    <Link to="/history">{item.original_filename}</Link>
                    <span className="badge">{describe(item)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="panel" aria-label="Waiting for review">
            <div className="panel-header">
              <h2>Waiting for review</h2>
              <Link to="/review">Open queue</Link>
            </div>
            <p className="stat-value" aria-label="Items waiting for review">
              {data.reviewCount}
            </p>
            <p className="muted small">{data.reviewCount === 1 ? "item needs" : "items need"} a decision.</p>
          </div>

          <div className="panel" aria-label="Active guideline">
            <div className="panel-header">
              <h2>Active guideline</h2>
              <Link to="/guidelines">Open</Link>
            </div>
            {data.guideline ? (
              <>
                <p>
                  <strong>Version {data.guideline.sequence}</strong>
                </p>
                <p className="muted small">
                  Saved by {data.guideline.created_by} on{" "}
                  {new Date(data.guideline.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                </p>
              </>
            ) : (
              <p className="muted small">No guideline has been saved yet.</p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
