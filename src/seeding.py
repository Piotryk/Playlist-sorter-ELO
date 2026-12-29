"""Seed initial ratings from playlist order (F9).

Pure logic with no I/O: turns a list of positions into primary ratings.
"""

from typing import Dict, Iterable, List

from defaults import INITIAL_RATING, SEED_MIN_RATING


def position_offsets(count: int) -> List[int]:
    """Return ELO offsets relative to `initial_rating` for `count` tracks.

    Always integers with step 1. With an odd count the middle lands exactly on the
    base value; with an even count there is one more position above the base than
    below it (N=4 -> +2, +1, 0, -1).
    """
    if count < 0:
        raise ValueError("Liczba utworow nie moze byc ujemna")
    top = count // 2
    return [top - index for index in range(count)]


def position_ratings(
    ordered_track_keys: Iterable[str],
    initial_rating: float = INITIAL_RATING,
) -> Dict[str, float]:
    """Map track keys (in playlist order) to starting ratings.

    Duplicates (a repeated `track_key`) are collapsed: the first occurrence
    determines the position and subsequent ones do not add extra offsets. The seed
    lower bound (`SEED_MIN_RATING`) applies only here, not in ELO calculations.
    """
    unique: List[str] = []
    seen = set()
    for key in ordered_track_keys:
        if key in seen:
            continue
        seen.add(key)
        unique.append(key)
    offsets = position_offsets(len(unique))
    base = float(initial_rating)
    floor = float(SEED_MIN_RATING)
    return {
        key: max(floor, base + offset) for key, offset in zip(unique, offsets)
    }
