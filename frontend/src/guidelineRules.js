import { LINE_KINDS, appliesTo } from "./rulesCard";

const LABELS = Object.fromEntries(LINE_KINDS.map(({ key, label }) => [label.toLowerCase(), key]));
const LABELLED = /^(meets|misses|mixed|not a fault)[ \t]*:[ \t]*(.+)$/i;

/**
 * Plain code, no model: Markdown in the suggested format to rules. A `## Rule name` heading
 * starts a rule; an optional `Applies to:` line (every photo when absent) and `- Meets:`,
 * `- Misses:`, `- Mixed:` and `- Not a fault:` bullets fill it. Everything else is returned as
 * `unplaced`, so the admin sees what was left out. A heading with no labelled bullet is not a rule.
 */
export function rulesFromGuideline(markdown) {
  const rules = [];
  const unplaced = [];
  let block = null;
  let seenTitle = false;
  let fence = null;

  function finishBlock() {
    if (!block) return;
    if (LINE_KINDS.some(({ key }) => block.lines[key].length)) {
      rules.push({ name: block.name, applies_to: appliesTo(block.applicability[0]), ...block.lines });
      unplaced.push(...block.applicability.slice(1).map((text) => `Applies to: ${text}`), ...block.extra);
    } else {
      unplaced.push(block.source.join("\n"));
    }
    block = null;
  }

  for (const line of markdown.split(/\r\n?|\n/)) {
    if (!line.trim()) continue;
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
    if (fence || marker) {
      if (!fence) fence = marker[1];
      else if (marker && marker[1].startsWith(fence) && !marker[2].trim()) fence = null;
      if (block) {
        block.source.push(line);
        block.extra.push(line);
      } else {
        unplaced.push(line);
      }
      continue;
    }
    const heading = line.match(/^ {0,3}(#{1,6})[ \t]+(.+?)\s*$/);
    if (heading) {
      finishBlock();
      if (heading[1] === "##" && heading[2].trim()) {
        block = {
          name: heading[2].trim(),
          applicability: [],
          lines: Object.fromEntries(LINE_KINDS.map(({ key }) => [key, []])),
          extra: [],
          source: [line],
        };
      } else if (heading[1] === "#" && !seenTitle && rules.length === 0 && unplaced.length === 0) {
        seenTitle = true;
      } else {
        unplaced.push(line);
      }
    } else if (block) {
      block.source.push(line);
      const applies = line.match(/^ {0,3}Applies to:[ \t]*(.+?)\s*$/i);
      const point = line.match(/^ {0,3}[-*+][ \t]+(.+?)\s*$/)?.[1].match(LABELLED);
      if (applies?.[1].trim()) block.applicability.push(applies[1].trim());
      else if (point) block.lines[LABELS[point[1].toLowerCase()]].push(point[2].trim());
      else block.extra.push(line);
    } else {
      unplaced.push(line);
    }
  }
  finishBlock();
  return { rules, unplaced };
}
