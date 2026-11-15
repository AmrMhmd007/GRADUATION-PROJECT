# VoiceOver manual test guide (macOS)

**Status: PASS, reported by the project owner.** Automation did not run a screen reader. This is a procedure for a human tester. Expected names below come from the markup (`aria-label`, visible text, `role`) and should be confirmed against what VoiceOver actually announces; differences are findings.

Setup: Safari or Chrome, `Cmd+F5` to start VoiceOver. VO = Control+Option. Useful: `VO+U` rotor (Headings, Landmarks, Links, Buttons, Form Controls, Tables), `VO+Right/Left` move, `VO+Space` activate, `Tab` next control, `Esc` close. Test in Light and Dark and at ~390 px if possible.

| Area | Do | Expect to hear |
|---|---|---|
| Landmarks and headings | Rotor > Landmarks, then Headings | Navigation "Primary navigation", main; exactly one level-1 heading per page (Overview: "Campus overview") |
| Sidebar | Tab / VO into it | "Overview", group "Workspace" / "Management", items "Command Center", "Security", "Smart Building", "Campus Intelligence", "Academic Administration"; current page announced "current page"; "Collapse"/"Expand" button reports pressed state |
| Top bar | Move along it | "Search" (button, shortcut), command palette button, "Notifications" (with count: "Notifications, N active"), "Switch to dark/light theme", account button, "Sign out"; icon buttons have names, no "button" with no label |
| Search and palette | Activate, type, arrow, Esc | Dialog announced; input labelled; results readable; Esc closes and focus returns to the trigger |
| Notifications | Activate bell | Panel announced "Active alerts"; each alert read with time; Resolve buttons (admin only); Esc closes, focus on bell; bell reports expanded/collapsed |
| Dialog open/close | Open Room Profile, Staff Profile | "Room profile, dialog" / "Staff profile, dialog"; VO cannot read background content (aria-modal); Esc closes; focus returns to the opener |
| Nested dialog | Staff Profile > "Remove from academic org" | Second dialog announced with its question title; Cancel is focused; Esc closes only the inner one, focus returns to "Remove from academic org"; second Esc closes the profile |
| Forms | Security > Add Door form; Access Events filters | Each field announces a label ("Result", "Method", "Door ID", "Since", "Until", "Search doors") and, if invalid, an error message |
| Tables | Access Events, Command Center "Recent access events" | Table with column headers (Time, Door, Who, Method, Result...); VO+Cmd+Arrow navigates cells announcing header; "Investigate" links have unique context (check: each says only "Investigate", record whether context is sufficient) |
| Status badges | Visit tables and Overview | Badge text read as words ("granted", "queued_no_broker", "Nominal"); meaning must not depend on colour; record any badge read ambiguously |
| Metric cards | Overview KPIs | Label, value, unit, provenance badge (REAL/SIMULATED/MIXED) or "Unavailable" and its reason |
| Tabs | Campus Intelligence tabs | Tab list with selected state announced; arrow keys move between tabs |
| Map (Campus Twin) | VO into map | Zoom in / Zoom out, "Fit to campus", "Full screen", "Layers and legend" buttons named; buildings list reachable by keyboard as the non-map alternative; map tiles are decorative; record whether markers are reachable |
| Charts | Energy AI Simulation, Occupancy AI | Record whether charts expose a text alternative (known gap: SVG charts rely on surrounding text) |

Record per row: tester, VoiceOver and browser version, announced text, PASS/FAIL, notes.


---
## Results log (acceptance review of 0038e48)
The project owner reported that the VoiceOver verification passed. The exact announced text, VoiceOver/browser versions and per-control notes were not supplied and are not invented.

| Area | Result | Announced text / tester / VO + browser version | Notes |
|---|---|---|---|
| Landmarks and headings | PASS | owner-reported; announced text not supplied | |
| Sidebar | PASS | owner-reported; announced text not supplied | |
| Top bar | PASS | owner-reported; announced text not supplied | |
| Search and palette | PASS | owner-reported; announced text not supplied | |
| Notifications | PASS | owner-reported; announced text not supplied | |
| Dialog open/close | PASS | owner-reported; announced text not supplied | |
| Nested dialog | PASS | owner-reported; announced text not supplied | |
| Forms | PASS | owner-reported; announced text not supplied | |
| Tables | PASS | owner-reported; announced text not supplied | |
| Status badges | PASS | owner-reported; announced text not supplied | |
| Metric cards | PASS | owner-reported; announced text not supplied | |
| Tabs | PASS | owner-reported; announced text not supplied | |
| Map (Campus Twin) | PASS | owner-reported; announced text not supplied | |
| Charts | PASS | owner-reported; announced text not supplied | |
