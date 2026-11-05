// Answer-card rules the editor needs before it talks to the server. The backend
// (modules/guidelines/cards.py) is the authority and validates every save again.

/** The five fixed scores, in percent. 100 is what the guideline wants, 0 is its opposite. */
export const SCORES = ["100", "75", "50", "25", "0"];
export const WEIGHTS = ["high", "medium", "low"];
/** How often a running generation is checked, in milliseconds. Tests shorten it. */
export const cardTiming = { pollMs: 3000 };
/** Longest guideline the generator accepts (the compile call has to fit the model context). */
export const MAX_GUIDELINE_CHARS = 60_000;

const NAME_MAX = 80;
const MOOD_WORD_MAX = 40;

/** Same normalization the backend applies before hashing: line endings and outer whitespace don't count. */
function normalizeMarkdown(text) {
  return `${text.replace(/\r\n?/g, "\n").trim()}\n`;
}

/**
 * True when a card generated from `source` still belongs to `draft`. Any other change to the
 * text makes the card stale, and the server would reject it with a hash mismatch.
 */
export function sameGuidelineText(source, draft) {
  return normalizeMarkdown(source) === normalizeMarkdown(draft);
}

/** A blank criterion with an id that is not used yet (ids must be unique within the card). */
export function newCriterion(fields) {
  const used = new Set(fields.map((f) => f.id));
  let n = fields.length + 1;
  while (used.has(`criterion_${n}`)) n += 1;
  return {
    id: `criterion_${n}`,
    name: `New criterion ${n}`,
    definition: "",
    guideline_quote: "(added by admin)",
    weight: "medium",
    must_pass: false,
    answer_type: "score5",
    anchors: Object.fromEntries(SCORES.map((s) => [s, ""])),
  };
}

/**
 * Plain-language reasons the card can't be saved yet, or an empty list. Covers what an
 * admin can break from the form; the server validates everything again on save and its
 * problems are shown after a failed save.
 */
export function cardProblems(card) {
  const problems = [];
  if (!card.fields?.length) problems.push("Add at least one criterion.");
  (card.fields ?? []).forEach((f, i) => {
    const label = f.name?.trim() ? `"${f.name.trim()}"` : `Criterion ${i + 1}`;
    if (!f.name?.trim()) problems.push(`Criterion ${i + 1}: give it a name.`);
    else if (f.name.length > NAME_MAX) problems.push(`${label}: shorten the name to ${NAME_MAX} characters or fewer.`);
    if (!f.definition?.trim()) problems.push(`${label}: describe what is judged.`);
    const missing = SCORES.filter((s) => !f.anchors?.[s]?.trim());
    if (missing.length) problems.push(`${label}: describe what a score of ${missing.map((s) => `${s}%`).join(", ")} looks like.`);
  });
  (card.mood_axes ?? []).forEach((m, i) => {
    if (!m.positive_word?.trim() || !m.opposite_word?.trim()) problems.push(`Mood word ${i + 1}: fill in both the word and its opposite.`);
    else if (m.positive_word.length > MOOD_WORD_MAX || m.opposite_word.length > MOOD_WORD_MAX) {
      problems.push(`Mood word ${i + 1}: keep each word to ${MOOD_WORD_MAX} characters or fewer.`);
    }
  });
  return problems;
}
