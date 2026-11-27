# A5a: The surface interaction, and Sentman behind the common signature

Step plan for task A5a in `docs/tasks.md` (overview: `docs/plans/A5_overview.md`). Written by Claude at the user's request, for review.

**Status: done 2026-11-26.**

## Goal

The third input of every gas-surface model, `SurfaceInteraction`, and the first model behind the signature every model shares (D-52):

  `(PanelFlowGeometry, FlowConditions, SurfaceInteraction) → FlatPlateCoefficients`

## What was built

| Where | What |
| --- | --- |
| `aero/accommodation.py` | `SurfaceInteraction`: α and wall temperature per epoch and panel as (T, N) arrays, or (1, N) when constant so they broadcast over any chunk without copies; the reflected-speed constant k (1/2 or 2/3, D-45); a description for the metadata. `constant_surface_interaction(spacecraft, reflected_speed_constant)`: each panel's values from its material (D-59); k required, chosen by model in `drag_area` |
| `aero/gas_surface_sentman.py` | `sentman_model(geometry, conditions, interaction)`: refuses different epochs, or an interaction for other panels; r per panel from the mean speed ratio, T∞, T_w, α and k (as (T, 1) columns against (T or 1, N) panels); then the Sentman plate coefficients at each panel's cos δ. The type hints come in under `TYPE_CHECKING`, since the modules that define those types import this one |
| `aero/gas_surface.py` | `GAS_SURFACE_MODEL_NAMES = ("sentman",)` and `gas_surface_model(name)`, importing the model when asked (no import cycle), refusing an unknown name |

## Tests

12, in `tests/aero/test_accommodation.py`.

- **`constant_surface_interaction`:** each panel takes its material's α and T_w (the conftest cube: aluminium on ±x and ±z, solar cells on ±y).
- **`SurfaceInteraction`:** five inconsistencies refused (α out of range, T_w ≤ 0, mismatched shapes, k not 1/2 or 2/3, no description).
- **`sentman_model`:**
  - equals the plate functions called panel by panel, for random cos δ over two epochs with different speed ratios and two materials (to 10⁻¹⁴);
  - reproduces the primer's head-on plate values (Dey et al. 2025a, k = 2/3, s = 7, T∞ = 1000 K, T_w = 300 K): 2.1591, 2.4966 and 3.4676 for α = 1, 0.9 and 0, as A2 checked through the plate functions;
  - a mismatched interaction, and other epochs, are refused.
- **The lookup:** `gas_surface_model("sentman")` is `sentman_model`; an unknown name is refused.
