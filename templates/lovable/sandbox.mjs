function exactKeys(value, keys) {
  return value !== null && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

// PostgreSQL emits an ISO date-time with an offset and up to six fractional digits.
// Date.parse alone accepts numbers and normalizes impossible dates like February 31.
function validTimestamp(value) {
  if (typeof value !== "string") return false;
  const pattern = /^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00))$/;
  const date = pattern.exec(value)?.[1];
  return !!date && Number.isFinite(Date.parse(value)) &&
    new Date(date).toISOString().slice(0, 10) === date;
}

function matchesShipment(value, fixture, channel) {
  const invoice = fixture === "invoice";
  const expected = {
    schema_version: "0.1.0", config_version: "0.1.0",
    shipment_id: invoice ? "syn-shipment-001" : "syn-shipment-002",
    customer_ref: "syn-customer-001", source_channel: channel,
    document_refs: invoice ? ["syn-invoice-001"] : [],
    status: invoice ? "intake" : "blocked",
    jurisdiction: "GB", port: "GBTIL", deadlines: [],
    evidence_refs: [invoice ? "syn-evidence-001" : "syn-evidence-002"],
  };
  return exactKeys(value, Object.keys(expected)) &&
    Object.entries(expected).every(([key, item]) => {
      const actual = value[key];
      if (!Array.isArray(item)) return actual === item;
      return Array.isArray(actual) && actual.length === item.length &&
        item.every((entry, index) => actual[index] === entry);
    });
}

// Supply the project's signed-in browser client. No admin key or user ID.
export async function submitSandboxCase(client, fixture = "invoice", channel = "web") {
  if (!["invoice", "missing"].includes(fixture) || !["web", "import"].includes(channel)) {
    throw new Error("Choose a built-in synthetic case and supported channel.");
  }
  let response;
  try {
    response = await client.rpc("outcome_intake_v1", {
      p_case: fixture, p_channel: channel,
    });
  } catch {
    throw new Error("Receipt unknown. Reconcile the same case before continuing.");
  }
  const { data, error } = response ?? {};
  if (error) {
    if (error.code === "23505") throw new Error("Conflict. Review the original receipt.");
    if (error.code === "42501") throw new Error("Check your sandbox access.");
    throw new Error("Receipt unknown. Reconcile the same case before continuing.");
  }
  if (!exactKeys(data, ["result", "received_at", "shipment"]) ||
      !["recorded", "replayed"].includes(data.result) ||
      !validTimestamp(data.received_at) ||
      !matchesShipment(data.shipment, fixture, channel)) {
    throw new Error("Unexpected receipt. Reconcile the original case.");
  }
  return data;
}
