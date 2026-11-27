# Decision log

Every science and design decision that shapes leodragkit, in one place, with its reason and what was rejected. Method documents and docstrings describe *what* the code does; this log records *why*.

**Rules.** Add an entry whenever a science convention, a default that changes results, a design rule or a validation approach is decided. Entries are never edited afterwards: to reverse a decision, add a new entry that supersedes the old one and mark the old one `Superseded by D-NN`. Dates are when the decision was made. "User" means the project lead decided.

**Carried-over conventions.** The science conventions in CLAUDE.md come from `swift_reentry/docs/decisions.md`. Each one is entered here, citing its swift_reentry entry, in the step that ports the code it governs.

Open questions are at the end.

---

## Package and scope

**D-01. The package is named `leodragkit`, imported as `import leodragkit as ldk`.** User, 2026-10-27. The PyPI, import and repository names are identical, with no separator: PyPI treats `leo-dragkit` and `leodragkit` as different names. On 2026-10-27 the name was free on PyPI, conda-forge and GitHub. Rejected: `dragkit` (searches collide with UI drag-and-drop libraries), `satdrag` (an existing satellite-drag project of that name), `orbitdrag` (accurate but generic).

**D-02. Spacecraft aerodynamics (plate models) are in scope as `leodragkit.aero`.** User, 2026-10-27. With it the package covers both sides of drag: the atmosphere (density) and the spacecraft (Cd·A/m). A physical Cd·A(t) from panel geometry, attitude and the atmosphere state gives an estimate of B that does not come from a density model. contigo_edr uses it for effective density. Method: `Drag_coefficient_primer_for_contigo.md`.

## Structure and dependencies

**D-03. Subpackages are organised by capability, one level deep, with a fixed import order.** User, 2026-10-27. The subpackages are `io`, `density`, `aero`, `orbit`, `forecast` and `workflows`, plus the modules `config`, `cli` and `provenance`. Rejected: grouping by workflow, because `io` and `density` serve every workflow and would have to be duplicated or imported across workflow folders.

**D-04. `aero` imports only numpy and scipy, and nothing from leodragkit.** User, 2026-10-27. contigo and other programs can then use it without starting the JVM or loading density models. Atmosphere inputs reach it as arrays.

**D-05. All Orekit (JPype) code lives in `leodragkit.orbit`.** User, 2026-10-27. Density models and `aero` stay free of Orekit types, so they can be tested and plotted without the JVM.

**D-06. One install with no optional extras; orekit_jpype is a core dependency.** User, 2026-10-27. contigo already uses Orekit, so extras would add complexity for no gain. D-04 keeps `aero` light by an import rule instead of by packaging.

**D-07. `requests` and `pyarrow` are added to the approved dependencies.** User, 2026-10-27. `requests` keeps downloads, including the Space-Track login, easy to read. `pyarrow` is needed for parquet.

**D-08. Caches and saved tables use parquet, not HDF5.** User, 2026-10-27. In the swift_reentry environment, PyTables and h5py could not both load in one process (swift_reentry CLAUDE.md, "OH_sur rules").

**D-09. The machine-learned models from swift_reentry (`ml_r3`, `ml_lag01`) are not ported.** User, 2026-10-27. Their grid cache and below-250 km extension are dropped with them, and xgboost is not a leodragkit dependency. Density models other than MSIS come from the separate model package (D-11).

## Density models

**D-10. A density model is anything that satisfies the `DensityModel` Protocol in `leodragkit/density/interface.py`.** User, 2026-10-27. The Protocol has three parts:

- `density(times_utc, latitude_deg, longitude_deg, altitude_km)` returns density in kg/m³. Solar geometry and local solar time are computed inside it from sim time.
- `f107_features(f107_table)` builds the model's F10.7 features from a daily F10.7 series, usually by wrapping the model's own function. Its column names match the model's cached features.
- The F10.7 window the model needs (lead-in and lead-out days) is declared, so an ensemble can check that the series is long enough. Centred averages, such as MSIS's 81-day mean, need future values.

Models that provide temperature and species number densities also return an `AtmosphereState` dataclass. Model types map to builder functions in a plain dictionary. Rejected: swift_reentry's `@register` decorator, which hides control flow and imports every model's dependencies when the package is imported.

**D-11. The models developed in den_pcaxg move to a separate model package (name open, Q-02) that does its own I/O.** User, 2026-10-27. It takes the models out of research code and lets other programs use them. Its design:

- **Space-weather I/O.** It owns all space-weather I/O (F10.7, Dst, Kp/ap, the NOAA forecast), and leodragkit imports its loaders. This keeps one parser per source.
- **Feature cache.** It keeps a parquet feature cache over all times with drivers. The cache is extended on request from its last row, computing over a lead-in window for lagged and averaged features.
- **Source flags.** Every row carries a source flag per driver, for example `dst_source` (final, provisional or real-time). Rows built from non-final drivers are recomputed when newer data arrive.
- **No extrapolation.** A request past the end of the drivers raises an error that names the last available date.

Its models satisfy D-10 by structure, without importing leodragkit.

**D-12. When `aero` takes temperature and composition from a model other than the density model, it warns and records both.** User, 2026-10-27. The composition model is an explicit config key. If it differs from the density model (in practice, any density model other than MSIS), `aero` raises a `MixedAtmosphereModelWarning`, and its output names both models. No silent fallback (CLAUDE.md, fail fast).

## I/O and provenance

**D-13. `leodragkit.io` holds orbit data only: TLEs, SP3 and attitude.** User, 2026-10-27. Every source module has the same four functions: `local_path_for_<source>`, `download_<source>` (fetches only when the remote copy is newer), `read_<source>_file` (a pure parser) and `load_<source>`. The download-if-newer check lives once, in `io/http_download.py`. Files keep the provider's names so files fetched by other tools can be reused. Forecast files are kept as dated snapshots, never overwritten. Data and output roots come from a main config outside the repository. dataio is not a dependency. *Superseded in part by D-34: one directory per data source instead of one data root.*

**D-14. There is no CCMC ephemeris reader. Start states come from a state vector with a required frame name.** User, 2026-10-27. The CCMC reader served one Swift task. The function takes the epoch, position, velocity and frame name, with no default frame, because GCRF, ITRF and TEME vectors look alike. It ports `swift_reentry/state.py::state_from_cartesian` and `::check_cartesian_state`. An SP3 start state is a to-do.

**D-15. Every input file is recorded when it is loaded: path, size, modification time and SHA-256.** User, 2026-10-27. Result objects carry the records of all their inputs and write them to the run manifest when saved. Recording at load time rather than at save time means a notebook result saved later still names the inputs it actually used. Several inputs change in place, and a file's modification time alone does not prove its content. Rejected: no records; records without a hash.

**D-30. Space-Track credentials are typed at a prompt (`getpass`), asked once before a download, used to log in and then discarded.** User, 2026-10-27. Typing keeps the credentials out of files and the environment for interactive use. Other secure sources, such as environment variables for runs on GitHub, are added later by decision. Credentials never appear in the repository, configs, logs, manifests or error messages.

**D-33. The main config's default location is `~/.leodragkit/main_config.yaml`, the same for a cloned repository and a pip install.** User, 2026-10-27. Every loader also accepts an explicit path. The location is stated in the README. `create_main_config` writes a new file there and never overwrites one. Rejected: a file in the repository for clones and the home folder for pip installs, which needs leodragkit to detect how it was installed and breaks with both installs; a file inside the installed package, which may be read-only and is deleted by an upgrade. This also settles how workflows find the main config, left open in the structure step: no environment variable is needed.

**D-34. The main config gives the output directory and one directory per data source that leodragkit reads itself, so existing data can be reused wherever it lives.** User, 2026-10-27. Supersedes D-13's single data root. Paths must be absolute (`~` is allowed); relative paths are rejected. A missing directory is created on first load with a warning naming it, after every path has been checked, so an invalid config leaves no folders behind. Each source gets its key in the task that first reads it. T-01 adds `geometry`, `tles` and `orekit_data`. Rejected: one data root with fixed subfolders (cannot point at data elsewhere); requiring directories to exist.

**D-35. `orekit_data: null` loads all Orekit data from the orekit-data pip package; a path names the user's own Orekit data folder, which must already exist.** User, 2026-10-27. That folder is never created, because an empty Orekit data folder would only fail later, far from the cause.

**D-36. Space-weather directories also go in leodragkit's main config, and leodragkit passes them to the model package's loaders.** User, 2026-10-27. The user edits one file. The model package still accepts directories directly, for use without leodragkit. The keys are added in task D1, once those loaders exist.

## Workflows and outputs

**D-16. Code is organised in three layers: building blocks, workflows and a command line.** User, 2026-10-27.

- **Building blocks** are functions in `io`, `density`, `aero` and `orbit` that return in-memory results.
- **Workflows**, in `leodragkit/workflows/`, cover one task each. Each takes typed settings and returns a result object, writing files only when given an output folder. Each result type has a `save_*` and a `load_*` in the module that produces it, so a notebook gets the same object from a fresh computation or a saved run.
- **The command line**, `ldk <workflow>` in `cli.py`, takes simple flags or a config file, calls one workflow and always saves.

Composite workflows such as `reentry_forecast` chain workflows in memory. There is no `scripts/` folder. Rejected: swift_reentry's design of one script per stage, with stages linked by run folders and run ids.

**D-17. Outputs are stored as `<output_root>/<workflow_name>/<run_id>/`.** User, 2026-10-27. The run id is a UTC timestamp plus an identifier, for example `20261027T153000Z_norad28485`. Each run folder has one `manifest.json` with settings, input records (D-15), code version and seeds. A composite run keeps its stages as subfolders inside its own run folder.

**D-18. The ensemble forecast and the B Monte Carlo require an output folder and fail immediately without one.** User, 2026-10-27. They take hours, and writing each task as it finishes is what allows a resume after a crash. They are the only workflows with resume.

**D-19. F10.7 for ensembles and forward forecasts is loaded in the model package and assembled in `leodragkit/forecast/driver_futures.py`.** User, 2026-10-27. The loader returns one daily series with an `f107_source` flag. It is built from OMNI2 adjusted flux converted to observed flux, observed Penticton flux, and dated NOAA 45-day forecast snapshots. Building each member's series (NOAA baseline times historical anomaly, held beyond day 45) is science convention, so it stays in leodragkit. Each model's `f107_features` then turns the series into features.

**D-20. Time-varying B inside Orekit is deferred.** 2026-10-27. Orekit's standard drag model takes a constant Cd·A, and B(t) would need a custom JPype drag adapter with a Python callback at every step. No current workflow needs it: contigo uses Cd·A(t) directly.

**D-21. `aero` returns B(t) as a time series, with an option to average it over one orbit or a chosen window.** User, 2026-10-27. contigo uses B(t) unaveraged: its effective density already weights B by v³ within each window (`contigo_edr edr_efd.py:148-151`), so averaging B first would change its result. The averaging option serves propagation, which takes a constant B while D-20 holds.

**D-22. Ballistic-coefficient estimation offers two modes, chosen in config.** User, 2026-10-27. Supersedes, for satellites with a geometry, the carried-over convention "B is estimated per density model" as a constant.

- **Constant B** (`constant`): one B fitted per density model, as in swift_reentry. This is the only mode for satellites without a geometry.
- **Scaled aero B** (`scaled_aero`): one dimensionless factor k fitted per density model, with B(t) = k · B_aero(t). Here k = 1 means the density model agrees with the physics.

Pure physics (B_aero(t) with no fit) needs no estimation workflow; it is `aero`'s own output, as contigo uses it.

Consequence: fitting `scaled_aero` means propagating with a B that varies in time, which D-20 defers. Until D-20 is revisited, `scaled_aero` propagates with B_aero averaged per orbit (D-21). See Q-06.

## Aero

**D-23. Energy accommodation α and wall temperature T_w are explicit inputs with no code defaults, and both are written to every output.** User, 2026-10-27. α is the dominant uncertainty in Cd. A hidden default would reach results unnoticed (CLAUDE.md, fail fast). The primer's proposed default T_w = 400 K is not adopted as a code default.

**D-24. The reflected-speed constant k is a parameter, ½ (Koppenwallner, ADBSat code) or ⅔ (Cook, Moe), defaulting to ½ and written to every output.** User, 2026-10-27. The default lets results be compared with ADBSat. The two values agree at α = 1 and differ by percent-level amounts as α falls (primer, section "Choices and pitfalls"). *Superseded for DRIA by D-45.*

**D-25. The relative velocity is the velocity relative to the co-rotating atmosphere, with no winds.** User, 2026-10-27. This matches contigo_edr's Earth-fixed velocity. Winds are added later, by decision, if a workflow needs them.

**D-26. `aero` computes drag only, not lift.** User, 2026-10-27. Lift is perpendicular to the relative velocity, so it does no work in the co-rotating frame and does not enter contigo's energy dissipation rate. Orekit's drag force acts along the relative velocity only, so nothing uses lift yet. *Superseded by D-39.*

**D-27. Quaternion functions take the scalar position (first or last) and the frame pair as required arguments, with no defaults.** User, 2026-10-27. A wrong convention silently turns ram faces into wake faces. Each new attitude source gets a test that its nadir-pointing axis points down.

**D-28. The aero method follows the drag-coefficient primer.** User, 2026-10-27. The method:

- free-molecular panel method, each panel a Sentman flat plate under diffuse reflection with incomplete accommodation;
- incidence angle cos δ = n̂_outward · v̂_rel;
- most-probable-speed ratio with one mean molecular mass first, and the per-species form later as a sensitivity test;
- Cd·A and B stored, never Cd alone;
- equations written from the published papers, with ADBSat's GPL-3 code used only as a test oracle.

Full list: `.claude/rules/aero.md`.

## Working with Claude Code

**D-31. Four project subagents, run one at a time: `reference-searcher`, `step-implementer`, `step-reviewer` and `citation-checker`.** User, 2026-10-27. The project defines a coding agent itself rather than leaving it to Claude Code's planning, so every step is implemented under the same written rules.

- The implementer runs only on a plan the user has approved, receives it verbatim, stops when anything is unclear (subagents cannot ask the user questions), and never commits.
- The three others are read-only. The reviewer has Bash to run tests, so its read-only status is enforced by its instructions, not by its tool list.
- Each step cycles: plan → approval → implement → review → the main session checks and reports.

Rejected: swift_reentry's parallel implementers in separate worktrees, and its `doc-sync` agent that wrote docs. Both conflict with the slow, one-change-at-a-time pace.

**D-50. A plate's force is q·A·(C_p·(−n̂_outward) + C_τ·t̂), with t̂ the flow direction (−v̂_rel) projected onto the plate and normalised; so its drag is C_d = C_p cos δ + C_τ sin δ. A plate's coefficients are returned together in a frozen dataclass.** User, 2026-10-29. Fixes the sign convention that task A5 uses to build force vectors from panels (D-39). Named fields cannot be swapped by mistake, which a tuple of three arrays would allow.

**D-52. Every gas-surface model returns `FlatPlateCoefficients` for one-sided plates and has one signature, `(PanelFlowGeometry, FlowConditions, SurfaceInteraction) → FlatPlateCoefficients`; `drag_area.py` picks the model by name from a plain dictionary.** User, 2026-10-29. `integration.py` then builds forces from coefficients alone and never knows which model ran. DRIA (the Sentman plate per species, mass-weighted) and the Walker blend (θ·C_ads + (1 − θ)·C_clean, linear in pressure and shear) both still return the contract. The types passed between stages are listed in `docs/aero_plan.md`, section 3a.

**D-53. The aero chain runs in this order: `frames.py` → `flow_conditions.py` → `accommodation.py` → gas-surface model → `shadowing.py` → `integration.py`, all driven by `drag_area.py`.** User, 2026-10-29.

- `FlowConditions` is a stage of its own, because the speed ratio per species drives the physics.
- aero's atmosphere input is named `AeroAtmosphere`, to keep it distinct from density's `AtmosphereState`.
- Shadowing is applied after the model, so per-panel results can show what a hidden panel would have contributed.

**D-54. aero is built for speed from the start: `drag_area.py` processes epochs in chunks, and every stage is vectorised over epochs and panels with no Python loop over panels; task A5 records a timing benchmark.** User, 2026-10-29. Supersedes D-43 for chunking and vectorising. Arrays shaped (epochs, panels, 3) grow fast: 10⁴ epochs × 10⁴ panels × 3 float64 values is about 2.4 GB. Numba, JAX, faster shadowing search and coefficient databases stay parked until a measurement shows they are needed.

**D-55. Gas-surface models are flat modules with a shared prefix: `gas_surface.py` holds the contract and the model table; each model is `gas_surface_<model>.py`.** User, 2026-10-29. Keeps aero one level deep (D-03) while grouping the models in any file listing. The first module, `flat_plate.py`, is renamed `gas_surface_sentman.py`, and `FlatPlateCoefficients` moves to `gas_surface.py`, so no model imports its return type from another model. Rejected: an `aero/gas_surface/` sub-package, which would break the one-level rule.

**D-56. `PanelSet` holds triangles wherever vertices are known (meshes and primitives); macro models are vertex-free panels; primitives take a maximum edge length.** User, 2026-10-29. Force and drag need only one normal and area per flat face, so triangles add nothing there. Shadowing needs a point-in-shape test and resolution, because each face is wholly lit or wholly shadowed; one shape type keeps that test uniform. Macro models support force, and moments when centroids are given, but not shadowing, and their results say so.

**D-57. ruff formats and lints the repository: line length 110, rules E, W, F and I (pycodestyle, pyflakes, import order), Markdown excluded; `ruff format .` and `ruff check .` run before every report.** User, 2026-10-30. Added to the approved dependencies and to `environment.yml`, configured in `pyproject.toml`. The first run reformatted the existing code mechanically; no logic changed, and the tests passed before and after. Markdown is excluded so hand-aligned examples in the docs are kept.

**D-58. Geometry conventions: outward normals follow counter-clockwise corner order, and a stored STL normal that disagrees raises; component poses are a centre plus x and z axes; reading a mesh requires its length unit.** User, 2026-10-30. One rule for "outward" means a broken file shows up at once. Axis vectors avoid Euler-angle conventions, which have the same silent-failure risk as quaternions. A unit error of 1000 in length is 10⁶ in area, so the unit is never assumed.

**D-59. Materials start minimal (name, wall temperature, energy accommodation); surface-atom mass and the CLL coefficients are added by the tasks that first need them (A9, A10).** User, 2026-10-30.

**D-60. trimesh is a test-only dependency: in `environment.yml`, not in the package's dependencies, and imported with `pytest.importorskip` so the suite still runs without it.** User, 2026-10-30. It is the independent oracle for mesh areas, normals and ray hits (D-41).

**D-61. Plots live in a `leodragkit/plots/` subpackage that imports from the subpackages it draws and is imported by none of them; plot functions take an optional figure or axes, return it, and write no files.** User, 2026-10-30. Keeps `aero` free of plotting libraries (D-04). There are three levels:

1. the spacecraft (A3p);
2. the spacecraft in the flow (A4–A6);
3. the spacecraft relative to the Earth (Track B).

**D-62. Interactive 3-D plots use plotly, an optional dependency: listed in `environment.yml`, not in the package's dependencies, imported only inside the functions that need it, which raise a clear error when it is missing; static figures use matplotlib.** User, 2026-10-30. Supersedes D-06 for this one library. plotly draws meshes with WebGL and true depth ordering. In an exploration it built a 20,480-triangle sphere and its HTML in 0.1 s (0.59 MB). matplotlib's 3-D toolkit draws faces back to front, which can misdraw overlaps and slows down for large meshes. plotly is MIT-licensed, with two small dependencies (narwhals, packaging).

**D-63. Macro-model normals whose length is within 10⁻³ of 1 are normalised; anything further off raises.** User, 2026-10-30. Published tables round their normals, often to 4 decimals, so |n̂| can miss 1 by about 10⁻⁴. This is a rounding allowance, like the cos δ clamp, with a named constant (`MACRO_MODEL_NORMAL_LENGTH_TOLERANCE`), not a silent fix. Inside a `PanelSet`, normals are unit vectors to 10⁻⁹, and a set built from triangles must agree with them.

**D-64. 3-D spacecraft plots have one implementation, in plotly; there is no matplotlib fallback.** User, 2026-10-30. Two implementations of the same figure would double the code and tests. matplotlib's 3-D toolkit also draws faces back to front, which misdraws overlapping panels. When plotly is missing, the plot raises an `ImportError` with the install command (D-62). A static figure for a report comes later, by decision, when one is needed.

**D-65. Each track has a running tutorial notebook, starting with `notebooks/aero_tutorial.ipynb`; every step adds a section showing what its code produces, and notebooks are committed with outputs cleared.** User, 2026-10-30. Passing tests do not show the end product; the notebook does. ruff formats and lints notebooks with the rest of the code (D-57). Clearing outputs keeps large interactive figures out of git.

**D-66. Outward orientation is checked rigorously, per component, wherever the geometry allows it.** User, 2026-10-30.

- **Closed components** (after welding coincident corners): every edge must be shared by two triangles running along it in opposite directions, and the signed volume must be positive. Otherwise raise, unless `reverse_winding=True` is passed; that flips every triangle and is recorded in `source`.
- **Open plates** are built from their declared normal, never from user-ordered corners.
- **A heuristic** lists panels that face the spacecraft's centre from outside, as a warning, never an error.
- **STL stored normals** must agree with corner order (D-58).

The checks live in `aero/geometry_checks.py`, with a per-component `summarise_geometry` table shown in the tutorial notebook. A clockwise triangle gives an inward normal, which silently swaps a ram face for a wake face. Users will write YAML descriptions and bring their own meshes, so mistakes are expected. Rejected: silent automatic flipping, which would hide a mistake rather than report it.

**D-67. A3b is split into A3b1 (primitives, poses, placing), A3b2 (joining) and A3b3 (orientation checks). The primitives are built in their own frames and subdivided to a chosen resolution.** User, 2026-10-30.

- **Own frames:** a plate in the x–y plane with normal +z; a box with edges along x, y and z; a cylinder with its axis along z, all centred on their own origin.
- **Resolution:** `max_edge_length_m` splits each rectangle into cells no longer than that on each side, two triangles per cell. Cylinders get ⌈2πR / max_edge_length_m⌉ segments, at least 8. `None` means the coarsest mesh, a documented choice rather than a hidden default.
- **Cylinder caps** are fans from their centres and are not refined; their triangles reach the rim.

One step would have been about 350 lines, beyond the per-step limit.

**D-68. Pose axes typed by hand may be rounded: `make_pose` accepts unit length and perpendicularity within 10⁻³, then makes them exact (normalise x, remove x's component from z, normalise z); beyond that it raises. A `Pose` itself insists on exact axes, and y = z × x.** User, 2026-10-30. This is the same rounding allowance as macro-model normals (D-63). Computing y from z and x makes the axes right-handed by construction.

**D-69. The environment uses OpenBLAS, not MKL (`libblas=*=*openblas` in `environment.yml`), and leodragkit is installed with `pip install -e . --no-deps`.** User, 2026-10-31.

- **Evidence.** The Jupyter kernel on the user's Windows machine died with exit code 3228369023 (`0xC06D007F`, a function missing from a DLL loaded at run time) at the notebook's first matrix product. The same product ran from the terminal. Replacing a PyPI scipy with conda-forge's did not help; switching `libblas` from MKL to OpenBLAS did. MKL loads a separate OpenMP library at run time; OpenBLAS carries its own threading.
- **Why `--no-deps`.** It stops pip from installing its own copies of numerical packages (scipy, pyarrow) over conda's, which is how the environment became mixed.
- **Cost.** OpenBLAS is as fast as MKL for leodragkit's work, whose matrices are 3 × 3; heavy numerics run in Orekit (Java).

The README has a troubleshooting note.

**D-70. A `Component` is one named part with one material, holding triangles already placed in the body frame; `join_components` joins them into one `PanelSet` with an explicit `source`.** User, 2026-10-31.

- A part with two materials becomes two components; per-face materials can come later if a real spacecraft needs them.
- Component names must be unique, and materials are listed once in order of first appearance.
- Poses are applied before joining, so joining never deals with poses.
- A required `source`, with no default, keeps provenance explicit (D-15).

**D-71. How the orientation checks of D-66 are built and reported.** User, 2026-10-31.

- **Where they run.** `join_components` runs them on every component, raising on a strict failure (closed and inconsistent, or closed with non-positive volume).
- **The heuristic.** It applies only to one-sided open components, and flags a component when at least 90% of its area (`INWARD_AREA_FRACTION_FOR_WARNING`) faces the spacecraft's area-weighted centre. A first version flagged every such panel; in testing it flagged half of an open tube (an antenna) beside the bus, by the tube's shape. A plate typed the wrong way round has all its area facing the centre.
- **Two-sided components** (every triangle has a reversed twin) are exempt.
- **The warning.** `GeometryOrientationWarning` is issued through `warnings.warn_explicit` with no registry, so it is shown every time rather than only once per line, and it still obeys filters (`warnings.simplefilter("error", GeometryOrientationWarning)` makes it an error). A global "always" filter was tried first; pytest and other tools reset filters, so it was unreliable.
- **Welding** rounds corners to a grid of 10⁻⁹ × the component's size.
- **`summarise_geometry`** returns plain dataclasses, with no pandas in `aero` (D-04). It prints as a text table, shows as an HTML table in Jupyter with rows needing attention shaded, and gives `rows()` for a DataFrame.

**D-72. A spacecraft is described as a mapping (usually a YAML file), checked and built by `aero/spacecraft.py` into a `Spacecraft`: name, `mass_kg`, `panel_set`, and `materials` aligned with the panel set's material names.** User, 2026-10-31.

- **Required keys:** `name`, `mass_kg`, `max_edge_length_m` (may be null, for the coarsest mesh), `materials` and `components`.
- **Shapes:** each component is a `box`, `plate` or `cylinder`, with exactly the keys its shape allows, a defined material, an optional resolution override, and a pose.
- **Errors** name their place in the description (for example `components[1] (panel_plus_y)`), and report missing and unknown keys together, so a misspelt key reads as both.
- **Where parsing happens.** aero never parses files (D-04): `io/geometry_files.py` reads the YAML.
- **Mass is required**, because B = Cd·A/m needs it and it belongs with the description.

**D-73. Every component has a pose, with no implicit default; a pose is `centre_m` plus exactly one orientation form.** User, 2026-10-31. The two forms: *Its "exactly one orientation form" is superseded by D-76.*

- **axes:** `x_axis` and `z_axis`, as in D-58;
- **rotation:** `rotation_axis` and `rotation_angle_deg`, a single rotation of the unrotated part by the right-hand rule (`make_pose_from_rotation`, using scipy's `Rotation.from_rotvec`).

A single rotation about one axis avoids the ordering ambiguity of Euler angles, which D-58 rejected; the axis may have any length. Hinged deployment (rotation about a hinge line) waits for articulation (A13).

**D-74. User-facing how-to guides live in `docs/guides/`, starting with `describing_a_spacecraft.md`, and are updated whenever the format they describe changes.** User, 2026-10-31. The guide covers frames, shapes, poses (plates in each plane, tilts, the rotation form), one or two sides, resolution, materials, the file format, the checks and their messages. The step plans record how something was built; the guides tell a newcomer how to use it.

**D-75. Materials defined in a description but used by no component are left out of the `Spacecraft`, with a `SpacecraftDescriptionWarning` naming them, shown every time.** User, 2026-10-31. Unused definitions are harmless (a shared materials block can be copied between files), but an unused material may mean a misspelt `material` name. The warning uses the same never-hidden mechanism as `GeometryOrientationWarning`, now shared in `aero/repeated_warnings.py`.

**D-76. A pose may combine both forms: orient by `x_axis` and `z_axis`, then turn by `rotation_angle_deg` about `rotation_axis`, given in the part's own frame as placed by the axes.** User, 2026-10-31. Supersedes D-73's "exactly one orientation form".

- **The three combinations:** axes; turn; or axes then turn.
- **Each pair must be complete.**
- **Mathematically** the orientation is R_axes · R_turn (`turn_pose_about_own_axis`); the turn is about the part's centre.
- **Why the own frame.** It makes "tilt this panel about its own long side" one line, without working out where that side ended up. With no axes the part starts unrotated, its own frame is the body frame, and the turn-only form keeps its meaning. Rejected: a body-frame rotation axis, which would make "about its own edge" need the edge's body direction.
- **Hinges** (turning about a hinge line, which moves the centre) wait for A13.

**D-77. Meshes (A3d1): `io/mesh_files.py` reads binary and ASCII STL and OBJ files into triangles in metres; a YAML component with `shape: mesh` names a file; `load_spacecraft_description` reads it; `build_spacecraft_from_triangles` builds a spacecraft from triangles directly.** User, 2026-11-01. A3d is split into A3d1 (meshes) and A3d2 (macro-model tables).

- **Units.** `length_unit` is required (`m`, `cm`, `mm`, `in`); everything inside leodragkit is in metres, so the conversion happens once, at reading.
- **Binary or ASCII** is decided by the file's size (84 + 50 N bytes), since some binary files begin with "solid".
- **Stored STL normals** must not point against the corner order; all-zero normals count as not stored.
- **Reversed winding.** `reverse_winding` is applied when reading, before the stored-normal check, and recorded in the source. This refines D-66, which placed it at building.
- **OBJ faces** with more than three corners become fans; negative indices count back from the last vertex.
- **One mesh file is one component with one material** (D-70); OBJ groups as components wait for a file that needs them.
- **A mesh keeps its own triangles:** `max_edge_length_m` is not allowed on it.
- **Two entry points.** The direct path, `read_stl_file` then `build_spacecraft_from_triangles`, needs no YAML. `aero` still never reads files (D-04), and io never imports aero.

**D-78. Macro models (A3d2) are CSV tables with columns `component`, `material`, `normal_x/y/z`, `area_m2`, and optionally all three `centroid_*_m`. A description uses `macro_model: {file: …}` instead of `components`; `build_spacecraft_from_macro_model` is the direct path. No triangles are invented, and no orientation heuristic is applied.** User, 2026-11-01.

- **Why no triangles.** A row gives a panel's direction and size, not its shape, so triangles would need invented edges, and shadowing would depend on them. A table that gives dimensions is written as plates instead.
- **Why a macro model is still useful.** A convex spacecraft without deployables never shadows itself, so its macro-model drag equals the triangle model's for the same panel physics. Reproducing published results (V5, A12) needs the published panels. And it is fast.
- **Why no heuristic.** Published tables list two-sided panels as front and back rows, and every back row faces the body, so the facing-the-body heuristic would flag them all. The summary says "not checkable"; the plot shows the normals.
- **A description holds one form or the other,** since a `PanelSet` has triangles for all panels or none.
- **The guide's section 5b** explains when a macro model is enough, and the example is `config/geometry/cubesat_3u_macro_model.yaml`.

**D-79. The working frame is ITRF (Earth-fixed): the relative velocity is the ITRF velocity; an attitude law's inertial velocity is computed in ITRF axes as v_ITRF + ω_E × r; aero uses no library frame transforms; frame labels come from a fixed, documented list (`"ITRF"`, `"orbit_level_spire"`) and must agree between attitude and velocity.** User, 2026-11-02.

- **Why the relative velocity needs no transform.** The atmosphere co-rotates with the Earth (D-25), so the satellite's velocity relative to the air is its Earth-fixed velocity.
- **Why the labels are checked.** Mixing an inertial attitude with an ITRF velocity would turn the flow by the Earth's rotation angle, anywhere from 0° to 360°, without an error.
- **Where the label list lives.** Its definitions are in `docs/plans/A4_attitude_and_flow_overview.md`. SP3 header names IGS08, IGb08, IGS14, IGb14, IGS20, ITR08, ITR14 and ITR20 map to `"ITRF"`.
- **Later transforms.** Inertial attitude sources will need the workflow (Orekit, Track B) to give `body_from_ITRF`.

*Corrected 2026-11-03: the header names are written ITR08, ITR14 and ITR20, not ITRF2008, ITRF2014 and ITRF2020: SP3's coordinate-system field is 5 columns wide (the specification's own example is ITR97).*

**D-80. aero interpolates nothing: it is evaluated at epochs where the attitude, the velocity and the atmosphere are all given, and checks that their times match.** User, 2026-11-02. The workflow chooses the epochs and owns resampling and gap rules. Interpolating Cd or B instead of attitude would not remove the risk of a slew inside a data gap. Supersedes Q-13's proposal of `Slerp` with a gap limit.

**D-81. `Attitude` holds epochs, `body_from_reference` (a scipy `Rotation`), a frame label and a source; converting quaternions requires the scalar position, the algebra (Hamilton or JPL) and the direction, with no defaults.** User, 2026-11-02. Resolves Q-13.

- **The attitude law** builds the orbit frame from r and the inertial velocity. Which body axis points along the flight direction and which towards nadir are both required arguments.

**D-82. Times are held as `Epochs`, the same instants as UTC, GPS and SPICE ET (TDB seconds past J2000), in `leodragkit/time_scales.py`, converted with spiceypy and NAIF's leap-second kernel `naif0012.tls`.** User, 2026-11-02.

- **spiceypy is an approved dependency.** It gives exactly SPICE's ET, matching contigo_edr, and duplicates contigo's approach here rather than depending on contigo.
- **The kernel** lives in a new `spice_kernels` data directory in the main config (an interface change), downloaded by an `io` module following the four-function template.
- **aero never imports `time_scales`.** It receives times as arrays on one named scale.

**D-83. Readers return one dataclass per kind of record, from `io/records.py`: `SatelliteStates` (epochs, positions m, velocities m/s, frame label, source; velocity required) and `AttitudeRecords` (epochs, quaternions as written, the file's conventions, frame label, a quality flag per epoch, source).** User, 2026-11-02.

- **One reader module per file format.**
- **Readers return every epoch with its flag;** `keep_observed` returns the observed ones and reports what it dropped, so both can be saved.
- **Why a dataclass, not a `Protocol`.** A concrete type per kind is the contract, and a `Protocol` would add nothing while no two classes need to look alike.

**D-84. Spire specifics, from the Spire Attitude and Navigation Product Summary (2021) and the user's files.**

- **leoAtt (CHAMP format plus a flag):**
  - quaternions are qx, qy, qz, qw, taking body vectors into Spire's orbit level frame (u′ = q u q*);
  - the algebra is read as Hamilton, an assumption (Q-14);
  - the orbit frame uses the inertial velocity, an assumption (Q-15);
  - times are GPS;
  - the flag meanings depend on the file version (1.2: 0 observed, 1 repeated, 2 default; 1.1: 0 real, 1 default), and an unknown version raises.
- **SP3:** a `V` clock rate of 999999.999999 means "not estimated" and is ignored, not treated as a bad record.

User, 2026-11-02. Details and references: `docs/plans/A4_attitude_and_flow_overview.md`.

**D-85. Spire leoAtt quaternions are read as the header states, body to orbit level frame (u′ = q u q*), with Hamilton algebra; the orbit level frame uses the inertial velocity.** User, 2026-11-02. Resolves Q-14 and Q-15.

- **Q-14, by the user's decision.** No document states the multiplication rule:
  - Spire's product summary repeats the header formula only;
  - the CDAAC page for COSMIC leoAtt files (https://cdaac-www.cosmic.ucar.edu/cdaac/cgi_bin/fileFormats.cgi?type=leoAtt, read 2026-11-02) gives the order (qx, qy, qz, qw) and the axis-angle meaning (qw = cos(θ/2)), but not the rule, and its `sca` formula is the conjugate of Spire's.

  The header formula with Hamilton algebra is the natural reading and matches scipy.
- **Q-15, on evidence.** COSMIC's leoAtt documentation defines its local level frame from position and velocity in an inertial frame (Inertial True-of-Epoch). Spire's summary describes an "orbit plane" and gives its onboard state in TEME. Spire has not confirmed it.
- **The inertial velocity in ITRF axes.** It is computed as v_ITRF + ω_E × r, so no inertial frame is needed (D-79). The orbit-frame axes are directions, and building them in ITRF coordinates gives them where they are used.
- **Revisit if Spire answers differently.** Each assumption is one argument in one place: the algebra when converting quaternions, the velocity when building the orbit frame.

**D-86. In aero, times are a `datetime64[ns]` array plus a time-scale label, not `Epochs`; orbit states are aero's own `OrbitStates`; and a small `common_epochs` helper keeps the epochs two inputs share exactly.** User, 2026-11-03.

- **Times.** aero only needs to know that its inputs refer to the same instants. Lining up attitude and orbit (GPS) with the atmosphere (UTC) is the workflow's job, using `Epochs`. So aero keeps importing nothing from `io` or `time_scales`, and needs neither spiceypy nor a kernel (D-04).
- **`OrbitStates`** is built by the workflow from `io`'s `SatelliteStates`, the same pattern as `AeroAtmosphere`.
- **`common_epochs` is selection, not interpolation** (D-80).
- **JPL quaternions** are read as Hamilton and inverted, since JPL multiplication is Hamilton's in reverse order.

**D-87. Records from several files are merged in `io/merging.py`, from a list of files.** User, 2026-11-03.

- **Orbits:** where files overlap, each epoch comes from the file in which it lies furthest from either end of its span.
- **Attitude:** an observed value beats a repeated or default one.
- **Ties** go to the earlier file in the list.
- **Differences in overlaps** are reported (`overlap_differences`, and one `RecordsMergedWarning`).
- **Attitude files of different versions are not merged.**
- **SP3 files in different ITRF realisations are merged,** keeping every name as written.
- **Provenance for several files:** `SatelliteStates` and `AttitudeRecords` carry `input_records` (a tuple), `dropped_records` as (file name, line number) pairs, and `SatelliteStates.frames_as_written` (a tuple).
- **Files are passed as a list,** not discovered by provider-specific names, since Spire won't be the only source.

Details: `docs/plans/I3_merging.md`.

**D-88. The flow on each panel (A4b).** User, 2026-11-04.

1. **Inputs.** `panel_flow_geometry(panel_set, attitude, states)` takes an attitude already in ITRF, with the states' epochs.
2. **Centroids.** Per-epoch centroids are left out of `PanelFlowGeometry`: nothing in A4b uses them; moments (A5) and shadowing (A6) take them from the `PanelSet`.
3. **Ready for moving parts.** cos δ and t̂ are written so the normals may be (N, 3) or (T, N, 3), with a test of each. Moving parts (parked) can then come in as time-dependent component poses, normals(t) = R(t) · n₀, without changing A4b's maths.
4. **Chunking.** It belongs in A5's `drag_area`, where the per-panel arrays are reduced to Cd·A; chunking inside A4b would save nothing while it returns every epoch. A4b gets a test that a slice of epochs gives the same rows as the full computation.
5. **No parallel work** until A5's benchmark shows a need (an estimate, not run: seconds to tens of seconds for a day at 1 Hz with 10,000 triangles).
6. **Zero speed** raises, naming the epoch.
7. **Colours.** The plot colours panels by cos δ on a fixed diverging scale: blue (wake, −1), white (edge-on, 0: the flow perpendicular to the normal), red (ram, +1).

**D-89. Orbit merging also resolves files on different time grids: an epoch is kept only if no other file covering that instant has it more central.** User, 2026-11-25. Extends D-87's orbit rule from identical epochs to instants. For a row at time *t* in file *f*, with *d_f(t)* the distance from *t* to the nearer end of *f*'s span: the row is set aside if another file *g* covers *t* and *d_g(t) > d_f(t)*, or *d_g(t) = d_f(t)* and *g* is earlier in the list. *g* covers *t* if *t* is one of *g*'s epochs, or lies between two consecutive epochs of *g* no more than 1.5 × *g*'s median step apart, so a gap in *g* does not remove *f*'s values. Files on one time grid give exactly D-87's result; files on offset grids give contiguous blocks instead of interleaving. Why: UCAR's hourly ~2 h fits sample on different seconds (e.g. :44 and :20 past the minute), and the epoch-by-epoch rule interleaved them (merged steps of 1–36 s instead of 60 s, decimetre jumps between neighbours; FM169, 2024-05-09 to 11). With the rule, those three days merge into 63 contiguous blocks, one per fit. The `RecordsMergedWarning` also counts values set aside between another file's epochs. Details: `docs/plans/I5_ucar_spire_orbits.md`.

**D-90. UCAR's Spire orbits are a source module, `io/ucar_spire_orbits.py`, reading daily archives in the user's layout `<ucar_spire>/leoOrb/<YYYY>/leoOrb_nrt_<YYYY>_<DDD>.tar.gz`.** User, 2026-11-25.

- **Layout.** An exception to the io rule "provider's own folders" (UCAR's is `level1b/<YYYY>/<DDD>/`, one archive per folder): the user's archives already use this layout, with UCAR's own file names. The rule remains the default; exceptions are recorded as decisions.
- **Data directory:** the main config's new `ucar_spire` key (D-34), passed by the caller like every other data directory.
- **Archives are kept as downloaded** and read in memory, never unpacked; no seek index and no notebook manifests (leoOrb archives are 1–3 MB, read whole in about 0.03 s).
- **Downloads** go through `io/http_download.py::download_file`. An archive on disk is treated as complete (UCAR writes each day once, the day after). Each download and each read is checked with gzip's CRC-32 and length, since UCAR publishes no checksums. A day UCAR lacks (HTTP 404) raises `UcarArchiveMissingError`. No retry loop.
- **Satellite ids** are the three-digit numbers in UCAR's member names (`"169"`), as in Spire's own SP3 files; UCAR's SP3 headers say `L99` for every satellite.
- **`load_ucar_spire_orbits`** returns a dict of `SatelliteStates` by satellite id (one entry when a satellite is named). It reads every day the span touches, and the days either side when available. A day of the span without an archive raises; with `allow_missing_days=True`, one `UcarDaysMissingWarning` names it and the rest is returned.
- **Provenance:** one `InputRecord` per archive read; member names appear in `dropped_records`.
- **Orbits only:** UCAR's attitude ("chacc 2.0") is left out; its overlapping files disagree by more than 10° at 24–41 % of shared seconds (2024-05-10), unexplained.

Details: `docs/plans/I5_ucar_spire_orbits.md`.

**D-91. aero's atmosphere and flow conditions (A4c).** User, 2026-11-04.

1. **Mass density is held separately from composition.** `AeroAtmosphere` holds the density model's mass density and the composition model's temperature and number densities, with both model names; when they differ, building it raises `MixedAtmosphereModelWarning` (D-12). The drag uses the mass density; speed ratios and mass fractions use the composition.
2. **The mean molecular mass is by number,** m̄ = Σ n m / Σ n.
3. **NaN number densities are refused,** naming the species and epoch, so a species a model left out is noticed; zero is allowed.
4. **Anomalous oxygen:** aero takes whatever named species it is given. The workflow (A7) should generally include anomalous oxygen, which counts towards MSIS's total mass density.
5. **k_B** = 1.380649 × 10⁻²³ J/K, exact in the SI since 2019, from `scipy.constants`.

Details: `docs/plans/A4c_flow_conditions.md`.

**D-92. From panels to Cd·A (A5).** User, 2026-11-26.

1. **Three steps:** A5a (surface interaction, model signature), A5b (integration), A5c (`drag_area`).
2. **The reference area is required, with no default,** and recorded in the output. Forces and Cd·A do not depend on it; only the coefficients do. Its values:
   - a number in m²;
   - `"projected"`: the area facing the flow at each epoch, Σ A·max(cos δ, 0);
   - `"mean_projected"`: that area's mean over the epochs computed;
   - `"max_projected"`: its maximum over those epochs;
   - `"face:<component>"`: the area of a named component's largest flat face, a fixed number (for example `"face:panel_plus_y"`, one side of a solar panel).

   **Caveat, stated in the code, the output and a warning:** until shadowing exists (A6), and whenever it is off, the projected areas count panels hidden behind other panels. They are exact only for convex shapes, and overestimate for spacecraft with deployables or concave parts. A `ProjectedAreaWithoutShadowingWarning` is shown every time a projected reference area is used without shadowing.
3. **Moments** are computed only when both a moment point and a reference length are given. They serve attitude dynamics and control, not drag or effective density.
4. **Lift and side force are orbit-based:** lift perpendicular to the flow towards radial-up, side force along the orbit normal. The body-frame force-coefficient vector stays authoritative (D-39).
5. **Sentman uses the mean speed ratio and the composition model's temperature,** k = 1/2 (D-45), and each panel's α and wall temperature from its material.
6. **B(t) = Cd·A(t) / m** (m²/kg, D-21); averaging over a window in seconds or over one orbit, only when asked.
7. **`drag_area` sizes its chunks from `memory_budget_gb`**, default 1.0, a performance setting.
8. **One result for the whole spacecraft per epoch, plus a breakdown by component:** each component's force-coefficient vector and Cd·A per epoch, (T, C), cheap since components are few. Per-panel contributions (T, N) only when asked, for diagnostics.
9. **The workflow `drag_area_from_attitude` (W1) moves to after A7.**
10. **The model lookup:** `gas_surface.py` holds `GAS_SURFACE_MODEL_NAMES` and `gas_surface_model(name)`, importing a model when asked (each model imports `gas_surface.py`, so a table built at import would be circular). Refines D-55.

Details: `docs/plans/A5_overview.md`.

## Licence

**D-32. leodragkit is released under the MIT licence.** User, 2026-10-27. This is compatible with D-28: the aero code is written from the published equations, and ADBSat's GPL-3 code is used only as a test oracle, never copied or translated.

**D-38. A back-facing panel keeps its small negative drag; panel contributions are never clipped to zero.** User, 2026-10-28. Molecules striking and leaving a rear face push the plate forward. Summed over a sphere, the plate formula matches Bird's sphere drag only with this sign (R-01), and ADBSat's force sum is likewise signed. Corrects the planning version of the primer, which said back faces give non-negative drag.

**D-39. aero returns the force-coefficient vector as its authoritative result, with drag, lift and side force derived from it; moments are returned when panel positions are known, built after drag works.** User, 2026-10-29. Supersedes D-26. The plate's pressure and shear coefficients give the force vector at almost no extra cost, and a full force vector is what attitude and torque studies need. Plan: `docs/aero_plan.md`.

**D-40. Gas-surface models are built in the order Sentman, then DRIA and CLL; Newton and Cook are used only as test limits.** User, 2026-10-29. DRIA is Sentman applied per species and mass-weighted (ADBSat's `coeff_DRIA.m`), so it adds a mixture rule rather than new physics. Schaaf–Chambré, Maxwell and Storch are parked until a use appears.

**D-41. Every geometry becomes one canonical panel set; geometry code is our own numpy code, with trimesh used only as a test oracle.** User, 2026-10-29. There are three ways in:

- YAML component descriptions (plate, box and cylinder primitives with pose, material and a two-sided flag);
- macro-model tables (normal, area, material, optional position);
- STL/OBJ meshes.

Readers live in `leodragkit.io`. A set without positions supports forces only, and its results say so. trimesh (MIT, numpy-only core) would cover readers and primitives, but its ray casting needs extra compiled packages (rtree or Embree), and the shadowing rule is ours to write either way. Rejected: trimesh as a runtime dependency.

**D-42. Satellites are made of named rigid components, each placed at a pose for every epoch before normals and shadowing are computed; poses stay fixed until articulation is built after CHAMP validation.** User, 2026-10-29. Designing this in now avoids a solver that assumes one rigid shape, which would be costly to undo. Per-epoch geometry is needed anyway, because attitude changes every epoch.

**D-43. Coefficient databases, interpolation, performance work (faster shadowing search, Numba or JAX), constellations, multiple reflections, analytic components and winds are parked; aero stays vectorised over epochs and panels so they can be added.** User, 2026-10-29.

**D-44. aero takes the relative-velocity vector for each epoch and never derives a speed from altitude.** User, 2026-10-29. ADBSat's built-in environment assumes a circular orbit with no co-rotation or winds (`toolbox/calc/environment.m`, `vinf = sqrt(mu_E/(R_E + h))`). Ignoring Earth's rotation alone changes the relative speed by up to about 6% and the flow direction by up to about 3.5° (derived). ADBSat comparisons feed both codes the same explicit speed and flow direction.

**D-45. The reflected-speed constant is tied to the model: Sentman defaults to k = 1/2 (ADBSat's convention); DRIA and the Walker accommodation model use k = 2/3, as published.** User, 2026-10-29. Resolves Q-08 and supersedes D-24 for DRIA. Dey et al. (2025a, eq. 2.4) and Pilinski et al. (2010) define the incident kinetic temperature as mV²/(3k_B), and Walker's Langmuir constant for DRIA was fitted in that formulation. The constant used is written to every output.

**D-46. CLL follows Storch (2002): the one-sided flat-plate force of the Schaaf–Chambré solution, with σ_n from Walker et al. (2014, eq. 27), as Dey et al. (2025a) apply it.** User, 2026-10-29. Resolves Q-09.

- **Force vector.** Storch's eq. 3.9 gives the force per unit area as a normal component plus a component along the flow, in terms of σ_n, σ_t, the speed ratio and Γ₁, Γ₂; §3.2.2 gives the flat plate per side. This supplies the force vector (D-39). Its component along the flow reproduces Dey et al.'s eq. 2.7 (derived; to be tested in A10).
- **Fitted variant.** Walker's fitted eq. 28 parameters, which ADBSat applies at every incidence although they were fitted for a plate facing the flow and for a sphere, come later and only for the ADBSat comparison.

**D-47. TU Delft geometry and SPARTA tables are downloaded into the `geometry` data directory and never committed until their licence is confirmed.** User, 2026-10-29. Resolves Q-10 for now. The licence is checked before task A12 starts.

**D-48. Analytic components (closed-form spheres and cylinders inside a satellite) are parked; their closed forms are used as tests.** User, 2026-10-29. Resolves Q-11. Examples are Dey et al. (2025a), eqs. 2.5–2.6 and 2.8–2.9.

## Documentation

**D-37. Code marks the stages of a function with numbered step comments, and gives reasons in plain words; decision ids stay in the docs.** User, 2026-10-28. A function with more than one stage marks each stage with a numbered comment saying what it does and, when not obvious, why (as in `leodragkit/config.py::load_main_config`). Decision ids (`D-NN`) appear in `docs/` and `.claude/` only, never in code, comments, docstrings or tests; `docs/code_tour.md` links modules to their decisions. Supersedes the part of CLAUDE.md principle 10 that had code cite its decision ids. Rejected: decision ids in comments, which the user found harder to read.


**D-29. A book without a DOI may be cited by a verified ISBN together with its edition.** User, 2026-10-27. Books such as Vallado's *Fundamentals of Astrodynamics and Applications* (the source of the test-only exponential atmosphere) often have no DOI. Table and equation numbers differ between editions, so the edition is part of the citation.

**D-49. A technical report with neither a DOI nor an ISBN is cited by author, year, title, issuing organisation, every report number on its cover and its release statement, with a note of where the copy read came from.** User, 2026-10-29. Extends D-29; resolves Q-12. Example: Storch, J. A. (2002), *Aerodynamic disturbances on spacecraft in free-molecular flow*, The Aerospace Corporation, Aerospace Report No. TR-2003(3397)-1, SMC-TR-03-06, 17 October 2002, approved for public release, distribution unlimited; read from a scanned copy uploaded to the project.

**D-51. Each step's working plan lives in `docs/plans/<task id>_<topic>.md`.** User, 2026-10-29. A plan gives the goal, files, required reading, work order, tests, traps and when the step is done, so the reading list and instructions travel with the code rather than staying in a chat. First example: `docs/plans/A1_flat_plate.md`.

---

## Open questions

**Q-01. How does the convention "drag depends only on B = Cd·A/m; B is estimated per density model" apply when `aero` models B(t)?** Resolved 2026-10-27 by D-21 and D-22.

**Q-02. Name of the separate model package (D-11).** To be settled when that package is designed.

**Q-03. Citation versions.** Parham & Barba was read as arXiv:1312.3691; the published version is doi:10.2514/6.2014-1492. The Doornbos thesis is cited as the 2011 TU Delft thesis; the published version is doi:10.1007/978-3-642-25129-0. Equation and section numbers must be checked against the version cited before either enters code or docs. *Partly resolved 2026-10-28:* the arXiv version of Parham & Barba says it was presented at the AIAA conference of doi:10.2514/6.2014-1492, and its eq. 4 (Bird's sphere drag) was checked there; Doornbos is cited by the Springer version, still unread.

**Q-04. The primer's flat-plate and sphere regression values (for example Cd = 2.1591) are derived, not published.** They are unverified here. Reproduce them independently, for example against ADBSat or Bird's sphere formula, before using them as test references. *Partly addressed 2026-10-28 (R-01):* the plate formula integrated over a sphere matches Bird's formula to six decimals; the plate values are reproduced from the same equations only. Task A2 completes it. *Updated 2026-10-30:* task A2 tests the sphere values against Bird and Dey et al. (eq. 2.5) and the k = 2/3 plate values against Dey et al. (eq. 2.3); the k = 1/2 plate values at α < 1 (2.4380, 3.2737) have no independent formula here and wait for the ADBSat comparison (A11).

**Q-05. Which servers report a modification time for the download-if-newer check?** To be determined per source when each source is ported. Space-Track is a query API, so for it "newer" means TLEs with epochs after the newest one cached.

**Q-06. Can Orekit hold a piecewise-constant drag coefficient without a Python callback?** Orekit parameter drivers may support values that change over time spans, which would let `scaled_aero` use a per-orbit B(t) inside one propagation. This is unverified: check it against the installed Orekit 13 jar before the `scaled_aero` mode is built. If it works, D-20 can be revisited cheaply.

**Q-07. Environment-variable credentials for Space-Track in production runs (planned, D-30).** Investigate before implementing:

- whether Space-Track's terms allow automated access from a CI service and from shared or service accounts;
- how GitHub stores secrets and passes them to a job as environment variables, and how it masks them in logs;
- which source wins when both are possible: environment variables or the prompt;
- how a run without a terminal fails when no environment variable is set. It must raise an error at once, never wait on a prompt nobody can answer;
- the variable names.

**Q-08. Which reflected-speed constant does each model use?** D-24 made k = 1/2 the default (ADBSat's code). But DRIA as published uses T_k,i = mV²/(3k_B), i.e. k = 2/3 (Dey et al. 2025a, eq. 2.4; Pilinski et al. 2010), and Walker's Langmuir constant for DRIA was fitted in that formulation. Proposal: Sentman keeps 1/2 by default; DRIA and the Walker model use 2/3, recorded in every output. *Resolved 2026-10-29 by D-45.*

**Q-09. Which CLL formulation, and where does its pressure–shear split come from?** There are two: *Resolved 2026-10-29 by D-46.*

- **Dey et al. (2025a, eq. 2.7)**: the Schaaf–Chambré flat plate as derived by Storch (2002), valid at any incidence, with σ_n from Walker's eq. 27.
- **ADBSat's `coeff_CLL.m`**: Walker's fitted eq. 28 parameters, which were fitted for a plate facing the flow and for a sphere, applied at every incidence.

Proposal: Dey/Storch as the baseline, the fitted form later for the ADBSat comparison. Eq. 2.7 gives drag only. The force vector (D-39) needs the separate pressure and shear terms, from Storch (2002) or Schaaf & Chambré (1958), neither of which is available here yet.

**Q-10. What licence covers TU Delft's CHAMP, GRACE, GOCE and Swarm geometry and SPARTA tables?** The standalone plan states CC BY-NC-SA 4.0; this was not confirmed. If true, the files are downloaded into the `geometry` data directory and never committed. *Resolved 2026-10-29 by D-47 (licence still to be checked before A12).*

**Q-11. Should analytic components (closed-form spheres and cylinders, as Dey et al. use for booms) be supported?** Proposal: parked (D-43); their closed forms serve as tests in the meantime.
 *Resolved 2026-10-29 by D-48.*

**Q-12. How are technical reports without a DOI or ISBN cited?** Storch (2002), an Aerospace Corporation report, has neither, so D-29's rule does not cover it. Proposal: cite such reports by author, year, title, issuing organisation, every report number on the cover, and the release statement, and record where the copy read came from. For Storch: The Aerospace Corporation, Aerospace Report No. TR-2003(3397)-1, SMC-TR-03-06, 17 October 2002, approved for public release, distribution unlimited; a scanned copy (uploaded to the project) was read. *Resolved 2026-10-29 by D-49.*

**Q-13. What form does the attitude input take?** Proposal (`docs/aero_plan.md`, section 3a):

- **Canonical form.** An `Attitude` dataclass holding a scipy `Rotation` named `body_from_reference`, plus the reference-frame name and a source. `frames.attitude_from_quaternions` converts files once, taking as required keyword arguments with no defaults: the scalar position, the quaternion algebra (Hamilton or JPL) and the rotation direction. scipy's `scalar_first` argument needs scipy ≥ 1.14.
- **Frame check.** The workflow expresses the relative velocity in the attitude's reference frame; `drag_area.py` fails if the labels differ.
- **Attitude law.** A simple velocity-and-nadir attitude law in `frames.py` (numpy only), for satellites without attitude data. Orekit's attitude laws come later, in `orbit/`.
- **Data gaps.** Interpolation with `Slerp`, failing across any gap longer than a configured limit, with no default. *Resolved 2026-11-02 by D-79 to D-81: attitude as proposed, but no interpolation in aero (D-80), so no `Slerp` or gap limit.*

**Q-14. Which quaternion product convention do Spire's leoAtt files use, Hamilton or JPL?** The product summary repeats u′ = q u q* without saying. The user's sample fits both: the body points to nadir either way, and the readings differ only in the sign of a 14.6° yaw. Read as Hamilton until confirmed; the user is asking Spire. *Resolved 2026-11-02 by D-85: Hamilton, by the user's decision.*

**Q-15. Which velocity defines Spire's orbit level frame: inertial, or Earth-fixed?** The summary's wording (an "orbit plane"; Y along −(r × v)) and the inertial (TEME) state in its telAtt product suggest inertial. Taken as inertial until confirmed; the two differ by up to about 3.8° in yaw for a 500 km orbit (an estimate). *Resolved 2026-11-02 by D-85: inertial, on evidence (CDAAC's COSMIC leoAtt documentation); not confirmed by Spire.*
