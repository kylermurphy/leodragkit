"""Tests for the surface interaction and the common model signature (task A5a).

- ``constant_surface_interaction`` gives every panel its material's α and wall temperature.
- ``sentman_model`` equals the plate functions called panel by panel, broadcasts a constant interaction
  over epochs, and reproduces the primer's head-on plate values (Dey et al. 2025a, k = 2/3, s = 7,
  T∞ = 1000 K, T_w = 300 K: 2.1591, 2.4966, 3.4676 for α = 1, 0.9, 0), already checked in A2.

Run: ``pytest tests/aero/test_accommodation.py``
"""

import numpy as np
import pytest

from leodragkit.aero.accommodation import SurfaceInteraction, constant_surface_interaction
from leodragkit.aero.flow_conditions import FlowConditions
from leodragkit.aero.frames import PanelFlowGeometry
from leodragkit.aero.gas_surface import GAS_SURFACE_MODEL_NAMES, gas_surface_model
from leodragkit.aero.gas_surface_sentman import (
    COOK_REFLECTED_SPEED_CONSTANT,
    KOPPENWALLNER_REFLECTED_SPEED_CONSTANT,
    compute_reflected_speed_ratio,
    compute_sentman_flat_plate_coefficients,
    sentman_model,
)
from leodragkit.aero.materials import SurfaceMaterial
from leodragkit.aero.spacecraft import Spacecraft

TIMES = np.array(["2023-12-18T09:52:13", "2023-12-18T09:52:14"], dtype="datetime64[ns]")
ALUMINIUM = SurfaceMaterial("aluminium", wall_temperature_kelvin=300.0, energy_accommodation=0.9)
SOLAR_CELL = SurfaceMaterial("solar_cell", wall_temperature_kelvin=350.0, energy_accommodation=1.0)


@pytest.fixture
def cube(unit_cube_panel_set):
    """The unit cube of tests/conftest.py: ±x and ±z faces aluminium, ±y faces solar cells."""
    return Spacecraft(
        name="cube", mass_kg=5.0, panel_set=unit_cube_panel_set, materials=(ALUMINIUM, SOLAR_CELL)
    )


def geometry(cos_incidence, times=TIMES):
    """A PanelFlowGeometry with the given cos δ (T, N): flow along −x, shear made consistent with cos δ."""
    cos_incidence = np.asarray(cos_incidence, dtype=float)
    count, panels = cos_incidence.shape
    sin_incidence = np.sqrt(1 - cos_incidence**2)
    shear = np.zeros((count, panels, 3))
    shear[..., 0] = -sin_incidence  # û = −x: a unit t̂ with û · t̂ = sin δ, as the type checks
    shear[..., 1] = np.abs(cos_incidence)
    return PanelFlowGeometry(
        times=times,
        time_scale="GPS",
        speed_m_per_s=np.full(count, 7800.0),
        flow_direction=np.tile([-1.0, 0.0, 0.0], (count, 1)),
        cos_incidence=cos_incidence,
        shear_directions=shear,
        source="test",
    )


def one_gas(speed_ratio, temperature_kelvin=1000.0, times=TIMES):
    """FlowConditions for a single species at the given speed ratio (per epoch)."""
    count = len(times)
    speed_ratio = np.broadcast_to(np.asarray(speed_ratio, dtype=float), (count,)).copy()
    return FlowConditions(
        times=times,
        time_scale="GPS",
        temperature_kelvin=np.full(count, temperature_kelvin),
        species_names=("O",),
        speed_ratios=speed_ratio[:, np.newaxis],
        mean_speed_ratio=speed_ratio,
        mean_molecular_mass_kg=np.full(count, 2.66e-26),
        mass_fractions=np.ones((count, 1)),
        density_model="test",
        composition_model="test",
    )


# --- constant_surface_interaction ---------------------------------------------------------------------


def test_each_panel_takes_its_materials_values(cube):
    interaction = constant_surface_interaction(cube, KOPPENWALLNER_REFLECTED_SPEED_CONSTANT)
    material_ids = cube.panel_set.material_ids
    assert interaction.energy_accommodation.shape == (1, 12) and interaction.panel_count == 12
    np.testing.assert_array_equal(interaction.energy_accommodation[0], np.where(material_ids == 0, 0.9, 1.0))
    np.testing.assert_array_equal(
        interaction.wall_temperature_kelvin[0], np.where(material_ids == 0, 300.0, 350.0)
    )
    assert interaction.reflected_speed_constant == 0.5 and "cube" in interaction.description


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"energy_accommodation": np.full((1, 2), 1.5)}, "in \\[0, 1\\]"),
        ({"wall_temperature_kelvin": np.zeros((1, 2))}, "must be positive"),
        ({"wall_temperature_kelvin": np.full((1, 3), 300.0)}, "one shape"),
        ({"reflected_speed_constant": 0.6}, "1/2 or 2/3"),
        ({"description": ""}, "description"),
    ],
)
def test_an_inconsistent_interaction_raises(change, message):
    arguments = {
        "energy_accommodation": np.full((1, 2), 0.9),
        "wall_temperature_kelvin": np.full((1, 2), 300.0),
        "reflected_speed_constant": 0.5,
        "description": "test",
    } | change
    with pytest.raises(ValueError, match=message):
        SurfaceInteraction(**arguments)


# --- sentman_model ------------------------------------------------------------------------------------


def test_sentman_model_equals_the_plate_functions_panel_by_panel(cube):
    rng = np.random.default_rng(5)
    cos_incidence = rng.uniform(-1, 1, size=(2, 12))
    interaction = constant_surface_interaction(cube, KOPPENWALLNER_REFLECTED_SPEED_CONSTANT)
    conditions = one_gas([7.0, 8.5])
    result = sentman_model(geometry(cos_incidence), conditions, interaction)
    for epoch in range(2):
        for panel in range(12):
            r = compute_reflected_speed_ratio(
                conditions.mean_speed_ratio[epoch],
                1000.0,
                interaction.wall_temperature_kelvin[0, panel],
                interaction.energy_accommodation[0, panel],
                reflected_speed_constant=0.5,
            )
            plate = compute_sentman_flat_plate_coefficients(
                cos_incidence[epoch, panel], conditions.mean_speed_ratio[epoch], r
            )
            assert result.drag_coefficient[epoch, panel] == pytest.approx(
                float(plate.drag_coefficient), rel=1e-14
            )
            assert result.pressure_coefficient[epoch, panel] == pytest.approx(
                float(plate.pressure_coefficient), rel=1e-14
            )


@pytest.mark.parametrize(("alpha", "primer_value"), [(1.0, 2.1591), (0.9, 2.4966), (0.0, 3.4676)])
def test_sentman_model_gives_the_primers_head_on_plate_values(alpha, primer_value):
    interaction = SurfaceInteraction(
        np.full((1, 1), alpha), np.full((1, 1), 300.0), COOK_REFLECTED_SPEED_CONSTANT, "test"
    )
    result = sentman_model(geometry(np.ones((2, 1))), one_gas(7.0), interaction)
    np.testing.assert_allclose(result.drag_coefficient, primer_value, atol=5e-5)


def test_a_mismatched_interaction_or_conditions_raise(cube):
    interaction = constant_surface_interaction(cube, KOPPENWALLNER_REFLECTED_SPEED_CONSTANT)
    with pytest.raises(ValueError, match="12 \\(epochs × panels\\); the geometry is 2 × 3"):
        sentman_model(geometry(np.ones((2, 3))), one_gas(7.0), interaction)
    with pytest.raises(ValueError, match="geometry's epochs"):
        sentman_model(
            geometry(np.ones((2, 12))), one_gas(7.0, times=TIMES + np.timedelta64(1, "s")), interaction
        )


def test_the_model_is_found_by_name():
    assert GAS_SURFACE_MODEL_NAMES == ("sentman",) and gas_surface_model("sentman") is sentman_model
    with pytest.raises(ValueError, match="No gas-surface model 'dria'"):
        gas_surface_model("dria")
