# Action updates

Action webhooks send CMR quote-decision references to an HTTPS receiver that you
approve in Nova's assistant connection settings. The receiver must keep a durable
inbox and start your agent. Connecting an MCP client does not start an agent when
a webhook arrives.

Webhooks support only ordinary service-writer CMR quote decisions in this version.
Schedule requests, Body Repair quotes and confirmations are not supported yet.
DSP owners and managers can use existing quote decision tools within their saved
permissions. A read-only connection cannot approve a quote.

## Ask what changed in a fleet

DSP owners, managers and dispatchers can ask for changes to fleet records instead of
reading whole lists again. Choose one or more kinds:

| Kind | Changes | Read next |
| --- | --- | --- |
| `defect` | `reported`, `reviewed`, `changed`, `removed` | the defect |
| `driver_report` | `waiting`, `sorted` | the vehicle report |
| `repair` | `scheduled`, `changed`, `finished` | the defect |
| `van` | `grounded`, `back_in_service` | the vehicle |

1. Read once without a cursor and save `next_cursor`:

```sh
nova actions events --kinds defect driver_report repair van --json
```

2. Read the current open defects and pending vehicle reports once.
3. Later, add `--after CURSOR` with the same kinds. Continue while `has_more` is true,
   and save the last `next_cursor`. Read only the records that the events name.

An event names a record and carries no detail. It does not approve or authorize
anything. A repair event names the defect. Body repair orders, bundle follow-up visits,
photos, comments and repeat reports make no event. For `reconcile_required`, read the list for that kind
again. Changes can repeat. A cursor works only with the kinds it was made for, and
expires after 30 days; `cursor_expired` returns a new one to use after a full read.

Without kinds, the read returns only CMR quote decisions. Webhooks send only those too.
Hosted MCP takes `kinds` as a list in the `query` object.

## Set up a receiver

1. Configure a public HTTPS receiver on port 443. Do not put credentials in its
   URL. On a `challenge` request, return JSON with the same `challenge` value.
   This setup probe precedes the signing-secret exchange. Do not start agent work
   for a challenge. Reject all other requests until a signing secret is installed.
2. Open your assistant connection in Nova settings. Enter the receiver URL and
   approve sending action references. Nova checks the receiver and creates a
   paused subscription. Copy the signing secret to the receiver's secret store.
3. Capture a baseline before you read all current actions:

```sh
nova actions events --json
nova actions list --json
```

Save the first response's `next_cursor`. Drain all action snapshot pages with
`nova actions list --after N --json` while `has_more` is true. Replay changes after
that saved baseline with `nova actions events --after CURSOR --json`. Save events
in the inbox before advancing the cursor.

4. In Nova settings, enter the saved baseline and confirm that the receiver saved
   current actions. Start delivery. Changes may repeat; process them once.

The commands and local MCP tools are `actions list` / `list_actions`, `actions get`
/ `get_action`, `actions events` / `list_action_events`, and `actions webhooks` /
`list_action_webhooks`. Hosted MCP uses a `query` object for reads that take fields.
Destination approval, signing-secret changes, pause and removal stay in Nova's
web settings. Tools never return a signing secret or callback URL.

## Receive and process

For data callbacks, verify `Webhook-Signature` before accepting a payload. Each
space-separated `v1=HEX` value is HMAC-SHA256 with a current signing secret over:

```text
Webhook-Timestamp + "." + Webhook-Id + "." + exact raw request body
```

Use the UTF-8 text of the signing secret as the HMAC key; do not decode it.
Use constant-time comparison and reject timestamps outside a five-minute window.
During a signing-secret change, Nova signs with both keys for ten minutes. Bound
the receiver's previous-key acceptance to that window.

Atomically save and deduplicate by `delivery_id`, then return a `2xx` response.
Deduplicate by `event_id` too, because manual replay can create a new batch. Never
advance business state merely because a delivery was accepted. Start or resume
agent work from the durable inbox. Read current actions and quotes through the
existing tools before requesting a decision. Preserve current amount checks,
consent, role restrictions and person-confirmation requirements.

An `action_events` batch contains reference-only `action.changed` events and a
`next_cursor`. A quote reference invalidates its pending line actions. An action
missing from a fully reconciled snapshot is no longer pending; this does not
prove that it was approved. `reconcile_required` carries no removed record IDs.
Capture a new baseline, refresh the current snapshot and replay from that baseline.
A subscription in `snapshot_required` must be resumed explicitly in Nova settings.

Nova retries temporary failures and uncertain HTTP outcomes with the same batch
identity. It stops automatic retries after 24 hours. Check delivery status with
`nova actions webhooks --json`. After a receiver failure, resume from its saved
acknowledged cursor if that cursor is retained. If replay reports `cursor_expired`,
capture the returned baseline before a fresh snapshot. Do not silently skip a gap.
The replay window is 30 days.

Disconnecting the assistant connection stops delivery. Webhooks do not extend its
inactivity lifetime. Loss of resource scope can require a new snapshot. If an API
read is denied, stop processing that record and clear unauthorized local work.

Service-account subscriptions are not supported. API/client source support alone
does not establish that a package is released or a receiver can start an agent.
