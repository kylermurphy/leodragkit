# Tasks and priorities

The order of work for leodragkit, at a high level. Each task's plan splits it into steps of about 150 lines of non-test code or less (CLAUDE.md, "How we work"). Decisions are cited as `D-NN` and open questions as `Q-NN` (`docs/decisions.md`).

**Updating this file.** Change a task's status when its last step is approved: `todo`, `in progress` or `done (date)`. Add new tasks at the end of their track. Reorder only with the user's approval. Results go in `docs/results_log.md`, not here.

## How the order was chosen

- **aero needs nothing else.** `aero` takes atmosphere values as arrays (D-04), so it can be built and tested before the rest of the package.
- **The orbit and forecast port waits on the model package.** MSIS needs F10.7 and ap drivers, and all space-weather I/O lives in the separate model package (D-11). M1 therefore comes before any density or orbit work.
- **aero comes first.** It is small, new code with no ports, so it tests the whole cycle (plan → approval → `step-implementer` → `step-reviewer` → report) before the large port starts. contigo_edr also gets B(t) early.

The tracks are interleaved or run one after the other, never in parallel.

## Setup

| ID | Task | Depends on | Size | Status | Notes |
|---|---|---|---|---|---|
| T-00 | Repository skeleton: `pyproject.toml` (name, `ldk` entry point, dependencies), `environment.yml`, empty subpackages with module docstrings, pytest markers, `docs/`, `.claude/` files, `.claude/settings.local.json` with swift_reentry in `additionalDirectories` | none | S | done (2026-10-27) | Still to confirm in a Claude Code session: reading swift_reentry works, editing it is refused. |
| T-01 | Main config: output directory and one directory per data source, typed and validated | T-00 | S | done (2026-10-28) | D-33 to D-36. Everything else reads it. |
| T-02 | Time scales: `Epochs` (UTC, GPS, SPICE ET) in `leodragkit/time_scales.py`, via spiceypy; `spice_kernels` data directory and the leap-second kernel downloader | T-01 | S | done (2026-11-03) | D-82. Overview: `docs/plans/A4_attitude_and_flow_overview.md`; step plan: `docs/plans/T-02_time_scales.md` |

## Track A: aero (first priority)

Plan and module layout: `docs/aero_plan.md`. Validation rungs V0–V7 are defined there.

| ID | Task | Depends on | Size | Status | Notes |
|---|---|---|---|---|---|
| A1 | `aero/gas_surface.py` (the contract) and `aero/gas_surface_sentman.py`: Sentman plate, returning the reflected-speed ratio and the pressure and shear coefficients (drag derived), with structural tests | T-00 | S | done (2026-10-30) | D-28, D-38, D-39, D-50, D-52, D-55. V0. Written by the user from the template |
| A2 | Independent checks of the plate: Bird / Dey sphere by quadrature; Dey eq. 2.3 = Sentman with k = 2/3; Sentman's hyperthermal limit and its fixed difference from Cook | A1 | S | done (2026-10-30) | Q-04 (except k = 1/2, α < 1, which waits for A11). R-04. V1, V2. Reference formulas written by the user |
| A3a | `aero/geometry.py`: `PanelSet`, built from triangles (normals, areas, centroids derived) or from bare panels (macro models), with validation | A1 | S | done (2026-10-30) | D-41, D-56, D-58, D-63. Written by the user from the template. Overview of A3: `docs/plans/A3_geometry_overview.md` |
| A3p | `plots/spacecraft.py`: interactive 3-D plot of a `PanelSet` (plotly): triangles coloured by component or material, outward normals, body axes; macro-model panels as arrows | A3a | S | done (2026-10-30) | D-61, D-62, D-64, D-65. Plot level 1. Tutorial notebook started. Written by the user from the template |
| A3b1 | `aero/geometry_builder.py`: primitives in their own frame (plate, box, cylinder) as outward triangles at a chosen resolution; `Pose` and placing; triangle edges in the plot | A3a | M | done (2026-10-31) | D-42, D-56, D-58, D-67, D-68. Step plan: `docs/plans/A3b1_primitives_and_poses.md`. Placing, plate and box by the user; cylinder by Claude at the user's request |
| A3b2 | `aero/geometry_builder.py`: joining placed components into one `PanelSet` | A3b1 | S | done (2026-10-31) | D-41, D-70. Notebook section 6: a 3U CubeSat. Step plan: `docs/plans/A3b2_joining_components.md`. Written by the user |
| A3b3 | `aero/geometry_checks.py`: orientation checks and `summarise_geometry` | A3b2 | M | done (2026-10-31) | D-66, D-71. trimesh as oracle. Step plan: `docs/plans/A3b3_orientation_checks.md`. `check_edges` and `compute_signed_volume_m3` by the user |
| A3c | `aero/materials.py`, `aero/spacecraft.py` and YAML spacecraft descriptions (reader in `io/geometry_files.py`); the rotation form of a pose; the guide `docs/guides/describing_a_spacecraft.md` | A3b3 | M | done (2026-11-01) | D-58, D-59, D-66, D-72 to D-76. Step plan: `docs/plans/A3c_spacecraft_descriptions.md`. `_build_component` by the user |
| A3d1 | `io/mesh_files.py`: binary and ASCII STL and OBJ readers, to metres; `shape: mesh` in descriptions with `load_spacecraft_description`; `build_spacecraft_from_triangles` | A3c | M | done (2026-11-01) | D-58, D-60, D-66, D-77. Step plan: `docs/plans/A3d1_meshes.md`. Parsers by the user; range check and single lookup added at review |
| A3d2 | macro-model tables (CSV: component, material, normal, area, optional centroid) → a `Spacecraft` without triangles; `macro_model` descriptions; the guide's section 5b; the GRACE macro model (Bettadpur 2012) as a second example | A3d1 | S | done (2026-11-01) | D-56, D-63, D-78. Step plan: `docs/plans/A3d2_macro_models.md`. Row parsing by the user; cell helpers added at review |
| I1 | `io/sp3_files.py` and `io/records.py`: `read_sp3_file` → `SatelliteStates` (frame from the header, velocity required) | T-02 | S | done (2026-11-03) | D-79, D-83, D-84. Step plan: `docs/plans/I1_sp3_states.md` |
| I2 | `io/spire_attitude_files.py`: `read_spire_attitude_file` → `AttitudeRecords`, version-dependent flags, `keep_observed` | I1 | S | done (2026-11-03) | D-83, D-84, D-85. Step plan: `docs/plans/I2_spire_attitude.md` |
| A4a | `aero/frames.py`: `Attitude`, conversion from quaternions, the orbit frame from r and v, the attitude law, `"orbit_level_spire"` → `"ITRF"`, epoch and frame checks | I2 | M | done (2026-11-03) | D-27, D-79, D-80, D-81, D-85, D-86. Step plan: `docs/plans/A4a_attitude.md` |
| I3 | `io/merging.py`: merge `SatelliteStates` and `AttitudeRecords` from several files (most central orbit value, observed attitude first), overlap differences, read lists of files; provenance for several files | A4a | S | done (2026-11-03) | D-87. Step plan: `docs/plans/I3_merging.md`. Added before A4b so later checks can use a full day |
| I4 | `io/http_download.py`: `download_file` takes an optional logged-in `requests.Session` (authorised downloads: NASA CSDA for Spire files; Space-Track in B1) | I3 | S | for review | Step plan: `docs/plans/I4_download_session.md`. Own commit |
| I5 | `io/ucar_spire_orbits.py`: UCAR's Spire orbits (leoOrb) from daily archives, loaded by date (`load_ucar_spire_orbits` → `SatelliteStates` by satellite); `read_sp3_lines`; orbit merging on offset time grids; config key `ucar_spire` | I4 | M | for review | D-89, D-90. Step plan: `docs/plans/I5_ucar_spire_orbits.md`. Four components, one commit each |
| A4b | `PanelFlowGeometry` (cos δ, shear direction t̂); plot level 2 (the flow on the spacecraft) | I3 | S | done (2026-11-04; component 3 for review) | D-44, D-50, D-53, D-61, D-88. Step plan: `docs/plans/A4b_flow_geometry.md` |
| A4c | `aero/flow_conditions.py`: `AeroAtmosphere` → `FlowConditions` (speed ratios per species and mean, mass fractions) | A4b | S | done (2026-11-26) | D-12, D-45, D-53, D-91. Step plan: `docs/plans/A4c_flow_conditions.md` |
| A5a | `accommodation.py`: constant `SurfaceInteraction`; the model lookup; `sentman_model` behind the common signature | A4c | S | done (2026-11-26) | D-45, D-52, D-55, D-92. Step plan: `docs/plans/A5a_surface_interaction.md`; overview `docs/plans/A5_overview.md` |
| A5b | `integration.py`: panel force sum, force-coefficient vector, Cd·A; drag, lift (radial) and side (orbit normal); projected and reference area; moments when asked; V2 meshed sphere | A5a | M | todo | D-21, D-38, D-39, D-50, D-92 |
| A5c | `drag_area.py`: chunks by memory budget, `AerodynamicResult`, B(t) and averaging, metadata, timing benchmark | A5b | M | todo | D-21, D-54, D-92. V3 |
| A6 | Shadowing: centroid projection with self-exclusion; plot shadowed panels | A5c | M | todo | Plate-in-front-of-box, L-shape and convex-sphere cases. V3 |
| A7 | Connect to `AtmosphereState`, with the mixed-model warning | A5c, D1 | S | todo | D-10, D-12 |
| A8 | `gas_surface_dria.py`: per-species Sentman, mass-weighted | A7 | S | todo | D-45. V1 |
| A9 | Accommodation: constant, and the Walker/Langmuir surface-coverage model | A8 | M | todo | Material surface-atom mass |
| A10 | `gas_surface_cll.py`: CLL plate (σ_n, σ_t), with constant and Walker accommodation | A9 | M | todo | D-46. V1, V2 |
| A11 | ADBSat comparison: reference numbers from ADBSat or ADBSat-PyVersion, run with explicit speeds | A6, A10 | S | todo | V4. Also reproduces the primer's k = 1/2 plate values at α < 1 (2.4380, 3.2737), closing Q-04 |
| A12 | Validation: Dey et al. GRACE and C/NOFS values; CHAMP and GRACE with TU Delft geometry, SPARTA tables and accelerometer densities | A11 | L | todo | Q-10. V5, V6 |
| A13 | Articulated components: hinge-angle series and Sun tracking | A12 | M | todo | D-42 |

## Model package (separate repository)

| ID | Task | Depends on | Size | Status | Notes |
|---|---|---|---|---|---|
| M1 | The model package: space-weather I/O with source flags, parquet feature cache, model loaders, the Protocol methods | T-00 | L | todo | D-11, D-19. It needs its own plan and rules. Name it first (Q-02). Designed in chat alongside Track A. |

## Track B: orbit and forecast

| ID | Task | Depends on | Size | Status | Notes |
|---|---|---|---|---|---|
| D1 | `density/interface.py` and `density/msis.py`: Protocol, `AtmosphereState`, MSIS with drivers from M1 | M1 | M | todo | D-10. Equivalence test against `swift_reentry/density/msis.py`. |
| B1 | `io/http_download.py` and `io/space_track_tles.py` | T-01 | M | todo | D-13, D-30. Check Space-Track's usage policy first. |
| B2 | `orbit/`: Orekit environment, atmosphere adapter, propagation, orbit-mean altitude | D1 | L | todo | Ports `orekit_env.py`, `atmosphere.py`, `propagate.py` and `compare.py`, over several steps. |
| B3 | Start states: from a state vector, and the TLE fit | B1, B2 | L | todo | D-14. `tle_state.py` (1,379 lines) splits into several steps. |
| B4 | B estimation, `constant` mode | B3 | L | todo | D-22. `ballistic.py` (2,507 lines): port only what the workflow uses. |
| B5 | Forecast: driver futures, members, runner, summary | B4, M1 | L | todo | D-18, D-19. Requires an output folder; resumes. |

## Workflows and command line

| ID | Task | Depends on | Size | Status | Notes |
|---|---|---|---|---|---|
| W1 | Workflows and `ldk` commands, added as each building block lands; the composite `reentry_forecast` last | per workflow | S each | todo | D-16, D-17. The first is `drag_area_from_attitude`, with A4.. `drag_area_from_attitude` comes after A7 (D-92) |

## Later (parked, not forgotten)

| Task | Waits on |
|---|---|
| `scaled_aero` B-estimation mode | Q-06 (time-varying drag coefficient in Orekit) |
| aero: coefficient databases and interpolation, faster shadowing, Numba/JAX, constellations, multiple reflections, analytic components, winds | D-43; a workflow that needs them |
| SP3 reader, and start states from SP3 | a need in a workflow |
| Attitude file reader | a real file to test against (D-27) |
| JB2008 | a decision on drivers for ensemble members |
| Environment-variable Space-Track credentials | Q-07 |
| Plot level 3: the spacecraft relative to the Earth (body axes against velocity, nadir and the orbit frame along an orbit) | B2 (orbit states) and Q-13 (attitude); D-61 |
