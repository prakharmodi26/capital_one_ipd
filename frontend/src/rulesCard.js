// The answer card in the editor: the brand's photo rules (card-meta-4). The backend
// (modules/guidelines/cards.py) is the authority and validates every save again.

export const CARD_VERSION = "card-meta-4";
export const OUTDATED = "ANSWER_CARD_OUTDATED";
export const OUTDATED_MESSAGE = "The active guideline's rules are in an older format. An admin needs to save them again before photos can be analyzed.";
/** The lines of a rule, in the order the guideline writes them. Meets and Misses are required. */
export const LINE_KINDS = [
  { key: "meets", label: "Meets", required: true },
  { key: "misses", label: "Misses", required: true },
  { key: "mixed", label: "Mixed", required: false },
  { key: "not_a_fault", label: "Not a fault", required: false },
];
export const NAME_MAX = 80;
/** How often a running AI draft is checked, in milliseconds. Tests shorten it. */
export const cardTiming = { pollMs: 3000 };
/** Longest guideline the AI draft accepts (the call has to fit the model context). */
export const MAX_GUIDELINE_CHARS = 60_000;

const RULE_KEYS = ["name", "applies_to", ...LINE_KINDS.map((kind) => kind.key)];

export function isCurrentCard(card) {
  return card?.card_version === CARD_VERSION;
}

/** Stored applicability: trimmed text, or null for every photo. */
export function appliesTo(text) {
  const trimmed = (text ?? "").trim();
  return ["", "every photo"].includes(trimmed.replace(/\.$/, "").toLowerCase()) ? null : trimmed;
}

function visibleRule(rule) {
  return Object.fromEntries(RULE_KEYS.map((key) => [key, rule[key]]));
}

const BLANK = { id: null, name: "", applies_to: null, meets: [], misses: [], mixed: [], not_a_fault: [] };

/** A form row for a stored or parsed rule (or a blank one). */
export function ruleDraft(rule = BLANK) {
  return { ...rule, applies_to: rule.applies_to ?? "", key: crypto.randomUUID() };
}

export function cardAsJson(rules) {
  return JSON.stringify({ rules: rules.map(visibleRule) }, null, 2);
}

function hasKeys(value, keys) {
  return value && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === keys.length && keys.every((key) => Object.hasOwn(value, key));
}

function isLines(value) {
  return Array.isArray(value) && value.every((line) => typeof line === "string");
}

/** The rules the form or the JSON describes, and plain-language problems with them. */
export function readRules({ rows, code }) {
  let rules = rows.map((row) => ({
    ...visibleRule(row),
    name: row.name.trim(),
    applies_to: appliesTo(row.applies_to),
    ...Object.fromEntries(LINE_KINDS.map(({ key }) => [key, row[key].map((line) => line.trim()).filter(Boolean)])),
  }));
  if (code !== null) {
    let parsed;
    try {
      parsed = JSON.parse(code);
    } catch {
      return { problems: ["Enter valid JSON."] };
    }
    if (!hasKeys(parsed, ["rules"]) || !Array.isArray(parsed.rules)) {
      return { problems: ['Use a JSON object with a "rules" array.'] };
    }
    rules = parsed.rules;
  }

  const problems = [];
  let formCompatible = true;
  if (!rules.length) problems.push("Add at least one rule.");
  rules.forEach((rule, i) => {
    if (!hasKeys(rule, RULE_KEYS) || typeof rule.name !== "string"
      || (rule.applies_to !== null && typeof rule.applies_to !== "string")
      || !LINE_KINDS.every(({ key }) => isLines(rule[key]))) {
      problems.push(`Rule ${i + 1} needs name as text, applies_to as text or null, and meets, misses, mixed and not_a_fault as lists of lines.`);
      formCompatible = false;
      return;
    }
    const label = rule.name.trim() ? `"${rule.name.trim()}"` : `Rule ${i + 1}`;
    if (!rule.name.trim()) problems.push(`Rule ${i + 1} needs a name.`);
    else if (rule.name.length > NAME_MAX) problems.push(`${label}: shorten the name to ${NAME_MAX} characters or fewer.`);
    for (const { key, label: kind, required } of LINE_KINDS) {
      const lines = rule[key];
      if (required && !lines.length) problems.push(`${label} needs at least one ${kind} point.`);
      else if (lines.some((line) => !line.trim() || /[\r\n]/.test(line))) problems.push(`${label}: write each ${kind} point on one line, with no blank ones.`);
    }
    if (typeof rule.applies_to === "string" && /[\r\n]/.test(rule.applies_to)) problems.push(`${label}: write Applies to on one line.`);
  });
  if (formCompatible) {
    const names = rules.map((rule) => rule.name.trim()).filter(Boolean);
    const keys = names.map((name) => name.toLowerCase());
    const repeated = [...new Set(names.filter((_, i) => keys.indexOf(keys[i]) !== keys.lastIndexOf(keys[i])))];
    if (repeated.length) problems.push(`Give each rule its own name. Used more than once: ${repeated.map((name) => `"${name}"`).join(", ")}.`);
  }
  return { rules: formCompatible ? rules : null, problems };
}

function sameLines(a, b) {
  return appliesTo(a.applies_to) === appliesTo(b.applies_to)
    && LINE_KINDS.every(({ key }) => JSON.stringify(a[key]) === JSON.stringify(b[key]));
}

/** Match rules from ID-free JSON (or a rebuilt guideline) to the rows they replace, keeping ids. */
export function reconcileRules(rows, rules) {
  const matches = Array(rules.length).fill(null);
  const remaining = new Set(rows);

  function match(predicate) {
    rules.forEach((rule, i) => {
      if (matches[i]) return;
      const row = [...remaining].find((candidate) => predicate(candidate, rule, i));
      if (!row) return;
      matches[i] = row;
      remaining.delete(row);
    });
  }

  match((row, rule) => row.name === rule.name && sameLines(row, rule));
  match((row, rule) => row.name === rule.name);
  match(sameLines);
  if (rows.length === rules.length) match((row, _, i) => row === rows[i]);

  return assignRuleIds(rules.map((rule, i) => ({
    ...ruleDraft(rule),
    id: matches[i]?.id ?? null,
    key: matches[i]?.key ?? crypto.randomUUID(),
  })), rows);
}

/** Give each named rule without an id one made from its name (same steps as cards.rule_id). */
export function assignRuleIds(rows, previous = []) {
  const used = new Set([...previous, ...rows].map((row) => row.id));
  return rows.map((row) => {
    if (row.id || !row.name.trim()) return row;
    const slug = row.name.normalize("NFKD").replace(/\p{Mark}/gu, "").toLowerCase()
      .replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    const base = /^[a-z]/.test(slug) && slug.length > 1 ? slug : slug ? `rule_${slug}` : "rule";
    let id = base.slice(0, 41);
    let index = 2;
    while (used.has(id)) {
      const suffix = `_${index++}`;
      id = base.slice(0, 41 - suffix.length) + suffix;
    }
    used.add(id);
    return { ...row, id };
  });
}

/** The card to save. Ids are kept from the rows (hidden, made at creation, kept on rename). */
export function storedCard(rows, rules, inCode) {
  const identified = inCode ? reconcileRules(rows, rules) : assignRuleIds(rows);
  return {
    card_version: CARD_VERSION,
    rules: rules.map((rule, i) => ({ id: identified[i].id, ...rule, applies_to: appliesTo(rule.applies_to) })),
  };
}
