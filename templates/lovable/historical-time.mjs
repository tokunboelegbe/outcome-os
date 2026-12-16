// Offline projection of one compact historical preparation 0.1.0 manifest line.
// The raw line is essential. A JavaScript Number can already have lost nanoseconds.
const fields = [
  "access", "filename", "mime_type", "modified_ns", "modified_utc", "reference",
  "schema_version", "scope", "sha256", "size", "source_id",
];
const integer = /,"modified_ns":(0|-?[1-9][0-9]{0,20}),"modified_utc":/;
const timestamp = /^((?!0000)[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{6}|[0-9]{9}))?\+00:00$/;
const billion = 1_000_000_000n;

function requireMatch(ok) {
  if (!ok) throw new Error("Invalid manifest time");
}

function parseLine(line) {
  requireMatch(typeof line === "string" && line.length <= 262144);
  // Quote the one integer token before parsing. The delimiters cannot occur
  // inside an escaped JSON string. Reject a missing, quoted or non-integer token.
  const token = integer.exec(line);
  requireMatch(token);
  const quoted = line.replace(integer, ',"modified_ns":"$1","modified_utc":');
  const row = JSON.parse(quoted);
  requireMatch(row && Object.keys(row).length === fields.length &&
    fields.every(key => Object.hasOwn(row, key) && (key === "size"
      ? Number.isSafeInteger(row[key]) && row[key] >= 0 && row[key] <= 33554432
      : typeof row[key] === "string" && row[key].length > 0 && !/[\uD800-\uDFFF]/u.test(row[key]))));
  requireMatch(row.schema_version === "0.1.0" && row.access === "read-only" &&
    ["synthetic", "private"].includes(row.scope) && row.modified_ns === token[1] &&
    /^[a-f0-9]{64}$/.test(row.sha256) && /^[a-f0-9]{64}$/.test(row.source_id));

  // Match the writer's sorted, compact ASCII JSON, including surrogate pairs.
  // This also rejects duplicate keys and noncanonical numeric representations.
  const canonical = JSON.stringify(row, fields).replace(/[\x7f-\uffff]/g,
    ch => "\\u" + ch.charCodeAt(0).toString(16).padStart(4, "0"));
  requireMatch(quoted === canonical);
  return row;
}

function utcText(ns) {
  // Divide at whole seconds. Negative remainders belong to the previous second.
  const fraction = ((ns % billion) + billion) % billion;
  const seconds = (ns - fraction) / billion;
  requireMatch(seconds >= -62135596800n && seconds <= 253402300799n);
  const stem = new Date(Number(seconds) * 1000).toISOString().slice(0, 19);
  return stem + "." + String(fraction).padStart(9, "0") + "Z";
}

/** Return time values only. A match says nothing about source identity or authority. */
export function readManifestTime(line) {
  try {
    const {modified_ns: modifiedNs, modified_utc: reportedUtc} = parseLine(line);
    const match = timestamp.exec(reportedUtc);
    requireMatch(match && new Date(match[1] + "Z").toISOString() === match[1] + ".000Z");
    const exactUtc = utcText(BigInt(modifiedNs));
    const normalized = match[1] + "." + (match[2] ?? "").padEnd(9, "0") + "Z";
    return {modifiedNs, exactUtc, reportedUtc, matches: exactUtc === normalized};
  } catch {
    // Native parser errors and filenames may contain input. Do not propagate them.
    throw new TypeError("Cannot read the original historical manifest time.");
  }
}
