import { useState } from "react";

const STORAGE_KEY = "alignly.showBrandScore";

function readShown() {
  try {
    return window.localStorage.getItem(STORAGE_KEY) !== "off";
  } catch {
    return true;
  }
}

function saveShown(shown) {
  try {
    window.localStorage.setItem(STORAGE_KEY, shown ? "on" : "off");
  } catch {
    // Storage can be blocked (private windows). The choice then lasts for this page only.
  }
}

/**
 * The weighted brand match score of one photo (ADR 0018). A number to compare photos by,
 * not a pass or fail. Must-pass criteria below 100 are always shown next to it and cap the
 * score (80% for 75, 60% for 50, 40% for 25 or 0). The uncapped average is shown too.
 * Each person can hide it; the choice is remembered in this browser and applies everywhere.
 */
export function BrandScore({ score }) {
  const [shown, setShown] = useState(readShown);
  if (!score) return null;

  function toggle() {
    saveShown(!shown);
    setShown(!shown);
  }

  if (!shown) {
    return (
      <p className="muted small">
        Brand match score is hidden.{" "}
        <button type="button" className="button button-ghost" onClick={toggle}>
          Show brand match
        </button>
      </p>
    );
  }

  return (
    <div className="panel" aria-label="Brand match score">
      <div className="panel-header">
        <h2>Brand match {score.score == null ? "-" : `${score.score}%`}</h2>
        <button type="button" className="button button-ghost" onClick={toggle}>
          Hide
        </button>
      </div>
      <p className="muted small">
        {score.scored_count} criteria scored{score.not_scored_count > 0 ? `, ${score.not_scored_count} could not be scored` : ""}. Weighted
        average of the criterion scores: high weight counts 3 times, medium 2, low 1.
      </p>
      {score.must_pass_misses.length > 0 && (
        <p className="form-notice">
          <strong>Must-pass criteria below 100:</strong> {score.must_pass_misses.map((c) => `${c.name} (${c.score})`).join(", ")}
          {score.capped && `. The score is capped at ${score.score}% because of this (${score.uncapped_score}% without the cap).`}
        </p>
      )}
    </div>
  );
}