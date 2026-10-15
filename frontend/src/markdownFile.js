// Reading and writing guideline Markdown files in the browser. Nothing here talks
// to the server: import fills the editor, export downloads what is on screen.

export const MAX_IMPORT_BYTES = 1024 * 1024; // 1 MB is far more than any guideline needs
const MARKDOWN_EXTENSIONS = [".md", ".markdown", ".txt"];

/** Returns the file's text, or throws an Error with a message fit to show the user. */
export async function readMarkdownFile(file) {
  const name = file.name.toLowerCase();
  if (!MARKDOWN_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    throw new Error("Choose a Markdown file (.md).");
  }
  if (file.size > MAX_IMPORT_BYTES) {
    throw new Error("That file is too large for a guideline (over 1 MB).");
  }
  const text = await file.text();
  if (text.includes("\u0000")) {
    throw new Error("That file isn't plain text.");
  }
  return text;
}

/** Downloads `text` as a Markdown file called `filename`. */
export function downloadMarkdown(filename, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}