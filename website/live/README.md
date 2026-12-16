# Building Outcome OS — Live

A read-only build log rendered as a standalone page or an embeddable web component. All activity comes from the validated feed in [source.js](source.js). The component needs no JS framework, external fonts, browser credentials or database access.

## Run locally

From the repository root, serve the static site.

```sh
python3 -m http.server --bind 127.0.0.1 --directory website 4173
```

Open [the build log](http://127.0.0.1:4173/live/) or [the snapshot-only version](http://127.0.0.1:4173/live/?snapshot=1). JavaScript modules require an HTTP(S) origin. Stop the local server with Ctrl+C.

- **Latest** follows new public events. Selecting a row jumps to that point in time and exposes its evidence. Verify the linked record before relying on a claim.
- **Replay** moves through the full ordered record, including events outside a filter. Select a speed from 0.5× to 8×. At 1× each event lasts two seconds. Restart, pause or scrub with arrow keys, Home and End. A paused event retains its identity when history changes. Jump to latest to resume following.
- **Agent network** shows senders and named recipients. An edge requires a recorded target. **Dependencies** points from a prerequisite to its dependent task. These are cumulative relationships up to the selected event. The highlighted node is the selected actor or task. Motion occurs on event changes and honors reduced motion settings.
- **Activity** lists all events newest first. Click a node to filter by participant or work item. Filter by evidence source independently. The timeline ticks summarize the sequence with taller marks for failures, blocks, outcomes and releases. Dense histories group adjacent events for drawing only.
- **Counts** describe the selected time. Participant totals include named recipients, people and GitHub. Work item totals count distinct tasks with events. Verified deliveries count verified release and outcome events. They do not measure business completion, approval or production readiness. Public links alone never elevate a report to verified.

## Freshness and privacy

While the page is visible, the subscriber rereads the same-origin `events.json` about every 15 seconds. The publisher must update that file to make new agent records visible. Default mode also checks public GitHub metadata at startup and every ten minutes subject to availability and rate limits. A refresh requiring more than ten GitHub reads defers the next check to at least fifteen minutes. The reader makes up to fourteen GitHub reads per refresh. Several tabs can share a quota. Use `?snapshot=1` to suppress the GitHub calls. The latest successful check and newest event timestamps are separate. A warning and a Stale label signal a failed refresh when history remains available. A failed GitHub batch adds no partial results. Saved history can remain visible during an outage. There is no claim of continuous monitoring or agent presence.

Only explicitly scoped branch histories can contribute commits. The [collector guide](../../core/activity/README.md) describes the current scope. Future PRs require a separately reviewed scope change for branch history even when GitHub already shows their opening and workflow results. No branch name pattern opts in. This never authorizes a deployment or publishing agent reports.

Publish only reviewed, sanitized public records through the approved event pipeline. Keep event IDs immutable. Reserve public URLs for the designated repository. Never paste customer material, source documents, secrets, private account metadata or raw provider responses into the feed. This page does not authorize or execute workflow actions.

## Add a route to an existing Lovable React app

Use an authorized review branch and staging environment. Check route ownership, static hosting, CSP and service-worker behavior first. Preserve the site's existing router and all current pages.

1. Copy `view.js`, `view.css`, `source.js` and the reviewed `events.json` into an unused directory such as `public/outcome-live/`. Keep them unbundled and together. Both CSS and JSON resolve relative to the modules. Serve the JSON without stale caching. Ensure your SPA fallback excludes these assets.
2. In the existing app shell's HTML load the component once. The script registers the element. It subscribes only when mounted and unsubscribes on removal.

```html
<script type="module" src="/outcome-live/view.js"></script>
```

3. In the existing React Router file import `createElement` from React. Insert this route inside the current `Routes` before the catch-all. Keep one `BrowserRouter`.

```jsx
<Route path="/building-outcome-os" element={createElement("outcome-live")} />
```

4. Link to `/building-outcome-os` from the approved navigation location. For other frameworks, mount `<outcome-live></outcome-live>` after loading the module. For subpath deployments, adjust asset URLs and the router basename together.
5. Check direct navigation, hard refresh, keyboard replay, phone layout, evidence links and navigations away and back. Verify no duplicate subscriptions, credentials or unintended host analytics. Where policy permits, the live reader needs HTTPS access to `api.github.com`. Use snapshot mode where this is unavailable. Keep existing security controls intact.

Review separately before deployment. Roll back by reverting the route, link, module tag and newly added static files. No business schema changes are needed.

## Verification

Run `python3 website/live/test_stale.py` to simulate a failed final GitHub read and recovery entirely offline. Run `node --test website/live/test_source.mjs` for the reader and `python3 website/live/test_view.py` for the optional Chromium interaction checks with Python Playwright installed. The browser test uses the actual saved public feed over loopback and withholds its final item until the next simulated poll. It tests two viewport widths, both graphs, replay controls, evidence labels, filter behavior, event insertion and isolation from external requests. It does not prove deployment to a particular Lovable site.

## Server-side refresh for a controlled preview

From a reviewed full checkout with the Python dependencies installed, run
`python3 -m tools.live_preview --refresh`. Use `/building-outcome-os/?snapshot=1`
to read only the same-origin snapshot in a browser. This mode is useful where
visitor networks restrict third-party requests. The page labels it Snapshot.
It still rereads the served data every 15 seconds while visible.

The server uses a single background reader for the fixed public GitHub repository.
It collects on startup and after every 60 local ticks (at least fifteen minutes).
A visitor cannot trigger an outbound call or supply inputs. Install an independently
reviewed local baseline first. Use an atomic, trusted append process for further
sanitized agent observations. A changed file can take two 15-second ticks plus
network time to appear. Receipt conflicts, redaction failures, truncation or
unavailable GitHub leave the last accepted snapshot visible. Inspect server
diagnostics and the newest event time. No push transport is implied. In-memory
updates are discarded on restart. Persist accepted observations separately
using the collector and normal review process. Stop the server to stop polling.
The demo server provides no production authentication or TLS termination.
