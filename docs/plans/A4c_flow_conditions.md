# A4c: The air the spacecraft meets

Step plan for task A4c in `docs/tasks.md`: the last part of the A4 group (`docs/plans/A4_attitude_and_flow_overview.md`). Three components; 1 and 2 are in one patch.

**Status: done 2026-11-26 (D-91).** Component 3 was written by Claude at the user's request, for review.

## Goal

Give the gas-surface models what they need about the air itself, alongside A4b's geometry:

- the **mass density** that sets the dynamic pressure;
- the **temperature and composition** that set each species' speed ratio, their mean, and the mass fractions.

## Definitions

These are the ones `gas_surface_sentman.py` already uses.

| Quantity | Formula | Used by |
| --- | --- | --- |
| speed ratio of species j | s_j = V / √(2 k_B T / m_j) | DRIA (A8): the Sentman plate per species |
| mean molecular mass, by number | m̄ = Σ n_j m_j / Σ n_j | Sentman (A1), as a single gas |
| mean speed ratio | s̄ = V / √(2 k_B T / m̄) = 1 / √(Σ w_j / s_j²) | Sentman (A1) |
| mass fraction | w_j = n_j m_j / Σ n_k m_k | DRIA's mass weighting (D-45) |

k_B = 1.380649 × 10⁻²³ J/K, exact in the SI since 2019 (`scipy.constants.k`). Magnitudes at T = 1000 K and V = 7.8 km/s, for illustration: s ≈ 10.1 for N₂, 7.7 for O, 3.8 for He.

## Decisions (the user's answers, 2026-11-04; D-91)

1. **Mass density is held separately** from composition, with both model names. A different density and composition model raises `MixedAtmosphereModelWarning` (D-12). The drag uses the density model's mass density; the speed ratios use the composition model's.
2. **The mean molecular mass is by number** (mean mass per molecule).
3. **NaN number densities are refused,** naming the species and epoch, so a species a model left out is noticed. Zero is allowed.
4. **Anomalous oxygen:** aero accepts whatever named species it is given. The workflow (A7) decides, and should generally include it, since it counts towards MSIS's total mass density.
5. **The user writes `flow_conditions`** (component 3).
6. **The notebook** (section 14) uses a small hand-built atmosphere until A7 brings MSIS in.

## Components

| # | Builds | Who |
| --- | --- | --- |
| 1 | `AeroAtmosphere` and `MixedAtmosphereModelWarning` | Claude (done) |
| 2 | `FlowConditions` | Claude (done) |
| 3 | `flow_conditions(geometry, atmosphere)`: checks the epochs agree, then s_j, m̄, s̄ and w_j; notebook section 14 | Claude, at the user's request (done) |

**`AeroAtmosphere`** (T epochs, S species):

| Field | Holds |
| --- | --- |
| times and scale | as elsewhere |
| `temperature_kelvin` | (T,) |
| `species_names` | (S,), distinct |
| `species_masses_kg` | (S,) |
| `number_densities_per_m3` | (T, S), ≥ 0, never NaN, at least one species present per epoch |
| `mass_density_kg_per_m3` | (T,) |
| `density_model`, `composition_model` | names; the warning when they differ |

**`FlowConditions`:**

| Field | Holds |
| --- | --- |
| times and scale | as elsewhere |
| `temperature_kelvin` | (T,) |
| `species_names` | (S,) |
| `speed_ratios` | (T, S) |
| `mean_speed_ratio` | (T,) |
| `mean_molecular_mass_kg` | (T,) |
| `mass_fractions` | (T, S) |
| model names | carried over |

Its checks tie the fields together without the masses or the speed: the mass fractions sum to 1, and s̄² = 1 / Σ w_j / s_j² (because s_j² ∝ m_j and w_j ∝ n_j m_j).

## Tests (components 1 and 2)

19, in `tests/aero/test_flow_conditions.py`, on a hand-built atmosphere with round illustrative numbers (O, N₂ and He at 1000 K; no N₂ at the second epoch). A valid `FlowConditions` is computed from the definitions written out in the test itself.

- **`AeroAtmosphere`:**
  - a valid one builds without a warning;
  - different models warn, every time;
  - a NaN is named by species and epoch;
  - nine inconsistent fields, each named.
- **`FlowConditions`:**
  - the hand-computed values are accepted;
  - six inconsistencies are refused, including fractions not summing to 1, fractions on the wrong species, and a mean speed ratio 0.1 % off.

## Component 3: `flow_conditions`

`flow_conditions(geometry, atmosphere)` → `FlowConditions`:

1. **The same instants.** It refuses an atmosphere whose epochs or time scale differ from the geometry's (D-80: evaluate the atmosphere at the geometry's epochs; nothing is interpolated).
2. **Speed ratios:** `geometry.speed_m_per_s` as (T, 1) and the temperature as (T, 1) against the masses (S,), so s_j = V / √(2 k_B T / m_j) comes out (T, S) with no loop.
3. **The mean molecular mass by number,** m̄ = Σ n_j m_j / Σ n_j, and s̄ = V / √(2 k_B T / m̄).
4. **Mass fractions,** w_j = n_j m_j / Σ n_k m_k.
5. **The result,** carrying both model names. `FlowConditions`' own checks (Σ w = 1, s̄² = 1 / Σ w_j / s_j²) then confirm the arithmetic.

A species absent at an epoch (n_j = 0) has a speed ratio but a mass fraction of 0, and no weight in the mean.

**Tests (component 3):** 8.

- the values equal the definitions written out in the test (to 10⁻¹⁴);
- the magnitudes quoted in this plan at 1000 K and 7.8 km/s: O 7.66, N₂ 10.13, He 3.83;
- an absent species has no mass fraction and no weight in the mean mass;
- one species gives its own speed ratio as the mean, with fraction 1;
- twice the speed doubles s, and four times the temperature halves it;
- a slice of epochs gives the same rows (for A5's chunks, D-88);
- other epochs, and another time scale, are refused;
- mixed density and composition models are carried through.

**Notebook section 14:** a hand-built atmosphere (O, N₂, O₂, He at 950 K; round illustrative numbers, not a model's output, labelled as such) over section 12's epochs, with section 13's speeds. It ran here both ways:

| | Speed | O | N₂ | O₂ | He | Mean |
| --- | --- | --- | --- | --- | --- | --- |
| speed ratio, FM134's files | 7809 m/s | 7.86 | 10.40 | 11.11 | 3.93 | 8.17 (m̄ = 17.31 u) |
| speed ratio, fallback orbit | 7730 m/s | 7.78 | 10.29 | 11.00 | 3.89 | 8.09 |
| mass fraction (both) | | 0.813 | 0.178 | 0.008 | 0.002 | |

The A4 group is complete with this step: attitude and orbits in ITRF (A4a), the flow on each panel (A4b), and the air (A4c), each on exactly shared epochs. A5 brings them together: the Sentman coefficients at each panel's cos δ and the mean speed ratio, summed into Cd·A.
