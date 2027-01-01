# Control panel and browser clients

[Maintenance](../MAINTENANCE.md) · [GUI terminology](gui-terminology.md) · [API](../../docs/api.md)

Use `tests/test_web.py` and `tests/test_api_clients.py` for request handling,
`tests/test_sse.py` for reconnection, and `tests/test_configuration.py` for
editing. Review [message delivery](execution.md#human-messaging-invariants)
when changing the Conversation sidebar.

## Server launch and directory selection

`--serve` starts without a browser or selected instance. `--open` opts into browser
launch; `--bind` accepts an IP address and defaults to loopback; `--port` defaults
to an available port. CLI commands still default to `.bootstrap`. Wildcard URLs
print loopback for local use and explain published-address substitution. Never
trust forwarded headers implicitly. Keep token paths, mutation token headers, and
same-authority Origin validation on non-loopback binds. Viewer request IDs must
also work on remote HTTP: use getRandomValues, not secure-context-only randomUUID.

No-selection snapshots must remain usable over SSE. Reject instance operations
until a home is selected. Directory browsing is read-only on the Host filesystem;
creation accepts a single final name under an existing parent and never reuses an
existing path. Creation and selection require an idle panel. New directories have
no inputs until Configuration initialization. Browser-owned recent paths are not
model state; preserve configuration/message drafts and stale-request guards.

## Directory tree

`directory-tree.js` owns lazy folder state, browser root preference, roving focus,
and keyboard navigation. `--browse-root` is serve-only, validated before binding;
without it the Host supplies its launch directory and the browser may prefer a
remembered root. Never treat the root as an access-control boundary or change the
Host/worker working directory to match it. Keep instance selection separate from
folder selection. Tree operations remain available during a run; opening/creating
instances retain Host idle checks and browser draft protection.

Each folder request has a ticket and root generation. Late responses cannot
replace a newer tree; collapsing while loading must stay collapsed. Refresh the
selected folder without recursively scanning children; retain usable cached
branches and show errors inline. Detect ancestor links when expanded, not through
an eager filesystem crawl. Use textContent for folder names. Preserve tree scroll
and focus across updates; selecting a row should not rebuild it and disrupt
pointer interactions. Browser-owned tree preferences never enter model context.

## Panel ownership and layout

The panel invokes the same CLI application entry point through an injected
interaction interface; it does not parse console output or redirect global streams.
Keep human input and progress out of the browser server's execution logic. Deliver queued
messages at API boundaries and defer them during retries so a retry repeats the same request. An Operator pause waits
for tool completion and checkpoints an eligible `operator_stop` invocation.

Use one running instance per panel. Read model-owned state through Executor, even
when the panel Host is root. Keep instance locks and optimistic configuration
writes. Keep loopback Host checks strict by default. Explicit non-loopback binds
accept published authorities, with same-authority HTTP/HTTPS Origin checks and the
random capability path; mutations also require its token header. Graph data must remain
escaped in the sandboxed viewer. Never interpolate it into the parent page as HTML.

The embedded viewer and graph-data layout are adapted from ttl-explorer under MIT;
retain `web_assets/TTL-EXPLORER-LICENSE.txt`. The copy is intentionally bundled,
without depending on ttl-explorer's private CLI module. Review upstream changes
explicitly rather than copying them automatically. Public docs describe operation.

The panel uses three viewport-height columns. Conversation is independent of
workspace tabs; keep its composer anchored and its waiting indicator available
when collapsed. Column layout preferences are browser-owned UI state, not graph
content. The embedded viewer is adapted with a left details pane and its own
Refresh control. When changing layout, check desktop and narrow geometry, both
drag and keyboard resizing, iframe boundaries, and absence of outer-page scroll.

The Instance summary and footer sit outside `#instance-content`, so scrolling
instance controls cannot hide identity/status or Start/Pause/Resume. Hide all three
regions when collapsing that sidebar. At constrained widths, opening a sidebar
prioritizes it over the other sidebar instead of immediately collapsing it again.

## Activity layout and data

Activity column geometry lives in `web_assets/activity-table.js`. The optional
Node 18+ tests (`tests/test_activity_table.cjs`) run through the Python suite
when a suitable Node executable is present; Node is not an application dependency.
Keep column preferences browser-owned and validate stored values. Live updates
replace table rows, so preserve expanded details by event identity. Column changes
must not alter journal data, collection, or the surrounding page's scroll extent.
Activity uses a bounded derived summary cache and byte-offset historical pages.
Load exact details separately with a verified digest and the instance guard.
Preserve incomplete-tail retry and explicit malformed/oversized-entry notices.
Live Interaction events are previews; durable journals and CLI JSON stay complete.
Historical event pages must not jump to the newest page on SSE updates.
Capture and authorize an Activity journal path under the panel lock, then release
that lock before scanning or loading details. Protect the derived cache with its
own lock so long reads do not block Pause or messaging. Clear the old run's page
cursor and visible rows when switching runs, before the new page arrives.

## Activity navigation

Activity reads the selected invocation journal, avoiding a mixture of events from
successive runs. An empty selector value follows the newest run; explicit paths
remain selected across new runs. A removed archive stays visibly unavailable
rather than silently returning to live activity. Guard asynchronous responses
against changed selections and instance switches. Do not rebuild an unchanged
selector during live updates. Footer Resume availability uses the newest record’s paused checkpoint
flag, independently of Activity selection; recheck the latest record on click.
Full resume validation remains in the Host.

## Live update transport

The browser uses one EventSource connection to `api/stream`; commands and journal
retrieval remain HTTP requests. Interaction changes notify a panel condition;
do not acquire the panel lock from an Interaction callback. Snapshot serialization
and socket writes happen outside the notification condition, and writes never
hold execution locks. Stream capacity is capped at 16 viewers, writes time out
after five seconds, and idle streams send a heartbeat every 15 seconds. A closed
viewer does not stop the Host. Server shutdown wakes and closes stream handlers.

Each frame replaces retained UI state and carries a server-epoch/version ID.
Every connection, including reconnects with an old Last-Event-ID, starts with a
fresh snapshot of the bounded buffers. Full historical activity stays in the
invocation journals. No command/tool replay occurs through this transport. Browser
rendering coalesces bursts; preserve historical Activity selections and composer
drafts. Connection status is distinct from execution status. Explicitly notify
Host start and completion; thread liveness alone can race the final notification.

## Configuration editing and initialization

`configuration.py` owns the form schema and TOML Kit round trips; validate through
CLI `validate_configuration`. Unknown or invalid content must remain repairable
in raw TOML without silent conversion loss. Form/TOML switching never writes to
disk. Do not drop comments or normalize unchanged numeric spellings. Keep form
fields aligned with supported Host and Limits settings.

GUI initialization reviews defaults first; CLI initialization still prepares
inputs before review. Both call `prepare_inputs` under the instance lock. GUI
initialization writes runtime.toml only if absent and its digest still matches.
Existing configuration requires an explicit save, and purpose cannot replace an
existing seed or active state. Preserve partial failures as partial inputs rather
than overwriting them on retry. Do not replace dangling links or unusable paths.
SSE input revisions refresh clean drafts; preserve dirty drafts and require reload
on conflicts. Start requires ready inputs; mutations remain blocked during a run.

## Viewer type filters

Preserve the embedded left details pane, toolbar and MIT attribution.
Node metadata includes every declared
RDF type with stable full identifiers; legacy kind/group still determine layout
and color. Visibility uses any-enabled semantics, with separate Resource/Literal
categories. Filter nodes and incident edges, never edges merely because their
predicate's node is hidden. Search/full facts still expose hidden resources.

Node text defaults to Name only; explicit URL/history choices take precedence.
Filter and node-text state belong to the view URL/history, not model state. The parent keeps
these preferences per instance during its session, passes them into refreshed iframes, and
accepts updates only from that iframe with the matching request ID and instance.
Reject stale/foreign messages; do not grant the sandbox same-origin access.
Show all, empty views, history, and SVG export must use the same visibility state.

A hidden graph iframe has zero viewport dimensions. Defer fitting a new view until
positive dimensions are observed. Retain the last usable viewport size across
hide/show and preserve zoom and the graph point at its center on resize. Do not
auto-fit an existing view merely because its tab became visible.

## Asynchronous browser boundaries

Configuration editing tracks changed fields and draft revisions; delayed
loads and conversions must not replace newer edits. Capture instance home and config digest before awaiting.
Keep controls locked during pending config work. Preserve large TOML integers
as strings at the browser boundary and reject unsafe form numeric conversions.

The browser sends URI-encoded `X-Bootstrap-Instance` on per-instance HTTP requests;
validate it under the panel lock. Graph frames carry their expected home in the
query. Explicit select and global status/stream endpoints intentionally follow
the shared panel selection. Clients without a header retain the existing API
behavior; headless clients should supply it when issuing instance-specific work.
No header or view state changes worker permissions or model API controls.

Use one snapshot application path for explicit selection and SSE. Reconnect the
EventSource on cached-page restoration and ignore old source callbacks. Neither
reconnection nor draft recovery may replay commands or tool calls.
