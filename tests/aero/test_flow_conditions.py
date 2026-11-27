"""Tests for the air the spacecraft meets (task A4c): components 1 and 2, AeroAtmosphere and FlowConditions.

The atmosphere is built by hand, with round illustrative numbers (not a model's output): three species, O, N2
and He, at 1000 K, with masses of 16, 28 and 4 atomic mass units. A valid FlowConditions is computed from it
with the definitions written out in the test, independently of the code under test.

Run: ``pytest tests/aero/test_flow_conditions.py``
"""

import warnings

import numpy as np
import pytest
from scipy.constants import atomic_mass, k

from leodragkit.aero.flow_conditions import AeroAtmosphere, FlowConditions, MixedAtmosphereModelWarning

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
