import { ApiError, apiFetch } from "./client";

/** The guideline version the analysis pipeline uses right now, or null before the first save. */
export async function fetchActiveGuideline() {
  try {
    const body = await apiFetch("/guidelines/active");
    return body.data;
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

/** Every saved version, newest first. */
export async function fetchGuidelineVersions() {
  const body = await apiFetch("/guidelines/versions?page_size=100");
  return [...body.data].sort((a, b) => b.sequence - a.sequence);
}

/**
 * "Save and use": store the Markdown and its reviewed answer card as a new version and
 * make it active. `expectedSequence` is the version the editor started from. If someone
 * saved a newer one in the meantime, the API answers 409 GUIDELINE_CONFLICT. A card that
 * breaks the card contract or was generated from other text is refused with 422
 * INVALID_ANSWER_CARD, one field error per problem.
 */
export async function saveGuidelineVersion(markdown, expectedSequence, answerCard) {
  const body = await apiFetch("/guidelines/versions", {
    method: "POST",
    body: { markdown, expected_sequence: expectedSequence, answer_card: answerCard },
  });
  return body.data;
}

/**
 * Make an earlier (or any saved) version the active one. `expectedSequence` is the active
 * version the caller last saw; if it moved on, the API answers 409 GUIDELINE_CONFLICT.
 */
export async function activateGuidelineVersion(versionId, expectedSequence) {
  const body = await apiFetch(`/guidelines/versions/${versionId}/activate`, {
    method: "POST",
    body: { expected_sequence: expectedSequence },
  });
  return body.data;
}
