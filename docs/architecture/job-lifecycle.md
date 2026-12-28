
# Job Lifecycle and State Management

## 1. Purpose

This document defines the lifecycle and allowed
state transitions of jobs in the Distributed Job
Execution Engine.

## 2. Job States

- QUEUED: Waiting for execution.
- RUNNING: Claimed by a worker.
- RETRY_WAIT: Waiting for a retry.
- SUCCEEDED: Completed successfully.
- FAILED: Terminal non-retryable failure.
- DEAD_LETTER: Quarantined after retry exhaustion.
- CANCEL_REQUESTED: Cancellation requested.
- CANCELLED: Cancellation confirmed.

## 3. Allowed State Transitions

| Current State | Event | Next State |
|---|---|---|
| QUEUED | Worker claims job | RUNNING |
| QUEUED | User cancels job | CANCELLED |
| RUNNING | Execution succeeds | SUCCEEDED |
| RUNNING | Retryable execution failure | RETRY_WAIT |
| RUNNING | Worker lease expires | RETRY_WAIT |
| RUNNING | Non-retryable execution failure | FAILED |
| RUNNING | User requests cancellation | CANCEL_REQUESTED |
| RETRY_WAIT | Retry becomes eligible | QUEUED |
| RETRY_WAIT | Retry limit exhausted | DEAD_LETTER |
| RETRY_WAIT | User cancels job | CANCELLED |
| CANCEL_REQUESTED | Worker confirms cancellation | CANCELLED |
| CANCEL_REQUESTED | Execution completes before cancellation | SUCCEEDED |

### Worker Crash Recovery

When a worker's lease expires:

1. The recovery manager detects the expired lease.
2. The previous execution attempt is recorded as abandoned.
3. The stale worker loses permission to update the job.
4. The job enters RETRY_WAIT.
5. The retry policy determines when it can be queued again.
6. If retry limits are exhausted, the job enters DEAD_LETTER.

### State Machine Rules

- Only explicitly permitted transitions are allowed.
- Every transition must be validated.
- Every execution attempt must be recorded.
- A stale worker must not overwrite a newer attempt.
- Cancellation and execution completion must be coordinated.
- Terminal states cannot be silently reopened.

## 4. Execution Attempts

Every execution attempt must be recorded separately.

An attempt records:
- Attempt number
- Worker ID
- Start time
- Completion time
- Execution outcome
- Error details

## 5. Reliability Requirements

- Enforce valid state transitions.
- Record every execution attempt.
- Use worker leases.
- Prevent stale workers from overwriting newer results.
- Implement bounded retries and backoff.
- Support recovery of abandoned jobs.
- Use idempotency safeguards.

## 6. Delivery Semantics

The system targets at-least-once job delivery.

Exactly-once execution is not guaranteed.

External side effects require idempotency safeguards.

## 7. Open Design Considerations

- Lease duration and renewal policy.
- Retry policy and backoff limits.
- Cancellation behaviour.
- Dead-letter redrive procedure.
- Worker crash recovery.
