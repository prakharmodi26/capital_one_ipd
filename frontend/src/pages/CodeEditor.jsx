import { useMemo } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { json } from "@codemirror/lang-json";
import { commonmarkLanguage } from "@codemirror/lang-markdown";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { EditorView } from "@codemirror/view";
import { tags } from "@lezer/highlight";

const languages = { json: json(), markdown: commonmarkLanguage };
const setup = { foldGutter: false, highlightActiveLine: false, highlightActiveLineGutter: false };
const highlighting = syntaxHighlighting(HighlightStyle.define([
  { tag: tags.heading, color: "var(--accent)", fontWeight: "700" },
  { tag: [tags.processingInstruction, tags.propertyName], color: "var(--accent)" },
  { tag: tags.string, color: "var(--code-string)" },
  { tag: tags.strong, fontWeight: "700" },
  { tag: tags.emphasis, fontStyle: "italic" },
  { tag: tags.url, color: "var(--accent)" },
]));

export function CodeEditor({ label, language, value, onChange, readOnly = false, height = "22rem" }) {
  const extensions = useMemo(() => [
    languages[language],
    highlighting,
    EditorView.lineWrapping,
    EditorView.contentAttributes.of({
      "aria-label": label,
      "aria-readonly": String(readOnly),
      spellcheck: "false",
      tabindex: "0",
    }),
  ], [label, language, readOnly]);

  return (
    <CodeMirror
      className="code-editor"
      value={value}
      onChange={onChange}
      height={height}
      theme="none"
      indentWithTab={false}
      basicSetup={setup}
      extensions={extensions}
      readOnly={readOnly}
      editable={!readOnly}
    />
  );
}
