# ADR-004: Verification Authority and Canonical Task Lifecycle

## Status

Accepted

## Context

Terminal task status could be written by multiple components, and verification
success was inferred from loosely coupled metrics. This allowed a task to reach
`COMPLETED` without authoritative evidence, and it made infrastructure failures
indistinguishable from unmet acceptance criteria. Import aliases also produced
duplicate module instances depending on whether the top-level or package import
path was used first.

## Decision

1. `VerificationEngine.evaluate_checks()` is the single decision authority.
   Pipelines only collect and execute checks; they do not decide success.
   Metrics are accepted only when `verification_results["authority"] ==
   "VerificationEngine"`; otherwise the runtime fails closed to `FAILED`.
2. Required checks must report exactly `PASS`. `NOT_RUN`, `ERROR`, `TIMEOUT`,
   `FAIL`, and `BLOCKED` prevent success. Evidence is represented by the
   `CheckEvidence` schema.
3. The canonical lifecycle is `PENDING`, `RUNNING`, `PAUSED`, `COMPLETED`,
   `FAILED`, `BLOCKED`, `CANCELLED`. Legacy `CREATED` and `RESUMING` normalize
   to `PENDING` and `RUNNING`. Transitions are validated centrally.
4. `BLOCKED` represents a legitimate external impossibility (missing
   dependency, unavailable verifier or local model, permission, configuration,
   security restriction, unreachable external service). It persists code,
   description, evidence, checkpoint, and a `TASK_BLOCKED` event, and can only
   be resumed explicitly.
5. Terminal status, checkpoint, and event are committed atomically by
   `finalize_task_attempt()` guarded by `attempt_id` and `RUNNING` state, so a
   stale worker cannot overwrite a newer attempt.
6. Legacy top-level imports are aliases of the canonical package modules, never
   separate module objects, regardless of import order.

## Consequences

- A task cannot be marked `COMPLETED` without canonical evidence.
- Infrastructure failures are recoverable and semantically distinct from
  verification failures.
- Legacy import paths remain supported without duplicated module state.
- Callers must supply `attempt_id` when claiming, pausing, cancelling, or
  finalizing an attempt.
