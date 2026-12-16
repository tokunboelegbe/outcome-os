import test from "node:test";
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {readManifestTime} from "../historical-time.mjs";

// Invented manifest lines, no filesystem access. Keep the integer token as text.
function line(ns, stamp = "2025-01-01T00:00:00+00:00", name = "sample.csv") {
  const raw = JSON.stringify({
    access: "read-only", filename: name, mime_type: "text/csv", modified_ns: "placeholder",
    modified_utc: stamp, reference: name, schema_version: "0.1.0", scope: "synthetic",
    sha256: "a".repeat(64), size: 42, source_id: "f".repeat(64),
  });
  return raw.replace('"modified_ns":"placeholder"', '"modified_ns":' + ns)
    .replace(/[\u007f-\uffff]/g, c => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
}

test("adjacent file times remain distinct across the year boundary", () => {
  const times = ["1735689599999999999", "1735689600000000000", "1735689600000000001"];
  const rows = times.map(ns => line(ns));
  assert.equal(new Set(rows.map(s => JSON.parse(s).modified_ns)).size, 1);
  const timesRead = rows.map(readManifestTime);
  assert.deepEqual(timesRead.map(r => r.modifiedNs), times);
  assert.deepEqual(timesRead.map(r => r.exactUtc), [
    "2024-12-31T23:59:59.999999999Z", "2025-01-01T00:00:00.000000000Z",
    "2025-01-01T00:00:00.000000001Z",
  ]);
  assert.deepEqual(timesRead.map(r => r.matches), [false, true, false]);
  assert.equal(timesRead[0].reportedUtc, "2025-01-01T00:00:00+00:00");
  assert.deepEqual(JSON.parse(JSON.stringify(timesRead)), timesRead);
});

test("pre-epoch fractions, seconds, leap days and both writer precisions", () => {
  for (const [ns, reported, expected] of [
    ["-62135596800000000000", "0001-01-01T00:00:00", "0001-01-01T00:00:00.000000000Z"],
    ["-1000000001", "1969-12-31T23:59:58.999999999", "1969-12-31T23:59:58.999999999Z"],
    ["-1000", "1969-12-31T23:59:59.999999", "1969-12-31T23:59:59.999999000Z"],
    ["-1", "1969-12-31T23:59:59.999999999", "1969-12-31T23:59:59.999999999Z"],
    ["0", "1970-01-01T00:00:00", "1970-01-01T00:00:00.000000000Z"],
    ["951782400123456789", "2000-02-29T00:00:00.123456789", "2000-02-29T00:00:00.123456789Z"],
    ["951868800123456789", "2000-03-01T00:00:00.123456789", "2000-03-01T00:00:00.123456789Z"],
    ["253402300799999999999", "9999-12-31T23:59:59.999999999", "9999-12-31T23:59:59.999999999Z"],
  ]) {
    const reportedUtc = reported + "+00:00";
    assert.deepEqual(readManifestTime(line(ns, reportedUtc)),
      {modifiedNs: ns, reportedUtc, exactUtc: expected, matches: true});
  }
});

test("escaped paths are data and stay out of the projection", () => {
  const name = 'SYNTHETIC-ONLY\n\x7f🌱é,"modified_ns":45,"modified_utc":.csv';
  const input = line("1735689600000000000", undefined, name).replace('"synthetic"', '"private"');
  const value = readManifestTime(input);
  assert.equal(value.modifiedNs, "1735689600000000000");
  assert.equal(value.matches, true);
  assert.deepEqual(Object.keys(value).sort(), ["exactUtc", "matches", "modifiedNs", "reportedUtc"]);
});

function refused(value) {
  assert.throws(() => readManifestTime(value), error => error instanceof TypeError &&
    error.message === "Cannot read the original historical manifest time." && !error.cause);
}

test("rejects malformed, duplicated and re-encoded inputs without reflecting data", () => {
  const row = line("0", undefined, "SYNTHETIC-MARKER");
  for (const v of [JSON.parse(row), 0, 0n, Symbol(), null, {}, [row], row + "\n", " " + row,
    row + row, row.slice(0, -1), "[" + row + "]", "x".repeat(262145),
    row.replace('"size":42', '"size":42.0'), row.replace('"size":42', '"size":1,"size":42'),
    row.replace('"size":42', '"size":42,"other":1'), row.replace('"size":42,', ""),
    row.replace('"modified_ns":0', '"modified_ns":1,"modified_ns":0'),
    row.replace('"modified_utc":', '"modified_utc":"x","modified_utc":'),
    row.replace('"access"', '"\\u0061ccess"'), row.replace('0.1.0', '0.2.0'),
    row.replace('"read-only"', '"writable"'), row.replace("SYNTHETIC-MARKER", "\\ud800"),
    row.replace('"synthetic"', '"unknown"'), row.replace('a'.repeat(64), 'z'.repeat(64))]) refused(v);
  for (const n of ['"0"', "null", "-0", "01", "+1", "1.5", "2e3", "0e0", "true", "-62135596800000000001",
    "253402300800000000000", "1".repeat(22)]) refused(line(n));
});

test("impossible calendar dates, rollover aliases and timezone changes are refused", () => {
  for (const t of ["2026-02-29T00:00:00+00:00", "2024-04-31T00:00:00+00:00", "2024-01-01T24:00:00+00:00",
    "2024-01-01T01:00:60+00:00", "2024-01-01T01:00:00+01:00", "0000-01-01T00:00:00+00:00",
    "2024-01-01T00:00:00.0001+00:00", "2024-01-01T00:00:00Z"]) refused(line("0", t));
});

// Compare the exact example as text. Never evaluate code extracted from Markdown.
async function checkBundledSample(file) {
  if (file.size > 8192) throw new Error("Expected the small bundled sample.");
  const decoder = new TextDecoder("utf-8", {ignoreBOM: true, fatal: true});
  const text = decoder.decode(await file.arrayBuffer());
  if (!text.endsWith("\n")) throw new Error("Expected the complete original output.");
  const lines = text.slice(0, -1).split("\n");
  if (lines.length !== 3) throw new Error("Expected three synthetic sources.");
  return lines.map(readManifestTime);
}

test("the guide reads three original rows and preserves exact timestamps", async () => {
  const guide = readFileSync(new URL("../HISTORICAL-TIME.md", import.meta.url), "utf8");
  const snippet = guide.split("```js\n")[1].split("\n```")[0];
  assert.equal(snippet, 'import { readManifestTime } from "./historical-time.mjs";\n\nexport ' +
    checkBundledSample.toString());
  const times = ["1735689599999999999", "1735689600000000000", "1735689600000000001"];
  const sample = times.map(ns => line(ns) + "\n");
  const result = await checkBundledSample(new File(sample, "synthetic.jsonl"));
  assert.deepEqual(result.map(r => r.modifiedNs), times);
  assert.deepEqual(result.map(r => r.matches), [false, true, false]);
});

test("the guide refuses a BOM, invalid UTF-8 and incomplete or oversized samples", async () => {
  const row = line("0") + "\n";
  const sample = row.repeat(3);
  const bom = new File([new Uint8Array([0xef, 0xbb, 0xbf]), sample], "synthetic.jsonl");
  assert.equal(await bom.text(), sample); // The previous example lost this distinction.
  await assert.rejects(checkBundledSample(bom), TypeError);
  const invalid = new File([new Uint8Array([0xc3]), sample], "synthetic.jsonl");
  await assert.rejects(checkBundledSample(invalid), TypeError);
  for (const text of [sample.slice(0, -1), row.repeat(2), row.repeat(4), "x".repeat(8193)]) {
    await assert.rejects(checkBundledSample(new File([text], "synthetic.jsonl")));
  }
});
