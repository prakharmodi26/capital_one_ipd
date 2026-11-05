import { apiFetch } from "./client";

/** Analyze `file` with the unsaved `markdown` and its `answerCard`, as the editor shows them. */
export async function runGuidelineTest(markdown, answerCard, file, signal) {
  const body = new FormData();
  body.append("markdown", markdown);
  body.append("answer_card", JSON.stringify(answerCard));
  body.append("file", file);
  return (await apiFetch("/guidelines/tests", { method: "POST", body, signal })).data;
}

export async function sendTestMessage(context, file, messages, signal) {
  const body = new FormData();
  body.append("context", context);
  body.append("file", file);
  body.append("messages", JSON.stringify(messages));
  return (await apiFetch("/guidelines/tests/messages", { method: "POST", body, signal })).data;
}
