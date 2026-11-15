import { ConfirmationDialog } from "../../ui";

// Confirmation for destructive actions in Academic Administration. Same props
// as before; now rendered with the shared ConfirmationDialog (portal, focus
// trap, Escape, focus return). While `busy`, cancelling is ignored, exactly as
// the previous implementation ignored Escape while busy.
export default function ConfirmDialog({ title, message, confirmLabel = "Delete", busy, onConfirm, onCancel }) {
  return (
    <ConfirmationDialog
      open
      title={title}
      message={message}
      confirmLabel={busy ? "Deleting…" : confirmLabel}
      busy={busy}
      onConfirm={onConfirm}
      onCancel={busy ? () => {} : onCancel}
    />
  );
}
