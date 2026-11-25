export const MANUAL_CARD_VERSION = "card-meta-3";
export const SCORING_PENDING = "MANUAL_CARD_SCORING_PENDING";
export const SCORING_PENDING_MESSAGE = "Scoring with hand-made cards is coming next";

function visibleRule({ name, applies_to, look_for }) {
  return { name, applies_to, look_for };
}

export function isManualCard(card) {
  return card?.card_version === MANUAL_CARD_VERSION;
}

export function manualRuleDraft(rule = { id: null, name: "", applies_to: "", look_for: [] }) {
  return { ...rule, key: crypto.randomUUID() };
}

export function manualCardAsJson(rules) {
  return JSON.stringify({ rules: rules.map(visibleRule) }, null, 2);
}

function hasKeys(value, keys) {
  return value && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === keys.length && keys.every((key) => Object.hasOwn(value, key));
}

export function readManualRules({ rows, code }) {
  let rules = rows.map((row) => ({ ...visibleRule(row), look_for: row.look_for.filter((point) => point.trim()) }));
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
    const label = `Rule ${i + 1}`;
    if (!hasKeys(rule, ["name", "applies_to", "look_for"]) || typeof rule.name !== "string"
      || typeof rule.applies_to !== "string" || !Array.isArray(rule.look_for)
      || !rule.look_for.every((point) => typeof point === "string")) {
      problems.push(`${label} needs name and applies_to as text, and look_for as a list of points.`);
      formCompatible = false;
      return;
    }
    if (!rule.name.trim()) problems.push(`${label} needs a name.`);
    if (!rule.applies_to.trim()) problems.push(`${label} needs to say which photos it judges.`);
    if (!rule.look_for.length || rule.look_for.some((point) => !point.trim() || /[\r\n]/.test(point))) {
      problems.push(`${label} needs at least one point, with one point per line.`);
    }
  });
  return { rules: formCompatible ? rules : null, problems };
}

function samePoints(a, b) {
  return a.applies_to === b.applies_to && JSON.stringify(a.look_for) === JSON.stringify(b.look_for);
}

/** Match the rules from ID-free JSON to the rules in the form before the switch. */
export function reconcileManualRules(rows, rules) {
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

  match((row, rule) => row.name === rule.name && samePoints(row, rule));
  match((row, rule) => row.name === rule.name);
  match(samePoints);
  if (rows.length === rules.length) match((row, _, i) => row === rows[i]);

  return assignManualRuleIds(rules.map((rule, i) => ({
    ...rule,
    id: matches[i]?.id ?? null,
    key: matches[i]?.key ?? crypto.randomUUID(),
  })), rows);
}

export function assignManualRuleIds(rows, previous = []) {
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

export function storedManualCard(rows, rules, inCode) {
  const identified = inCode ? reconcileManualRules(rows, rules) : assignManualRuleIds(rows);
  return {
    card_version: MANUAL_CARD_VERSION,
    fields: rules.map((rule, i) => ({ id: identified[i].id, ...rule })),
  };
}
