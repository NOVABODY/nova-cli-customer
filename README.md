# Nova CLI

The `nova-fora-cli` distribution provides the customer Nova Fora client. It signs in through your browser and uses the existing
customer workflows. The CLI and local MCP share named operations,
including vehicle, work-order, defect and vehicle-report reads, photo downloads,
cursor-based packages, notifications, search, team defaults, and health checks.
It does not accept passwords or service keys or expose arbitrary API commands.
The named customer write and photo-upload commands require explicit write consent.
Workshop event tools provide durable delivery with explicit local acknowledgment.

## Install

Use Python 3.11 or later and a working OS credential store. Install from the customer repository in a dedicated environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install "nova-fora-cli @ git+https://github.com/NOVABODY/nova-cli-customer.git@main"
nova --help
```

Use a reviewed tag or full commit SHA instead of `main` to pin an installation.
Release wheels supplied by Nova can also be installed by file path. Each
successful Check job retains its tested wheel and `release-receipt.json` for
14 days. The receipt records the source revision and source/package hashes.
Use an approved release from a reviewed main-branch revision. A pull-request
artifact is a test candidate.

Do not install the unrelated `nova-cli` package from PyPI. The distribution name
`nova-fora-cli` does not change the OAuth client ID, keyring service, profiles or
command names. Registry ownership must be verified before publishing registry
installation instructions. Your Nova deployment
must allow browser connections and the operations you request.

## Use

```sh
nova profile set personal --api https://app.nova4a.com/api
nova --profile personal auth login
nova vehicle list --status grounded --json
nova vehicle get VAN-0001 --json
nova auth status
nova auth refresh
nova auth logout
```

Use `profile set NAME --api URL` when your account uses a different Nova deployment.

Login opens Nova in your browser. Check the account and permissions, then approve
or decline. The client uses S256 PKCE and a bound local callback. Refresh tokens
stay in the OS credential store; access tokens stay in process memory. The client
uses the returned lifetime to refresh access before it expires, including before
a write in a long-running MCP session. It sends each write once and does not
repeat writes after a 401, timeout, or unknown result. No file
credential fallback is available. Unlock your OS credential store if access fails.

For SSH sessions, containers, or blocked local callbacks, use `nova auth login
--manual`. Use an interactive terminal with a private input prompt. Open the printed URL in your browser. Approve the request in Nova.
The browser may show a connection error at the final loopback URL. Copy that
complete URL from its address bar and paste it at the hidden CLI prompt. The CLI
checks the issuer, state and exact callback before it exchanges the code. Do not
share or save the callback URL. Manual login still requires an unlocked OS
credential store; it does not save credentials in files.

`auth status` reports local credential presence, not server verification.
`auth logout` removes the local credential and requests server disconnect at
`/oauth/revoke`. Check `server_revoked`: if false, the server disconnect is not
confirmed. Disconnect the connection in Nova account settings. A timeout does
not restore local credentials or retry the request. The API must include the
revocation endpoint before this client can confirm server disconnect.

`auth logout` elimina la credencial local y solicita la desconexión del servidor.
Compruebe `server_revoked`: si es false, no se confirmó la desconexión. Desconecte
la conexión en la configuración de su cuenta de Nova. `profile remove NAME` also
removes only the local profile and its credential. Use a separate profile for
each Nova host. `NOVA_PUBLIC_PROFILE` can select a saved public profile.

## Local MCP

```sh
python3 -m pip install "nova-fora-cli[mcp] @ git+https://github.com/NOVABODY/nova-cli-customer.git@main"
nova-mcp --profile personal --file-root "$PWD/agent-files"
```

Create the input folder before you start the server. Use `--file-root` to select
the folder for files that tools can read and upload. Paths are relative to this
folder or absolute paths inside it. File and directory links are refused. If you
omit `--file-root`, local input files are disabled. The model cannot change this
setting. The server takes a bounded copy before a tool reads a file; a file swap
cannot change that copy. MCP JSON inputs have a 1 MiB limit. Photo inputs have a
50 MiB limit, source spreadsheets have a 20 MiB limit, and saved import reviews
have a 100 MiB limit. MCP photo uploads require a JPEG, PNG, HEIC, or WebP
signature and use its detected type instead of the supplied MIME type. This
signature check does not decode or certify the image. Cortex source extensions
must match the declared CSV or XLSX format. File-reading tools disclose local
reads and external effects even when they do not change server records.

CLI JSON file and stdin inputs also have a 1 MiB limit; file paths must refer to
regular files. Direct CLI photo arguments retain their existing behavior.
Human-readable terminal output escapes control characters. JSON output preserves
record values. Photo downloads accept portable IDs and refuse linked destinations;
ordinary existing photo files can still be replaced safely.

Use the same dedicated environment as the CLI. The separate HTTP MCP service
also uses a `nova-mcp` command; install that service in a different environment.
Configure a local MCP client to launch the command above over stdio. It exposes the same
customer handlers as the CLI through named tools. Run `nova capabilities
--json` for the tool names and schemas. API responses retain the fields authorized
for your role; the client does not replace full vehicle records with a projection.
The MCP shares the public CLI's profile, credential store and refresh lock.

File tools save data under the public client data directory and return local file
paths and URIs. Record-read MCP calls allow at most 100 API reads and 10 MiB of response data;
each response is limited to 2 MiB. Photo calls allow at most 10 defect IDs, 20
photos and 100 MiB in total, with the existing 50 MiB limit per photo. Photos use
signed HTTPS URLs without Nova bearer credentials. Wait calls are limited to 25
seconds. CLI file paths, cursor options and polling controls remain available.

File tools create local files and can update a local cursor. Their MCP annotations
identify these effects. Cursors are bound to the signed-in account, organization
and connection; a new sign-in cannot reuse another account's cursor. A failed
file or stdout write does not advance the cursor. Disconnect in Nova to deny
subsequent calls, including from an already-running MCP process.

## Discover capabilities

Run `nova capabilities` for the full command table of contents. Agents can use
`nova capabilities --json` for arguments, schemas, examples, effects, OAuth scopes
and MCP tool references. Use `nova capabilities --command "vehicle get" --json`
to inspect one command. Discovery is offline and requires no credentials. It
does not claim that an account or deployment permits an operation.

The CLI provides named customer reads, changes, uploads, and workshop events.
See the [command reference](docs/Commands.md) and [workflow coverage](docs/CustomerParity.md)
for available actions and browser handoffs.

## Consent and legacy read commands

Fresh login requests the full vehicle read operations shown in browser consent:
`vehicles.list_full.v1` and `vehicles.get_full.v1`. Existing connections with the
older projected fleet grants are not upgraded. Sign in again to approve the full
read operations. A denial can also mean that your current account cannot read
the record; new consent does not bypass account permissions.

To request other reads, supply the complete operation list. For example:

```sh
nova auth login --operations "vehicles.list_full.v1 vehicles.get_full.v1 work_orders.list.v1 work_orders.get.v1 defects.list.v1 defects.get.v1 defects.photos.list.v1"
nova vehicle list --status all --dsp-id DSP-0001 --json
nova wo get WO-0001 --json
nova defects list --status scheduled --json
nova defect photos FD-0001 --out ./photos
nova defect pull --vehicle VAN-0001 --out ./defects.json
```

`wo` and `work-orders`, `defects`, and `notifications` retain the legacy aliases.
The `defect list --status` filter runs on the returned page.
Use `nova COMMAND --help` for each command's options. Capability discovery lists
required operation IDs without granting access. A list-only grant cannot read
record detail. Work-order waits and line-item reads use the work-order detail
grant; package pulls use the corresponding list grant.

See [command compatibility](docs/LegacyCliParity.md) for aliases and client behavior.
Your deployment must allow the requested operation before a command can succeed.

## Customer changes and photo uploads

Read-only consent is still the default. Request the combined scope and each named
operation before using a change command. Browser consent and current account
permissions must both allow the operation. For example:

```sh
nova auth login --scope "nova:read nova:write" --operations "work_orders.get.v1 work_orders.schedule.update.v1 uploads.presign.v1 defects.photos.create.v1"
nova work-order schedule WO-0001 --scheduled-at 2026-10-26T09:00:00-04:00
nova upload photo ./damage.jpg --kind defect --parent-id FD-0001 --commit
```

Report a catalog defect with `defect create` (`create_defect` in local MCP):

```sh
nova auth login --scope "nova:read nova:write" --operations "defect_catalog.get.v1 defects.create.v1 uploads.presign.v1 defects.photos.create.v1"
nova defect create --vehicle-id VAN-0001 --source maintenance_request --part headlight --defect-type not_working --vendor-workshop-id 3
```

Use the catalog for part, type and position values. `--details` accepts a JSON
object string up to 64 KiB; the API validates its catalog-specific fields. The
reporting user is your account. Reporter and mileage overrides are not accepted.
An inspection source requires your open inspection. Choose one internal or
external shop; routing still depends on current relationships and permissions.
After creation, use the returned defect ID with the photo-upload command above.
Creation itself does not upload a photo. The API must support `defects.create.v1`;
existing consent does not expand automatically.

The upload grant permits the existing upload kinds. `--commit` needs a separate
parent-photo operation: `defects.photos.create.v1`, `inspections.photos.create.v1`,
or `vehicle_reports.photos.create.v1`. Signed upload requests send no Nova bearer
token and do not follow redirects. Photos are limited to 50 MiB.

Change requests are sent once. An expired cached token, a timeout, or another error
does not trigger an automatic retry. Server errors and redirects after a change
request also have an unknown outcome. The client can refresh before the first send.
A defect report must identify the expected vehicle and catalog fields in its
success response; an incomplete or mismatched response has an unknown outcome.
An `outcome_unknown` error means the response was lost; check the record before you
try again. Business rejections retain their details, including version conflicts,
mileage requirements, and validation failures. Existing duplicate and concurrency
rules remain owned by each API operation.

MCP exposes the same named commands and reports their write effects. It does not
expose a generic request tool. File arguments must name files; MCP does not read
stdin. Capability discovery shows required scopes, operation IDs, and conditional
photo-commit grants. Discovery does not establish permission to perform a change.


## Workshop events

Event commands require `nova:read` and the `workshop_events.list.v1` operation.
The account must be able to manage the selected workshop. Obtain a head cursor,
read and reconcile the work-order snapshot, then initialize a private local inbox:

```sh
nova auth login --operations "workshop_events.list.v1 work_orders.list.v1 work_orders.get.v1"
nova events head --vendor-workshop-id 3 --json
# Reconcile the snapshot before saving its bootstrap cursor.
nova events init --vendor-workshop-id 3 --state-file ./events.sqlite --after CURSOR --snapshot-reconciled
nova events watch --vendor-workshop-id 3 --state-file ./events.sqlite
nova events ack --vendor-workshop-id 3 --state-file ./events.sqlite EVENT_CURSOR
```

`watch` emits NDJSON. Each page and resume cursor are committed together before
output. A failed output can therefore leave the cursor advanced with the accepted
events still pending; restart to replay them. Acknowledge each event only after
processing it. Events are invalidation signals; use the record tools to read the
current state. Empty long polls produce no output. `--once` reads one page without
retrying; continuous watch retries transient read failures up to five times.
`--max-pending` stops new reads until accepted events are acknowledged.

The inbox is bound to the API, profile, account, organization, connection, and
workshop. Token refresh retains it; a new login requires a new inbox. Current
server access is checked before replay or acknowledgment. An expired cursor
returns `cursor_expired` and `reset_cursor`. Reconcile a new snapshot, process and
acknowledge pending events, then use `events init --reset --snapshot-reconciled`
with the returned cursor. Reset never discards pending events.

MCP exposes `events_head`, `events_init`, `events_watch`, and `events_ack`. It uses
managed inboxes under the public client data directory, without caller-provided
file paths. Each watch call fetches at most one page of 500 events, waits at most
25 seconds, and returns at most 1,000 pending events. Lower `max_pending` to use a
smaller batch. Pending events are returned before another remote page is read.
Repeated calls return unacknowledged events. The result reports
`pending_count` and `backpressure`; use `events_ack` after processing each item.
Local inbox effects are declared in MCP annotations and offline capabilities.

Vehicle-report pulls use strict timestamp/ID keysets. Each page confirms `keyset: true`. Older APIs fail without advancing
the cursor. Pulls use offset zero with the saved `(updated_at, id)` boundary so
an earlier report moving forward does not hide an unprocessed report. A newer
version replaces the earlier version within a pull; consumers upsert between
pulls. A timestamp-only saved cursor replays its timestamp to retain tied IDs.
This is an incremental scan, not a database snapshot.

Defect pulls also require the confirmed API keyset contract. New defect cursors
store both `reported_at` and `id`; `cursor_before` and `cursor_after` use that
object shape. Existing timestamp-only cursor files replay their saved timestamp
once, then save a numeric-ID boundary. Upsert by defect ID to absorb this
compatibility replay. New defects at a saved timestamp remain reachable. No
checkpoint advances until the whole pull and its output complete.

Review a Cortex CSV or XLSX file with `nova fleet-import review --file fleet.csv`.
Use `--options '{"corrections":{"2":{"vin":"1FTBR1C85LKA12345"}},"excluded_rows":[]}'`
to resend the same original file with cumulative corrections and exclusions.
The API returns source rows, field errors and mapped rows without importing
fleet data. Review corrections with the human; do not invent fleet facts.
The separate `vehicles.fleet_import.review.v1` grant uses read scope. Requires
the customer Cortex admission API; existing default grants gain no permission.
Local stdio MCP exposes `review_cortex_file` using the same local path/bytes
contract. This is not a hosted assistant file-transfer or import-apply claim.
Limits: 20 MiB source file and 64 KiB JSON options; existing API decoding and
row limits also apply. No source file is rewritten or archived by review.

Local MCP retains its 2 MiB response limit for Cortex previews. Use the CLI
for a larger preview, or review a smaller source file without changing row facts.

Save the corrected Cortex review as JSON. Run
`nova fleet-import preview --review-file reviewed.json` for database checks,
then `nova fleet-import apply --review-file reviewed.json` only after reviewing
the result with the human. Both require full scope and the separate
`vehicles.fleet_import.apply.v1` grant. `preview_fleet_import` and
`apply_fleet_import` expose the same actions in local MCP. Preview makes no fleet
changes; apply can create or update vans. `--add-missing-stations` and
`--deactivate-missing` are explicit options. Deactivation is blocked after
excluded, inactive or skipped source rows. Resolve errors or explicitly exclude
rows through Cortex review first; do not edit facts to bypass an import error.

Import accepts 1–2000 mapped rows and a complete review JSON of at most 100 MiB.
No automatic split occurs, because deactivation cannot be split safely. Partial
row errors retain results but return CLI exit 1 and MCP isError. A lost/invalid
apply response or server failure returns outcome_unknown; inspect the fleet
before trying again. Neither preview nor apply automatically retries its POST.

Connect through the existing browser flow with the review/import operations:
`nova auth login --scope "nova:read nova:write" --operations "vehicles.fleet_import.review.v1 vehicles.fleet_import.apply.v1"`.
Fleet reads for recovery require their own consent, or use the fleet in your
browser. This does not expand an existing saved connection.

### Visit composition

The existing `nova work-order schedule` command and local `schedule_work_order`
tool accept visit defect selection. Repeat `--include-defect-id` and `--exclude-defect-id` with numeric
IDs (local MCP `include_defect_id` / `exclude_defect_id` arrays), up to 100 each.
Do not repeat an ID or place it in both lists. Omitted fields remain absent.
The existing `work_orders.schedule.update.v1` grant is unchanged; the API owns
state, workshop/defect eligibility, visit locks and customer confirmation.
Selection can affect other work orders. Read current visits before changes and
check them before another attempt if the result is unknown. No retry is added.

A null repair time is rejected by the API; use the existing unschedule workflow
to remove a schedule. Clearing a repair bucket or assignment remains supported.

### PAVE report reads

Read the PAVE report history for a van, the reports for a Body Repair order,
or the order's comparison. Use a record ID that your account can read.

```sh
nova auth login --operations "vehicles.pave_reports.list.v1 body_repair.pave.list.v1 body_repair.pave.compare.v1"
nova vehicle pave-reports VAN-0001 --json
nova body-repair pave-reports BRR-0001 --json
nova body-repair pave-comparison BRR-0001 --json
```

The API must allow these operations for the registered client. Obtain new
browser consent for each required operation. Default login permissions do not
include these reads. The API checks the role, organization, order and report
visibility on every request. A held post-repair report can have an ID and phase
with no grade or evidence. Do not treat withheld values as a missing report.

Local MCP uses `list_vehicle_pave_reports`, `list_body_repair_pave_reports` and
`compare_body_repair_pave_reports`. An order report list uses the standard MCP
`items` wrapper. Other API fields stay unchanged. These tools do not start a scan,
change a report, or download files. Open the van or Body Repair order in Nova to
use its normal report controls. PAVE and Body Repair are product terms.

### Body Repair order reads

```sh
nova auth login --operations "body_repair.requests.list.v1 body_repair.requests.get.v1"
nova body-repair list --stage open --limit 20 --offset 0 --json
nova body-repair get BRR-0001 --json
```

The API must allow these operations for the registered client. Obtain new browser
consent. Default permissions do not include these reads. List filters are
`--status`, `--stage open`, `--limit` (1–200), `--offset` (0 or more), and
`--vehicle-id`. These tools do not expose staff scope or fetch another page.
For audience and losing-bidder shop rows, pass the returned `request_token` to
`body-repair get`; use the token for those rows. A token can start with
`-`. Put the token after `--` so the CLI reads it as a literal value:

```sh
nova body-repair get --json -- "$request_token"
```

Use `order_number` as the
human reference. The API owns each role's fields and visibility. Its vendor
queue can report `total` as the returned row count, so do not infer a complete
queue from that value or assume offset pagination applies to every role.

Local MCP tools are `list_body_repair_requests` and `get_body_repair_request`.
The list keeps the API's `items` and `total` object. These two tools read orders and do not fetch another page automatically.
Use the separate document commands for file downloads.


### Body documentation ZIP

`nova body-repair documentation BRR-0001 --lang es --out documentation.zip`
saves the original authorized ZIP (64 MiB limit), without extraction or overwrite.
`--lang` selects `en` or `es` (default `en`) for receipt text and filenames.
Local MCP `download_body_repair_documentation` takes `request_ref` and `lang`;
it embeds original ZIP bytes up to 1 MiB, with size/hash metadata and no file write.
For larger files use the CLI command or download documentation from the order.
Requires explicit `body_repair.documents.documentation.read.v1` consent and the
coordinated API admission/privacy fix. PDF limits and default permissions stay fixed.

Read a stored Body PAVE image with `nova body-repair pave-image
--storage-key=KEY --category panel --idx 0 --out image.bin`. Use the selected
public profile (`--profile NAME`). PNG, JPEG and WebP bytes retain their format.
CLI limit: 64 MiB; local MCP limit: 1 MiB. Oversize tools return a CLI command.
Consulta una imagen PAVE guardada con el mismo comando y el perfil público
seleccionado. Límite de CLI: 64 MiB; límite de MCP local: 1 MiB.
The API controls scope and POST evidence holds. This command does not run a scan,
fetch a provider URL, or change a report. Explicit image-read consent is required.

Read permitted inspection evidence with `nova inspection list --page 1 --per-page 20`
and `nova inspection get INS-42`. List accepts DSP/van, date, result and status filters.
An omitted status uses the API's submitted default. Pagination is explicit (1–100
rows per page); no additional pages, photos or XLSX files are fetched. Complete API
JSON is preserved. The two named reads require explicit inspection-operation consent.
Consulta las inspecciones permitidas con `nova inspection list` y `nova inspection get`.
Si no se indica el estado, se usa el estado enviado de la API. Usa la página y el
número de filas por página para consultar más resultados. No se descargan fotos ni XLSX.

### Stored photo references

Use `nova defect list-photos FD-123` or the local MCP tool `list_defect_photos`
to read permitted photo metadata. The response retains `items`, `total` and
all permitted fields. This read requires `defects.photos.list.v1` consent.
It does not fetch a provider URL or download files. Use the existing
`defect photos` command to download photos.

Usa `nova defect list-photos FD-123` o la herramienta local MCP
`list_defect_photos` para consultar los metadatos de fotos permitidos. La
respuesta conserva `items`, `total` y los campos permitidos. Esta consulta
requiere el permiso `defects.photos.list.v1`. No accede a una URL del
proveedor ni descarga archivos. Usa `defect photos` para descargar fotos.
Review pending defects with `nova defect-review queue --limit 50`. Read the
history with `nova defect-review history FD-1`. Use `nova defect-review approve
FD-1` or `nova defect-review reject FD-1 --reject-reason-code duplicate` to record
a decision. Run `nova capabilities --command "defect-review approve" --json` for
all routing fields. Request the exact `defect_reviews.queue.list.v1`,
`defect_reviews.list.v1`, `defect_reviews.approve.v1`, or
`defect_reviews.reject.v1` operations at sign-in. Decisions require write scope.

Use `nova vehicle decode-vin 1FTBR1C80MKA12345` to read VIN data. Use
`nova vehicle update VAN-1 --data '{"plate":"NEW123"}'` to change van data.
The MCP tools are `decode_vehicle_vin` and `update_vehicle`; the update tool
accepts a closed `data` object. Omitted fields stay unchanged. Explicit `null`
is sent to the API. Human updates accept `location` values `parking_lot`,
`offsite` and `checked_out` through the native partial update. Existing
check-in/check-out commands retain their handoff and evidence workflow.
Request `vehicles.decode_vin.v1` or `vehicles.update.v1` at sign-in. Updates
require write scope. The API controls role, tenant, mileage and field permissions.
Consulta los datos del VIN con `nova vehicle decode-vin`. Cambia los datos
permitidos del van con `nova vehicle update`. Los campos omitidos no cambian.
El campo `location` acepta `parking_lot`, `offsite` y `checked_out` mediante
la actualización nativa. Los comandos para registrar entrada y salida
conservan su proceso de entrega y pruebas. La API aplica los permisos de
rol, organización y campos.

Set a defect cost with `nova defect set-cost FD-7 --estimated-cost 12.3450`
or stdio MCP `set_defect_cost({"defect_id":"FD-7","estimated_cost":"12.3450"})`.
This uses native `POST /defects/{defect_id}/cost`, operation
`defects.cost.set.v1`, and full `nova:read nova:write` consent. The API decides
role, tenant, active work-order access and automatic approval. Input is a decimal
string greater than zero and at most 999999.99; the native receipt is preserved.
After an unknown outcome, read the defect before another attempt.

Add a van with `nova vehicle create --data '{"fleet_id":"NEW1","vin":"1FTBR1C80MKA12345","plate":"NEW123","year":2021,"make":"Ford","model":"Transit"}'`.
The `create_vehicle` MCP tool accepts the same closed `data` object. Request
`vehicles.create.v1` and write scope at sign-in. Optional fields stay omitted
unless supplied. The API owns uniqueness, role and tenant checks. Update-only
fields and custody changes are not accepted by this command.
Añade un van con `nova vehicle create --data`. Se requieren el ID de flota,
VIN, matrícula, año, marca y modelo. Solicita el permiso `vehicles.create.v1`
y el alcance de escritura. La API comprueba los permisos y los datos duplicados.


Use `vehicle update-note VAN-7 3 --body Fixed` or `vehicle delete-note VAN-7 3`
for a note that you can manage. Request `vehicles.notes.update.v1` or
`vehicles.notes.delete.v1` with write consent. The API checks note ownership
and van access. List up to 200 notes with `vehicle list-notes VAN-7 --limit 200`.
Cambia o elimina una nota que puedas gestionar con `vehicle update-note` o
`vehicle delete-note`. La API comprueba la autoría y el acceso al van.
The server checks note ownership and the current connection permissions.
Read native repair requests with `nova repair-request list`, `get RR-7`, or
`external-vendor-options RR-7`. Stdio tools are `list_repair_requests`,
`get_repair_request` and `list_repair_request_external_vendor_options`. Request
`repair_requests.list.v1`, `repair_requests.get.v1` or
`repair_requests.external_vendor_options.list.v1` at sign-in. List filters use
the native status and rental routing fields; one page defaults to 100 records
and permits at most 500. Native fields and totals stay unchanged. Routing and
approval mutations are excluded. Companion API admission must be deployed.

Aggregate reports use `report work-order-completion`, `report repair-metrics`, and
`report inspection-compliance`. The local MCP tools are
`get_work_order_completion_report`, `get_repair_metrics_report`, and
`get_inspection_compliance_report`. Use optional `--date-from` and `--date-to`
(`YYYY-MM-DD`) and `--dsp-id`; the first two reports also accept
`--vendor-workshop-id`. Omit dates to use API defaults (UTC today and 30 days
before it, or 7 days for compliance). Filters only narrow permitted records.
Blank filters and invalid filter strings retain API behavior. The API rejects
reversed dates and repair metric windows over 366 days. Reports retain all native
fields, nullable metrics, SLA basis, timestamps, and series; the client does not
calculate metrics. Each report requires its matching `reports.*.get.v1` grant.

Read Fleet Updates with `nova fleet-updates list`. Use the native kind, status, group, limit and offset filters. Resolve an existing issue with `nova fleet-issue resolve 7 keep`. The other native actions are `inactive`, `update_plate` and `plate_correct`; the API checks which actions the issue permits. An inactive action can make the van inactive. These commands do not submit unlisted van reports or reconcile the fleet. Resolution requires full write consent and `fleet_issues.resolve.v1`; listing requires `fleet_updates.list.v1`.

Consulta las actualizaciones de flota con `nova fleet-updates list`. Resuelve un problema con `nova fleet-issue resolve 7 keep`. La API comprueba el rol, la organización y las acciones permitidas. La acción `inactive` puede desactivar el van. Estas operaciones no envían informes de vans no incluidos ni concilian la flota.

Cancel a repair request with `repair-request cancel RR-7 --reason Done`.
Request `repair_requests.cancel.v1` and write consent. The API cancels eligible
child work orders and sends the existing notifications. Completed requests
remain fulfilled; the returned status reflects the native rollup. Read the
request after an unknown outcome before another attempt.
Cancela una solicitud con `repair-request cancel RR-7`. La API cancela las
órdenes de trabajo correspondientes y envía las notificaciones existentes.
Consulta la solicitud tras un resultado desconocido antes de otro intento.

Use `nova repair-request dismiss-rental-routing RR-7`, or local stdio tool
`dismiss_rental_routing`, to dismiss an obsolete rental routing reminder.
Request `repair_requests.rental_routing.dismiss.v1` with fresh write consent.
The native request stays open; no cost is accepted, repair routed, or vendor
email sent. Native role and DSP scope checks apply. After an unknown outcome,
read the repair request before another attempt; the client never retries the write.

`nova repair-request preview-external-vendor-options --vehicle-id VAN-7
--repair-type mechanical` reads native vendor options before a request exists.
Optional flags are `--defect-id` and `--service-station-code`. Local MCP tool
`preview_repair_request_external_vendor_options` uses the same closed inputs.
Request `repair_requests.external_vendor_options.preview.v1` read consent.
The API owns Station, category, tenant, and contact selection. This creates no
request, dispatch, or vendor email; recipient addresses are not returned.

Read vendor repair scores with `vendor-scorecard get VW-7` and comparisons with
`vendor-scorecard benchmarks VW-7`. The local MCP tools are
`get_vendor_scorecard` and `get_vendor_scorecard_benchmarks`. Both accept optional
`--days` (1–365); omit it to use the platform scorecard window. The summary also
accepts `--subject-kind work_order` or `body_repair`; comparisons accept optional
`--dsp-id`. The API controls role, fleet, workshop, relationship, and anonymous
rating release rules. Native fields and calculations remain unchanged. These
reads do not submit feedback or create correction work. Request the matching
`vendor_scorecard.get.v1` or `vendor_scorecard.benchmarks.get.v1` permission.

Read the selected local day's scheduled work with
`daily-work scheduled DSP-7 --service-date 2026-06-14` or the local MCP tool
`list_dsp_scheduled_work`. The service date is required. The API controls the DSP
role and tenant scope, timezone, live state, and labels. Native fields remain
unchanged. Request `dashboards.dsp_scheduled_work.list.v1` read permission.

Consulta el trabajo programado del día local con este comando o herramienta.
Introduce la fecha del servicio. La API controla los permisos y los datos actuales.

Read a daily work summary with `daily-work summary DSP-7 [--service-date YYYY-MM-DD]`
or `get_dsp_daily_work_summary`. Omit the date to use the DSP-local previous day.
Mark the summary as read with `daily-work acknowledge DSP-7 --service-date YYYY-MM-DD`
or `acknowledge_dsp_daily_work_summary`. The acknowledgment date is required.
The API retains native work, defect, count, label, and role/tenant rules. Read and
acknowledgment require the matching `dashboards.dsp_daily_work_summary.get.v1` and
`dashboards.dsp_daily_work_summary.acknowledge.v1` grants; acknowledgment needs full
write consent. It stores this principal's read state. No automatic write retry occurs;
read the summary after an unknown outcome before another attempt.

Consulta un resumen diario con `daily-work summary`. Omite la fecha para consultar
el día anterior en la zona horaria de la flota. Marca el resumen como leído con
`daily-work acknowledge` y su fecha. Se requiere permiso completo para marcarlo.
Consulta el resumen tras un resultado desconocido antes de otro intento.
### Repair rating and problem queues

`list_pending_vendor_feedback` reads native repairs that still need a rating. `list_vendor_problem_reports` reads native repair problem reports. The API owns the caller's role and tenant scope, active workshop scope, the pending-rating window and clamp, status normalization, and invalid-filter behavior. Optional filters stay omitted unless supplied. Native rows and fields are retained; MCP array results use the existing `items` envelope. These tools do not submit ratings or change reports.

Use `nova vendor-scorecard pending-feedback [--days 30] [--dsp-id DSP-7]` and `nova vendor-scorecard problem-reports [--vendor-workshop-id VW-7] [--status open]`.


### Report quality reads

Use `nova report inspector-performance [--days 30] [--dsp-id DSP-7]` or `nova report driver-da-quality [--days 30]`. The read tools are `list_inspector_performance` and `list_driver_da_quality`. Inspector reports require a site administrator or vendor administrator. Driver reports require a DSP owner, manager or dispatcher and include their own fleet. Optional `days` accepts 1–365; omitted filters retain API defaults. The API owns role and tenant scope, invalid-report details, and calculations.

Delegated reads require the exact live permissions `reports.inspector_performance.list.v1` and `reports.driver_da_quality.list.v1`. Service accounts retain the same authorized business outcome and native scope.
Read fleet/rental companies with `fmc-company list`; `--include-inactive`
retains the platform's administrator-only inactive view. Set a van's company
with `vehicle set-fmc-company VAN-7 --company-id FMC-8`. Local MCP tools are
`list_fmc_companies` (`active_only` defaults to true) and
`set_vehicle_fmc_company` (closed `vehicle_id`, `company_id` inputs). Request
`fmc_companies.list.v1` read or `vehicles.fmc_company.update.v1` write consent.
The API owns role, tenant, active-company and rental-scope checks. An uncertain
assignment is not retried; read the van before another attempt.

Use `nova capacity-evidence list`, `get`, `file`, `review`, or `upload` and the
matching local MCP tools to read or submit FMC evidence. Staff review accepts
`--evidence-id` and `--decision accepted|rejected`. Acceptance needs no note;
rejection requires `--note`. Upload accepts `--ref`, `--unit`, `--kind`,
`--content-type`, `--content-base64`, optional `--lines`, and
`--authorization-number`. The API checks the shop, van, role and tenant.
Request the matching `capacity.evidence.list.v1`, `get.v1`, `content.v1`,
`review.v1` or `upload.v1` operation. Writes require explicit write consent.
File output contains private base64 bytes. Local MCP keeps its existing response
size limits. After an unknown write outcome, read the record before another attempt.

Bundle van returns use `record_bundle_return` (CLI: `bundle-return record`).
This adapter requires the API return receipt `{task_id, status: checked_in, mileage}`
and `capacity.transport.check_in.v1`. The API keeps platform custody role,
Station, evidence and mileage checks. Old delegated consent does not gain this
operation. Calls do not retry mutations; an unconfirmed receipt reports an
unknown outcome. Release after the matching Nova API contract. No package or
hosted deployment is part of this source change.

### Bundle workflow reads

Named read-only tools `list_bundle_offers`, `get_bundle_offer_report`, and
`list_bought_bundle_vans` use fixed bundle routes. They preserve responsibility
counts, shop-local deadlines, current steps, human fleet labels when permitted,
and frozen pricing terms. Lapsed vans keep the server's masked response.
These reads never buy a bundle, record authorization, charge a payment or book
transport. The server owns account access and current operation consent.

Commands: `bundle-workflow list`, `bundle-workflow report REF`, and `bundle-workflow vans REF`.


### Body repair intake and capture links

Use `body-repair create --data JSON` to submit a repair request. The `data`
object uses the native intake fields: `vehicle_id` (numeric), `mode`,
`text_description`, `issues`, `defect_items`, PAVE reports and capture links.
Use `ownership: rental` when you add a rental van. Rental ownership does not
mean the `rental` submission mode: that mode is for return damage comparisons.

The matching tools are `create_body_repair_request`,
`add_body_repair_inspection_link`, `replace_body_repair_inspection_link`, and
`request_body_repair_inspection_link`. The link commands are
`body-repair add-inspection-link`, `body-repair replace-inspection-link`, and
`body-repair request-inspection-link`; use `--help` for their fields.
New explicit write consent is required. The API checks roles, fleet scope,
PAVE evidence and order state. Only assigned shop roles can generate or cancel
redo links. A person must complete the scan. Provider fees can apply.
After an unknown outcome, read the van or Body request before trying again.
A submitted request does not prove shop acceptance or a completed scan.

Envía una solicitud con `body-repair create --data JSON`. Los comandos y las
herramientas conservan los permisos, el alcance de flota y los requisitos de
PAVE. Una persona debe completar el escaneo. Después de un resultado desconocido,
consulta el van o la solicitud antes de intentar de nuevo.


### Scan-team requests and scheduling

Use `pave-scan request VAN-7` to ask the scan team to scan a van. Read
`vehicle pave-reports VAN-7` to check its request and report. The scan request
has no date until authorized staff or the responsible workshop sets one.
Use `pave-scan upcoming DSP-7 --window-hours 1440` to read booked dates.
Use `pave-scan request-change DSP-7 7 --preferred-at 2026-11-09T02:00:00Z`
to ask for another day; the booked day stays until the team changes it.

Authorized scheduling agents use `pave-scan platform-list`, `platform-schedule`,
`platform-cancel`, or the corresponding `workshop-` actions. Use `--help` for
IDs and date fields. Dates require an explicit UTC offset. Site-admin service
accounts can schedule Nova work; platform human delegation remains unavailable.
Shop agents can schedule only their own workshop. The API checks the active
scan switch, saved PAVE link, roles and booking state. A person performs the scan.
After `outcome_unknown`, read the current schedule before another write.

Solicita un escaneo con `pave-scan request VAN-7`. El personal autorizado o el
taller configura la fecha. Usa `request-change` para solicitar otro día.
La fecha programada no cambia hasta que el equipo la cambie. Una persona
debe hacer el escaneo. Consulta el programa después de un resultado desconocido.
`nova inspection-recap report DSP_ID` reads the released first-platform recap
within the current recipient's station scope. It cannot generate, release, or
send a recap. `nova vendor-referral list` and `nova vendor-referral submit` use
the existing referral workflow. Submission requires `--contact-consent` and
repeated `--repair-types` options. These actions do not scope a vendor or dispatch
repairs. Each command and matching stdio MCP tool has its own delegated operation
consent. Existing browser/S256 login and public profile storage are unchanged.


`nova defect list --first-recap-dsp-id 7 --no-open-only` reads the released recap critical cohort under current recipient scope. The same optional MCP filter uses `defects.list.v1`. Membership is historical; repair status and critical labels are current. Resolved records remain unless another filter excludes them. This does not grant access to another DSP.

## Station tire vendor setup

List tire vendors for each selected Station. Add an eligible vendor, or share a
local vendor contact when no vendor is available. Contact sharing submits a
setup request and queues email to site admins; it does not add a vendor or
create a referral. Reload choices after an availability conflict. Use the saved
request or choices to check an unknown write outcome before another attempt.
Site admins can list requests, create or associate the vendor through vendor
administration, and mark a request handled. The server checks role, DSP and
Station access on every call.

Use `nova tire-vendor list`, `add`, `share-contact`, `requests`, or `handle`.
Read each subcommand's `--help` for explicit arguments. An email address or phone
number is required for contact sharing. Local MCP exposes
`list_station_tire_vendors`, `add_station_tire_vendor`,
`share_tire_vendor_contact`, `list_vendor_setup_requests`, and
`handle_vendor_setup_request` with the same fields and result checks.

### Review shop opportunities

Use `nova defect opportunities` to review open CMR/CNMR opportunities in your
current customer and station scope. No work-order reference is required.
The list includes ad-hoc reports and excludes defects accepted by a shop or
held by an active bundle claim. Review is read-only; it does not approve,
claim, or accept a repair. Use page and per-page options to read more results.

For defects already sent to your shop, use `nova defect accept <defect>` with
an optional `--ro-number`, or `nova defect reject <defect>` with a
`--reject-reason-code` and optional `--reason`. Accept returns the work order
for repair work. Reject changes only the selected defect. Declining an entire
offer remains a separate operation. Omit reroute options to keep the platform
policy; `--reroute` and `--no-reroute` explicitly select another behavior.

MCP exposes `list_defect_opportunities`, `accept_defect`, and `reject_defect`.
Decisions require write access and the corresponding consent or machine
permissions. After an unknown outcome, read the defect before another attempt.


## Workflow skills

After sign-in, the local MCP server advertises `list_skills` and `get_skill`.
Read the catalog, then `nova-fora-basics` and the workflow needed for the task.
The library uses your current authenticated connection. It does not grant
permission to change records or install instructions automatically.

```sh
nova skills list --json
nova skills get --name nova-fora-basics --json
nova skills get --name nova-shop-service-writer --file references/pricing.md --json
```

Use only file paths returned in the catalog. All 27 skills and their references
are available to logged-in customer accounts. Clients that cache MCP tools must
refresh discovery after updating. No public website download is required.

Después de iniciar sesión, el servidor MCP local anuncia `list_skills` y
`get_skill`. Lee el catálogo, `nova-fora-basics` y el flujo necesario para la tarea.
Usa solo las rutas de archivo del catálogo. Las habilidades no conceden permiso
para cambiar registros y no se instalan de forma automática.
### Shop Body repair quotes

See [Body quote workflow](docs/BodyQuotes.md) for eligible leads, shop quotes,
explicit scope review, submission and withdrawal. Review scope changes with the
user before confirmation.

See [photo uploads](docs/PhotoUploads.md) for custody files, completion evidence,
consent and transport limits in the coordinated candidate release.
## Shop steps without payment writes

See [bought bundle shop steps](docs/BundleShopSteps.md) for FMC packets,
authorization evidence, pickup dates, zero-price exits and Nova contact. Purchase,
initial pickup readiness and payment changes use the API response’s `browser_url`.
Consulta los [pasos del paquete](docs/BundleShopSteps.md). La compra, la recogida
inicial y los cambios de pago se hacen en el `browser_url` de la API.
## Shop ratings

Read `list_pending_vendor_feedback` and select exactly one repair. Confirm the
rating with the user before sending. Use `rate_work_order` to approve work,
`request_work_order_correction` to ask the shop to fix it again, or
`rate_body_repair` for a body repair. Confirm a correction request separately:
it reopens the work order or creates correction work. A correction needs a reason.

The local correction tool is listed only after this client completes consent
for correction. Existing connections must sign in again to record this consent.
This local record is a discovery hint; the API checks live grants on every write.

Ordinary ratings require `vendor_scorecard.feedback.submit.v1`; correction
requests require `vendor_scorecard.feedback.correction.v1` instead. Delegated
connections need write scope and fresh explicit consent. Existing grants do not
gain permissions. The API checks role, tenant, bound acting user and Station.
DSP owners, managers and dispatchers rate their own fleet. Site admins can rate
work orders but cannot rate body repairs. Machine access retains native key,
role, tenant, acting-user and Station checks.

Work orders accept optional `reason`, `escalate`, `impressive_attribute` and
`negative_attribute`. Attributes are `turnaround_time`, `communication`,
`professionalism`, `work_quality` or `price`. The approval tool fixes vote/decision
to `up`/`approved`; the correction tool fixes them to `down`/`correction_requested`.
Body repairs accept integer `stars` (1–5), unique `tags` and optional `reason`.
Tag topics are `repair_quality`, `van_condition`, `communication`, `pickup_return`.
Use `good_` tags for 5 stars, either prefix for 4, and `problem_` tags for 1–3.
Ratings of 1 or 2 stars escalate automatically. Subject fields cannot be mixed.
Reasons accept at most 1000 characters. Body ratings need completed hand-back,
custody, eligibility, the enabled rating setting and the 14-day change window.

`escalate` defaults to false. If true, this rating counts toward the second-vendor
trigger. It can open a `SCORECARD_SECOND_VENDOR` case for Nova platform staff.
Get the user's explicit approval before setting it to true.
`reason` explains the rating. `impressive_attribute` selects a strong point;
`negative_attribute` selects a weak point. Attribute choices are turnaround time,
communication, professionalism, work quality and price.

`escalate` tiene el valor predeterminado false. Con true, la calificación cuenta
para el criterio de un segundo proveedor. Puede abrir un caso
`SCORECARD_SECOND_VENDOR` para el personal de la plataforma Nova. Obtén la
aprobación explícita del usuario antes de usar true. `reason` explica la
calificación; `impressive_attribute` indica un punto positivo y
`negative_attribute` un punto negativo.

Errors preserve the distinction between invalid choices (400), sign-in (401),
permission refusal (403), missing repair (404), repair state/custody/deadline
conflict (409), schema errors (422), and unavailable body ratings (503). Repeated
submissions use native update/supersession; there is no duplicate-rating error.
An uncertain response requires reading the repair before another attempt. Writes
are never retried automatically.

Confirma la calificación con el usuario antes de enviarla. Para pedir al taller
que repare el trabajo de nuevo, confirma también la solicitud de corrección.
Esta solicitud vuelve a abrir la orden o crea trabajo de corrección y requiere
un motivo y el permiso de corrección. Las calificaciones normales usan el permiso
de envío. Usa un máximo de 1000 caracteres para el motivo. No mezcles los campos
de carrocería con los de una orden de trabajo. Consulta la reparación después
de un resultado desconocido antes de intentar de nuevo.

Commands: `nova vendor-scorecard rate-work-order WO-7`,
`nova vendor-scorecard request-correction WO-7 --reason "Repair the finish"`,
and `nova vendor-scorecard rate-body-repair BRR-7 --stars 5 --tags good_repair_quality`.
Repeat `--tags` for multiple tags. Read each command's `--help` for optional fields.

This package uses browser/S256 delegated authentication. It does not expose
service-account keys, password login, a hosted HTTP service or a separate
ChatGPT plugin UI. Use the matching machine client for service-account access.

## Team invitations and Roger setup

List pending invitations with `team-invitation list`. Before `team-invitation invite`,
confirm the invitee email and role with the user. Set `--email`, `--role` and
integer `--org-id`; optional fields are `--full-name`, `--phone`, `--language en|es`
and `--station`. Use `resend INV-7` or `revoke INV-7` under the same command.
The invitee gets the join link by email. Clients strip `accept_url` and never
fetch or build that link. SMTP acceptance does not prove recipient acceptance.
Platform invitation writes require the web app.

Use `roger status`, `roger start` and `roger channel`.
Open the returned `authorize_url` unchanged and select Allow in Slack.
The link expires within minutes (at most 600 seconds, bounded by credential
expiry). For `slack_setup_reconnect_required`, refresh or reconnect and start
again. Read status after browser consent. Starting setup needs write consent,
although it uses GET. Omit `--intake-channel-id` to keep the current channel;
pass an empty value to clear it. MCP also accepts explicit null to clear.
No callback, OAuth code exchange, token provisioning, token read or disconnect
tool is exposed. No change is retried automatically after an uncertain outcome.

Confirma el correo y el rol con el usuario antes de invitar. La persona invitada
recibe el enlace por correo. Usa la aplicación web para invitaciones de plataforma.
Abre el enlace de Slack y selecciona Permitir. El enlace caduca en minutos.
Actualiza o vuelve a conectar y solicita otro enlace si caduca. Consulta el estado
después del permiso en Slack. Omite el canal para conservarlo; vacío o null lo borra.

Requires the matching API release. Do not release these clients ahead of it.
The API owns role, tenant, Station, duplicate, rate-limit and consent checks.
Machine invitation access requires a live acting-user binding, an organization
and unrestricted Station scope. The service account remains the audit actor.
Errors retain structured API codes and distinguish 400 invalid requests, 401
authentication, 403 authority, 404 missing/unavailable, 409 conflicts, 422 invalid
fields, 429 rate limits and 503 temporary infrastructure failures.

The customer package exposes CLI and local stdio MCP with browser/S256 OAuth.
It has no hosted endpoint or separate ChatGPT plugin and no machine login.
Request fresh exact operation consent and `nova:read nova:write` for writes.

### DSP Body repair decisions

Select a quote with `select_body_repair_quote` (`body_repair.quotes.select.v1`).
Required: `request_ref`, `quote_id`. Optional: `pickup_details`, `suggested_time`,
`grade` (3–5), `scope` (`new_damage`), `pickup_report_id`. Pickup details require
`van_location` and `key_location`; optional fields are `address`, `contact_name`,
`contact_phone`, `access_notes`, `expected_version`. A suggested time requires
`proposed_date` (ISO date), `pickup_window`, `reason`, and pickup details.
Selection records the shop-side lead fee and collects no DSP payment. Referral
credit requires the browser; these tools do not accept or send that field.

Use `confirm_body_repair_pickup` (`body_repair.pickup.confirm.v1`) for the first
fleet answer, with `van_location`, `key_location`, and `expected_version` from
the read's `pickup_schedule_version`. Use `accept_body_repair_pickup`
(`body_repair.pickup.accept.v1`) for a later shop offer after locations are saved.
Acceptance requires `expected_version` and does not accept `return_date`.
Use version 0 explicitly for legacy orders. Read after 409 or an unknown outcome
before another decision. Writes are sent once, without automatic retries.

Each operation needs current role, fleet/Station access and explicit write
consent. Existing grants do not expand; connect again to review new permissions.
400 means invalid quote/logistics; 401 means invalid authentication; 403 means
consent/role/Station/offer-side refusal; 404 means unavailable order/quote;
409 means stale version, state, dates or custody; 422 means invalid fields;
503 means unavailable Station policy. Reads retain native response fields.

Body order reads surface `browser_action` with an absolute Nova web URL and
bilingual guidance, including when `payment_url` is null. `sign_off` opens the
report page; `pay` opens the payment page. An HTTPS `payment_url` is labeled
"Invoice or receipt / Factura o recibo" without a payment instruction. Invalid
links are omitted with a bilingual note. Sign-off and payment must finish in the
browser; no write tool performs them. At `awaiting_return`, the DSP has no physical-return step.
The shop records check-in after the payment guard. No deposit step is added.

Selecciona una cotización y confirma la recogida con los permisos indicados.
Envía `pickup_schedule_version` como `expected_version`. Consulta la orden después
de un conflicto o resultado desconocido antes de otro intento. El crédito por
recomendación, la aprobación final y el pago requieren el navegador. El taller
registra la entrada del van después de comprobar el pago; el DSP no registra la devolución.

Release these commands only after the matching Nova API is available.

Commands use the same fields as the tools:

```sh
nova body-repair select-quote BRR-7 --quote-id BRQ-9 --grade 4
nova body-repair confirm-pickup BRR-7 --expected-version 7 --van-location 'Bay 2' --key-location Office
nova body-repair accept-pickup BRR-7 --expected-version 8
```

`--pickup-details` and `--suggested-time` accept JSON objects (at most 64 KiB each).

Bundle workflow reads preserve the API's frozen pricing rule and parameters,
including `sliding_transport_base_v6` per-defect base fees (`line_base_price`), v5 transport and older offers. The API computes
the amounts. These clients do not recalculate fees or change purchase permissions.

### Reject one customer-paid defect before a quote

With the coordinated API update, use `nova work-order decline WO-42
--defect-id 7 --decline-reason-code parts_unavailable`. Local MCP accepts
`defect_id` on `decline_work_order`. It targets one unquoted CMR/CNMR defect,
including an unaccepted same-van candidate; sibling work is preserved. The API
owns reason-based routing and rejects quoted, priced, started, or foreign scope.
The canceled-order response identifies `source_work_order_id` and
`declined_defect_id`. No quote is sent. Read the source and returned order after
an unknown result before any further write. The existing decline grant applies.

Con la actualización coordinada de la API, usa `--defect-id` o `defect_id` en
MCP para rechazar solo un defecto CMR/CNMR sin cotización. La API aplica el
motivo y conserva los otros trabajos. No se envía una cotización. Consulta el
resultado antes de otra escritura si el resultado es desconocido.


Site admins can remove an unaccepted bundle with `remove_bundle` or
`nova bundle remove REF`.
Removal revokes offer links and releases reserved defects. The record and audit
history remain. Accepted bundles return a conflict. Delegated access requires
explicit `capacity.offers.remove.v1` write consent; existing grants do not gain it.
Read the current bundle after an unknown outcome before trying again.


### Fleet repair value

Site administrators can read planning values for all matching active vans,
including grounded vans. The API returns fleet and DSP totals, per-van values,
missing-estimate counts and defect details. USD cents are integers; null means
no complete repair estimate. Shared repairs are counted once by the API.
These values are current pre-tax planning estimates, not approved quotes.

Use `nova report fleet-repair-value --station-code DVA1` (repeat `--station-code` for several stations). The MCP tool is
`get_fleet_repair_value_report`. Filters: `dsp_id`, `station_code` (array),
`vehicle_class`, `make`, `location`, and `grounded`.
The API route is `/v1/dashboards/reports/vehicle-availability` with
`include_repair_value=true`. Delegated access requires new explicit
`reports.vehicle_availability.get.v1` consent. Existing grants stay unchanged;
non-admin principals receive 403. Deployment settings still govern hosted
service-key access.


Rush repairs require explicit cost-risk acknowledgment. Present the warning and
obtain acknowledgment before sending `rush_acknowledged: true` with `is_rush`.
Rush work receives priority and immediate repair before formal FMC approval;
the DSP may have to pay the full repair cost if the FMC declines. Do not infer
acknowledgment from the rush flag. The API enforces and audits the requirement.

For AMR routing outside the van's FMC relationship, inspect `defect-routing shops` with `--defect-id` and `--include-out-of-scope`. An authorized DSP owner or manager can use `defect-review approve --accept-out-of-fmc-cost` only after explicit approval that the DSP may pay the full repair cost. CLI and local MCP share this field. The API keeps the defect and billing category AMR and records the confirmation with the selected shop.

Para asignar trabajo AMR a un taller sin una relación activa con la FMC, consulta la advertencia con esas opciones. Usa `--accept-out-of-fmc-cost` solo después de la aprobación explícita del costo total. La API mantiene la categoría AMR y registra la confirmación para el taller seleccionado.

Fleet repair values accept `date_from` and `date_to` (CLI: `--date-from`,
`--date-to`) as YYYY-MM-DD. Dates include both endpoints in America/New_York
and filter the first defect report date. The API defaults to today and the
previous 13 calendar days. Other report filters and access rules still apply.

### Bundle schedule fees (candidate API change)

New PM/AMR (`dsp_schedule_v2`) and CMR (`cmr_schedule_v1`) offers start the shop
fee when the DSP approves the exact pickup and return schedule. CMR charges
10% of approved repair prices. Readiness, repair quote approval and a proposed
schedule do not start this fee. Existing offers retain their saved terms.

PM/AMR also charges each van 7 calendar days after purchase when no approval or
decline is posted for it. Any partial approval or decline stops that fallback;
pending evidence does not extend it. A declined document under staff review
stops the fallback; staff rejection of invalid evidence restores eligibility.
Pickup requires the current DSP schedule approval and confirmed PM/AMR payment,
including bank payments. Timeout payment alone does not permit pickup.

The existing version-bound decision tool remains a consented write. Dispatch
once and read back an unknown outcome. No new grants, product skills, release
or hosted deployment are included. Vendor projections preserve
`fee_collection=schedule_charge` and frozen pricing/payment metadata.

Fleet repair values accept repeated `repair_category` values (`AMR`, `CMR`, `other`).
Use repeated `--repair-category` CLI flags where available. AMR includes PM; CMR
includes CNMR; Other includes all remaining or unclassified groups. Omit the
filter to include every category. The API echoes `repair_value.repair_categories`.

Body quote lists preserve the API's quotes and role flags without requiring
a top-level request ID. CMR quote responses preserve closed quotes and expired
line decisions. Decision inputs remain approved/rejected; writes do not replay.

Bundle pickup accepts `pickup_date` (YYYY-MM-DD), without start/end times.
The API derives midnight through DSP/Station loadout. CLI: `bundle-shop pickup
B-1 1 --pickup-date 2026-11-20 --estimated-return-date 2026-11-21`. Legacy
start/end requests remain supported; do not combine them with `pickup_date`.
This requires the coordinated API update. / La recogida de paquetes acepta
`pickup_date` (AAAA-MM-DD), sin horas de inicio y fin. La API calcula el intervalo
desde medianoche hasta la salida del DSP/estación. No combines la fecha con horas.
Se requiere la actualización coordinada de la API.

Bundle readers accept `sliding_transport_minimum_v7` with the frozen
`line_minimum_price`, marginal bands and transport. The API applies the
minimum to each defect share; clients preserve prices and allocations without
recalculating them. Existing v6 added-base and older pricing rules remain readable.
This reader update must be released before the API starts producing v7 offers.


### Admin open quotes

`get_open_quotes_report` reads `/dashboards/reports/open-quotes`. The customer
CLI uses `nova report open-quotes --stage approved_work`. Filters are `kind`
(`body`, `body_revision`, `cmr`), `stage` (`awaiting_decision`, `approved_work`),
literal `search`, `offset` and `limit` (maximum 200). Site administrators only.
The API owns authorization, expiry and totals. Requires operation
`reports.open_quotes.get.v1` and fresh explicit read consent.

Approved quotes remain open until work is complete. A partly decided CMR quote
can match both stage filters, but appears once in the combined report. Rejected
and canceled lines are excluded. A pending body revision appears on the accepted
quote row; its proposed replacement total is separate and is not added to the
approved amount. Competing shop offers remain separate. Release the API and
issuer registration before this adapter.

### Site-admin vendor defect reports

`get_vendor_defect_report`, `get_vendor_defect_report_options`, and
`export_vendor_defect_report` require fresh explicit
`reports.vendor_defects.get.v1` read consent from a site administrator. Customer
connections remain denied. Use report options to select an enrolled shop or an
external vendor. Set `date_basis=sent` for provider-accepted external emails;
enrolled-shop `relationship=assigned` uses defect report dates. `critical`
selects saved report-time criticality. JSON counts cover the full population
even with `max_rows`; CSV/Excel exports omit that display cap and embed original
bytes up to 2 MiB. No email is sent. A failed or oversized export returns an error.

The matching CLI commands are `nova report vendor-defects`,
`nova report vendor-defects-options`, and `nova report vendor-defects-export`.
The report and export require `--date-from` and `--date-to`; exports also
require `--format csv|xlsx --out FILE`. Existing files are not overwritten.
To request this operation, use the existing explicit `nova auth login
--operations reports.vendor_defects.get.v1` consent flow with a site-admin account.

See [Bundle routing](docs/BundleRouting.md) for vendor-bound queue results and draft destinations.


### Work-order prices in MCP

MCP work-order results omit line estimates, final-price fields, defect cost
estimates and estimate-derived totals. Use `list_cmr_quotes` or `get_cmr_quote`
to read submitted CMR quote amounts. Use `status: all` and the defect filter to include immediately authorized rush
quotes. The default pending list does not include all submitted quotes. Updating a line estimate does not submit a quote. Ordinary CLI and
API output retain their existing fields.

Los resultados MCP de órdenes de trabajo omiten las estimaciones de línea, los
precios finales, los costos estimados de defectos y los totales derivados de
estimaciones. Usa `list_cmr_quotes` o `get_cmr_quote` para consultar los importes
de cotizaciones CMR enviadas. Usa `status: all` y el filtro de defectos para incluir las cotizaciones urgentes
autorizadas de inmediato. La lista pendiente no incluye todas las cotizaciones. Cambiar una estimación de línea no envía una cotización. Las salidas
normales de CLI y API conservan sus campos actuales.

CMR submission requires integer `parts_cents` and `labor_cents`; Nova derives the
combined amount. El envío de CMR requiere `parts_cents` y `labor_cents` enteros;
Nova calcula el importe total.

### Send a rental repair to a shop at DSP cost

For one AMR or PM defect, select `vendor_workshop_id` and set
`accept_out_of_fmc_cost: true` only after the DSP accepts the full repair cost.
This can release pending or rejected rental approval. It does not record
rental-company approval or change the defect category. The API checks the
caller's role, tenant, consent and the shop's other eligibility rules. For rush
work, also set `is_rush: true` and `rush_acknowledged: true` after the rush
warning is accepted. Read the existing request before retrying an uncertain write.

Para un defecto AMR o PM, selecciona `vendor_workshop_id` y usa
`accept_out_of_fmc_cost: true` solo después de que el DSP acepte el costo total.
Esto permite enviar una reparación pendiente o rechazada por la compañía de
alquiler. No registra su aprobación ni cambia la categoría del defecto. La API
comprueba el rol, la organización, el consentimiento y la elegibilidad del taller.
Para trabajo urgente, usa también `is_rush: true` y `rush_acknowledged: true`
después de aceptar el aviso. Consulta la solicitud antes de repetir una operación
cuyo resultado no conoces.


### No-charge CMR quotes / Cotizaciones CMR sin cargo

If the total quote price is $0, confirm that the customer will not be charged
for the repairs. Then set `no_charge_confirmed: true` in the CLI JSON
(`cmr-quote submit --data`) or the MCP request. The API approves the work without
DSP approval. Omit this field or set it to false for a quote with a positive
price. The API rejects a $0 quote without confirmation. The API also rejects a
positive quote with this field set to true. Existing permissions, consent,
payment setup, and idempotency rules still apply.

Para una cotización con un total de piezas y mano de obra de $0, usa
`no_charge_confirmed: true` solo después de que el usuario confirme que no se
cobrará al cliente por las reparaciones. La API aprueba el trabajo sin la
aprobación del DSP. Omite el campo o usa false para cotizaciones con cargo.
Se mantienen los permisos, el consentimiento, la configuración de pagos y las
reglas de idempotencia existentes.


Repair-line editing does not accept `estimated_price`. Submit mechanical CMR/CNMR
prices with `submit_cmr_quote`, using the work order, parts and labor. An existing
repair line does not replace the quote or block submission. Final-price and
progress edits keep their existing permissions.

La edición de líneas de reparación no acepta `estimated_price`. Envía los precios
CMR/CNMR con `submit_cmr_quote`, con la orden de trabajo, piezas y mano de obra.
Una línea de reparación existente no sustituye la cotización ni impide su envío.
Los cambios de precio final y avance conservan sus permisos actuales.

### Vendor workshops (candidate API change)

For enabled multi-workshop vendors, `nova work-order list --vendor-workshop-ids
1,2` selects the current authorized workshops. The single `--vendor-workshop-id`
filter still works. An owning vendor admin can save an unassigned intake proposal
with `nova work-order assignment set WO-1 --proposed-workshop-id 2`, then commit
it with `nova work-order schedule WO-1 --vendor-workshop-id 2 --scheduled-at
2026-11-24T10:00:00-05:00 --ro-number WEST-100`. Use a permitted time from the
current defaults. External tracking requires a real RO at scheduling. Saving a
proposal or accepting intake does not release it to workshop writers. The local
MCP tools expose these same optional fields; API authorization remains final.

Para proveedores con varios talleres activados, usa `--vendor-workshop-ids 1,2`
para seleccionar talleres autorizados. El administrador del proveedor puede
guardar `proposed_workshop_id` en la asignación y usar `vendor_workshop_id` al
programar. El seguimiento externo requiere un RO real. La preparación y la
aceptación no muestran la entrada sin taller a los asesores de servicio.

### Report a problem

Use `nova bug-report submit --note "The inspection button fails." --report-id UUID`
with optional repeated `--photo-file screen.png`. Generate and keep a UUID for
each report. Include only data you can share with Nova support. The
`report_bug` MCP tool accepts the same fields and up to three image data URLs
in `photos`. Each photo is limited to 4,000,000 characters; the total is limited
to 6,000,000. CLI files can be PNG, JPEG, or WebP.

The API uses the same enabled intake, storage, and optional Slack and sheet copies
as the in-app reporter. Keep the report ID after an unknown outcome. Do not send
a new report or automatically repeat the write. Reuse the same ID and content
for an explicit retry. A receipt contains `ok` and `duplicate`. Customer delegated
access requires `nova:read nova:write` and `bug_reports.create.v1` consent; reconnect
to add this operation to an existing connection. Updated packages, API admission
and client registration must be released together.
