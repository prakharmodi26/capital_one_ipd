import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import {
  activateGuidelineVersion,
  fetchActiveGuideline,
  fetchGuidelineVersions,
  saveGuidelineVersion,
} from "../api/guidelines";
import { cardProblems, sameGuidelineText } from "../answerCard";
import { hasRole, useAuth } from "../auth/context";
import { GUIDELINE_TEMPLATE } from "../guidelineTemplate";
import { downloadMarkdown, readMarkdownFile } from "../markdownFile";
import { ROLES } from "../navigation";
import { renderMd } from "../renderMd";
import { AnswerCardSection } from "./AnswerCardSection";
import { GuidelineTestArea } from "./GuidelineTestArea";
import { GuidelineWritingHelp } from "./GuidelineWritingHelp";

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
        <p className="muted">The rules every photo is checked against, and every version saved so far.</p>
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
 * Admin editor. Starts from the active version and its answer card, or from an empty draft
 * before the first save; nothing is stored until "Save and use", which saves the guideline
 * and its card together.
 */
function GuidelineEditor({ active, onSaved, onDirtyChange }) {
  const baseMarkdown = active?.markdown ?? "";
  const baseSequence = active?.sequence ?? 0;
  const baseCard = active?.answer_card ?? null;
  const [draft, setDraft] = useState(baseMarkdown);
  // {card, source, warnings, original}: `source` is the text the card was generated from and
  // `original` the card before the admin's edits.
  const savedCard = baseCard ? { card: baseCard, source: baseMarkdown, warnings: [], original: baseCard } : null;
  const [card, setCard] = useState(savedCard);
  const [confirmingTemplate, setConfirmingTemplate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [saveProblems, setSaveProblems] = useState([]);
  const [notice, setNotice] = useState(null);
  const fileInput = useRef(null);
  const testButton = useRef(null);
  const [testing, setTesting] = useState(false);

  const unchanged = draft === baseMarkdown && (card?.card ?? null) === baseCard;
  const empty = draft.trim() === "";
  const problems = card ? cardProblems(card.card) : [];
  // Saving and testing both need a card that belongs to this exact text and is filled in.
  const blockedBecause = !card
    ? "Generate an answer card before saving or testing."
    : !sameGuidelineText(card.source, draft)
      ? "The guideline changed after the card was generated. Generate a new card before saving or testing."
      : problems.length > 0
        ? "Finish the answer card before saving or testing."
        : null;
  const testCard = blockedBecause === null ? card.card : null;

  // Lets the page warn before something replaces the editor's text (e.g. a rollback).
  useEffect(() => {
    onDirtyChange(!unchanged);
    return () => onDirtyChange(false);
  }, [unchanged, onDirtyChange]);

  async function handleSave() {
    setSaving(true);
    setError(null);
    setSaveProblems([]);
    try {
      onSaved(await saveGuidelineVersion(draft, baseSequence, card.card));
    } catch (err) {
      setError(saveErrorMessage(err));
      if (err instanceof ApiError && err.code === "INVALID_ANSWER_CARD") setSaveProblems(err.fieldErrors.map((f) => f.message));
      setSaving(false);
    }
  }

  async function handleImport(event) {
    const file = event.target.files[0];
    event.target.value = ""; // so choosing the same file again still triggers a change
    if (!file) return;
    setConfirmingTemplate(false);
    setError(null);
    setNotice(null);
    try {
      setDraft(await readMarkdownFile(file));
      setNotice(`Imported ${file.name}. Review it, then "Save and use" to make it active.`);
    } catch (err) {
      setError(err.message);
    }
  }

  function insertTemplate() {
    setConfirmingTemplate(false);
    setDraft(GUIDELINE_TEMPLATE);
    setError(null);
    setNotice('Inserted the template. Replace the example rules with your own, then generate the answer card.');
  }

  function handleDiscard() {
    setDraft(baseMarkdown);
    setCard(savedCard);
    setConfirmingTemplate(false);
    setNotice(null);
    setError(null);
    setSaveProblems([]);
    setTesting(false);
  }

  function handleExport() {
    const name = active && unchanged ? `brand-guideline-v${active.sequence}.md` : "brand-guideline-draft.md";
    downloadMarkdown(name, draft);
  }

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Edit guideline</h2>
        <span className="muted small">{active ? `Started from version ${active.sequence}` : "No version saved yet"}</span>
      </div>

      <GuidelineWritingHelp />

      <div className="panel-tools">
        <button type="button" className="button button-ghost" disabled={confirmingTemplate}
          onClick={draft.trim() ? () => setConfirmingTemplate(true) : insertTemplate}>
          Insert template
        </button>
        <button type="button" className="button button-ghost" onClick={() => fileInput.current.click()}>
          Import .md
        </button>
        <button type="button" className="button button-ghost" onClick={handleExport}>
          Export .md
        </button>
        <input
          ref={fileInput}
          type="file"
          accept=".md,.markdown,.txt,text/markdown,text/plain"
          aria-label="Import Markdown file"
          className="sr-only"
          tabIndex={-1}
          onChange={handleImport}
        />
      </div>
      {confirmingTemplate && (
        <div className="form-notice" role="alertdialog" aria-label="Replace guideline text">
          <p>The template replaces the text in the editor. Export it first if you want to keep a copy.</p>
          <div className="panel-actions">
            <button type="button" className="button button-ghost" onClick={() => setConfirmingTemplate(false)}>
              Keep my text
            </button>
            <button type="button" className="button button-primary" onClick={insertTemplate}>
              Replace with template
            </button>
          </div>
        </div>
      )}

      <div className="editor-split">
        <label className="field">
          <span>Guideline (Markdown)</span>
          <textarea
            className="markdown-editor"
            name="guideline-markdown"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            spellCheck="false"
            rows={16}
          />
        </label>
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
      <AnswerCardSection markdown={draft} value={card} onChange={setCard} />

      {card && problems.length > 0 && (
        <div className="form-error" role="note" aria-label="Unfinished answer card">
          <p>Finish the answer card before saving:</p>
          <ul className="problem-list">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      {error && (
        <div className="form-error" role="alert">
          <p>{error}</p>
          {saveProblems.length > 0 && <ul className="problem-list">{saveProblems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}

      <div className="panel-actions">
        <span className="muted small">
          {blockedBecause ?? (unchanged ? "No changes yet." : "Unsaved changes. They are lost if you leave this page.")}
        </span>
        <button type="button" ref={testButton} className="button button-ghost" disabled={empty || saving || !testCard}
          aria-expanded={testing} onClick={() => setTesting(true)}>Test guideline</button>
        <button type="button" className="button button-ghost" disabled={unchanged || saving} onClick={handleDiscard}>
          Discard changes
        </button>
        <button type="button" className="button button-primary" disabled={unchanged || empty || saving || blockedBecause !== null} onClick={handleSave}>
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
        <button
          type="button"
          className="button button-ghost"
          onClick={() => downloadMarkdown(`brand-guideline-v${version.sequence}.md`, version.markdown)}
        >
          Export .md
        </button>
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
      <pre className="markdown-view">{version.markdown}</pre>
    </div>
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
    if (error.code === "VALIDATION_ERROR") return "The guideline can't be empty.";
    if (error.code === "INVALID_ANSWER_CARD") return "The server didn't accept the answer card. Fix these problems, or generate a new card:";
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
