"""The air the spacecraft moves through, as the gas-surface models need it: AeroAtmosphere and FlowConditions.

``AeroAtmosphere`` is aero's own atmosphere input, built by the workflow from ``density``'s
``AtmosphereState`` (aero never imports ``density``, D-04). It keeps two things apart (D-12, D-91):

- the **mass density** that sets the dynamic pressure, from the density model;
- the **temperature and composition** that set the speed ratios, from the composition model (in practice
  MSIS). When the two models differ, building it warns (``MixedAtmosphereModelWarning``) and both names are
  kept.

``FlowConditions`` is what the gas-surface models read (D-53), per epoch and species:

- the speed ratio s_j = V / √(2 k_B T / m_j), the spacecraft's speed over the species' most probable thermal
  speed;
- the mean speed ratio s̄ = V / √(2 k_B T / m̄), with m̄ = Σ n_j m_j / Σ n_j the mean mass per molecule
  (Sentman's single gas);
- the mass fractions w_j = n_j m_j / Σ n_k m_k, which DRIA uses to weight its per-species results (D-45).

Step plan: ``docs/plans/A4c_flow_conditions.md``.

Read first: ``AeroAtmosphere``, then ``FlowConditions``.
"""

from dataclasses import dataclass

import numpy as np
import scipy.constants

from leodragkit.aero.frames import TIME_SCALES
from leodragkit.aero.repeated_warnings import warn_every_time

# The Boltzmann constant, 1.380649e-23 J/K: exact in the SI since 2019 (scipy.constants, CODATA).
BOLTZMANN_CONSTANT_J_PER_K = scipy.constants.k

# How closely mass fractions must sum to 1, and the mean speed ratio match the species', after arithmetic.
FRACTION_TOLERANCE = 1e-9


class MixedAtmosphereModelWarning(UserWarning):
    """The density comes from one model and the temperature and composition from another (D-12).

    Their mass densities need not agree, so the drag uses the density model's and the speed ratios use the
    composition model's. Shown every time. To make it an error:
    ``warnings.simplefilter("error", MixedAtmosphereModelWarning)``.
    """


@dataclass(frozen=True)
class AeroAtmosphere:
    """The atmosphere at T epochs, with S species: aero's input, built by the workflow (D-04, D-12, D-91).

    Number densities may be zero (a species absent at that height) but never NaN: a model that did not compute
    a species must be resolved by the workflow, not passed on silently (D-91).
    """

    times: np.ndarray  # (T,) datetime64[ns], strictly increasing
    time_scale: str  # from TIME_SCALES
    temperature_kelvin: np.ndarray  # (T,) the neutral temperature, > 0
    species_names: tuple[str, ...]  # (S,), e.g. ("He", "O", "N2", "O2", "Ar", "H", "N", "O_anomalous")
    species_masses_kg: np.ndarray  # (S,) > 0
    number_densities_per_m3: np.ndarray  # (T, S) ≥ 0, never NaN
    mass_density_kg_per_m3: np.ndarray  # (T,) > 0, from the density model: what the drag uses
    density_model: str  # e.g. "NRLMSIS 2.1"
    composition_model: str  # e.g. "NRLMSIS 2.1"; when it differs, MixedAtmosphereModelWarning

    def __post_init__(self) -> None:
        _check_aero_atmosphere(self)
        if self.density_model != self.composition_model:
            warn_every_time(
                f"The density comes from {self.density_model} and the temperature and composition from "
                f"{self.composition_model}: the drag uses the first's mass density, the speed ratios the "
                "second's composition, and both names are kept (D-12).",
                MixedAtmosphereModelWarning,
                caller_depth=2,
            )

    def __len__(self) -> int:
        return len(self.times)


@dataclass(frozen=True)
class FlowConditions:
    """The gas the spacecraft meets at T epochs, per species: the second input of every gas-surface model.

    Built by ``flow_conditions`` from a ``PanelFlowGeometry`` and an ``AeroAtmosphere`` on the same epochs.
    Its checks tie the fields together without the masses or the speed: the mass fractions sum to 1, and
    s̄² = 1 / Σ_j (w_j / s_j²), which follows from the definitions (s_j² ∝ m_j and w_j ∝ n_j m_j).
    """

    times: np.ndarray  # (T,) datetime64[ns], strictly increasing
    time_scale: str  # from TIME_SCALES
    temperature_kelvin: np.ndarray  # (T,) > 0
    species_names: tuple[str, ...]  # (S,)
    speed_ratios: np.ndarray  # (T, S) > 0
    mean_speed_ratio: np.ndarray  # (T,) > 0
    mean_molecular_mass_kg: np.ndarray  # (T,) > 0, by number: Σ n m / Σ n
    mass_fractions: np.ndarray  # (T, S) in [0, 1], summing to 1 at each epoch
    density_model: str
    composition_model: str

    def __post_init__(self) -> None:
        _check_flow_conditions(self)

    def __len__(self) -> int:
        return len(self.times)


def _check_aero_atmosphere(atmosphere: AeroAtmosphere) -> None:
    """Raise ValueError, naming the field (and the species and epoch for a NaN), if it is inconsistent."""
    # 1. Times, species and their masses.
    count = _check_times(atmosphere.times, atmosphere.time_scale, "AeroAtmosphere")
    species = _check_species_names(atmosphere.species_names, "AeroAtmosphere")
    _check_array(atmosphere.species_masses_kg, (species,), "AeroAtmosphere.species_masses_kg", positive=True)

    # 2. Number densities: a NaN is named, so whoever built this sees which species the model left out.
    densities = atmosphere.number_densities_per_m3
    if not isinstance(densities, np.ndarray) or densities.shape != (count, species):
        raise ValueError(
            f"AeroAtmosphere.number_densities_per_m3 must have shape ({count}, {species}), "
            f"got {np.shape(densities)}."
        )
    missing = np.isnan(densities)
    if np.any(missing):
        epoch, index = (int(value) for value in np.argwhere(missing)[0])
        raise ValueError(
            f"AeroAtmosphere.number_densities_per_m3 is NaN for {atmosphere.species_names[index]!r} at epoch "
            f"{epoch} ({int(missing.sum())} NaN in all): the model did not give that species. Decide in the "
            "workflow whether it is absent (0) or the model must be changed (D-91)."
        )
    if not np.all(np.isfinite(densities)) or np.any(densities < 0):
        raise ValueError("AeroAtmosphere.number_densities_per_m3 must be finite and ≥ 0.")
    if np.any(densities.sum(axis=1) == 0):
        raise ValueError("AeroAtmosphere.number_densities_per_m3 has an epoch with no gas at all.")

    # 3. Temperature, mass density and model names.
    _check_array(atmosphere.temperature_kelvin, (count,), "AeroAtmosphere.temperature_kelvin", positive=True)
    _check_array(
        atmosphere.mass_density_kg_per_m3, (count,), "AeroAtmosphere.mass_density_kg_per_m3", positive=True
    )
    _check_model_names(atmosphere, "AeroAtmosphere")


def _check_flow_conditions(conditions: FlowConditions) -> None:
    """Raise ValueError, naming the field, if a FlowConditions is inconsistent."""
    # 1. Shapes and values.
    count = _check_times(conditions.times, conditions.time_scale, "FlowConditions")
    species = _check_species_names(conditions.species_names, "FlowConditions")
    _check_array(conditions.temperature_kelvin, (count,), "FlowConditions.temperature_kelvin", positive=True)
    _check_array(conditions.speed_ratios, (count, species), "FlowConditions.speed_ratios", positive=True)
    _check_array(conditions.mean_speed_ratio, (count,), "FlowConditions.mean_speed_ratio", positive=True)
    _check_array(
        conditions.mean_molecular_mass_kg, (count,), "FlowConditions.mean_molecular_mass_kg", positive=True
    )
    fractions = conditions.mass_fractions
    _check_array(fractions, (count, species), "FlowConditions.mass_fractions", positive=False)
    if np.any(fractions < 0) or np.any(fractions > 1):
        raise ValueError("FlowConditions.mass_fractions must lie in [0, 1].")
    _check_model_names(conditions, "FlowConditions")

    # 2. The fields agree with one another: Σ w = 1, and s̄² = 1 / Σ (w_j / s_j²).
    if np.any(np.abs(fractions.sum(axis=1) - 1) > FRACTION_TOLERANCE):
        raise ValueError("FlowConditions.mass_fractions must sum to 1 at every epoch.")
    from_species = 1 / np.sqrt(np.sum(fractions / conditions.speed_ratios**2, axis=1))
    if np.any(np.abs(from_species / conditions.mean_speed_ratio - 1) > FRACTION_TOLERANCE):
        raise ValueError(
            "FlowConditions.mean_speed_ratio must equal 1 / √(Σ w_j / s_j²), the mean speed ratio of the "
            "mean molecular mass by number."
        )


def _check_times(times, time_scale: str, owner: str) -> int:
    """Raise ValueError unless ``times`` is non-empty, increasing datetime64[ns], on a known scale."""
    if not isinstance(times, np.ndarray) or times.dtype != np.dtype("datetime64[ns]") or times.ndim != 1:
        raise ValueError(f"{owner}.times must be a one-dimensional datetime64[ns] array.")
    if len(times) == 0 or np.any(np.isnat(times)) or np.any(np.diff(times) <= np.timedelta64(0, "ns")):
        raise ValueError(f"{owner}.times must be non-empty and strictly increasing, with no NaT.")
    if time_scale not in TIME_SCALES:
        raise ValueError(f"{owner}.time_scale must be one of {TIME_SCALES}, got {time_scale!r}.")
    return len(times)


def _check_species_names(names, owner: str) -> int:
    """Raise ValueError unless ``names`` is a non-empty tuple of distinct, non-empty strings."""
    if (
        not isinstance(names, tuple)
        or not names
        or not all(isinstance(name, str) and name for name in names)
        or len(set(names)) != len(names)
    ):
        raise ValueError(f"{owner}.species_names must be a non-empty tuple of distinct names, got {names!r}.")
    return len(names)


def _check_array(values, shape: tuple[int, ...], name: str, *, positive: bool) -> None:
    """Raise ValueError unless ``values`` is a finite array of ``shape`` (and > 0 when ``positive``)."""
    if not isinstance(values, np.ndarray) or values.shape != shape or not np.all(np.isfinite(values)):
        raise ValueError(f"{name} must be finite with shape {shape}, got {np.shape(values)}.")
    if positive and np.any(values <= 0):
        raise ValueError(f"{name} must be positive.")


def _check_model_names(record, owner: str) -> None:
    """Raise ValueError unless both model names are non-empty strings."""
    for field in ("density_model", "composition_model"):
        value = getattr(record, field)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{owner}.{field} must name the model.")
