"""Tests for the air the spacecraft meets (task A4c): AeroAtmosphere, FlowConditions, and flow_conditions.

The atmosphere is built by hand, with round illustrative numbers (not a model's output): three species, O, N2
and He, at 1000 K, with masses of 16, 28 and 4 atomic mass units. A valid FlowConditions is computed from it
with the definitions written out in the test, independently of the code under test.

Run: ``pytest tests/aero/test_flow_conditions.py``
"""

import warnings

import numpy as np
import pytest
from scipy.constants import atomic_mass, k

from leodragkit.aero.flow_conditions import (
    AeroAtmosphere,
    FlowConditions,
    MixedAtmosphereModelWarning,
    flow_conditions,
)
from leodragkit.aero.frames import PanelFlowGeometry

TIMES = np.array(["2023-12-18T09:52:13", "2023-12-18T09:52:14"], dtype="datetime64[ns]")
SPECIES = ("O", "N2", "He")
MASSES_KG = np.array([16.0, 28.0, 4.0]) * atomic_mass
DENSITIES_PER_M3 = np.array([[8e14, 2e14, 1e13], [8e14, 0.0, 1e13]])  # no N2 at the second epoch
TEMPERATURE_K = np.array([1000.0, 1000.0])
SPEED_M_PER_S = 7800.0


def atmosphere_arguments():
    """Valid AeroAtmosphere arguments, as a dict to change one field at a time."""
    return {
        "times": TIMES,
        "time_scale": "GPS",
        "temperature_kelvin": TEMPERATURE_K,
        "species_names": SPECIES,
        "species_masses_kg": MASSES_KG,
        "number_densities_per_m3": DENSITIES_PER_M3,
        "mass_density_kg_per_m3": DENSITIES_PER_M3 @ MASSES_KG,
        "density_model": "NRLMSIS 2.1",
        "composition_model": "NRLMSIS 2.1",
    }


def conditions_by_hand():
    """FlowConditions arguments from the definitions: s_j = V/√(2kT/m_j), m̄ = Σnm/Σn, w_j = n_j m_j/Σnm."""
    thermal_speed = np.sqrt(2 * k * TEMPERATURE_K[:, np.newaxis] / MASSES_KG)  # (T, S)
    mean_mass = (DENSITIES_PER_M3 @ MASSES_KG) / DENSITIES_PER_M3.sum(axis=1)
    return {
        "times": TIMES,
        "time_scale": "GPS",
        "temperature_kelvin": TEMPERATURE_K,
        "species_names": SPECIES,
        "speed_ratios": SPEED_M_PER_S / thermal_speed,
        "mean_speed_ratio": SPEED_M_PER_S / np.sqrt(2 * k * TEMPERATURE_K / mean_mass),
        "mean_molecular_mass_kg": mean_mass,
        "mass_fractions": DENSITIES_PER_M3 * MASSES_KG / (DENSITIES_PER_M3 @ MASSES_KG)[:, np.newaxis],
        "density_model": "NRLMSIS 2.1",
        "composition_model": "NRLMSIS 2.1",
    }


# --- AeroAtmosphere -----------------------------------------------------------------------------------


def test_a_valid_atmosphere_is_built_quietly():
    with warnings.catch_warnings():
        warnings.simplefilter("error", MixedAtmosphereModelWarning)
        atmosphere = AeroAtmosphere(**atmosphere_arguments())
    assert len(atmosphere) == 2 and atmosphere.species_names == SPECIES


def test_density_from_one_model_and_composition_from_another_warns_every_time():
    arguments = atmosphere_arguments() | {"density_model": "a neural-network model"}
    for _ in range(2):
        with pytest.warns(MixedAtmosphereModelWarning, match="from a neural-network model .* NRLMSIS 2.1"):
            AeroAtmosphere(**arguments)


def test_a_species_the_model_left_out_is_named():
    densities = DENSITIES_PER_M3.copy()
    densities[1, 2] = np.nan
    with pytest.raises(ValueError, match="NaN for 'He' at epoch 1"):
        AeroAtmosphere(**(atmosphere_arguments() | {"number_densities_per_m3": densities}))


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("number_densities_per_m3", -DENSITIES_PER_M3, "finite and ≥ 0"),
        ("number_densities_per_m3", np.zeros((2, 3)), "no gas at all"),
        ("number_densities_per_m3", DENSITIES_PER_M3[:, :2], "shape \\(2, 3\\)"),
        ("species_names", ("O", "O", "He"), "distinct names"),
        ("species_masses_kg", np.array([16.0, 0.0, 4.0]), "species_masses_kg must be positive"),
        ("temperature_kelvin", np.array([1000.0, 0.0]), "temperature_kelvin must be positive"),
        ("mass_density_kg_per_m3", np.array([1e-11, np.inf]), "mass_density_kg_per_m3 must be finite"),
        ("density_model", "", "density_model must name the model"),
        ("time_scale", "TAI", "time_scale must be one of"),
    ],
)
def test_an_inconsistent_atmosphere_raises_naming_the_field(field, value, message):
    with pytest.raises(ValueError, match=message):
        AeroAtmosphere(**(atmosphere_arguments() | {field: value}))


# --- FlowConditions -----------------------------------------------------------------------------------


def test_conditions_computed_by_hand_are_accepted():
    conditions = FlowConditions(**conditions_by_hand())
    assert len(conditions) == 2
    np.testing.assert_allclose(conditions.mass_fractions[1, 1], 0.0)  # no N2 at the second epoch


@pytest.mark.parametrize(
    ("field", "change", "message"),
    [
        ("mass_fractions", lambda a: a * 0.99, "sum to 1"),
        ("mass_fractions", lambda a: a[:, ::-1], "1 / √\\(Σ w_j / s_j²\\)"),
        ("mean_speed_ratio", lambda a: a * 1.001, "1 / √\\(Σ w_j / s_j²\\)"),
        ("speed_ratios", lambda a: -a, "speed_ratios must be positive"),
        ("mass_fractions", lambda a: a[:, :2], "shape \\(2, 3\\)"),
        ("mean_molecular_mass_kg", lambda a: a * 0, "mean_molecular_mass_kg must be positive"),
    ],
    ids=[
        "fractions not summing to 1",
        "fractions on the wrong species",
        "mean speed ratio off",
        "negative",
        "shape",
        "zero mean mass",
    ],
)
def test_inconsistent_conditions_raise(field, change, message):
    arguments = conditions_by_hand()
    arguments[field] = change(arguments[field])
    with pytest.raises(ValueError, match=message):
        FlowConditions(**arguments)


# --- flow_conditions (component 3) ---------------------------------------------------------------------


def geometry_at(times=TIMES, speeds=(SPEED_M_PER_S, SPEED_M_PER_S), time_scale="GPS"):
    """A one-panel PanelFlowGeometry with the given speeds: flow_conditions uses only speeds and epochs."""
    count = len(times)
    return PanelFlowGeometry(
        times=times,
        time_scale=time_scale,
        speed_m_per_s=np.array(speeds, dtype=float),
        flow_direction=np.tile([-1.0, 0.0, 0.0], (count, 1)),
        cos_incidence=np.ones((count, 1)),
        shear_directions=np.zeros((count, 1, 3)),
        source="test",
    )


def test_the_conditions_follow_the_definitions():
    conditions = flow_conditions(geometry_at(), AeroAtmosphere(**atmosphere_arguments()))
    by_hand = conditions_by_hand()
    for field in ("speed_ratios", "mean_speed_ratio", "mean_molecular_mass_kg", "mass_fractions"):
        np.testing.assert_allclose(getattr(conditions, field), by_hand[field], rtol=1e-14, atol=1e-30)
    assert conditions.species_names == SPECIES and conditions.density_model == "NRLMSIS 2.1"


def test_the_speed_ratios_have_the_sizes_quoted_in_the_plan():
    # At 1000 K and 7.8 km/s: O about 7.7, N2 about 10.1, He about 3.8 (masses 16, 28 and 4 u).
    conditions = flow_conditions(geometry_at(), AeroAtmosphere(**atmosphere_arguments()))
    np.testing.assert_allclose(conditions.speed_ratios[0], [7.66, 10.13, 3.83], atol=0.01)


def test_an_absent_species_has_a_speed_ratio_but_no_mass_or_say_in_the_mean():
    conditions = flow_conditions(geometry_at(), AeroAtmosphere(**atmosphere_arguments()))
    assert conditions.mass_fractions[1, 1] == 0.0  # no N2 at the second epoch
    only_o_and_he = (8e14 * 16.0 + 1e13 * 4.0) / (8e14 + 1e13) * atomic_mass
    assert conditions.mean_molecular_mass_kg[1] == pytest.approx(only_o_and_he, rel=1e-14)


def test_one_species_gives_its_own_speed_ratio_as_the_mean():
    arguments = atmosphere_arguments() | {
        "species_names": ("O",),
        "species_masses_kg": MASSES_KG[:1],
        "number_densities_per_m3": DENSITIES_PER_M3[:, :1],
        "mass_density_kg_per_m3": DENSITIES_PER_M3[:, 0] * MASSES_KG[0],
    }
    conditions = flow_conditions(geometry_at(), AeroAtmosphere(**arguments))
    np.testing.assert_allclose(conditions.mean_speed_ratio, conditions.speed_ratios[:, 0], rtol=1e-14)
    np.testing.assert_allclose(conditions.mass_fractions, 1.0)


def test_the_speed_ratio_scales_with_speed_and_falls_with_temperature():
    faster = flow_conditions(geometry_at(speeds=(7800.0, 15600.0)), AeroAtmosphere(**atmosphere_arguments()))
    np.testing.assert_allclose(faster.speed_ratios[1, 0] / faster.speed_ratios[0, 0], 2.0, rtol=1e-14)
    hotter = atmosphere_arguments() | {"temperature_kelvin": np.array([1000.0, 4000.0])}
    np.testing.assert_allclose(
        flow_conditions(geometry_at(), AeroAtmosphere(**hotter)).speed_ratios[:, 0] * [1, 2],
        flow_conditions(geometry_at(), AeroAtmosphere(**atmosphere_arguments())).speed_ratios[0, 0],
        rtol=1e-14,
    )  # four times the temperature halves the speed ratio


def test_a_slice_of_epochs_gives_the_same_rows():
    # What lets drag_area (A5) work in chunks, as for the geometry (D-88).
    full = flow_conditions(geometry_at(), AeroAtmosphere(**atmosphere_arguments()))
    arguments = atmosphere_arguments()
    one = {
        key: (
            value[1:]
            if key in ("times", "temperature_kelvin", "number_densities_per_m3", "mass_density_kg_per_m3")
            else value
        )
        for key, value in arguments.items()
    }
    part = flow_conditions(geometry_at(TIMES[1:], speeds=(SPEED_M_PER_S,)), AeroAtmosphere(**one))
    np.testing.assert_array_equal(part.speed_ratios, full.speed_ratios[1:])
    np.testing.assert_array_equal(part.mass_fractions, full.mass_fractions[1:])


def test_an_atmosphere_on_other_epochs_or_another_scale_is_refused():
    atmosphere = AeroAtmosphere(**atmosphere_arguments())
    with pytest.raises(ValueError, match="nothing is interpolated"):
        flow_conditions(geometry_at(TIMES + np.timedelta64(1, "s")), atmosphere)
    with pytest.raises(ValueError, match="UTC"):
        flow_conditions(geometry_at(time_scale="UTC"), atmosphere)


def test_mixed_models_are_carried_through():
    with pytest.warns(MixedAtmosphereModelWarning):
        atmosphere = AeroAtmosphere(**(atmosphere_arguments() | {"density_model": "a neural-network model"}))
    conditions = flow_conditions(geometry_at(), atmosphere)
    assert (conditions.density_model, conditions.composition_model) == (
        "a neural-network model",
        "NRLMSIS 2.1",
    )
