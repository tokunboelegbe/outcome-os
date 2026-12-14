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
  const [id, state] = fixture === "invoice"
    ? ["syn-shipment-001", "intake"] : ["syn-shipment-002", "blocked"];
  if (!["recorded", "replayed"].includes(data?.result) ||
      !Number.isFinite(Date.parse(data.received_at)) ||
      data.shipment?.schema_version !== "0.1.0" ||
      data.shipment?.source_channel !== channel ||
      data.shipment?.shipment_id !== id || data.shipment?.status !== state) {
    throw new Error("Unexpected receipt. Reconcile the original case.");
  }
  return data;
}
