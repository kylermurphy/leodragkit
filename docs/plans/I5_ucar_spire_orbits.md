# I5: UCAR's Spire orbits (leoOrb) from their daily archives

**Status: for review, 2026-11-25.** Components 1–3 committed (`7616d6b`, `255d6d2`, `f1bf121`); component 4 for review. User guide: `docs/guides/reading_orbit_and_attitude_files.md`, "UCAR's Spire orbits, by date". Mode: **Claude writes it** (written in the design chat after approval, as four components, each stopped for review). Written by Claude from the user's answers of 2026-11-25.

## Goal

Read UCAR's near-real-time Spire orbit files straight from UCAR's daily `.tar.gz` archives into `SatelliteStates`, for any satellites and time span, downloading missing archives when asked. Archives are never unpacked: each is read once, in memory.

## Decisions (the user's answers, 2026-11-25)

1. **Orbits only.** UCAR's attitude (leoAtt, "chacc 2.0") is left out: a different format, and its overlapping files disagree by more than 10° at 24–41 % of shared seconds (2024-05-10), unexplained.
2. **No seek index, no notebook manifests.** leoOrb archives are 1–3 MB; reading one whole takes about 0.03 s (measured: 196 members, 4.4 MB of text). leodragkit reads the archives directly: no `indexed_gzip` (not an approved dependency) and no reading of the notebook's `ucar_days.csv` / `ucar_files.csv`. "Building the cache" is downloading archives (`allow_download=True`, or `download_ucar_spire_orbit_archive`).
3. **Merging fits on different time grids** (new decision D-89, below), in `merge_satellite_states`, for every source.
4. **The user's folder layout** (new decision D-90, below). The io rule stays: keep the provider's names and folders when sensible.
5. **Satellite id:** the three-digit number from UCAR's file name (`"169"`), matching Spire's own SP3 files (UCAR's SP3 writes `L99` for every satellite).
6. **`load_ucar_spire_orbits` always returns `dict[satellite id, SatelliteStates]`**: one entry when `satellite_id` is given, every satellite in the span when it is not.
7. **Days missing at UCAR raise by default; `allow_missing_days=True` warns and returns what exists.** Confirmed 2026-11-25.
8. **Provenance:** one `InputRecord` per daily archive read (its SHA-256 is cheap at 1–3 MB); member names appear in `dropped_records`. No change to `records.py`.
9. **Downloads** reuse `io/http_download.py::download_file`; each archive is treated as fixed once complete (UCAR writes each day once, the next day). No retry loop. Integrity is checked with gzip's CRC-32 and length (UCAR publishes no checksums).

The decisions are recorded as **D-89** (merging on offset grids) and **D-90** (the UCAR source module) in `docs/decisions.md`.

## UCAR facts this step relies on (measured 2026-11-19 to 2026-11-25)

- **Server:** `https://data.cosmic.ucar.edu/gnss-ro/spire/noaa/nrt/level1b/<YYYY>/<DDD>/leoOrb_nrt_<YYYY>_<DDD>.tar.gz`; days from 2020-12-16, with gaps (e.g. 2021-01-16 to 2021-09-07, 2023-07-19 to 2024-01-15). A day without an archive gives HTTP 404.
- **Archive:** one per day, single-member gzip, 1–3 MB; one tar member per satellite per hour, named `leoOrb_<YYYY>.<DDD>.<NNN>.<HH>_0001.0001_sp3` (NNN: the satellite's three-digit number; HH: the hour).
- **Each member:** SP3-c, velocity flag `V`, coordinate system IGS08, time system GPS, satellite id `L99`, 60 s steps with no gaps inside a file (571 files checked), a ~2 h fit (e.g. 127 epochs). Read unchanged by `read_sp3_file`'s parsing.
- **Overlaps:** consecutive fits overlap; their grids can be offset (:44 vs :20 s). Where they share epochs they agree to 0.1–0.8 m in position and < 1 mm/s in velocity (FM169, 2024-05-09 to 11).
- **Days:** fit `00` of day D starts near 23:00 on D−1, and fit `23` ends near 00:47 on D+1, so an instant's fits can lie in the neighbouring day's archive.
- **Speed:** three days of FM169 (70 fits): read 0.13 s, parse 0.45 s, merge 0.07 s (one CPU).
- **Not in tarfile's stream mode:** gzip's CRC is checked only when the stream is read to its end; tarfile stops at the tar end marker. Read the rest.

## Required reading

`CLAUDE.md`; `.claude/rules/io.md`; decisions D-13, D-15, D-34, D-83, D-84, D-87 and the drafts above; `leodragkit/io/merging.py`; `leodragkit/io/sp3_files.py`; `leodragkit/io/records.py`; `leodragkit/io/http_download.py`; `leodragkit/time_scales.py::Epochs`; `leodragkit/config.py::DataDirectories`; `tests/io/test_merging.py`, `tests/io/test_sp3_files.py`.

## Searched (search first)

This repository: `io/sp3_files.py::read_sp3_file` (parsing reused), `io/merging.py::merge_satellite_states` (merging reused, rule extended), `io/http_download.py::download_file` (downloads), `io/records.py::input_record_for`, `keep_observed` (the pattern for slicing `Epochs`). `swift_reentry`: no UCAR or tar reading. Standard library: `tarfile` (stream mode `r|gz`, members read in memory), `gzip` (CRC and length checked at the end of the stream), `datetime`. No new dependency. Facts and archive handling were worked out in the user's local notebook `spire_navigation_search_and_download.ipynb` (not in the repository; cited for provenance only).

## Components (each stops for review)

### 1. Merging on offset grids (D-89), `io/merging.py`

- `merge_satellite_states` keeps its signature. Its choice of rows changes to the rule in D-89: for every row, check the other files that cover its instant (`numpy.searchsorted` on each file's epochs) and set it aside if one of them is more central there, or equally central and earlier in the list. The kept rows are then sorted by GPS time. `merge_attitude_records` is unchanged.
- The `RecordsMergedWarning` also counts the rows set aside at instants no other file had exactly.
- **Tests:** the existing orbit tests pass unchanged (they are the equivalence tests: files on one grid give D-87's result). New: two files on offset grids give two contiguous blocks switching at the midpoint of the overlap, with no interleaving; a gap in one file keeps the other's values there; an equal-centrality tie on offset grids goes to the earlier file; the warning's counts.
- **Size:** about 50 lines.

### 2. Parsing SP3 text that is not a file on disk, `io/sp3_files.py`

- New public function (approved by the user 2026-11-25, under the io rule "no other public functions"): `read_sp3_lines(lines: list[str], file_name: str, kernel, input_records: tuple[InputRecord, ...], satellite_id: str | None = None) -> SatelliteStates`. It holds today's parsing; `file_name` names the source in messages and `dropped_records`; `input_records` is the provenance to attach.
- `read_sp3_file(path, kernel, satellite_id=None)` becomes: read the lines, make the input record, call `read_sp3_lines`. No behaviour change.
- **Tests:** the existing SP3 tests pass unchanged; new: `read_sp3_lines` on a file's lines gives the same states as `read_sp3_file`; `file_name` appears in a dropped-record warning.
- **Size:** about 20 lines net.

### 3. Config key, local path and download

- **`config.py`:** `DataDirectories.ucar_spire: Path` ("UCAR's daily Spire archives, kept as downloaded"), in `load_main_config`, `create_main_config` and `config/main_config.example.yaml` (`ucar_spire: E:/data/spire/ucar`). Tests updated.
- **`io/ucar_spire_orbits.py`** (new), first part:
  - `local_path_for_ucar_spire_orbit_archive(data_directory: Path, day: date) -> Path`: `<data_directory>/leoOrb/<YYYY>/leoOrb_nrt_<YYYY>_<DDD>.tar.gz`.
  - `download_ucar_spire_orbit_archive(day: date, data_directory: Path) -> Path`: returns the local path at once if the archive exists (fixed once complete, declared in the docstring); otherwise downloads with `download_file`, then reads the gzip stream to its end so gzip checks its CRC-32 and length. A bad archive is deleted and raises `ValueError` naming the day and how to fix it. HTTP 404 raises `UcarArchiveMissingError` (a `FileNotFoundError`), naming the day: UCAR has no archive for it.
- **Tests:** the path; an existing archive is returned with no download (the downloader replaced by one that fails if called); a fake download of a valid archive is kept; a truncated one is deleted and raises; a 404 raises `UcarArchiveMissingError`; one real day downloaded and checked (marked `network`, 1.5 MB).
- **Size:** about 70 lines.

### 4. Reading and loading, and the docs

- `read_ucar_spire_orbit_file(archive_path: Path, kernel, satellite_id: str | None = None) -> list[SatelliteStates]`: one pass through the archive in memory (`tarfile` stream mode, then the rest of the gzip stream for the CRC check). For each member: its name must match UCAR's pattern and it must be a regular file, or raise naming the archive and member; members of other satellites are skipped when `satellite_id` is given; the text is parsed by `read_sp3_lines` (the file's `L99`) and labelled with the number from the member's name. One `InputRecord` for the archive, shared by all its members. Returns one `SatelliteStates` per fit, in member order; an empty list if the satellite is not in that day.
- `data_directory` is required, as in every leodragkit load function (none reads the main config itself): callers pass `main_config.data_directories.ucar_spire`, or any other directory.
- `load_ucar_spire_orbits(data_directory: Path, start_utc: datetime, end_utc: datetime, kernel, satellite_id: str | None = None, allow_download: bool = False, allow_missing_days: bool = False) -> dict[str, SatelliteStates]`:
  1. `start_utc` and `end_utc` must be timezone-aware UTC with `start_utc < end_utc`, or raise.
  2. **Days.** The span's days are required; the day before and the day after are read too when present (fits there reach into the span) and skipped when not, as the docstring states (confirmed 2026-11-25).
  3. A required day not on disk: downloaded if `allow_download`; otherwise, or if UCAR has no archive for it, it is missing. Missing days raise `FileNotFoundError` listing them and how to fix it (`allow_download=True`; or `allow_missing_days=True` to continue). With `allow_missing_days`, one `UcarDaysMissingWarning` lists them and the rest is returned.
  4. Each archive read once; fits grouped by satellite; each satellite merged with `merge_satellite_states` (one `RecordsMergedWarning` per satellite, D-87, D-89); trimmed to `[start_utc, end_utc)` (a private helper slicing `Epochs` as `keep_observed` does).
  5. Satellites with no epoch in the span are left out. A requested `satellite_id` with none raises, naming it and the span. Nothing at all raises.
- **Docs:** D-89 and D-90 in `docs/decisions.md`; task row I5 in `docs/tasks.md`; `docs/code_tour.md`; a section in `docs/guides/reading_orbit_and_attitude_files.md`; `.claude/rules/io.md`: "uses the provider's own file names and folders, unless a decision records an exception (D-90)"; the merging line mentions D-89.
- **Tests** (archives built by the tests with UCAR-like members; no UCAR or Spire data committed, as for I1): one fit per member, labelled `"169"`; a satellite filter; an unexpected member name raises; a corrupt archive raises; one `InputRecord` per archive. Loading: a span over three days of test archives gives one `SatelliteStates` per satellite, trimmed to the span, with offset-grid fits merged into contiguous blocks; a missing required day raises naming it; `allow_missing_days` warns and returns the rest; a missing neighbouring day is skipped; an absent requested satellite raises; naive or reversed times raise.
- **Size:** about 110 lines.

## Traps

- **UCAR's SP3 says `L99` for every satellite:** take the id from the member's name, never from the header.
- **gzip's CRC is not checked by tarfile's stream mode:** read the stream to its end, in both download and read.
- **Never extract members to disk** and never use member paths as file paths; check each name against the pattern.
- **Offset grids:** without component 1, merged UCAR orbits interleave fits.
- **Neighbouring days:** without them, the first and last hour of a span lose fits; they are optional so that a span ending today (whose next day does not exist yet) still loads.
- **`SatelliteStates` needs strictly increasing epochs:** only the merged result is trimmed; never concatenate fits without merging.
- **Windows:** nothing here keeps files open; no `indexed_gzip`.

## Not in this step

UCAR attitude; the seek index; reading the notebook's manifests; retries; Spire's own CSDA archives (already files, read by `read_sp3_file`); the same offset-grid rule for attitude merging (noted as a suggestion if attitude files ever need it).

## Done when

The four components are implemented and reviewed; `ruff format .` and `ruff check .` pass; the step's tests and the fast suite pass (output pasted, network test run once and reported); the user has loaded a span of their own archives (e.g. FM169, 2024-05-10) in a notebook and checked the result.

## How it went

**Deviations from the plan:**

- **Component 1:** the planned test of an equal-centrality tie *on offset grids* was dropped. With different grids the instant where two files are equally central never falls on an epoch, so the case cannot be built from simple spans; ties use the same code as on one grid, which `test_the_order_of_the_list_only_breaks_ties` covers.
- **Component 3:** a 404 leaves an empty year folder (`download_file` creates the folder before asking the server). Harmless, so left as it is.
- **Component 4:** `load_ucar_spire_orbits` keeps each archive's `InputRecord` once. Every fit of an archive names the same archive, so the merged states otherwise listed it once per fit (70 entries for 3 archives). `read_ucar_spire_orbit_file` also checks gzip's CRC on every read, not only on download.

**A fix after review: merging time grew with the square of the number of files.** Loading 2022-07-01 to 2023-01-01 for every satellite ran for over 60 minutes. Both the row choice and `overlap_differences` compared every file with every other: about 4,000 fits per satellite over six months, so about 16 million pairs. Measured on one satellite: 7 days (155 fits) 0.67 s, 14 days (310 fits) 2.74 s, projected about 8 minutes per satellite and 3.5 hours for 26. Now only files whose spans overlap are compared (`_overlapping_file_pairs`); no other pair can share or cover an epoch, so the results cannot change. Checked on 14 days of every satellite (26 satellites, 5,269 fits): identical merged states and the same 6,222 overlap differences in the same order; merging time 43.5 s → 1.4 s. A month of every satellite now loads in 51 s (1.6 s per day, nearly all of it reading the SP3 text), peak memory 0.3 GB.

**Checked with real archives** (exploration, not committed; 2026-11-25):

- **Merging (component 1):** FM169, 2024-05-09 to 11, 70 fits. Before: interleaved fits, 610 clean 60 s steps per day. After: 4,351 epochs in 63 contiguous blocks, one per fit, none reused; every other step is a hand-over between fits, plus one real data gap.
- **Parsing in memory (component 2):** all 196 members of 2024-05-10 identical read in memory and read from files.
- **Downloads (component 3):** a real day downloaded and checked (network test); 2021-05-01, inside UCAR's gap, raised `UcarArchiveMissingError`.
- **Loading (component 4):** FM169, 2024-05-10: 1,440 epochs, 00:00:26 to 23:59:26 UTC, in 0.52 s. Every satellite that day: 11 satellites in 3.2 s. 22:00–02:00 across midnight into an empty folder: the four archives needed were downloaded, 240 epochs. 2021-05-01: raises by default; with `allow_missing_days`, warns, then reports no orbit at all.
- **Member names:** every member of archives from 2020, 2021, 2023, 2024 and 2026 matched UCAR's name pattern, was a regular file, matched its archive's day, and had `L99` in its header.

**Review fix (2026-11-26):** an archive member with a non-ASCII byte raised a bare `UnicodeDecodeError`, naming neither the archive nor the member. Members are now decoded with replacement, as `io/text_files.py` does: the parser rejects that one record, and the `Sp3RecordsDroppedWarning` names the member. Test: `test_a_non_ascii_byte_drops_its_record_and_names_the_member`, which fails without the fix.

**Review fix (2026-11-26): members must belong to their archive's day.** A member named for another day (a `2019.001` member inside a 2024 archive) was read without complaint. `read_ucar_spire_orbit_file` now takes the archive's day from its UCAR name (`leoOrb_nrt_<YYYY>_<DDD>.tar.gz`, `ARCHIVE_NAME_PATTERN`) and raises, naming both days, for a member named for another day. An archive not named that way now raises too, since its name is what gives the day; `load_ucar_spire_orbits` always uses UCAR's names, so loading is unchanged. Tests: a member for day 130 inside day 131's archive, and a renamed archive; both fail without the fix. Two existing tests that wrote archives under other names (`odd.tar.gz`, `corrupt.tar.gz`) now use UCAR's name.
