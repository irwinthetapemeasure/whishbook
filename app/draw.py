"""The name draw: give everyone one person to buy for.

Rules, strongest first:
  * nobody draws themselves;
  * nobody draws someone in their own household (when households are set);
  * nobody gets the same person they had in recent years (last year at least,
    and up to AVOID_YEARS back when that still leaves a valid draw).
If even last year can't be avoided, the draw fails unless the admin allows repeats.
"""
import random
from typing import Dict, List, Optional, Sequence, Tuple

AVOID_YEARS = 3
SAMPLE_TRIES = 5000
_rng = random.SystemRandom()

Pairs = Dict[int, int]


def _allowed(names: Sequence[Tuple[int, str]], history: Sequence[Pairs]):
    house = {nid: (h or "").strip().casefold() for nid, h in names}
    ok = {}
    for g, _ in names:
        ok[g] = {
            r for r, _ in names
            if r != g
            and not (house[g] and house[g] == house[r])
            and all(past.get(g) != r for past in history)
        }
    return ok


def _sample(ids: List[int], ok: Dict[int, set], rng) -> Optional[Pairs]:
    """Uniform among valid draws: shuffle and keep the first one that follows the rules."""
    receivers = list(ids)
    for _ in range(SAMPLE_TRIES):
        rng.shuffle(receivers)
        if all(r in ok[g] for g, r in zip(ids, receivers)):
            return dict(zip(ids, receivers))
    return None


def _match(ids: List[int], ok: Dict[int, set], rng) -> Optional[Pairs]:
    """Randomised bipartite matching: finds a valid draw whenever one exists."""
    owner: Dict[int, int] = {}  # receiver -> giver
    givers = list(ids)
    rng.shuffle(givers)
    options = {g: rng.sample(sorted(ok[g]), len(ok[g])) for g in givers}

    def place(g, seen):
        for r in options[g]:
            if r in seen:
                continue
            seen.add(r)
            if r not in owner or place(owner[r], seen):
                owner[r] = g
                return True
        return False

    for g in givers:
        if not place(g, set()):
            return None
    return {g: r for r, g in owner.items()}


def make_draw(names: Sequence[Tuple[int, str]], history: Sequence[Pairs],
              allow_repeats: bool = False, rng=None) -> Tuple[Optional[Pairs], int]:
    """Draw names.

    names:   (name_id, household) for everyone taking part.
    history: past years' {giver: receiver}, most recent first.
    Returns (pairs, years_avoided). pairs is None when no valid draw exists.
    """
    rng = rng or _rng
    ids = [nid for nid, _ in names]
    if len(ids) < 2:
        return None, 0
    floor = 0 if allow_repeats else min(1, len(history))
    for years in range(min(AVOID_YEARS, len(history)), floor - 1, -1):
        ok = _allowed(names, history[:years])
        if any(not ok[g] for g in ids):
            continue
        pairs = _sample(ids, ok, rng) or _match(ids, ok, rng)
        if pairs:
            return pairs, years
    return None, 0
