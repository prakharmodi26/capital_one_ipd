# ADR 0005: Backend verdicts and append-only human review

- **Status:** Accepted.
- **Date:** 2026-09-15.

## Context

False approvals are harmful. Model output can be uncertain or malformed, and
human decisions require attribution and a complete trail.

## Decision

The model returns validated characteristic judgments and evidence. A versioned
backend policy computes `aligned`, `not_aligned`, or `needs_review`. Human
changes append immutable review events with required comments and authenticated
username snapshots.

A regular user may resolve only `needs_review`. An admin may change any verdict,
including returning it to review. Optimistic concurrency makes the first valid
simultaneous review win.

## Consequences

- Verdict logic is deterministic, testable, and independent of UI rendering.
- The original model-derived result remains immutable.
- Current verdict can be read efficiently but must remain consistent with the
  review event stream.
- The final characteristic and decision-policy grammar remains an evolving,
  versioned contract.
- Review events and admin overrides cannot be edited or individually deleted.

