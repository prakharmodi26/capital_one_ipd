import { formatDate } from "../analysisStatus";
import { RuleAnswers } from "./RuleAnswers";

/**
 * The validated result of one run: the photo summary and one level and justification per rule of
 * the guideline's rules. There is no score and no verdict; the answers are suggestions. A run saved
 * without a summary shows none. A run saved in the older format (`older_result`) shows its stored
 * answers as they were.
 */
export function RunResult({ run }) {
  const { result, older_result: older, provenance } = run;
  const facts = (result ?? older).file_facts;
  const summary = result?.photo_summary;
  return (
    <div className="run-result">
      {summary && (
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
      )}

      <div className="panel" aria-label="Rules">
        <div className="panel-header">
          <h2>{result ? "Rules" : "Criteria"}</h2>
          {result && <span className="muted small">Suggestions only. Each rule is judged on its own.</span>}
        </div>
        {result ? <RuleAnswers answers={result.answers} /> : <OlderAnswers result={older} />}
      </div>

      <p className="muted small">
        Guideline version {provenance.guideline_sequence} · {provenance.answer_card_version} · {provenance.output_schema_version} ·{" "}
        {provenance.model_returned ?? provenance.model_requested}
        {facts && <> · {fileFacts(facts)}</>}
      </p>
    </div>
  );
}

/** A result from before rule levels, shown plainly as stored. */
function OlderAnswers({ result }) {
  return (
    <>
      <p className="form-notice">This photo was analyzed with an older format that scored each criterion out of 100. Its answers are shown as they were saved.</p>
      <div className="table-scroll">
        <table className="user-table" aria-label="Older answers">
          <thead>
            <tr>
              <th scope="col">Criterion</th>
              <th scope="col">Answer</th>
              <th scope="col">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {result.answers.map((answer, index) => (
              <tr key={answer.id ?? index}>
                <td>{answer.name}</td>
                <td className="small nowrap">{{ cannot_assess: "Can't assess", not_applicable: "Not applicable" }[answer.answer] ?? `${answer.answer} of 100`}</td>
                <td className="small">{answer.evidence}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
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
          .filter((attempt) => attempt.raw_responses && Object.values(attempt.raw_responses).some(Boolean))
          .map((attempt) => (
            <details key={attempt.attempt_number} className="card-json">
              <summary>Raw model replies for try {attempt.attempt_number}</summary>
              {Object.entries(attempt.raw_responses).map(
                ([name, text]) => text && <pre key={name} className="markdown-view">{`${name}: ${text}`}</pre>,
              )}
            </details>
          ))}
    </div>
  );
}
