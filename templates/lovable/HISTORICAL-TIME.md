# Compare historical file times in JavaScript

Keep the original `manifest.jsonl` text from Historical Data Preparation 0.1.0.
A JavaScript Number loses precision for many nanosecond timestamps. For example,
the three integers below all become the same Number with ordinary JSON parsing.

| Original modified_ns | Exact UTC |
| --- | --- |
| 1735689599999999999 | 2024-12-31T23:59:59.999999999Z |
| 1735689600000000000 | 2025-01-01T00:00:00.000000000Z |
| 1735689600000000001 | 2025-01-01T00:00:00.000000001Z |

Calling BigInt on the rounded Number cannot restore lost digits. The
[public RC1](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1)
can also round its separate UTC text into the next day. These are two different
places where precision can be lost. A file time describes the exported copy.
Use the originating system's revision history to establish a business event time.

## Exercise the reader offline

In a reviewed checkout, from `templates/lovable`, run the following with Node 22
or 24. The focused tests need no packages, account, server or business data.

```sh
node --test tests/historical-time.test.mjs
```

Expect seven passes and no skipped tests. For an end-to-end check, follow the
[development guide](../../skills/historical-data-preparation/README.md) on Linux
to prepare a copy of the bundled synthetic sample. Keep outputs outside the
project. Select only that invented sample for a browser test.

## Use in a disposable Lovable project

Copy [historical-time.mjs](historical-time.mjs) beside the component that needs
the comparison. The module needs native BigInt and ES modules. It has no imports
and makes no requests. It runs separately from the sandbox intake flow and has
no database permissions. Keep file selection local. Do not put manifests in
client bundles, browser logs, telemetry, public assets or upload fields.

```js
import { readManifestTime } from "./historical-time.mjs";

export async function checkBundledSample(file) {
  if (file.size > 8192) throw new Error("Expected the small bundled sample.");
  const decoder = new TextDecoder("utf-8", {ignoreBOM: true, fatal: true});
  const text = decoder.decode(await file.arrayBuffer());
  if (!text.endsWith("\n")) throw new Error("Expected the complete original output.");
  const lines = text.slice(0, -1).split("\n");
  if (lines.length !== 3) throw new Error("Expected three synthetic sources.");
  return lines.map(readManifestTime);
}
```

Use the original bytes. The earlier `File.text()` example silently removed a
leading UTF-8 byte order mark. Here `ignoreBOM: true` preserves that character
so the reader can reject the altered first line. `fatal: true` rejects invalid
UTF-8 before it can be replaced with another character.

Supply one original line at a time, without its LF. Do not trim, pretty-print,
parse or reserialize the file first. The three-row example is a size and count
check only. Confirm the sample against its pinned originals separately.

| Returned field | How to use it |
| --- | --- |
| `modifiedNs` | Keep the signed decimal string. Compare numerically with BigInt, never by string ordering. |
| `exactUtc` | Display the integer-derived UTC with nine fractional digits and a trailing Z. |
| `reportedUtc` | Retain the writer's text, including the original precision and offset. |
| `matches` | A false result means the two representations disagree. Flag the discrepancy and compare with the source filesystem. |

## Limits and recovery

The reader checks compact, sorted ASCII JSON in the 0.1.0 writer's field layout,
a line limit of 262,144 characters, integer syntax, UTC dates in years 0001
through 9999 and a +00:00 offset. It accepts zero, six or nine fractional digits
including equivalent zero padding. It returns no filenames or other metadata.
It checks the shape needed to read time. It cannot certify paths, MIME types,
hashes, scope, completeness, origin or authorization. A successful time comparison
cannot detect an earlier conversion that changed both values consistently.

Stop on a parsing error or a mismatch. Preserve the original file. Compare
`modified_ns` to the same immutable source's `st_mtime_ns` in Python, including
the file digest and path in the comparison. Retrieve the original manifest if
a previous conversion rounded it. Never edit saved evidence to force a match.
To roll back the optional reader, remove its import and use the offline
[RC1 sample checker](../../tools/rc1_check/README.md) on a fresh copy of the release.
