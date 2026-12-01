import { useEffect, useId, useRef, useState } from "react";
import { fetchAnswerCardGeneration, startAnswerCard } from "../api/answerCards";
import { ApiError } from "../api/client";
import { rulesFromGuideline } from "../guidelineRules";
import { LINE_KINDS, MAX_GUIDELINE_CHARS, assignRuleIds, cardAsJson, cardTiming, readRules, reconcileRules, ruleDraft } from "../rulesCard";
import { CodeEditor } from "./CodeEditor";

// A few failed checks in a row are tolerated (a flaky connection during a minutes-long job).
const MAX_FAILED_CHECKS = 3;
// With more rules than this, rules start collapsed to one summary line each.
const OPEN_UP_TO = 3;

/**
 * The answer card: the rules every photo is judged on. The admin writes them here (primary),
 * builds them from guideline Markdown in the suggested format (plain code, no model), or, as a
 * secondary path, asks the model for a draft. `draft` is {rows, code}: the form rows, or the
 * JSON text while the JSON view is open.
 */
export function RulesEditor({ markdown, draft, onChange, rules, problems, showProblems, saving }) {
  const { rows, code } = draft;
  const inCode = code !== null;
  const [open, setOpen] = useState(() => new Set(rows.length <= OPEN_UP_TO ? rows.map((row) => row.key) : []));
  const [pending, setPending] = useState(null); // {rules, source} waiting for "Replace rules"
  const [unplaced, setUnplaced] = useState([]);
  const ai = useAiDraft(markdown, (drafted) => offer(drafted, "draft"));
  const ruleProblems = inCode ? [] : rows.map((row) => readRules({ rows: [row], code: null }).problems);

  function setRows(next) {
    onChange({ rows: next, code: null });
  }

  function editRule(row, patch) {
    setRows(rows.map((item) => item === row ? { ...row, ...patch } : item));
  }

  function moveRule(index, direction) {
    const next = [...rows];
    const [row] = next.splice(index, 1);
    next.splice(index + direction, 0, row);
    setRows(next);
  }

  function toggle(key) {
    setOpen((old) => {
      const next = new Set(old);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function replaceWith(next) {
    const reconciled = reconcileRules(rows, next);
    setOpen(new Set(reconciled.length <= OPEN_UP_TO ? reconciled.map((row) => row.key) : []));
    setRows(reconciled);
    setPending(null);
  }

  function offer(next, source) {
    if (rows.length || (inCode && (rules?.length || !rules))) setPending({ rules: next, source });
    else replaceWith(next);
  }

  function build() {
    const built = rulesFromGuideline(markdown);
    setUnplaced(built.unplaced);
    if (built.rules.length) offer(built.rules, "guideline");
  }

  function addRule() {
    const row = ruleDraft();
    setOpen((old) => new Set(old).add(row.key));
    setRows([...rows, row]);
  }

  const allOpen = rows.length > 0 && rows.every((row) => open.has(row.key));
  const busy = saving || ai.running || pending !== null;

  return (
    <div className="rules-editor">
      <div className="panel-header">
        <div className="panel-tools">
          <button type="button" className="button button-ghost" disabled={busy || !markdown.trim()} onClick={build}>
            Build rules from guideline
          </button>
        </div>
        <div className="editor-toggle" role="group" aria-label="Rules view">
          <button type="button" className="button button-ghost" aria-pressed={!inCode}
            disabled={saving || (inCode && !rules)} onClick={() => inCode && setRows(reconcileRules(rows, rules))}>
            Form
          </button>
          <button type="button" className="button button-ghost" aria-pressed={inCode}
            disabled={saving} onClick={() => !inCode && onChange({ rows: assignRuleIds(rows), code: cardAsJson(rules) })}>
            JSON
          </button>
        </div>
      </div>

      {pending && (
        <div className="form-notice" role="alertdialog" aria-label="Replace rules">
          <p>{pending.source === "draft" ? "The AI draft is ready. It" : "Building from the guideline"} will replace the rules in this draft.</p>
          <div className="panel-actions">
            <button type="button" className="button button-ghost" onClick={() => setPending(null)}>Keep current rules</button>
            <button type="button" className="button button-primary" onClick={() => replaceWith(pending.rules)}>Replace rules</button>
          </div>
        </div>
      )}
      {unplaced.length > 0 && (
        <div className="form-notice" role="status">
          <p><strong>Guideline text that could not be placed</strong></p>
          <p>A rule starts with a level-two heading and needs labelled bullets: - Meets:, - Misses:, - Mixed: or - Not a fault:.</p>
          <ul className="problem-list">
            {unplaced.map((text, index) => <li className="unplaced-guideline-text" key={index}>{text}</li>)}
          </ul>
        </div>
      )}

      {inCode ? (
        <CodeEditor label="Rules JSON" language="json" value={code}
          onChange={(text) => onChange({ rows, code: text })} readOnly={saving} height="24rem" />
      ) : (
        <fieldset className="rules-list" aria-label="Rules" disabled={saving}>
          {rows.length === 0 && <p className="muted small">No rules yet. Add them by hand, or build them from a guideline written in the template's format.</p>}
          {rows.length > OPEN_UP_TO && (
            <div className="rules-list-tools">
              <span className="muted small">{rows.length} rules</span>
              <button type="button" className="button button-link"
                onClick={() => setOpen(new Set(allOpen ? [] : rows.map((row) => row.key)))}>
                {allOpen ? "Collapse all" : "Expand all"}
              </button>
            </div>
          )}
          {rows.map((row, index) => (
            <Rule key={row.key} rule={row} number={index + 1} open={open.has(row.key)}
              problems={showProblems ? ruleProblems[index] : []}
              first={index === 0} last={index === rows.length - 1}
              onToggle={() => toggle(row.key)}
              onEdit={(patch) => editRule(row, patch)}
              onNameBlur={() => !row.id && setRows(assignRuleIds(rows))}
              onMove={(direction) => moveRule(index, direction)}
              onRemove={() => setRows(rows.filter((item) => item !== row))} />
          ))}
          <div className="panel-tools">
            <button type="button" className="button button-ghost" onClick={addRule}>Add rule</button>
          </div>
        </fieldset>
      )}

      {(inCode || showProblems) && problems.length > 0 && (
        <ul className="form-error problem-list" role="alert" aria-label="Rule problems">
          {problems.map((problem) => <li key={problem}>{problem}</li>)}
        </ul>
      )}

      <AiDraft ai={ai} markdown={markdown} disabled={busy} />
    </div>
  );
}

function Rule({ rule, number, open, problems, first, last, onToggle, onEdit, onNameBlur, onMove, onRemove }) {
  const id = useId();
  const counts = LINE_KINDS.filter(({ key }) => rule[key].some((line) => line.trim()))
    .map(({ key, label }) => `${rule[key].filter((line) => line.trim()).length} ${label}`);
  return (
    <section className="rule-card" aria-label={`Rule ${number}`}>
      <div className="rule-header">
        <button type="button" className="rule-toggle" aria-expanded={open} aria-controls={`${id}-body`} onClick={onToggle}>
          <svg className="rule-chevron" viewBox="0 0 12 12" aria-hidden="true"><path d="M4.5 2.5 8 6l-3.5 3.5" /></svg>
          <span className="rule-title">
            <strong>{rule.name.trim() || `Rule ${number}`}</strong>
            <span className="muted small">{rule.applies_to.trim() || "Every photo"}{counts.length > 0 && ` · ${counts.join(" · ")}`}</span>
          </span>
          {problems.length > 0 && <span className="badge badge-danger">Needs attention</span>}
        </button>
        <div className="panel-tools rule-actions">
          <button type="button" className="button button-ghost" aria-label={`Move rule ${number} up`} disabled={first} onClick={() => onMove(-1)}>
            <span aria-hidden="true">↑</span>
          </button>
          <button type="button" className="button button-ghost" aria-label={`Move rule ${number} down`} disabled={last} onClick={() => onMove(1)}>
            <span aria-hidden="true">↓</span>
          </button>
          <button type="button" className="button button-ghost" aria-label={`Remove rule ${number}`} onClick={onRemove}>Remove</button>
        </div>
      </div>
      <div id={`${id}-body`} className="rule-body" hidden={!open}>
        <div className="rule-inputs">
          <label className="field">
            <span>Rule name</span>
            <input name={`rule-${number}-name`} value={rule.name} maxLength={200} onChange={(event) => onEdit({ name: event.target.value })} onBlur={onNameBlur}
              placeholder="Bright, natural light" />
          </label>
          <div className="field">
            <label htmlFor={`${id}-applies`}>Applies to</label>
            <textarea id={`${id}-applies`} name={`rule-${number}-applies-to`} className="reason-input grow-input" rows={1} value={rule.applies_to}
              placeholder="Every photo" aria-describedby={`${id}-applies-hint`} onChange={(event) => onEdit({ applies_to: event.target.value.replace(/\r?\n/g, " ") })} />
            <span id={`${id}-applies-hint`} className="field-hint muted small">Leave empty for every photo, or name the kind of photo, such as product shots.</span>
          </div>
        </div>
        <div className="rule-lines">
          {LINE_KINDS.map((kind) => (
            <Lines key={kind.key} kind={kind} lines={rule[kind.key]} name={`rule-${number}-${kind.key}`}
              hint={`${id}-lines-hint`} onChange={(lines) => onEdit({ [kind.key]: lines })} />
          ))}
        </div>
        <span id={`${id}-lines-hint`} className="field-hint muted small">One point per box. Describe what can be seen in the photo. Enter adds a point.</span>
        {problems.length > 0 && (
          <ul className="form-error problem-list" aria-label={`Rule ${number} problems`}>
            {problems.map((problem) => <li key={problem}>{problem.replace(/^Rule 1 /, "This rule ")}</li>)}
          </ul>
        )}
      </div>
    </section>
  );
}

/** The points of one line kind: one growing box each, Enter adds the next, Remove drops one. */
function Lines({ kind, lines, name, hint, onChange }) {
  const id = useId();
  const shown = lines.length ? lines : [""];
  const focus = useRef(null); // the box to focus once the new lines are on screen

  useEffect(() => {
    if (focus.current === null) return;
    document.getElementById(`${id}-${focus.current}`)?.focus();
    focus.current = null;
  });

  const setFocus = (index) => {
    focus.current = index;
  };

  function set(index, text) {
    const parts = text.split(/\r?\n/);
    const next = [...shown.slice(0, index), ...parts, ...shown.slice(index + 1)];
    onChange(next);
    if (parts.length > 1) setFocus(index + parts.length - 1);
  }

  function remove(index) {
    onChange(shown.filter((_, i) => i !== index));
    setFocus(Math.max(0, index - 1));
  }

  return (
    <fieldset className="field lines-field">
      <legend>{kind.label} <span className="muted small">{kind.required ? "required" : "optional"}</span></legend>
      {shown.map((line, index) => (
        <div className="line-row" key={index}>
          <textarea id={`${id}-${index}`} name={`${name}-${index + 1}`} className="reason-input grow-input" rows={1} value={line}
            aria-label={`${kind.label} point ${index + 1}`} aria-describedby={hint}
            onChange={(event) => set(index, event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                const at = event.target.selectionStart;
                set(index, `${line.slice(0, at)}\n${line.slice(at)}`);
              } else if (event.key === "Backspace" && !line && shown.length > 1) {
                event.preventDefault();
                remove(index);
              }
            }} />
          {shown.length > 1 && (
            <button type="button" className="icon-button line-remove" aria-label={`Remove ${kind.label} point ${index + 1}`} onClick={() => remove(index)}>
              <span aria-hidden="true">×</span>
            </button>
          )}
        </div>
      ))}
      <button type="button" className="button button-link line-add" onClick={() => { onChange([...shown, ""]); setFocus(shown.length); }}>
        Add {kind.label} point
      </button>
    </fieldset>
  );
}

/** Secondary: ask the model for a draft of the rules (minutes, in a background job). */
function useAiDraft(markdown, onDrafted) {
  const [job, setJob] = useState(null); // {id, startedAt} while a draft runs
  const [starting, setStarting] = useState(false);
  const [failure, setFailure] = useState(null); // {message, problems}
  const [now, setNow] = useState(() => Date.now());

  function finish(generation) {
    setJob(null);
    if (generation.status === "succeeded") onDrafted(generation.card.rules);
    else setFailure({ message: generation.error?.message ?? "The draft could not be made. Please try again.", problems: generation.error?.problems ?? [] });
  }

  // Check the running draft every few seconds until it finishes. Leaving the page stops checking.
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
        else finish(generation);
      } catch (err) {
        if (cancelled) return;
        failedChecks += 1;
        if (!(err instanceof ApiError && [403, 404].includes(err.status)) && failedChecks < MAX_FAILED_CHECKS) {
          timer = setTimeout(check, cardTiming.pollMs);
          return;
        }
        setJob(null);
        setFailure({ message: err instanceof ApiError && err.status === 404 ? "The draft expired. Start a new one." : "We lost track of the draft. Start a new one.", problems: [] });
      }
    };
    timer = setTimeout(check, cardTiming.pollMs);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      clearInterval(tick);
    };
    // finish() only calls setters and the latest onDrafted; re-running on its identity would restart polling.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job]);

  async function start() {
    setFailure(null);
    setStarting(true);
    try {
      const generation = await startAnswerCard(markdown);
      if (generation.status === "running") {
        setNow(Date.now());
        setJob({ id: generation.id, startedAt: Date.now() });
      } else {
        finish(generation);
      }
    } catch (err) {
      setFailure({ message: err instanceof ApiError && err.code === "FORBIDDEN" ? "Only admins can draft rules." : "We couldn't start the draft. Try again in a moment.", problems: [] });
    } finally {
      setStarting(false);
    }
  }

  return { running: starting || job !== null, elapsed: job ? now - job.startedAt : 0, failure, start };
}

function AiDraft({ ai, markdown, disabled }) {
  const tooLong = markdown.length > MAX_GUIDELINE_CHARS;
  return (
    <div className="ai-draft">
      <p className="muted small">
        Or{" "}
        <button type="button" className="button button-link" disabled={disabled || !markdown.trim() || tooLong} onClick={ai.start}>
          draft rules from the guideline with AI
        </button>
        {" "}for a guideline in another format. It takes a few minutes, and every rule needs your review.
      </p>
      {ai.running && (
        <span className="card-progress" role="status">
          <span className="spinner spinner-small" aria-hidden="true" /> Drafting… {formatElapsed(ai.elapsed)}
        </span>
      )}
      {tooLong && <p className="muted small">The guideline is longer than {MAX_GUIDELINE_CHARS.toLocaleString()} characters, too long for an AI draft.</p>}
      {ai.failure && (
        <div className="form-error" role="alert">
          <p>{ai.failure.message}</p>
          {ai.failure.problems.length > 0 && <ul className="problem-list">{ai.failure.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}
    </div>
  );
}

function formatElapsed(ms) {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
