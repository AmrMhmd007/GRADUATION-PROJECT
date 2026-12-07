export function describeAlert(a) {
  const room = a.door_name || `Door #${a.door_id}`;
  if (a.type === "access_requested") {
    return `${room} — access requested${a.requested_by_name ? ` by ${a.requested_by_name}` : ""}`;
  }
  if (a.type === "student_waiting") {
    return `${room} — ${a.requested_by_name || "a student"} is here for a lecture but the lecturer has not opened the door yet`;
  }
  if (a.type === "unknown_face_request") {
    return `${room} — unknown person asking to enter`;
  }
  if (a.type === "high_power_empty_room") {
    // Raised by services/energy_service.py: a high-draw device (AC or a
    // plug) is still on while that room's occupancy sensor reports it empty.
    return `${room} — high-power device left on in an empty room`;
  }
  return `${room} — ${a.type}`;
}
