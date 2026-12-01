import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import {
  activateGuidelineVersion,
  fetchActiveGuideline,
  fetchGuidelineVersions,
  saveGuidelineVersion,
} from "../api/guidelines";
import { hasRole, useAuth } from "../auth/context";
import { GUIDELINE_TEMPLATE } from "../guidelineTemplate";
import { LINE_KINDS, cardAsJson, isCurrentCard, readRules, ruleDraft, storedCard } from "../rulesCard";
import { downloadMarkdown, readMarkdownFile } from "../markdownFile";
import { ROLES } from "../navigation";
import { renderMd } from "../renderMd";
import { CodeEditor } from "./CodeEditor";
import { GuidelineTestArea } from "./GuidelineTestArea";
import { RulesEditor } from "./RulesEditor";

export function GuidelinesPage() {
  const { user } = useAuth();
  const isAdmin = hasRole(user, [ROLES.ADMIN]);

  const [loaded, setLoaded] = useState(false);
  const [active, setActive] = useState(null);
  const [versions, setVersions] = useState([]);
  const [loadError, setLoadError] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [hasUnsavedEdits, setHasUnsavedEdits] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchActiveGuideline(), fetchGuidelineVersions()])
      .then(([current, all]) => {
        if (cancelled) return;
        setActive(current);
        setVersions(all);
        setSelectedId(current?.id ?? null);
        setLoaded(true);
      })
      .catch(() => {
        if (!cancelled) setLoadError("We couldn't load the guidelines. Try again in a moment.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // A successful save becomes the active version and the newest entry in the history.
  function handleSaved(saved) {
    setActive(saved);
    setVersions((old) => [saved, ...old.map((v) => ({ ...v, is_active: false }))]);
    setSelectedId(saved.id);
  }

  // Activating a saved version only moves the active pointer; no version is created or changed.
  function handleActivated(activated) {
    setActive(activated);
    setVersions((old) => old.map((v) => ({ ...v, is_active: v.id === activated.id })));
    setSelectedId(activated.id);
  }

  const selected = versions.find((v) => v.id === selectedId) ?? active;

  return (
    <section className="page">
      <header className="page-header">
        <h1>Brand guidelines</h1>
        <p className="muted">Manage the photography guideline, its rules, and version history.</p>
      </header>

      {loadError && (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      )}
      {!loaded && !loadError && <p className="muted">Loading guidelines…</p>}

      {loaded && (
        <div className="guidelines-layout">
          {isAdmin ? (
            <GuidelineEditor
              key={active?.id ?? "first"}
              active={active}
              onSaved={handleSaved}
              onDirtyChange={setHasUnsavedEdits}
            />
          ) : active ? (
            <GuidelineViewer title={`Active guideline · version ${active.sequence}`} version={active} />
          ) : (
            <p className="muted">No guideline has been saved yet. An admin can create the first version.</p>
          )}

          <VersionHistory versions={versions} selectedId={selected?.id} onSelect={setSelectedId} />

          {selected && selected.id !== active?.id && (
            <GuidelineViewer
              key={selected.id}
              title={`Version ${selected.sequence}`}
              version={selected}
              activation={isAdmin && active ? { active, hasUnsavedEdits, onActivated: handleActivated } : null}
            />
          )}
        </div>
      )}
    </section>
  );
}

/**
 * Admin editor: the guideline Markdown and its rules. "Save and use" activates a new version.
 */
function GuidelineEditor({ active, onSaved, onDirtyChange }) {
  const baseMarkdown = active?.markdown ?? "";
  const baseSequence = active?.sequence ?? 0;
  const baseCard = active?.answer_card ?? null;
  const baseRules = isCurrentCard(baseCard) ? baseCard.rules : [];
  const outdated = Boolean(baseCard) && !isCurrentCard(baseCard);
  const [rulesDraft, setRulesDraft] = useState(() => ({ rows: baseRules.map(ruleDraft), code: null }));
  const [showProblems, setShowProblems] = useState(false);
  const [draft, setDraft] = useState(baseMarkdown);
  const [markdownRevision, setMarkdownRevision] = useState(0);
  const [confirming, setConfirming] = useState(null); // {what: "template" | "import", markdown, name}
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const fileInput = useRef(null);
  const testButton = useRef(null);
  const [testing, setTesting] = useState(false);

  const rules = readRules(rulesDraft);
  const rulesUnchanged = Boolean(rules.rules) && cardAsJson(rules.rules) === cardAsJson(baseRules);
  const unchanged = draft === baseMarkdown && rulesUnchanged;
  const testCard = rules.problems.length === 0 ? storedCard(rulesDraft.rows, rules.rules, rulesDraft.code !== null) : null;

  // Lets the page warn before something replaces the editor's text (e.g. a rollback).
  useEffect(() => {
    onDirtyChange(!unchanged);
    return () => onDirtyChange(false);
  }, [unchanged, onDirtyChange]);

  async function handleSave() {
    if (rules.problems.length > 0) {
      setShowProblems(true);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      onSaved(await saveGuidelineVersion(draft, baseSequence, testCard));
    } catch (err) {
      setError(saveErrorMessage(err));
      setSaving(false);
    }
  }

  async function handleImport(event) {
    const file = event.target.files[0];
    event.target.value = ""; // so choosing the same file again still triggers a change
    if (!file) return;
    setError(null);
    setNotice(null);
    try {
      const markdown = await readMarkdownFile(file);
      if (draft.trim() && draft !== markdown) setConfirming({ what: "import", markdown, name: file.name });
      else importMarkdown(markdown, file.name);
    } catch (err) {
      setError(err.message);
    }
  }

  function importMarkdown(markdown, name) {
    setConfirming(null);
    replaceMarkdown(markdown);
    setNotice(`Imported ${name}. Build the rules from it or edit them, then "Save and use" to make it active.`);
  }

  function replaceMarkdown(markdown) {
    setDraft(markdown);
    // Replacing the whole document also resets its undo history.
    setMarkdownRevision((revision) => revision + 1);
  }

  function insertTemplate() {
    setConfirming(null);
    replaceMarkdown(GUIDELINE_TEMPLATE);
    setError(null);
    setNotice("Inserted the template. Replace the placeholders, then build the rules from it.");
  }

  function handleDiscard() {
    replaceMarkdown(baseMarkdown);
    setRulesDraft({ rows: baseRules.map(ruleDraft), code: null });
    setShowProblems(false);
    setConfirming(null);
    setNotice(null);
    setError(null);
    setTesting(false);
  }

  function handleExport() {
    const name = active && draft === baseMarkdown ? `brand-guideline-v${active.sequence}.md` : "brand-guideline-draft.md";
    downloadMarkdown(name, draft);
  }

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Edit guideline</h2>
        <span className="muted small">{active ? `Started from version ${active.sequence}` : "No version saved yet"}</span>
      </div>

      <div className="panel-tools">
        <button type="button" className="button button-ghost" disabled={saving || confirming !== null}
          onClick={draft.trim() ? () => setConfirming({ what: "template" }) : insertTemplate}>
          Start from template
        </button>
        <button type="button" className="button button-ghost" disabled={saving || confirming !== null} onClick={() => fileInput.current.click()}>
          Import .md
        </button>
        <button type="button" className="button button-ghost" onClick={handleExport}>
          Export .md
        </button>
        <input
          ref={fileInput}
          type="file"
          name="guideline-file"
          accept=".md,.markdown,.txt,text/markdown,text/plain"
          aria-label="Import Markdown file"
          className="sr-only"
          tabIndex={-1}
          onChange={handleImport}
        />
      </div>
      {confirming && (
        <div className="form-notice" role="alertdialog" aria-label="Replace guideline text">
          <p>
            {confirming.what === "template" ? "The template" : `${confirming.name}`} replaces the text in the editor. Export it first if you
            want to keep a copy.
          </p>
          <div className="panel-actions">
            <button type="button" className="button button-ghost" onClick={() => setConfirming(null)}>
              Keep my text
            </button>
            <button type="button" className="button button-primary"
              onClick={confirming.what === "template" ? insertTemplate : () => importMarkdown(confirming.markdown, confirming.name)}>
              {confirming.what === "template" ? "Replace with template" : "Replace with the file"}
            </button>
          </div>
        </div>
      )}

      <div className="editor-split">
        <div className="field">
          <span>Guideline (Markdown)</span>
          <CodeEditor key={markdownRevision} label="Guideline (Markdown)" language="markdown" value={draft} onChange={setDraft} readOnly={saving} />
        </div>
        <div className="field">
          <span>Preview</span>
          {draft.trim() ? (
            <div className="markdown-preview" aria-label="Markdown preview" dangerouslySetInnerHTML={{ __html: renderMd(draft) }} />
          ) : (
            <div className="markdown-preview" aria-label="Markdown preview">
              <span className="muted">Nothing to preview yet.</span>
            </div>
          )}
        </div>
      </div>

      {notice && (
        <p className="form-notice" role="status">
          {notice}
        </p>
      )}
      <div className="card-mode panel-header">
        <h3>Rules</h3>
        <span className="muted small">Each photo is judged on every rule: meets, mixed or misses.</span>
      </div>
      {outdated && (
        <p className="form-notice">
          This version's rules are in an older format and can't be used for new analyses. Build the rules from the guideline or add them
          by hand, then save.
        </p>
      )}
      <RulesEditor markdown={draft} draft={rulesDraft} onChange={setRulesDraft} rules={rules.rules}
        problems={rules.problems} showProblems={showProblems} saving={saving} />

      {error && (
        <div className="form-error" role="alert">
          <p>{error}</p>
        </div>
      )}

      <div className="panel-actions">
        <span className="muted small">{unchanged ? "No changes yet." : "Unsaved changes. They are lost if you leave this page."}</span>
        <button type="button" ref={testButton} className="button button-ghost" disabled={saving || !testCard}
          title={testCard ? undefined : "Fix the rules to test them"} aria-expanded={testing} onClick={() => setTesting(true)}>Test guideline</button>
        <button type="button" className="button button-ghost" disabled={unchanged || saving} onClick={handleDiscard}>
          Discard changes
        </button>
        <button type="button" className="button button-primary" disabled={unchanged || saving} onClick={handleSave}>
          {saving ? "Saving…" : "Save and use"}
        </button>
      </div>
      {testing && <GuidelineTestArea markdown={draft} card={testCard} onClose={() => {
        setTesting(false);
        testButton.current?.focus();
      }} />}
    </div>
  );
}

function GuidelineViewer({ title, version, activation = null }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [confirming, setConfirming] = useState(false);
  const isRollback = activation && version.sequence < activation.active.sequence;

  async function handleActivate() {
    setConfirming(false);
    setBusy(true);
    setError(null);
    try {
      activation.onActivated(await activateGuidelineVersion(version.id, activation.active.sequence));
    } catch (err) {
      setError(activateErrorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>{title}</h2>
        <span className="muted small">
          Saved by {version.created_by} on {formatDate(version.created_at)}
        </span>
      </div>
      <div className="panel-tools">
        {version.markdown.trim() && <button
          type="button"
          className="button button-ghost"
          onClick={() => downloadMarkdown(`brand-guideline-v${version.sequence}.md`, version.markdown)}
        >
          Export .md
        </button>}
        {activation && (
          <button
            type="button"
            className="button button-primary"
            disabled={busy || confirming}
            onClick={activation.hasUnsavedEdits ? () => setConfirming(true) : handleActivate}
          >
            {busy ? "Working…" : isRollback ? "Roll back to this version" : "Make this version active"}
          </button>
        )}
      </div>
      {confirming && (
        <div className="form-notice" role="alertdialog" aria-label="Unsaved edits">
          <p>
            You have unsaved edits in the editor. {isRollback ? "Rolling back" : "Making this version active"} will
            replace them with this version's text, and they can't be recovered.
          </p>
          <div className="panel-actions">
            <button type="button" className="button button-ghost" onClick={() => setConfirming(false)}>
              Keep editing
            </button>
            <button type="button" className="button button-primary" onClick={handleActivate}>
              Discard edits and continue
            </button>
          </div>
        </div>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {version.markdown.trim() && (
        <details className="card-json" open={!isCurrentCard(version.answer_card)}>
          <summary>Guideline text</summary>
          <div className="markdown-preview markdown-preview-auto" dangerouslySetInnerHTML={{ __html: renderMd(version.markdown) }} />
        </details>
      )}
      <h3>Rules</h3>
      {isCurrentCard(version.answer_card) ? (
        <RulesSummary rules={version.answer_card.rules} />
      ) : (
        <p className="form-notice">
          {version.answer_card
            ? "This version's rules are in an older format. They stay stored but can't be used for new analyses."
            : "This version has no rules."}
        </p>
      )}
    </div>
  );
}

function RulesSummary({ rules }) {
  return (
    <ol className="rules-summary" aria-label="Rules">
      {rules.map((rule) => (
        <li key={rule.id}>
          <p>
            <strong>{rule.name}</strong> <span className="muted small">· {rule.applies_to ?? "Every photo"}</span>
          </p>
          <dl>
            {LINE_KINDS.filter(({ key }) => rule[key].length).map(({ key, label }) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>
                  <ul>{rule[key].map((line, index) => <li key={index}>{line}</li>)}</ul>
                </dd>
              </div>
            ))}
          </dl>
        </li>
      ))}
    </ol>
  );
}

function VersionHistory({ versions, selectedId, onSelect }) {
  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Version history</h2>
      </div>
      {versions.length === 0 && <p className="muted small">No versions saved yet.</p>}
      <ol className="version-list" aria-label="Guideline versions">
        {versions.map((v) => (
          <li key={v.id}>
            <button
              type="button"
              className={`version-item${v.id === selectedId ? " is-selected" : ""}`}
              aria-pressed={v.id === selectedId}
              onClick={() => onSelect(v.id)}
            >
              <span className="version-number">Version {v.sequence}</span>
              {v.is_active && <span className="badge">Active</span>}
              <span className="muted small">
                {v.created_by} · {formatDate(v.created_at)}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </div>
  );
}

function saveErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.code === "GUIDELINE_CONFLICT") {
      return "Someone saved a newer version while you were editing. Your text is still here: copy it, reload the page, and apply your changes to the latest version.";
    }
    if (error.code === "FORBIDDEN") return "Only admins can change the guidelines.";
    if (error.code === "INVALID_ANSWER_CARD") return "The server didn't accept the rules. Check each rule's name, Applies to and lines.";
  }
  return "We couldn't save the guideline. Try again in a moment.";
}

function activateErrorMessage(error) {
  if (error instanceof ApiError) {
    if (error.code === "GUIDELINE_CONFLICT") {
      return "Someone changed the active guideline since you opened this page. Reload the page and try again.";
    }
    if (error.code === "FORBIDDEN") return "Only admins can change the guidelines.";
  }
  return "We couldn't change the active version. Try again in a moment.";
}

function formatDate(iso) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
