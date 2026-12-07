from ui.effects.base import TRAY_CORNER_RADIUS, TrayEffect
from ui.effects.ferrofluid_effect import FerrofluidPoolEffect
from ui.effects.gear_effect import GearShredEffect
from ui.effects.laser_effect import AmberLaserEffect

EFFECT_MODES: tuple[tuple[str, str, str], ...] = (
    ("gear", "齿轮", "精密齿轮切屑模式"),
    ("laser", "光束", "琥珀光束气化模式"),
    ("ferrofluid", "磁流", "磁流体吞噬模式"),
)

MODE_TO_FULL_NAME: dict[str, str] = {m: full_name for m, _, full_name in EFFECT_MODES}
VALID_EFFECT_MODES: frozenset[str] = frozenset(m for m, _, _ in EFFECT_MODES)


def create_effect(mode: str) -> TrayEffect:
    if mode == "laser":
        return AmberLaserEffect()
    if mode == "ferrofluid":
        return FerrofluidPoolEffect()
    return GearShredEffect()


__all__ = [
    "TRAY_CORNER_RADIUS",
    "EFFECT_MODES",
    "MODE_TO_FULL_NAME",
    "VALID_EFFECT_MODES",
    "TrayEffect",
    "GearShredEffect",
    "AmberLaserEffect",
    "FerrofluidPoolEffect",
    "create_effect",
]
