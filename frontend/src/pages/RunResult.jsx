import { formatDate } from "../analysisStatus";
import { BrandScore } from "./BrandScore";

const ANSWER_LABELS = { cannot_assess: "Can't assess", not_applicable: "N/A" };

/**
 * The validated result of one run: the photo summary and one answer per criterion of the
 * guideline's answer card. There is no verdict and no pass or fail; the answers are suggestions.
 */
export function RunResult({ run }) {
  const { result, provenance } = run;
  const summary = result.photo_summary;
  return (
    <div className="run-result">
      <p className="form-notice">
        Suggestion only. Each criterion is scored on its own, where 100 matches the guideline. Confidence is how sure the model was and is not
        calibrated yet.
      </p>

      <BrandScore score={run.brand_score} />

      <div className="panel" aria-label="Photo summary">
        <div className="panel-header">
          <h2>Photo summary</h2>
        </div>
        <p>{summary.content_description}</p>
        <p className="muted">{summary.vibe_and_mood}</p>
        <p>
          <span className="badge">Sentiment: {summary.sentiment.label}</span> <span className="muted small">{summary.sentiment.analysis}</span>
        </p>
        {summary.mood_words.length > 0 && (
          <p className="word-list">
            {summary.mood_words.map((word) => (
              <span key={word} className="badge">
                {word}
              </span>
            ))}
          </p>
        )}
        {summary.response_to_user && (
          <div className="form-notice" aria-label="Answer to your question">
            <strong>Answer to your question:</strong> {summary.response_to_user}
          </div>
        )}
      </div>

      <div className="panel" aria-label="Criteria">
        <div className="panel-header">
          <h2>Criteria</h2>
          <span className="muted small">{result.answers.length} answered</span>
        </div>
        <div className="table-scroll">
          <table className="user-table" aria-label="Answers by criterion">
            <thead>
              <tr>
                <th scope="col">Criterion</th>
                <th scope="col">Answer</th>
                <th scope="col">Confidence</th>
                <th scope="col">Evidence</th>
              </tr>
            </thead>
            <tbody>
              {result.answers.map((answer) => (
                <tr key={answer.id}>
                  <td>
                    <div className="user-cell-email">{answer.name}</div>
                    <div className="muted small">
                      {answer.weight} weight{answer.must_pass ? " · must pass" : ""}
                    </div>
                  </td>
                  <td>
                    <span className="badge">{ANSWER_LABELS[answer.answer] ?? `${answer.answer} / 100`}</span>
                  </td>
                  <td className="small">{answer.confidence == null ? "-" : `${Math.round(answer.confidence * 100)}%`}</td>
                  <td className="small">{answer.evidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {result.mood.length > 0 && (
          <p className="muted small">Mood: {result.mood.map((m) => `${m.positive_word} (${m.answer})`).join(", ")}</p>
        )}
      </div>

      <p className="muted small">
        Guideline version {provenance.guideline_sequence} · answer card {provenance.answer_card_version} · {provenance.output_schema_version} ·{" "}
        {provenance.model_returned ?? provenance.model_requested}
        {result.file_facts && <> · {fileFacts(result.file_facts)}</>}
      </p>
    </div>
  );
}

function fileFacts(facts) {
  const parts = [facts.format, facts.width && facts.height ? `${facts.width} x ${facts.height}` : null];
  if (facts.size_bytes) parts.push(`${(facts.size_bytes / (1024 * 1024)).toFixed(1)} MB`);
  return [parts.filter(Boolean).join(" "), `camera data: ${facts.has_camera_data ? "yes" : "none"}`, `color profile: ${facts.color_space ?? "none"}`].join(" · ");
}

const OUTCOME_LABELS = {
  running: "Running",
  succeeded: "Succeeded",
  failed: "Failed",
  retry_scheduled: "Failed, will retry",
  abandoned: "Abandoned (worker stopped)",
};

/** Every try of a run. Admins also see the raw model replies, which are kept for audit. */
export function AttemptsPanel({ attempts, isAdmin }) {
  if (!attempts || attempts.length === 0) return null;
  return (
    <div className="panel" aria-label="Attempts">
      <div className="panel-header">
        <h2>Attempts</h2>
      </div>
      <div className="table-scroll">
        <table className="user-table" aria-label="Attempts by try">
          <thead>
            <tr>
              <th scope="col">Try</th>
              <th scope="col">Started</th>
              <th scope="col">Took</th>
              <th scope="col">Outcome</th>
              <th scope="col">Error code</th>
            </tr>
          </thead>
          <tbody>
            {attempts.map((attempt) => (
              <tr key={attempt.attempt_number}>
                <td>{attempt.attempt_number}</td>
                <td className="small nowrap">{formatDate(attempt.started_at)}</td>
                <td className="small">{attempt.latency_ms == null ? "-" : `${(attempt.latency_ms / 1000).toFixed(1)} s`}</td>
                <td>{OUTCOME_LABELS[attempt.outcome] ?? attempt.outcome}</td>
                <td className="small">{attempt.error_code ?? "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {isAdmin &&
        attempts
          .filter((attempt) => attempt.raw_responses && (attempt.raw_responses.card || attempt.raw_responses.summary))
          .map((attempt) => (
            <details key={attempt.attempt_number} className="card-json">
              <summary>Raw model replies for try {attempt.attempt_number}</summary>
              {["card", "summary"].map(
                (name) => attempt.raw_responses[name] && <pre key={name} className="markdown-view">{`${name}: ${attempt.raw_responses[name]}`}</pre>,
              )}
            </details>
          ))}
    </div>
  );
}
