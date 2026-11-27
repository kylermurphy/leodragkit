"""How each panel's surface exchanges energy with the gas: ``SurfaceInteraction``, the third input of every
gas-surface model (D-52, D-53).

For now the interaction is constant: each panel takes its material's energy accommodation α and wall
temperature T_w (D-59). The Walker / Langmuir surface-coverage model, where α depends on atomic-oxygen
adsorption, comes in task A9 with the same type.

The reflected-speed constant k is held here too, because it is tied to the model (D-45): Sentman uses
k = 1/2 (``KOPPENWALLNER_REFLECTED_SPEED_CONSTANT``), DRIA and the Walker model 2/3
(``COOK_REFLECTED_SPEED_CONSTANT``). ``drag_area`` chooses it by model, and it is written to every output.

Step plan: ``docs/plans/A5a_surface_interaction.md``.

Read first: ``SurfaceInteraction``, then ``constant_surface_interaction``.
"""

from dataclasses import dataclass

import numpy as np

from leodragkit.aero.gas_surface_sentman import (
    COOK_REFLECTED_SPEED_CONSTANT,
    KOPPENWALLNER_REFLECTED_SPEED_CONSTANT,
)
from leodragkit.aero.spacecraft import Spacecraft

REFLECTED_SPEED_CONSTANTS = (KOPPENWALLNER_REFLECTED_SPEED_CONSTANT, COOK_REFLECTED_SPEED_CONSTANT)


@dataclass(frozen=True)
class SurfaceInteraction:
    """Each panel's energy accommodation and wall temperature, per epoch, and the reflected-speed constant.

    The arrays are (T, N), or (1, N) when the same at every epoch (a constant interaction), so that they
    broadcast against a chunk of any length without being copied.
    """

    energy_accommodation: np.ndarray  # α, (T or 1, N), in [0, 1]
    wall_temperature_kelvin: np.ndarray  # T_w, (T or 1, N), > 0
    reflected_speed_constant: float  # k: 1/2 (Sentman) or 2/3 (DRIA, Walker), D-45
    description: str  # how it was obtained, for the output's metadata

    def __post_init__(self) -> None:
        alpha, temperature = self.energy_accommodation, self.wall_temperature_kelvin
        for name, values in (("energy_accommodation", alpha), ("wall_temperature_kelvin", temperature)):
            if not isinstance(values, np.ndarray) or values.ndim != 2 or not np.all(np.isfinite(values)):
                raise ValueError(f"SurfaceInteraction.{name} must be a finite (T or 1, N) array.")
        if alpha.shape != temperature.shape:
            raise ValueError(
                f"SurfaceInteraction arrays must have one shape, got {alpha.shape} and {temperature.shape}."
            )
        if np.any(alpha < 0) or np.any(alpha > 1):
            raise ValueError("SurfaceInteraction.energy_accommodation must lie in [0, 1].")
        if np.any(temperature <= 0):
            raise ValueError("SurfaceInteraction.wall_temperature_kelvin must be positive.")
        if self.reflected_speed_constant not in REFLECTED_SPEED_CONSTANTS:
            raise ValueError(
                f"SurfaceInteraction.reflected_speed_constant must be 1/2 or 2/3 (D-45), got "
                f"{self.reflected_speed_constant!r}."
            )
        if not isinstance(self.description, str) or not self.description:
            raise ValueError("SurfaceInteraction.description must say how the interaction was obtained.")

    @property
    def panel_count(self) -> int:
        return self.energy_accommodation.shape[1]


def constant_surface_interaction(
    spacecraft: Spacecraft, reflected_speed_constant: float
) -> SurfaceInteraction:
    """Each panel's α and wall temperature from its material, the same at every epoch: (1, N) arrays.

    Parameters
    ----------
    spacecraft
        Its panels and their materials (``materials[panel_set.material_ids[p]]`` is panel p's).
    reflected_speed_constant
        k, tied to the model (D-45): ``KOPPENWALLNER_REFLECTED_SPEED_CONSTANT`` (1/2) for Sentman,
        ``COOK_REFLECTED_SPEED_CONSTANT`` (2/3) for DRIA. No default: ``drag_area`` chooses it by model.

    Example::

        interaction = constant_surface_interaction(cubesat_3u, KOPPENWALLNER_REFLECTED_SPEED_CONSTANT)
        interaction.energy_accommodation.shape   # (1, 1700)
    """
    material_ids = spacecraft.panel_set.material_ids
    alpha_by_material = np.array(
        [material.energy_accommodation for material in spacecraft.materials], dtype=float
    )
    temperature_by_material = np.array(
        [material.wall_temperature_kelvin for material in spacecraft.materials], dtype=float
    )
    return SurfaceInteraction(
        energy_accommodation=alpha_by_material[material_ids][np.newaxis, :],
        wall_temperature_kelvin=temperature_by_material[material_ids][np.newaxis, :],
        reflected_speed_constant=reflected_speed_constant,
        description=f"constant, from the materials of {spacecraft.name!r}",
    )
