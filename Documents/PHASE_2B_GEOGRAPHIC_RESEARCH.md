# Phase 2B.0: Geographic evidence and campus mapping research

*2026-11-15, branch `feature/campus-digital-twin`. Research only. No production data, GeoJSON or code was changed. Companion files: `research/aiu-geo-source-register.json`, `research/aiu-building-matching-proposal.json` (and `.csv`).*

## Summary

No defensible campus boundary and no verified building location or footprint exists in anything retrieved. The only coordinates are two third-party points about 570 m apart. The official AIU pages that might hold a campus map could not be read by automation and need a person. A legitimate path to real geometry exists (official CAD or GIS from AIU or the New Alamein City Authority, a surveyed boundary, or tracing from imagery whose terms allow it), but it needs evidence the project does not hold yet.

## 1. Existing project data

| Item | State | Class |
|---|---|---|
| Reference point 30.8116875 N, 28.9298125 E (`aiu-campus-reference`) | `APPROXIMATE`, LOW. Centre of a uniRank map embed | approximate |
| Campus boundary (`aiu-campus-boundary`) | `UNMAPPED`, geometry null | unknown |
| Service Building B16 | `UNMAPPED`; name from an EMCO brochure | unknown (name only) |
| Verified polygons | none | none exist |
| 23 master-plan labels, 5 page headings | text and image-space pins only; all `UNCONFIRMED` built status | historical |
| Matching table (`aiu-facility-matching.json`) | 23 rows, all `UNVERIFIED`, no backend link | historical |
| Building A / Building B | demo seed placeholders | unverified, no source |
| Campus Twin map | OSM street tiles for context only; draws a polygon only if `VERIFIED` | n/a |

Nothing in the repository is `VERIFIED`. The 2020 plan has no scale bar or north arrow and its pins are percentages of an image.

## 2. Official AIU sources

| URL | Result |
|---|---|
| `aiu.edu.eg/campus-maps/` | **Blocked.** The fetch tool refused it (robots.txt unreachable or disallowed). Not bypassed. Needs manual review in a browser. |
| `aiu.edu.eg/contact-us/` | **Blocked**, same. |
| `aiu.edu.eg/robots.txt` | Blocked, same. |
| 2020 Faculties PDF | Read earlier from the owner's copy. Names and layout only; no geography. |
| AIU news pages | Only search snippets were available. They say the campus was still being completed in 2026 (construction progress, a services building, student accommodation under construction). |

Search found no official campus map, no architect named by AIU, and no report of a conference hall, library or hospital opening. Absence from search results is not evidence that they do not exist.

Other documented references: REDCON's project page (client NUCA, built-up area 263,020 m², contract for 4 educational and 2 housing buildings); an Architizer master-plan entry with no named designer; an Invest-Gate 2023 article on a design by Criteria Design Group for an "Egyptian University in Al-Alamein" on **50 acres**, not named as AIU. Wikipedia says AIU is on **about 150 acres**. These two sizes conflict, and neither is a survey. For scale only: 150 acres is about 607,000 m², 50 acres about 202,000 m².

## 3. Imagery and data sources

Resolution and capture dates at AIU were **not** established for any source; each needs a check by a person at the campus location.

| Source | Resolution | Capture date | AIU coverage | Licence / use | Footprint extraction | Attribution | Integration |
|---|---|---|---|---|---|---|---|
| OpenStreetMap | vector data, not imagery | per-object edit history | Unconfirmed: no AIU element found by search; API fetch blocked | ODbL data; tile servers have a usage policy (dev only) | Reading existing OSM data is permitted with share-alike; none known for AIU | "© OpenStreetMap contributors" | Already used as dev tiles. Data via Overpass or an export, run by a person |
| Esri World Imagery | 15 m globally, 2.5 m SPOT, sub-metre in many places; Egypt unknown | Click in Wayback shows capture date, resolution and accuracy | Imagery exists; quality at AIU unknown | Sources conflict. Tracing to make vector data is granted for OSM editing; other use is under Esri's Terms; free app use needs a developer account, no revenue, under 1M tiles/month; "export for offline" uses a separate layer | Allowed for OSM editing per Esri; for a private dataset the item terms must be read | Esri and data providers | Account and key (not created) |
| Sentinel-2 | 10 m (4 bands) | exact per scene, five-day class revisit | full | Free and open | Not usable: a 10 m pixel is about a building width | "Copernicus Sentinel data [year]/ESA" | Copernicus Data Space or STAC; no account needed for browsing, one for download |
| Overture / Open Buildings / Microsoft footprints | ML-derived outlines | per release | Unchecked | ODbL or CC BY | Candidates only, never verification | Per dataset | Download by bounding box; check in a person-run step |
| Google Maps imagery | high | per tile | yes | Terms restrict copying, derivative works, caching | Do not trace | n/a | Not suitable |
| Mapbox, Planet, Maxar and others | Not researched in this phase | | | | | | |

Not legal advice. Nothing was configured and no account was created.

## 4. Campus boundary

Not identifiable from what was retrieved.

- Official campus map: not retrieved.
- Official architectural drawings: only the 2020 plan, which has no scale, north or georeference. It must not be assumed accurate.
- Public datasets: no AIU boundary confirmed in OSM, Overture or other sources (several could not be queried).
- Imagery: no dated, licensed imagery was inspected.
- Points: Wikipedia mirror 30.81639, 28.93222 versus uniRank 30.8116875, 28.9298125 differ by about 570 m (523 m north-south, 230 m east-west). Both are unexplained single points. Neither is a boundary, and the reference point must not become one.

Plausible routes: AIU facilities or planning office CAD; NUCA / New Alamein City Authority plot plan; an on-site GNSS survey of boundary corners; or a boundary traced from imagery after its terms and date are recorded.

## 5. Building reconciliation (proposal only)

Historical names stay separate from current records. A "candidate" shows name similarity from an unreviewed source and is not a match. Full columns (evidence type, source date, missing evidence) are in the JSON and CSV files.

| Ref | Historical label (2020) | Current-name candidate | Source | Location | Footprint | Confidence |
|---|---|---|---|---|---|---|
| mp-01 | FACULTY OF INTERNATIONAL LAW STUDIES | none found in the faculty list read | none | UNKNOWN | NONE | NONE |
| mp-02 | FACULTY OF BUSINESS ADMINISTRATION | Faculty of Business (candidate) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-03 | FACULTY OF COMPUTER SCIENCE | Faculty of Computer Science and Engineering (candidate) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-04 | FACULTY OF ENGINEERING  1- | Faculty of Engineering (one faculty vs two labels) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-05 | FACULTY OF ART & DESIGN | Faculty of Arts and Design (candidate) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-06 | FACULTY OF ENGINEERING 2- | Faculty of Engineering (one faculty vs two labels) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-07 | UTILITY  BUILDING | 'services building' mentioned in AIU news snippet (not assumed equal) | aiu-news-site | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-08 | STAFF AND POSTGRAD ACCOMODATION (FEMALE) | student/staff accommodation buildings (generic) | aiu-news-site, wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-09 | STUDENTS ACCOMODATION (FEMALE) | student accommodation buildings (generic) | aiu-news-site, wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-10 | FACULTY OF TOURISM AND HOSPITABILITY | none found in the faculty list read | none | UNKNOWN | NONE | NONE |
| mp-11 | OUTDOOR THEATER | Outdoor theatre (same facility name) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-12 | UNIVERSITY MANAGEMENT | University administration building (generic) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-13 | CENTRAL LIBRARY & STUDENTS FACILITIES | Central library (generic) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-14 | FACULTY OF PHARMACY | Faculty of Pharmacy (candidate) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-15 | FACULTY OF SCIENCES | Faculty of Advanced Basic Science (name differs) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-16 | FACULTY OF POSTGRAD | none found | none | UNKNOWN | NONE | NONE |
| mp-17 | FACULTY OF DENTISTRY | Faculty of Dental Medicine (name differs) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-18 | MEDICAL SCHOOL | none found in the faculty list read | none | UNKNOWN | NONE | NONE |
| mp-19 | DENTISTRY HOSPITAL | Dentistry hospital (generic) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-20 | INDOOR SPORTS HALL | Indoor sports hall (generic) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-21 | UNIVERSITY HOSPITAL | University hospital (generic) | wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-22 | STAFF AND POSTGRAD ACCOMODATION (MALE) | staff/postgraduate accommodation (generic) | aiu-news-site | UNKNOWN | NONE | LOW (name correspondence only) |
| mp-23 | STUDENTS ACCOMODATION (MALE) | student accommodation buildings (generic) | aiu-news-site, wikipedia-aiu | UNKNOWN | NONE | LOW (name correspondence only) |
| hd-administration | ADMINISTRATION BUILDING (page heading) | none | aiu-faculties-pdf-2020 | UNKNOWN | NONE | NONE |
| hd-conference | CONFERENCE HALL (page heading) | none | aiu-faculties-pdf-2020 | UNKNOWN | NONE | NONE |
| hd-library | LIBRARY (page heading) | none | aiu-faculties-pdf-2020 | UNKNOWN | NONE | NONE |
| hd-university | UNIVERSITY HOSPITAL (page heading) | none | aiu-faculties-pdf-2020 | UNKNOWN | NONE | NONE |
| hd-student | STUDENT ENTERTAINMENT (page heading) | none | aiu-faculties-pdf-2020, wikipedia-aiu | UNKNOWN | NONE | NONE |
| rec-building-a | (not a historical label) | unknown placeholder | none | UNKNOWN | NONE | NONE |
| rec-building-b | (not a historical label) | unknown placeholder | none | UNKNOWN | NONE | NONE |
| rec-b16 | (not a historical label) | Alamein University - Service Building B16 (as written by EMCO) | emco-profile-2025 | UNKNOWN | NONE | LOW (existence of a named building) |

Notes:

- Wikipedia lists the current faculties as Business, Arts and Design, Engineering, Computer Science and Engineering, Pharmacy, Advanced Basic Science, Dental Medicine and Physical Therapy, but says there are 13 fields, so absence from the list is not proof. Law, Tourism and Hospitality, Postgrad and Medical School have no current counterpart found.
- Engineering appears as two plan labels (1 and 2) but one faculty. Sciences and Dentistry have different current names. Counts such as "4 accommodation towers" matching four plan labels are not evidence.
- Building A and B have no source. **Service Building B16** is only named by EMCO and is not equated to `UTILITY BUILDING` or to the "services building" in AIU news; those are possibilities to test.
- The existence of a plan label never shows a facility was built.

## 6. Findings

1. **Reliable geographic information found:** none that is surveyed. Reliable only as non-geographic facts: faculty names and campus facilities (secondary), a contractor scope, and the approximate size range.
2. **Suitable imagery:** none is configured. Esri World Imagery (with the Wayback date check) is the most plausible for viewing and, under its stated OSM terms, tracing, pending a read of the item terms. Sentinel-2 is useful only for dated context. OSM is the lawful base map. Google imagery is not suitable for tracing.
3. **Defensible boundary:** no.
4. **Buildings that can be located:** none. Existence of some named buildings is supported by secondary sources; none has a position.
5. **Uncertain:** campus area (150 vs 50 acres), which point is closer to the campus, whether any OSM campus polygon exists, which plan labels were built, current names for Law, Tourism, Postgrad and Medical School, and the identity of B16.
6. **Evidence needed next, in order:**
   1. A person opens the AIU campus-maps and contact pages and saves what they show with the date.
   2. Request CAD or GIS and a plot plan from AIU facilities or NUCA, with permission to use them.
   3. A person checks OSM for AIU elements (record IDs and versions) and Esri Wayback for capture date and resolution over the campus.
   4. Read the Esri item terms, or choose another provider whose terms allow derived vector data.
   5. Optionally survey boundary corners on site with GNSS and record method and accuracy.
   6. Only then add `VERIFIED` features with source, date and MEDIUM or HIGH confidence, as the validator already requires.

## 7. Limits of this research

Official pages were not read. Web search summaries were used for several licence points and are marked as such. Wikipedia and Invest-Gate are low-reliability sources. No imagery was viewed.
