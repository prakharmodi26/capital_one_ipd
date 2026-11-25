import { useId } from "react";
import { assignManualRuleIds, manualCardAsJson, manualRuleDraft, reconcileManualRules } from "../manualCard";
import { CodeEditor } from "./CodeEditor";

const LOOK_FOR_EXAMPLE = "Direct bright lighting everywhere\nLighting not focused on one spot\nOverall the image should be bright";

export function ManualAnswerCardEditor({ draft, onChange, rules, problems, showProblems, saving, build }) {
  const { rows, code } = draft;
  const inCode = code !== null;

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

  return (
    <div className="manual-card-editor">
      <div className="panel-header">
        <div className="panel-tools">
          <button type="button" className="button button-ghost" disabled={saving || build.disabled} onClick={build.onBuild}>
            Build card from guideline
          </button>
        </div>
        <div className="editor-toggle" role="group" aria-label="Hand-made card view">
          <button type="button" className="button button-ghost" aria-pressed={!inCode}
            disabled={saving || (inCode && !rules)} onClick={() => inCode && setRows(reconcileManualRules(rows, rules))}>
            Form
          </button>
          <button type="button" className="button button-ghost" aria-pressed={inCode}
            disabled={saving} onClick={() => !inCode && onChange({ rows: assignManualRuleIds(rows), code: manualCardAsJson(rules) })}>
            JSON code
          </button>
        </div>
      </div>

      {build.confirming && (
        <div className="form-notice" role="alertdialog" aria-label="Replace card rules">
          <p>Building from the guideline will replace the rules in this draft.</p>
          <div className="panel-actions">
            <button type="button" className="button button-ghost" onClick={build.onCancel}>Keep current rules</button>
            <button type="button" className="button button-primary" onClick={build.onConfirm}>Replace rules</button>
          </div>
        </div>
      )}
      {build.unplaced.length > 0 && (
        <div className="form-notice" role="status">
          <p><strong>Guideline text that could not be placed</strong></p>
          <p>Each rule needs a level-two heading, one Applies to line, and at least one bullet point.</p>
          <ul className="problem-list">
            {build.unplaced.map((text, index) => <li className="unplaced-guideline-text" key={index}>{text}</li>)}
          </ul>
        </div>
      )}

      {inCode ? (
        <CodeEditor label="Hand-made answer card JSON" language="json" value={code}
          onChange={(text) => onChange({ rows, code: text })} readOnly={saving} height="24rem" />
      ) : (
        <fieldset className="manual-card-rules" aria-label="Hand-made answer card rules" disabled={saving}>
          {rows.length === 0 && <p className="muted small">No rules yet. Markdown is optional when you add rules by hand.</p>}
          {rows.map((row, index) => (
            <ManualRule key={row.key} rule={row} number={index + 1}
              first={index === 0} last={index === rows.length - 1}
              onEdit={(patch) => editRule(row, patch)}
              onNameBlur={() => !row.id && setRows(assignManualRuleIds(rows))}
              onMove={(direction) => moveRule(index, direction)}
              onRemove={() => setRows(rows.filter((item) => item !== row))} />
          ))}
          <div className="panel-tools">
            <button type="button" className="button button-ghost" onClick={() => setRows([...rows, manualRuleDraft()])}>Add rule</button>
          </div>
        </fieldset>
      )}

      {(inCode || showProblems) && problems.length > 0 && (
        <ul className="form-error problem-list" role="alert" aria-label="Hand-made card problems">
          {problems.map((problem) => <li key={problem}>{problem}</li>)}
        </ul>
      )}
    </div>
  );
}

function ManualRule({ rule, number, first, last, onEdit, onNameBlur, onMove, onRemove }) {
  const applies = useId();
  const lookFor = useId();
  return (
    <section className="manual-card-rule" aria-label={`Rule ${number}`}>
      <div className="panel-header">
        <h4>Rule {number}</h4>
        <div className="panel-tools manual-rule-actions">
          <button type="button" className="button button-ghost" aria-label={`Move rule ${number} up`} disabled={first} onClick={() => onMove(-1)}>
            <span aria-hidden="true">↑</span>
          </button>
          <button type="button" className="button button-ghost" aria-label={`Move rule ${number} down`} disabled={last} onClick={() => onMove(1)}>
            <span aria-hidden="true">↓</span>
          </button>
          <button type="button" className="button button-ghost" aria-label={`Remove rule ${number}`} onClick={onRemove}>Remove</button>
        </div>
      </div>
      <div className="manual-rule-inputs">
        <label className="field">
          <span>Rule name</span>
          <input value={rule.name} onChange={(event) => onEdit({ name: event.target.value })} onBlur={onNameBlur}
            placeholder="Bright, even lighting" />
        </label>
        <div className="field">
          <label htmlFor={applies}>Applies to</label>
          <input id={applies} value={rule.applies_to} onChange={(event) => onEdit({ applies_to: event.target.value })}
            placeholder="Every photo" aria-describedby={`${applies}-hint`} />
          <span id={`${applies}-hint`} className="field-hint muted small">Which photos this rule judges, e.g. every photo, portraits, product shots.</span>
        </div>
      </div>
      <div className="field">
        <label htmlFor={lookFor}>What to look for</label>
        <textarea id={lookFor} className="reason-input look-for-input" rows={3} value={rule.look_for.join("\n")} placeholder={LOOK_FOR_EXAMPLE}
          aria-describedby={`${lookFor}-hint`} onChange={(event) => onEdit({ look_for: event.target.value.split("\n") })} />
        <span id={`${lookFor}-hint`} className="field-hint muted small">Describe what a passing photo shows and what makes it fail, one point per line.</span>
      </div>
    </section>
  );
}
