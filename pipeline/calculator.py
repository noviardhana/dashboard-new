"""
calculator.py
=============
Pull odds and 50-50 status. No UI code.

Model (community values, not official):
    5★ chance on pull p = base                          before soft pity
                        = base + (p - soft + 1) * step  from soft pity
                        = 100%                          at hard pity
soft / hard pity come from config.py. After a lost rate-up, the next 5★ is the wanted item.
Capturing Radiance is left out, so Genshin Character odds are slightly conservative.
"""

import numpy as np
import pandas as pd

if __package__:
    from .config import GameConfig
else:
    from config import GameConfig

# banner -> (base rate, soft pity step, chance that a non-guaranteed 5★ is the WANTED item)
_CHARACTER = (0.006, 0.06, 0.5)
MODELS = {
    "GI": {"Character Event": _CHARACTER,
           # 75% featured, shared by two weapons; Epitomized Path guarantees the chosen one after one miss
           "Weapon Event": (0.007, 0.07, 0.375)},
    "HSR": {"Character Event": _CHARACTER, "Collab Character Event": _CHARACTER,
            "Light Cone Event": (0.008, 0.07, 0.75), "Collab Light Cone Event": (0.008, 0.07, 0.75)},
}


def banners(cfg: GameConfig) -> list:
    """Banners the calculator supports."""
    return [b for b in cfg.banner_order if b in MODELS[cfg.key]]


def hazards(cfg: GameConfig, banner: str) -> np.ndarray:
    """5★ chance on pulls 1..hard pity."""
    base, step, _ = MODELS[cfg.key][banner]
    soft, hard = cfg.soft_pity[banner], cfg.hard_pity[banner]
    pull = np.arange(1, hard + 1)
    h = np.minimum(base + np.maximum(pull - soft + 1, 0) * step, 1.0)
    h[-1] = 1.0
    return h


def odds_curve(cfg: GameConfig, banner: str, copies: int = 1, pity: int = 0, guaranteed: bool = False) -> np.ndarray:
    """curve[n] = chance of having `copies` of the wanted item within n pulls. The last value is 1."""
    if copies < 1:
        raise ValueError("copies must be at least 1")
    h = hazards(cfg, banner)
    hard = len(h)
    win = MODELS[cfg.key][banner][2]
    dist = np.zeros((copies, 2, hard))   # [copies owned, guaranteed, pity]
    dist[0, int(bool(guaranteed)), min(max(int(pity), 0), hard - 1)] = 1.0
    done, curve = 0.0, [0.0]
    for _ in range(copies * 2 * hard):   # worst case: every copy needs two hard pities
        hit = (dist * h).sum(axis=2)     # [copies, guaranteed]
        new = np.zeros_like(dist)
        new[:, :, 1:] = dist[:, :, :-1] * (1 - h[:-1])
        for c in range(copies):
            got = hit[c, 1] + hit[c, 0] * win
            if c + 1 < copies:
                new[c + 1, 0, 0] += got
            else:
                done += got
            new[c, 1, 0] += hit[c, 0] * (1 - win)
        dist = new
        curve.append(min(done, 1.0))
    curve[-1] = 1.0
    return np.array(curve)


def pulls_for(curve: np.ndarray, chance: float) -> int:
    """Fewest pulls that reach `chance` (0..1)."""
    return int(np.argmax(curve >= chance - 1e-12))


def worst_case(cfg: GameConfig, banner: str, copies: int = 1, pity: int = 0, guaranteed: bool = False) -> int:
    """Pulls that always suffice: every 5★ at hard pity and every 50-50 lost."""
    hard = len(hazards(cfg, banner))
    return copies * 2 * hard - min(max(int(pity), 0), hard - 1) - (hard if guaranteed else 0)


def guarantee_state(history: pd.DataFrame, banner: str):
    """True = next 5★ is guaranteed, False = 50-50, None = unknown.

    `history` is the FULL history of one account."""
    b = history[(history["banner_type"].astype(str) == banner) & (history["rarity"] == 5)]
    if b.empty:
        return False
    order = "pull_number" if "pull_number" in b.columns and b["pull_number"].notna().all() else "datetime"
    last = b.sort_values(order, kind="stable")["win_50_50"].iloc[-1]
    if pd.isna(last):
        return None   # the last 5★ could not be judged
    return last == "Lose"


def status_label(cfg: GameConfig, history: pd.DataFrame, banner: str):
    """'Guaranteed', '50-50' / '75-25', or None (no rate-up on this banner, or unknown)."""
    chance = cfg.rateup_chance.get(banner)
    if not chance:
        return None
    state = guarantee_state(history, banner)
    if state is None:
        return None
    return "Guaranteed" if state else f"{chance}-{100 - chance}"
