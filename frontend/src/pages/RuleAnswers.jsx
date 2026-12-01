const GROUPS = [
  { level: "misses", title: "Misses" },
  { level: "mixed", title: "Mixed" },
  { level: "meets", title: "Meets" },
  { level: "cannot_assess", title: "Can't assess", note: "The photo doesn't show enough to judge these rules." },
  { level: "not_applicable", title: "Not applicable", note: "What these rules are about isn't in this photo." },
];

/**
 * One answer per rule, grouped by level: what misses first, then mixed, then meets, then the
 * rules the photo could not be judged on or that do not apply. No score and no verdict.
 */
export function RuleAnswers({ answers }) {
  return (
    <div className="rule-answers">
      {GROUPS.map(({ level, title, note }) => {
        const group = answers.filter((answer) => answer.level === level);
        if (!group.length) return null;
        return (
          <section key={level} className="rule-group" aria-label={`${title} (${group.length})`}>
            <h3>
              <span className={`level level-${level}`}>{title}</span> <span className="muted small">{group.length}</span>
            </h3>
            {note && <p className="muted small">{note}</p>}
            <ul>
              {group.map((answer) => (
                <li key={answer.id} className="rule-answer">
                  <strong>{answer.name}</strong>
                  <p>{answer.justification ?? `This photo is not one of: ${answer.applies_to}.`}</p>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
