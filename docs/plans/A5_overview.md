# A5: From panels to Cd·A(t), overview

The A5 group joins A4's inputs into the drag result. Agreed with the user 2026-11-26 (D-92). Each step gets its own plan; one patch per step.

## The chain, for one chunk of epochs (D-53, D-54)

```
PanelFlowGeometry ┐
FlowConditions    ├─ SurfaceInteraction ─→ gas-surface model ─→ FlatPlateCoefficients (T, N)
materials         ┘                                                     │
                                       integration: Σ over panels  ←────┘
                                       → force-coefficient vector, drag / lift / side, Cd·A, moments
drag_area: runs it chunk by chunk, joins the chunks, B(t) = Cd·A / m, averaging, metadata
```

## Steps

| Step | Builds | Who |
| --- | --- | --- |
| **A5a** | `accommodation.py`: a constant `SurfaceInteraction` from the materials; the model lookup in `gas_surface.py`; `sentman_model` behind the common signature (D-52) | Claude (done) |
| **A5b** | `integration.py`: the panel force sum and Cd·A (the user's part); drag, lift and side force, the projected area and the reference area, moments, and validation V2 (a meshed sphere against Bird's values, A2) (Claude) | user and Claude |
| **A5c** | `drag_area.py`: chunks by a memory budget, `AerodynamicResult`, B(t) and averaging, metadata, the timing benchmark | Claude |

The workflow `drag_area_from_attitude` (W1) moves to after A7, when MSIS is connected. Until then, tests and the notebook use hand-built atmospheres.

## Decisions (the user's answers, 2026-11-26; D-92)

1. **Three steps**, A5a, A5b and A5c, in that order.
2. **Reference area: required, with no default.**
   - **Why it's needed.** The forces themselves don't need it: a panel's force is q·A_i·(C_p(−n̂) + C_τ t̂), summed. Only the *coefficients* (force / (q·A_ref)) need a reference, and Cd·A doesn't depend on it.
   - **Its values:**

     | Value | Reference area |
     | --- | --- |
     | a number, in m² | that area, for every epoch |
     | `"projected"` | the area facing the flow at each epoch, Σ A_i·max(cos δ_i, 0): time-varying |
     | `"mean_projected"` | that area's mean over the epochs computed: one constant |
     | `"max_projected"` | its maximum over those epochs: one constant |
     | `"face:<component>"` | the area of a named component's largest flat face (its panels sharing one outward normal, summed): one constant. For example `"face:panel_plus_y"` gives one side of a solar panel, `"face:bus"` a box's largest face |

   - **Recorded:** the choice and its value(s), in the output.
   - **Caveat, stated explicitly in three places** (the docstring, the output's metadata, and a `ProjectedAreaWithoutShadowingWarning` shown every time a projected reference area is used without shadowing): until shadowing exists (A6), and whenever it is off, the projected areas count panels hidden behind other panels. They are **exact only for convex shapes**, and **overestimate for spacecraft with deployables or concave parts**: a solar panel behind the bus still counts.
3. **Moments: computed only when both the moment point and the reference length are given.**
   - **What they're for:** the aerodynamic torque on the spacecraft, for attitude dynamics and control studies (reaction-wheel loads, stability, deployables).
   - **Not needed** for drag, energy dissipation rates or effective densities. They need panel centroids.
4. **Lift and side force are orbit-based.** Drag is along the flow direction. Lift is the force component perpendicular to it towards radial-up (away from the Earth), and side force is the component along the orbit normal. That is the split used for energy dissipation rates, effective densities and accelerometer comparisons. The force-coefficient vector in the body frame stays the authoritative result (D-39).
5. **Sentman uses the mean speed ratio and the composition model's temperature, with k = 1/2 (D-45),** and each panel's α and wall temperature from its material. Documented in `sentman_model` and here. DRIA (A8) will use the per-species values.
6. **B(t) = Cd·A(t) / m** in m²/kg (D-21), with the mass from the `Spacecraft`. Averaging is optional, over a window in seconds or over one orbit (the period from the orbit states, by vis-viva); neither is applied unless asked.
7. **Chunk size from a memory budget in gigabytes:** an argument of `drag_area`, `memory_budget_gb`, default 1.0, changed per call. It's a performance setting, not a modelling choice.
8. **One result per epoch for the whole spacecraft, with a breakdown by component.** Each component's force-coefficient vector and Cd·A per epoch, (T, C) and (T, C, 3), are always kept: components are few, so this is cheap, and it shows which parts carry the drag (as section 13 of the notebook did for areas). Per-panel contributions (T, N) are kept only when asked, for diagnostics.
9. **W1 moves to after A7.**
10. **Who writes:** as in the table. The user may change this; they will say.

**The model lookup (D-55).** `gas_surface.py` holds the model names and `gas_surface_model(name)`, which imports the model when asked: each model module imports `gas_surface.py` for `FlatPlateCoefficients`, so a table built at import time would be circular.
