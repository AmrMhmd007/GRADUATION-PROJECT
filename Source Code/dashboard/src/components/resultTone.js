// Badge tone for an access-event / command result. Values come from the backend:
// granted, success and sent are delivered/allowed; denied and failure are refusals;
// queued_no_broker means the command was NOT delivered (no broker), so it is a warning.
export function resultTone(result) {
  if (result === "granted" || result === "success" || result === "sent") return "ok";
  if (result === "denied" || result === "failure") return "bad";
  if (result === "queued_no_broker") return "warn";
  return "muted";
}
