import { Fragment, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { fetchAnswerCardGeneration, startAnswerCard } from "../api/answerCards";
import {
  MAX_GUIDELINE_CHARS,
  SCORES,
  WEIGHTS,
  cardTiming,
  newCriterion,
  sameGuidelineText,
} from "../answerCard";

// A few failed checks in a row are tolerated (a flaky connection during a minutes-long job).
const MAX_FAILED_CHECKS = 3;

/**
 * The answer card inside the guideline editor: generate it from the draft (minutes, in a
 * background job), then review and edit it. `value` is `{card, source, warnings, original}`
 * or null, where `source` is the guideline text the card was generated from and `original` is
 * the card before any edits. Saving happens in the editor, together with the guideline.
 */
export function AnswerCardSection({ markdown, value, onChange }) {
  const [job, setJob] = useState(null); // {id, startedAt, markdown} while a generation runs
  const [starting, setStarting] = useState(false);
  const [failure, setFailure] = useState(null); // {message, problems}
  const [now, setNow] = useState(() => Date.now());
  const [confirmingReplace, setConfirmingReplace] = useState(false);

  const running = starting || job !== null;
  const tooLong = markdown.length > MAX_GUIDELINE_CHARS;
  const edited = Boolean(value) && value.card !== value.original;

  function finish(generation, source) {
    setJob(null);
    if (generation.status === "succeeded") {
      onChange({ card: generation.card, source, warnings: generation.quote_warnings ?? [], original: generation.card });
    } else {
      setFailure({
        message: generation.error?.message ?? "The answer card could not be generated. Please try again.",
        problems: generation.error?.problems ?? [],
      });
    }
  }

  // Check the running generation every few seconds until it finishes. Leaving the page stops checking.
  useEffect(() => {
    if (!job) return undefined;
    let cancelled = false;
    let timer;
    let failedChecks = 0;
    const check = async () => {
      try {
        const generation = await fetchAnswerCardGeneration(job.id);
        if (cancelled) return;
        failedChecks = 0;
        if (generation.status === "running") timer = setTimeout(check, cardTiming.pollMs);
        else finish(generation, job.markdown);
      } catch (err) {
        if (cancelled) return;
        failedChecks += 1;
        const final = err instanceof ApiError && [403, 404].includes(err.status);
        if (!final && failedChecks < MAX_FAILED_CHECKS) {
          timer = setTimeout(check, cardTiming.pollMs);
          return;
        }
        setJob(null);
        setFailure({ message: checkErrorMessage(err), problems: [] });
      }
    };
    timer = setTimeout(check, cardTiming.pollMs);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
    // finish() only calls setters and the latest onChange; re-running on its identity would restart polling.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job]);

  // Elapsed-time display while generating.
  useEffect(() => {
    if (!job) return undefined;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [job]);

  async function handleGenerate() {
    const source = markdown;
    setConfirmingReplace(false);
    setFailure(null);
    setStarting(true);
    try {
      const generation = await startAnswerCard(source);
      if (generation.status === "running") {
        const startedAt = Date.now();
        setNow(startedAt);
        setJob({ id: generation.id, startedAt, markdown: source });
      } else {
        finish(generation, source);
      }
    } catch (err) {
      setFailure({ message: startErrorMessage(err), problems: [] });
    } finally {
      setStarting(false);
    }
  }

  const stale = value && !sameGuidelineText(value.source, markdown);

  return (
    <section className="answer-card" aria-labelledby="answer-card-heading">
      <div className="panel-header">
        <h3 id="answer-card-heading">Answer card</h3>
        {value && <span className="muted small">{value.card.fields.length} criteria</span>}
      </div>
      <p className="muted small">
        The questions every photo is scored on, generated from the guideline above. Review and edit them, then save
        them together with the guideline.
      </p>

      <div className="panel-tools">
        <button type="button" className="button button-ghost" disabled={running || confirmingReplace || !markdown.trim() || tooLong}
          onClick={edited ? () => setConfirmingReplace(true) : handleGenerate}>
          {value ? "Generate a new card" : "Generate answer card"}
        </button>
        {running && (
          <span className="card-progress" role="status">
            <span className="spinner spinner-small" aria-hidden="true" /> Generating… {formatElapsed(job ? now - job.startedAt : 0)}.
            This usually takes 2 to 4 minutes.
          </span>
        )}
      </div>
      {confirmingReplace && (
        <div className="form-notice" role="alertdialog" aria-label="Replace answer card">
          <p>You've edited this card. A new card replaces it, and your edits can't be recovered.</p>
          <div className="panel-actions">
            <button type="button" className="button button-ghost" onClick={() => setConfirmingReplace(false)}>
              Keep my card
            </button>
            <button type="button" className="button button-primary" onClick={handleGenerate}>
              Replace with a new card
            </button>
          </div>
        </div>
      )}
      {tooLong && (
        <p className="form-error" role="alert">
          The guideline has {markdown.length.toLocaleString()} characters. Shorten it to {MAX_GUIDELINE_CHARS.toLocaleString()} or fewer
          before generating a card.
        </p>
      )}
      {failure && (
        <div className="form-error" role="alert">
          <p>{failure.message}</p>
          {failure.problems.length > 0 && <ul className="problem-list">{failure.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}

      {!value && !running && !failure && <p className="muted">No answer card yet. Generate one before saving.</p>}

      {value && (
        <>
          {stale && (
            <p className="form-error" role="alert">
              The guideline changed after this card was generated. Generate a new card before saving.
            </p>
          )}
          <CardEditor card={value.card} warnings={value.warnings} onChange={(card) => onChange({ ...value, card })} />
        </>
      )}
    </section>
  );
}

function CardEditor({ card, warnings, onChange }) {
  const [openScores, setOpenScores] = useState(() => new Set());
  // "field:<id>" or "mood:<id>" while that row's Remove waits for a second click.
  const [confirmingRemove, setConfirmingRemove] = useState(null);

  function update(next) {
    setConfirmingRemove(null);
    onChange(next);
  }
  const removeField = (i) => update({ ...card, fields: card.fields.filter((_, j) => j !== i) });
  const removeMood = (i) => update({ ...card, mood_axes: card.mood_axes.filter((_, j) => j !== i) });
  const setField = (i, patch) => update({ ...card, fields: card.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const setAnchor = (i, score, text) => setField(i, { anchors: { ...card.fields[i].anchors, [score]: text } });
  const setMood = (i, patch) => update({ ...card, mood_axes: card.mood_axes.map((m, j) => (j === i ? { ...m, ...patch } : m)) });

  function toggleScores(id) {
    setOpenScores((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function addCriterion() {
    const field = newCriterion(card.fields);
    setOpenScores((old) => new Set(old).add(field.id));
    update({ ...card, fields: [...card.fields, field] });
  }

  return (
    <div className="card-editor">
      <p className="form-notice">Every card also gets a photo summary: what is in the picture, its mood and a short sentiment. It can't be edited.</p>

      {warnings.length > 0 && (
        <div className="card-warnings" role="note" aria-label="Warnings">
          <p>
            <strong>Check these:</strong> the generator quoted text that isn't in the guideline word for word. They don't
            block saving.
          </p>
          <ul className="problem-list">{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}

      <details className="card-preview">
        <summary>Preview the criteria as reviewers will read them</summary>
        {card.fields.map((f) => (
          <div key={f.id} className="preview-field">
            <p>
              <strong>{f.name}</strong> <WeightBadges field={f} />
            </p>
            <p className="muted small">{f.definition}</p>
            <dl>
              {SCORES.map((s) => (
                <div key={s}>
                  <dt>{s}%</dt>
                  <dd>{f.anchors?.[s]}</dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </details>

      <h4>Criteria</h4>
      <p className="muted small">Scores: 100% is what the guideline wants, 0% is its opposite, 50% means both are visible.</p>
      <div className="table-scroll">
        <table className="criteria-table" aria-label="Criteria">
          <thead>
            <tr>
              <th scope="col">Criterion</th>
              <th scope="col">Weight</th>
              <th scope="col">Must pass</th>
              <th scope="col">What is judged</th>
              <th scope="col"><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {card.fields.map((f, i) => {
              const n = i + 1;
              const open = openScores.has(f.id);
              return (
                <Fragment key={f.id}>
                  <tr>
                    <td>
                      <textarea aria-label={`Criterion ${n} name`} rows={2} value={f.name} onChange={(e) => setField(i, { name: e.target.value })} />
                    </td>
                    <td>
                      <select aria-label={`Criterion ${n} weight`} value={f.weight} onChange={(e) => setField(i, { weight: e.target.value })}>
                        {WEIGHTS.map((w) => <option key={w} value={w}>{w}</option>)}
                      </select>
                    </td>
                    <td>
                      <input type="checkbox" aria-label={`Criterion ${n} must pass`} checked={f.must_pass} onChange={(e) => setField(i, { must_pass: e.target.checked })} />
                    </td>
                    <td>
                      <textarea aria-label={`Criterion ${n} what is judged`} rows={2} value={f.definition} onChange={(e) => setField(i, { definition: e.target.value })} />
                    </td>
                    <td>
                      <div className="row-actions">
                        <button type="button" className="button button-ghost" aria-expanded={open} aria-label={`Score descriptions for criterion ${n}`} onClick={() => toggleScores(f.id)}>
                          Scores
                        </button>
                        <RemoveButton
                          label={`criterion ${n}`}
                          confirming={confirmingRemove === `field:${f.id}`}
                          onAsk={() => setConfirmingRemove(`field:${f.id}`)}
                          onCancel={() => setConfirmingRemove(null)}
                          onConfirm={() => removeField(i)}
                        />
                      </div>
                    </td>
                  </tr>
                  {open && (
                    <tr className="criterion-scores">
                      <td colSpan={5}>
                        <div className="anchor-grid">
                          {SCORES.map((s) => (
                            <label key={s} className="field">
                              <span>{s}%</span>
                              <textarea aria-label={`Criterion ${n} score ${s}`} rows={4} value={f.anchors?.[s] ?? ""} onChange={(e) => setAnchor(i, s, e.target.value)} />
                            </label>
                          ))}
                        </div>
                        <p className="muted small">From the guideline: {f.guideline_quote}</p>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="panel-tools">
        <button type="button" className="button button-ghost" onClick={addCriterion}>Add criterion</button>
      </div>

      <h4>Mood words</h4>
      {card.mood_axes.length === 0 ? (
        <p className="muted small">No mood words.</p>
      ) : (
        <div className="table-scroll">
          <table className="criteria-table" aria-label="Mood words">
            <thead>
              <tr>
                <th scope="col">Word</th>
                <th scope="col">Opposite</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {card.mood_axes.map((m, i) => (
                <tr key={m.id}>
                  <td><input type="text" aria-label={`Mood word ${i + 1}`} value={m.positive_word} onChange={(e) => setMood(i, { positive_word: e.target.value })} /></td>
                  <td><input type="text" aria-label={`Mood word ${i + 1} opposite`} value={m.opposite_word} onChange={(e) => setMood(i, { opposite_word: e.target.value })} /></td>
                  <td>
                    <div className="row-actions">
                      <RemoveButton
                        label={`mood word ${i + 1}`}
                        confirming={confirmingRemove === `mood:${m.id}`}
                        onAsk={() => setConfirmingRemove(`mood:${m.id}`)}
                        onCancel={() => setConfirmingRemove(null)}
                        onConfirm={() => removeMood(i)}
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {card.not_compiled.length > 0 && (
        <>
          <h4>Left out</h4>
          <p className="muted small">Parts of the guideline the generator didn't turn into criteria.</p>
          <ul className="left-out small" aria-label="Left out">
            {card.not_compiled.map((n, i) => (
              <li key={i}>
                <q>{truncate(n.guideline_quote, 120)}</q> <span className="muted">{n.reason}</span>
              </li>
            ))}
          </ul>
        </>
      )}

      <details className="card-json">
        <summary>Raw JSON</summary>
        <p className="muted small">Read only. It always shows the card as edited above.</p>
        <pre className="markdown-view" aria-label="Answer card JSON">{JSON.stringify(card, null, 2)}</pre>
      </details>
    </div>
  );
}

/** Remove needs a second click, so a stray click doesn't throw away a criterion or mood word. */
function RemoveButton({ label, confirming, onAsk, onCancel, onConfirm }) {
  if (!confirming) {
    return (
      <button type="button" className="button button-ghost" aria-label={`Remove ${label}`} onClick={onAsk}>
        Remove
      </button>
    );
  }
  return (
    <>
      <button type="button" className="button button-danger" aria-label={`Confirm remove ${label}`} onClick={onConfirm}>
        Confirm remove
      </button>
      <button type="button" className="button button-ghost" aria-label={`Keep ${label}`} onClick={onCancel}>
        Cancel
      </button>
    </>
  );
}

function WeightBadges({ field }) {
  return (
    <>
      <span className="badge">{field.weight} weight</span>
      {field.must_pass && <span className="badge badge-strong"> must pass</span>}
    </>
  );
}

function truncate(text, max) {
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

function formatElapsed(ms) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  const m = Math.floor(seconds / 60);
  return m ? `${m}m ${seconds % 60}s` : `${seconds}s`;
}

function startErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.code === "FORBIDDEN") return "Only admins can generate answer cards.";
    if (error.code === "VALIDATION_ERROR") return "Write the guideline first. It can't be empty or longer than 60,000 characters.";
  }
  return "We couldn't start generating the card. Try again in a moment.";
}

function checkErrorMessage(error) {
  if (error instanceof ApiError && error.status === 404) {
    return "This generation is no longer available (it expired or was started in another session). Generate the card again.";
  }
  if (error instanceof ApiError && error.status === 403) return "Only admins can generate answer cards.";
  return "We lost contact with the server while the card was generating. Generate it again.";
}
