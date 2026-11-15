# Phase 2B.1: Human evidence intake

*2026-11-15, branch `feature/campus-digital-twin`. Preparation only. No coordinate, boundary or footprint is recorded here, and no production data was changed. Builds on `PHASE_2B_GEOGRAPHIC_RESEARCH.md` (commit 936d14d), `research/aiu-geo-source-register.json` and `research/aiu-building-matching-proposal.json`.*

## 1. Purpose and ground rules

Phase 2B.0 found no verified boundary, location or footprint. This document lists what a person must collect so a later phase can add `VERIFIED` features without guessing. The existing validator already requires, for a `VERIFIED` feature: a closed polygon, a declared source, an ISO source date and MEDIUM or HIGH confidence.

1. Collect first, interpret later. Attach the original file; do not retype coordinates.
2. Every entry records who issued it, its date, and whether it may be used. No permission recorded means "do not use".
3. Do not bypass the AIU site's access rules. Open its pages in a normal browser as a person and save what you see.
4. Attachments go in a folder outside the repository (rights are unconfirmed, as with the 2020 plan image). Only the log, which holds no coordinates, may be committed.
5. Compute a SHA-256 for each file (`shasum -a 256 file` on a Mac).
6. A name match is never a location match. Historical 2020 labels, current names and backend records stay separate.

## 2. Evidence classes

| Class | Examples | Weight | May verify alone? |
|---|---|---|---|
| **Official university** | AIU campus map or CAD, facilities-office plan, signed list of buildings, written reply from AIU | High for names and layout; for geometry only if georeferenced | Names: yes. Geometry: only a georeferenced drawing with stated accuracy |
| **Government or cadastral** | NUCA / New Alamein City Authority plot allocation or plot drawing, decree with plot description, Egyptian Survey Authority material | High for the boundary | Boundary: yes if it is a georeferenced drawing |
| **Licensed imagery** | Esri World Imagery or another provider, used under terms the owner has accepted, with a recorded capture date | Medium to high for location and footprints | Footprints and locations: yes, with a recorded date, resolution and permission to trace |
| **Secondary** | Wikipedia, news, contractor pages, directories, Architizer | Low | Never. May support a name or prompt a question |
| **Unverified observation** | Own photos, phone GPS, a walk-through, hearsay | Lowest | Never. Useful only to point to where to ask for proper evidence |

Proposed confidence rule (for the owner to approve, not yet enforced by the validator): HIGH needs one official, cadastral or surveyed source plus an independent second source that agrees; MEDIUM needs one official, cadastral or licensed-imagery source with stated date, accuracy and permission; anything resting only on secondary sources or observations stays LOW and cannot be `VERIFIED`.

## 3. Missing evidence items

IDs are used in the intake log. "Updates" names the existing record changed once the item is accepted. "Unlocks" is what could then be marked verified. Nothing is marked verified by collecting an item; the reviewer must accept it.

### 3.1 Campus boundary

| ID | Required evidence | Preferred source | Validation | Updates | Unlocks |
|---|---|---|---|---|---|
| B1 | Official campus boundary or site plan, preferably CAD/GIS or a PDF with stated coordinate system and control points | AIU facilities or planning office; AIU campus-maps page (open manually); consultant of record | Issuer and date stated; coordinate system stated; at least two known real-world points checked against a second source; AIU written permission | `aiu-campus-maps` (access status), `aiu-campus-boundary` | `aiu-campus-boundary` as a closed polygon, MEDIUM or HIGH |
| B2 | Plot allocation or plot drawing for the campus land (area, plot number, georeference) | NUCA or the New Alamein City Authority, via AIU legal or facilities office | Official stamp or letterhead; area compared with the claimed size (150 or 50 acres) | Register: add a government source; note on the 150 vs 50 acre conflict | Boundary (cadastral), and settles the area |
| B3 | Survey of boundary corners with method (for example RTK GNSS), accuracy and date | Licensed surveyor engaged by the owner, with AIU consent for site access | Survey report with stated accuracy; control checked against B1 or B2 | Register: add survey source | Boundary at HIGH when it agrees with B1 or B2 |
| B4 | Dated imagery showing the perimeter, with provider terms permitting tracing | Licensed imagery (see 3.5) | Capture date and resolution recorded; terms captured (I2) | `aiu-campus-boundary` notes | Corroboration only; boundary at MEDIUM only if no B1-B3 exists |
| B5 | Record of any OSM campus element (ID, version, date, editor) | OpenStreetMap, checked by a person | Compare with B1-B3; OSM is crowd-sourced | `osm-aiu-element` | Corroboration only |
| B6 | Explanation of the two third-party points (uniRank vs Wikipedia mirror, about 570 m apart) | AIU, or the sites' authors | Reply from AIU on which point is where | `unirank-location`, `wikipedia-aiu` | Nothing by itself; resolves a conflict |

### 3.2 Building locations

| ID | Required evidence | Preferred source | Validation | Updates | Unlocks |
|---|---|---|---|---|---|
| L1 | Official site plan with each building labelled and georeferenced | AIU facilities office; B1 plan if it shows buildings | As B1; each label matched to the official name list (N1) | Matching proposal rows `mp-01` to `mp-23`, `hd-*` | Location status for a building, then a point or polygon |
| L2 | As-built or construction drawings with site coordinates or grid | Design consultant or contractor (REDCON, EMCO, others) with AIU permission | Drawing title block and date; ties to a surveyed point | Rows `rec-b16`, `mp-07`, accommodation rows | Location and footprint of the specific buildings covered |
| L3 | Dated licensed imagery in which the building can be seen | Licensed imagery (3.5) | Building seen in imagery on a stated date and matched to an official name through L1 or N1, not by guess | Matching rows (`satellite_match` in the 2A table) | Location, if name match is official |
| L4 | Confirmation that Building A and Building B are placeholders, or what they stand for | Owner of the backend data (project team) | Written note by the owner | Rows `rec-building-a`, `rec-building-b` | Nothing geographic; keeps them out of the map |
| L5 | AIU statement whether Service Building B16 is the "Utility Building" or the "services building" | AIU facilities office or EMCO | Written reply naming both | Rows `rec-b16`, `mp-07`; source `emco-profile-2025` | Name link; location only with L1 or L2 |
| L6 | Photographs or notes from the site (building, signs, date) | Project team member on site | Date and location stated by the observer | Unverified-observation entries | Nothing by itself; use to ask better questions |

### 3.3 Building footprints

| ID | Required evidence | Preferred source | Validation | Updates | Unlocks |
|---|---|---|---|---|---|
| F1 | Footprint polygons from CAD or GIS (as-built preferred) | AIU facilities office; consultant | Georeferenced; stated accuracy; building identified by an official name | Matching rows; a future `VERIFIED` feature | Footprint, MEDIUM or HIGH |
| F2 | Footprint traced from licensed imagery, with the tracing permission and imagery date recorded | Licensed imagery (3.5) plus L1 or N1 for the name | Second person re-traces a sample; offset checked against a surveyed point | Matching rows; `source_date` = imagery capture date | Footprint at MEDIUM; HIGH only with an independent check |
| F3 | Survey of building corners | Licensed surveyor | Survey report | Matching rows | Footprint at HIGH |
| F4 | Candidate outlines from OSM or Overture | Open datasets, downloaded by a person | Only for triage; compare with F1-F3 | `overture-buildings`, `osm-aiu-element` | Nothing by themselves |

### 3.4 Current official building names

| ID | Required evidence | Preferred source | Validation | Updates | Unlocks |
|---|---|---|---|---|---|
| N1 | Official list of campus buildings with names (English and Arabic if available) and numbers | AIU facilities office; AIU official pages read manually | Issuer and date stated; names compared with the faculty list on the official site | Matching rows: `current_official_name_found` | Current name for each listed building |
| N2 | Faculty-to-building statement (which faculty occupies which building) | AIU registrar or facilities office | Written, dated | Rows for faculty labels (`mp-02`, `mp-03`, `mp-14` and others) | Name link between a 2020 label and a current building |
| N3 | Statement of which planned facilities exist, are open or are still under construction (university hospital, dentistry hospital, conference hall, library, accommodation) | AIU administration | Written, dated; consistent with official news | `built_status` in the inventory; rows `mp-19`, `mp-21`, `hd-*` | Built status (not location) |
| N4 | Official equivalence for renamed or missing faculties (Sciences vs Advanced Basic Science, Dentistry vs Dental Medicine; Law, Tourism, Postgrad, Medical School) | AIU registrar | Written, dated | Rows `mp-01`, `mp-10`, `mp-15`, `mp-16`, `mp-17`, `mp-18` | Historical-to-current name link |
| N5 | Full read of AIU news pages found only as snippets | A person, in a browser | Page URL, date and text saved | `aiu-news-site` | Moves statements from snippet to read |

### 3.5 Satellite imagery: acquisition dates and licensing

| ID | Required evidence | Preferred source | Validation | Updates | Unlocks |
|---|---|---|---|---|---|
| I1 | Screenshot of Esri Wayback metadata over the campus: capture date, resolution, accuracy, provider, release | Esri Wayback viewer, used by a person | Screenshot shows the clicked point and metadata; repeat for each release used | Register: add imagery source with capture date | Imagery date for any tracing |
| I2 | The current Terms of Use text for World Imagery as shown on the ArcGIS item page (date captured) and a decision on tracing and storing derived vector data | Esri item page; Esri contact if unclear | Quote and date saved; owner or supervisor decides; reply from Esri if the terms are ambiguous | `osm-wiki-esri` (resolve the conflict between sources) | Permission to trace, if granted |
| I3 | Same two items for any other imagery provider the owner may choose | Provider site | As I1 and I2 | Register: new source | Alternative imagery |
| I4 | OSM licensing notes for any OSM data kept (ODbL, attribution, share-alike) | openstreetmap.org/copyright | Page saved with date | `osm-aiu-element` | Use of OSM-derived data |
| I5 | Sentinel-2 scene ID and date for dated context, if used | Copernicus Data Space browser | Scene ID, date and cloud cover saved | `sentinel-2` | Context only; not footprints |
| I6 | Decision that Google imagery is excluded from tracing | Project owner | Recorded decision | `google-maps-terms` | Closes the question |

## 4. Order of work

1. B1, N1 and B2 first: one official plan and a name list answer most questions. Ask through the AIU contact route and record who replied.
2. I1 and I2 while waiting, so imagery can corroborate.
3. L1, L2, L5, N2 to N4 once a plan or list exists.
4. F1 before F2: use official CAD in preference to tracing.
5. B3 and F3 only if nothing official is available.

## 5. Intake template

The template is `research/aiu-evidence-intake-template.json`. Copy it to `aiu-evidence-intake-log.json` and add one object to `entries` per piece of evidence. Each entry holds:

- Identity: `entry_id`, `item_ids` (for example `B1`), `targets` (the record or feature it supports), `evidence_class` (one of the five above), `item_type`, `title`, `collected_by`, `collected_on`.
- Source: issuer, URL if any, document title, document or capture date, edition, contact person or office, how it was obtained.
- Files: path (outside the repository), kind (screenshot, pdf, cad, gis, photo, email), SHA-256, description. Several files per entry are allowed.
- Content: what it shows, the coordinate system and accuracy as stated by the source (not your own estimate), limitations.
- Permission: status (`GRANTED_IN_WRITING`, `PUBLIC_TERMS_ALLOW`, `REFUSED`, `NOT_ASKED`, `UNKNOWN`), who granted it, date, scope, attribution wording, whether tracing and redistribution are allowed, and the licence or terms reference.
- Review: reviewer name, decision (`PENDING`, `ACCEPTED`, `REJECTED`, `NEEDS_MORE`), date, notes, and `records_to_update`.

Rules for filling it in: unknown stays `null`; screenshots show the page address and date where possible; an email or written permission is attached as a file; secondary and observation entries are labelled as such and never set `ACCEPTED` for geometry.

## 6. Acceptance gate for a later phase

A feature may be added only when every point holds: an accepted entry of class official, government or licensed imagery covers it; `permission.status` allows the intended use; source date is recorded; name comes from an official list, not from a 2020 label alone; and the validator passes. Until then the Campus Twin continues to show only the approximate reference point. The conversion itself is a separate step and is not started here.

## 7. What this phase did not do

No source was contacted, no file was downloaded, no coordinate or outline was entered, and no existing research file was edited.
