# Recoverable online-judge evaluate

Use the authenticated asynchronous API for batch evaluation. The older
`POST /v1/judge/evaluate` still returns a synchronous result for existing
clients, but its response cannot be recovered after a connection timeout.

1. Send the same `JudgeRequest` body to `POST /v1/judge/operations` with
   `X-API-Key` and a stable `Idempotency-Key` (for example, one key per
   run/submission/suite pair). The server commits the request to SQLite before
   returning HTTP 202, an `operation_id`, and a relative `Location` header.
2. Poll `GET /v1/judge/operations/{operation_id}`. `completed` includes the
   judge result. `failed` is infrastructure failure, never WA or CE.
3. If the POST response is lost, resend the **identical body and key**. The
   server returns the same operation. Reusing a key with changed body returns
   HTTP 409. If the client did not supply a key and lost the response, there
   is no safe lookup; always supply one for batch work.
4. `DELETE /v1/judge/operations/{operation_id}` cancels queued work immediately.
   For a running job, it requests cancellation. The active compile or testcase
   is allowed to finish, then the judge stops before the next phase and
   records `canceled`. Poll until the terminal status is visible.

Operations are persisted in `output/api/online-judge/operations.sqlite3` and
survive an API restart. A running operation is queued again after a process
crash under the **same ID**. Its sandbox execution may repeat after a crash;
the contract deduplicates client submissions, not physical executions across
an unclean process failure. Terminal records are retained for at least seven
days and purged on a later submission. Keep the returned ID and request hash
with the client run manifest.

The request hash covers the canonical JSON body, including source, language,
all testcases, checker, and resource limits. Source and testcases are stored in
the local database to allow recovery, but are absent from status responses
and ordinary operation log lines. Limit access to the database as to other
private judge artifacts.

The historic timed-out request `cf954-B:36523046:official` used the synchronous
endpoint. It has no operation ID or server-side request hash in the available
access log, so its outcome remains **UNKNOWN**. Do not replay that old request
to infer its prior outcome. Start a separate, explicitly authorized retest
using the asynchronous endpoint and a new idempotency key.
