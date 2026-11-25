// The suggested Markdown format uses ATX level-two headings and unordered lists.
export function rulesFromGuideline(markdown) {
  const rules = [];
  const unplaced = [];
  let block = null;
  let seenTitle = false;
  let fence = null;

  function finishBlock() {
    if (!block) return;
    if (block.applicability.length === 1 && block.points.length > 0) {
      rules.push({ name: block.name, applies_to: block.applicability[0], look_for: block.points });
      unplaced.push(...block.extra);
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
        block = { name: heading[2].trim(), applicability: [], points: [], extra: [], source: [line] };
      } else if (heading[1] === "#" && !seenTitle && rules.length === 0 && unplaced.length === 0) {
        seenTitle = true;
      } else {
        unplaced.push(line);
      }
    } else if (block) {
      block.source.push(line);
      const applies = line.match(/^ {0,3}Applies to:[ \t]*(.+?)\s*$/i);
      const point = line.match(/^ {0,3}[-*+][ \t]+(.+?)\s*$/);
      if (applies?.[1].trim()) block.applicability.push(applies[1].trim());
      else if (point?.[1].trim()) block.points.push(point[1].trim());
      else block.extra.push(line);
    } else {
      unplaced.push(line);
    }
  }
  finishBlock();
  return { rules, unplaced };
}
