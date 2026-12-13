// Optional short beep for new admin notifications (off by default; the choice is remembered in this browser).
const KEY = "aiu_notify_sound";

export function soundEnabled() {
  try { return localStorage.getItem(KEY) === "1"; } catch { return false; }
}

export function setSoundEnabled(on) {
  try { localStorage.setItem(KEY, on ? "1" : "0"); } catch { /* storage unavailable: keep default */ }
}

export function beep(tone = "info") {
  if (!soundEnabled()) return;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.type = "sine";
    o.frequency.value = tone === "bad" ? 440 : tone === "warn" ? 620 : 880;
    g.gain.setValueAtTime(0.0001, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.15, ctx.currentTime + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + (tone === "bad" ? 0.5 : 0.22));
    o.connect(g); g.connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + (tone === "bad" ? 0.55 : 0.25));
    o.onended = () => ctx.close();
  } catch { /* browsers may block audio before the first click: ignore */ }
}
