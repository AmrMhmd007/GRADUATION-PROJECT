// Ordered registry of open dialogs so only the topmost one reacts to Escape / Tab
// (a confirm dialog opened over a profile modal must not also close the profile).
// Each hook keeps its own stack; both are ordered by mount time.
export function createDialogStack() {
  const items = [];
  return {
    push(t) { items.push(t); },
    remove(t) { const i = items.indexOf(t); if (i >= 0) items.splice(i, 1); },
    isTop(t) { return items[items.length - 1] === t; },
  };
}
