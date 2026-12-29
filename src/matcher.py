"""Pair selection strategies.

By default the mini-tournament picks tracks with the fewest games and plays
a round-robin schedule within the group. Also available: "New tracks"
(fewest-games track + random opponent), balanced, random, "keep one" and
Focus modes. Methods operate on unique active tracks.
"""

import math
import random
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from defaults import (
    FOCUS_BAND_FRACTION,
    FOCUS_BAND_SHARE,
    KEEP_ONE_PROBABILITY,
    MINI_TOURNAMENT_GAMES,
    MINI_TOURNAMENT_TRACK_COUNT,
)

Pair = Tuple[str, str]
PairCountProvider = Callable[[Sequence[Pair]], Mapping[Pair, int]]


@dataclass(frozen=True)
class PairCandidate:
    """An active track candidate with its normalized rating and game count."""
    track_key: str
    rating: float
    games: int


@dataclass(frozen=True)
class MatchmakingMethod:
    """Registered pair-selection strategy with a key, label and choose callback."""
    key: str
    label: str
    choose: Callable[..., Optional[Pair]]


@dataclass
class MatchmakingState:
    """Per-session mutable state for the mini-tournament schedule."""
    tournament_track_keys: Optional[frozenset[str]] = None
    tournament_games_played: int = 0
    tournament_schedule: Optional[Tuple[Pair, ...]] = None

    def reset_tournament(self) -> None:
        """Clear the mini-tournament schedule and pair counter."""
        self.tournament_track_keys = None
        self.tournament_games_played = 0
        self.tournament_schedule = None


def _normalize_pair(a: str, b: str) -> Pair:
    return (a, b) if a <= b else (b, a)


def _choose_balanced_pair(
    candidates: Sequence[PairCandidate],
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
) -> Optional[Pair]:
    """Return a pair (left, right) or None when fewer than 2 tracks exist.

    Selection order: lowest total games in the pair first (sum of both tracks),
    then the fewest previous comparisons of the pair, then the smallest rating
    difference.
    """
    rng = rng or random.Random()

    unique: Dict[str, PairCandidate] = {}
    for candidate in candidates:
        unique.setdefault(candidate.track_key, candidate)
    if len(unique) < 2:
        return None
    candidates_list = list(unique.values())

    min_games = min(c.games for c in candidates_list)
    pool = [c for c in candidates_list if c.games <= min_games]
    if len(pool) < 2:
        pool = [c for c in candidates_list if c.games <= min_games + 1]
    if len(pool) < 2:
        pool = sorted(candidates_list, key=lambda c: (c.games, c.rating))[:2]

    # Random tie order, then stable sorting by rating.
    pool = list(pool)
    rng.shuffle(pool)
    pool.sort(key=lambda c: c.rating)

    lookahead = max(1, int(lookahead))
    raw_pairs: List[Tuple[PairCandidate, PairCandidate, Pair, float, int]] = []
    seen = set()
    for i in range(len(pool)):
        for step in range(1, lookahead + 1):
            j = i + step
            if j >= len(pool):
                break
            a, b = pool[i], pool[j]
            normalized = _normalize_pair(a.track_key, b.track_key)
            if normalized in seen:
                continue
            seen.add(normalized)
            raw_pairs.append(
                (a, b, normalized, abs(a.rating - b.rating), a.games + b.games)
            )

    if exclude_pair is not None:
        excluded = _normalize_pair(exclude_pair[0], exclude_pair[1])
        filtered = [p for p in raw_pairs if p[2] != excluded]
        if filtered:
            raw_pairs = filtered

    if not raw_pairs:
        return None

    counts: Mapping[Pair, int] = {}
    if pair_count_provider is not None:
        counts = pair_count_provider([p[2] for p in raw_pairs]) or {}

    # First the pair's total games (a track with fewer games cannot
    # lose to a pair of two tracks with more games), then avoiding
    # repeats, and finally rating closeness.
    min_total_games = min(p[4] for p in raw_pairs)
    at_min_games = [p for p in raw_pairs if p[4] == min_total_games]
    min_count = min(int(counts.get(p[2], 0)) for p in at_min_games)
    at_min_count = [
        p for p in at_min_games if int(counts.get(p[2], 0)) == min_count
    ]
    min_diff = min(p[3] for p in at_min_count)
    best = [p for p in at_min_count if p[3] <= min_diff + 1e-9]

    a, b, _, _, _ = rng.choice(best)
    if rng.random() < 0.5:
        return (b.track_key, a.track_key)
    return (a.track_key, b.track_key)


def _unique_candidates(candidates: Sequence[PairCandidate]) -> List[PairCandidate]:
    unique: Dict[str, PairCandidate] = {}
    for candidate in candidates:
        unique.setdefault(candidate.track_key, candidate)
    return list(unique.values())


def _orient_pair(a: str, b: str, rng: random.Random) -> Pair:
    if rng.random() < 0.5:
        return (b, a)
    return (a, b)


def _choose_random_pair(
    candidates: Sequence[PairCandidate],
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
) -> Optional[Pair]:
    del pair_count_provider, lookahead
    rng = rng or random.Random()
    unique = _unique_candidates(candidates)
    if len(unique) < 2:
        return None

    excluded = (
        _normalize_pair(*exclude_pair) if exclude_pair is not None else None
    )
    while True:
        a, b = rng.sample(unique, 2)
        if excluded is None or len(unique) == 2:
            break
        if _normalize_pair(a.track_key, b.track_key) != excluded:
            break
    return _orient_pair(a.track_key, b.track_key, rng)


def _choose_new_tracks_pair(
    candidates: Sequence[PairCandidate],
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
) -> Optional[Pair]:
    """One track with the fewest games + a random opponent.

    Deliberately does not prefer unique pairs and does not change the first track
    just because it was already compared: a new track should be compared
    repeatedly while it has the fewest games.
    """
    del pair_count_provider, lookahead
    rng = rng or random.Random()
    unique = _unique_candidates(candidates)
    if len(unique) < 2:
        return None

    min_games = min(candidate.games for candidate in unique)
    min_games_pool = [
        candidate for candidate in unique if candidate.games == min_games
    ]
    first = rng.choice(min_games_pool)
    others = [
        candidate for candidate in unique
        if candidate.track_key != first.track_key
    ]

    if exclude_pair is not None:
        excluded = _normalize_pair(*exclude_pair)
        if first.track_key in excluded:
            previous_partner = (
                excluded[1] if excluded[0] == first.track_key else excluded[0]
            )
            filtered = [
                candidate for candidate in others
                if candidate.track_key != previous_partner
            ]
            if filtered:
                others = filtered

    second = rng.choice(others)
    return _orient_pair(first.track_key, second.track_key, rng)


def _choose_keep_one_pair(
    candidates: Sequence[PairCandidate],
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
) -> Optional[Pair]:
    del pair_count_provider, lookahead
    rng = rng or random.Random()
    unique = _unique_candidates(candidates)
    if len(unique) < 2:
        return None

    probability = min(1.0, max(0.0, float(KEEP_ONE_PROBABILITY)))
    by_key = {candidate.track_key: candidate for candidate in unique}
    previous_keys = (
        [key for key in exclude_pair if key in by_key]
        if exclude_pair is not None
        else []
    )
    if previous_keys and rng.random() < probability:
        retained_key = rng.choice(previous_keys)
        previous_other = next(
            (key for key in exclude_pair if key != retained_key), None
        )
        opponents = [
            candidate for candidate in unique
            if candidate.track_key != retained_key
        ]
        alternatives = [
            candidate
            for candidate in opponents
            if candidate.track_key != previous_other
        ]
        if alternatives:
            opponents = alternatives
        opponent = rng.choice(opponents)
        if exclude_pair.index(retained_key) == 0:
            return (retained_key, opponent.track_key)
        return (opponent.track_key, retained_key)

    return _choose_random_pair(unique, rng=rng, exclude_pair=exclude_pair)


FOCUS_MODES = ("top", "bottom", "middle")


def focus_band_indices(
    count: int,
    mode: str,
    fraction: Optional[float] = None,
) -> Tuple[int, ...]:
    """Return indices of positions (0 = top of the ranking) in the Focus mode band."""
    if mode not in FOCUS_MODES:
        raise ValueError(f"Nieznany tryb Focus: {mode}")
    if count <= 0:
        return ()
    fraction_value = FOCUS_BAND_FRACTION if fraction is None else fraction
    fraction_value = min(1.0, max(0.0, float(fraction_value)))
    band_size = max(1, min(count, int(round(count * fraction_value))))
    if mode == "top":
        return tuple(range(band_size))
    if mode == "bottom":
        return tuple(range(count - band_size, count))
    start = (count - band_size) // 2
    return tuple(range(start, start + band_size))


def _focus_raw_weights(count: int, mode: str, decay: float) -> Tuple[float, ...]:
    if count <= 0:
        return ()
    if count == 1:
        return (1.0,)
    last = count - 1
    if mode == "top":
        return tuple(
            math.exp(-decay * index / last) for index in range(count)
        )
    if mode == "bottom":
        return tuple(
            math.exp(-decay * (last - index) / last) for index in range(count)
        )
    return tuple(
        math.exp(-decay * abs(2.0 * index / last - 1.0))
        for index in range(count)
    )


def _focus_band_mass(
    count: int,
    mode: str,
    decay: float,
    band: Tuple[int, ...],
) -> float:
    weights = _focus_raw_weights(count, mode, decay)
    total = sum(weights)
    if total <= 0.0:
        return 0.0
    return sum(weights[index] for index in band) / total


def _solve_focus_decay(
    count: int,
    mode: str,
    fraction: float,
    share: float,
) -> float:
    band = focus_band_indices(count, mode, fraction)
    if count <= 1 or not band:
        return 0.0
    share = min(0.999999, max(0.0, share))
    if share <= len(band) / count:
        return 0.0
    low = 0.0
    high = 1.0
    while (
        _focus_band_mass(count, mode, high, band) < share
        and high < 64.0
    ):
        high *= 2.0
    for _ in range(80):
        middle = (low + high) / 2.0
        if _focus_band_mass(count, mode, middle, band) < share:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


@lru_cache(maxsize=64)
def _focus_probabilities_cached(
    count: int,
    mode: str,
    fraction: float,
    share: float,
) -> Tuple[float, ...]:
    if mode == "bottom":
        # Exact mirror image of top: solving decay separately caused
        # float rounding differences and broke symmetry.
        return tuple(
            reversed(_focus_probabilities_cached(count, "top", fraction, share))
        )
    decay = _solve_focus_decay(count, mode, fraction, share)
    weights = _focus_raw_weights(count, mode, decay)
    total = sum(weights)
    return tuple(weight / total for weight in weights)


def focus_probabilities(
    count: int,
    mode: str = "top",
    fraction: Optional[float] = None,
    share: Optional[float] = None,
) -> Tuple[float, ...]:
    """Probability of picking a track by its ranking position.

    ``top``: the higher, the greater the weight; ``bottom``: mirrored;
    ``middle``: highest weight in the middle (Laplace distribution). Weights are
    exponential in the normalized position, and the decay rate is chosen so that
    the ``fraction`` band (e.g. top 1/5) accounts for ``share`` (e.g. 80%) of
    weighted picks. Every weight is positive.
    """
    if mode not in FOCUS_MODES:
        raise ValueError(f"Nieznany tryb Focus: {mode}")
    if count <= 0:
        return ()
    fraction_value = min(
        1.0, max(0.0, float(FOCUS_BAND_FRACTION if fraction is None else fraction))
    )
    share_value = float(FOCUS_BAND_SHARE if share is None else share)
    return _focus_probabilities_cached(
        count, mode, fraction_value, share_value
    )


def _weighted_index(weights: Sequence[float], rng: random.Random) -> int:
    total = sum(weights)
    target = rng.random() * total
    cumulative = 0.0
    for index, weight in enumerate(weights):
        cumulative += weight
        if target < cumulative:
            return index
    return len(weights) - 1


def _choose_focus_pair(
    candidates: Sequence[PairCandidate],
    mode: str,
    both_weighted: bool,
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
) -> Optional[Pair]:
    del pair_count_provider, lookahead
    rng = rng or random.Random()
    unique = _unique_candidates(candidates)
    if len(unique) < 2:
        return None
    ranked = sorted(unique, key=lambda candidate: -candidate.rating)
    probabilities = focus_probabilities(len(ranked), mode)
    excluded = (
        _normalize_pair(*exclude_pair) if exclude_pair is not None else None
    )

    first_index = _weighted_index(probabilities, rng)
    first = ranked[first_index]
    remaining = [
        (candidate, probabilities[index])
        for index, candidate in enumerate(ranked)
        if index != first_index
    ]
    if (
        excluded is not None
        and first.track_key in excluded
        and len(remaining) > 1
    ):
        partner_key = excluded[1] if excluded[0] == first.track_key else excluded[0]
        filtered = [
            (candidate, weight)
            for candidate, weight in remaining
            if candidate.track_key != partner_key
        ]
        if filtered:
            remaining = filtered

    if both_weighted:
        second_index = _weighted_index(
            [weight for _, weight in remaining], rng
        )
        second = remaining[second_index][0]
    else:
        second = rng.choice([candidate for candidate, _ in remaining])
    return _orient_pair(first.track_key, second.track_key, rng)


def _choose_focus_top_both(
    candidates: Sequence[PairCandidate], **kwargs
) -> Optional[Pair]:
    return _choose_focus_pair(candidates, "top", True, **kwargs)


def _choose_focus_top_one(
    candidates: Sequence[PairCandidate], **kwargs
) -> Optional[Pair]:
    return _choose_focus_pair(candidates, "top", False, **kwargs)


def _choose_focus_bottom_both(
    candidates: Sequence[PairCandidate], **kwargs
) -> Optional[Pair]:
    return _choose_focus_pair(candidates, "bottom", True, **kwargs)


def _choose_focus_bottom_one(
    candidates: Sequence[PairCandidate], **kwargs
) -> Optional[Pair]:
    return _choose_focus_pair(candidates, "bottom", False, **kwargs)


def _choose_focus_middle_both(
    candidates: Sequence[PairCandidate], **kwargs
) -> Optional[Pair]:
    return _choose_focus_pair(candidates, "middle", True, **kwargs)


def _choose_focus_middle_one(
    candidates: Sequence[PairCandidate], **kwargs
) -> Optional[Pair]:
    return _choose_focus_pair(candidates, "middle", False, **kwargs)


def round_robin_schedule(track_keys: Sequence[str]) -> Tuple[Pair, ...]:
    """Return all unique pairs of the group in circle-method order.

    For an odd number of tracks a bye is added and skipped in the result;
    every real pair appears exactly once.
    """
    ordered = sorted(dict.fromkeys(track_keys))
    count = len(ordered)
    if count < 2:
        return ()

    participants: List[Optional[str]] = list(ordered)
    if count % 2 == 1:
        participants.append(None)
    participant_count = len(participants)
    rotation = participants
    schedule: List[Pair] = []
    for _ in range(participant_count - 1):
        for index in range(participant_count // 2):
            first = rotation[index]
            second = rotation[participant_count - 1 - index]
            if first is not None and second is not None:
                schedule.append(_normalize_pair(first, second))
        rotation = [rotation[0], rotation[-1], *rotation[1:-1]]
    return tuple(schedule)


def _order_schedule_by_history(
    schedule: Tuple[Pair, ...],
    pair_count_provider: Optional[PairCountProvider],
) -> Tuple[Pair, ...]:
    if pair_count_provider is None or not schedule:
        return schedule
    counts = pair_count_provider(schedule) or {}
    return tuple(
        sorted(
            schedule,
            key=lambda pair: int(counts.get(_normalize_pair(*pair), 0)),
        )
    )


def _select_tournament_tracks(
    candidates: Sequence[PairCandidate], rng: random.Random
) -> frozenset[str]:
    target_count = max(2, int(MINI_TOURNAMENT_TRACK_COUNT))
    ordered = sorted(candidates, key=lambda candidate: candidate.games)
    selected: List[PairCandidate] = []
    index = 0
    while index < len(ordered) and len(selected) < target_count:
        games = ordered[index].games
        end = index
        while end < len(ordered) and ordered[end].games == games:
            end += 1
        tied = ordered[index:end]
        needed = target_count - len(selected)
        if len(tied) > needed:
            selected.extend(rng.sample(tied, needed))
        else:
            selected.extend(tied)
        index = end
    return frozenset(candidate.track_key for candidate in selected)


def _choose_mini_tournament_pair(
    candidates: Sequence[PairCandidate],
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
    state: Optional[MatchmakingState] = None,
) -> Optional[Pair]:
    del lookahead
    rng = rng or random.Random()
    unique = _unique_candidates(candidates)
    if len(unique) < 2:
        return None
    state = state if state is not None else MatchmakingState()
    active_keys = frozenset(candidate.track_key for candidate in unique)
    tournament_keys = state.tournament_track_keys
    tournament_games = max(1, int(MINI_TOURNAMENT_GAMES))

    if (
        tournament_keys is None
        or not tournament_keys <= active_keys
        or state.tournament_schedule is None
        or state.tournament_games_played >= tournament_games
    ):
        tournament_keys = _select_tournament_tracks(unique, rng)
        schedule = round_robin_schedule(sorted(tournament_keys))
        schedule = _order_schedule_by_history(schedule, pair_count_provider)
        state.tournament_track_keys = tournament_keys
        state.tournament_schedule = schedule
        state.tournament_games_played = 0

    schedule = state.tournament_schedule or ()
    if not schedule:
        return None
    index = state.tournament_games_played % len(schedule)
    pair = schedule[index]

    if exclude_pair is not None and len(schedule) > 1:
        excluded = _normalize_pair(*exclude_pair)
        if _normalize_pair(*pair) == excluded:
            # Keep all unique pairs in the cycle, moving
            # the current pair to the end of the schedule.
            schedule = schedule[1:] + schedule[:1]
            state.tournament_schedule = schedule
            pair = schedule[index]

    return _orient_pair(pair[0], pair[1], rng)


BALANCED_MATCHMAKING_METHOD = "balanced"
MINI_TOURNAMENT_METHOD = "mini_tournament"
NEW_TRACKS_METHOD = "new_tracks"
RANDOM_MATCHMAKING_METHOD = "random"
KEEP_ONE_MATCHMAKING_METHOD = "keep_one"
FOCUS_TOP_BOTH_METHOD = "focus_top_both"
FOCUS_TOP_ONE_METHOD = "focus_top_one"
FOCUS_BOTTOM_BOTH_METHOD = "focus_bottom_both"
FOCUS_BOTTOM_ONE_METHOD = "focus_bottom_one"
FOCUS_MIDDLE_BOTH_METHOD = "focus_middle_both"
FOCUS_MIDDLE_ONE_METHOD = "focus_middle_one"
DEFAULT_MATCHMAKING_METHOD = MINI_TOURNAMENT_METHOD
MATCHMAKING_METHODS = {
    MINI_TOURNAMENT_METHOD: MatchmakingMethod(
        key=MINI_TOURNAMENT_METHOD,
        label="Mini-turniej (domyślny)",
        choose=_choose_mini_tournament_pair,
    ),
    NEW_TRACKS_METHOD: MatchmakingMethod(
        key=NEW_TRACKS_METHOD,
        label="Nowe utwory",
        choose=_choose_new_tracks_pair,
    ),
    BALANCED_MATCHMAKING_METHOD: MatchmakingMethod(
        key=BALANCED_MATCHMAKING_METHOD,
        label="Najmniej gier",
        choose=_choose_balanced_pair,
    ),
    KEEP_ONE_MATCHMAKING_METHOD: MatchmakingMethod(
        key=KEEP_ONE_MATCHMAKING_METHOD,
        label="Zachowaj jedno",
        choose=_choose_keep_one_pair,
    ),
    RANDOM_MATCHMAKING_METHOD: MatchmakingMethod(
        key=RANDOM_MATCHMAKING_METHOD,
        label="Losowy",
        choose=_choose_random_pair,
    ),
    FOCUS_TOP_BOTH_METHOD: MatchmakingMethod(
        key=FOCUS_TOP_BOTH_METHOD,
        label="Focus top (oba z rozkładu)",
        choose=_choose_focus_top_both,
    ),
    FOCUS_TOP_ONE_METHOD: MatchmakingMethod(
        key=FOCUS_TOP_ONE_METHOD,
        label="Focus top (jeden + losowy)",
        choose=_choose_focus_top_one,
    ),
    FOCUS_BOTTOM_BOTH_METHOD: MatchmakingMethod(
        key=FOCUS_BOTTOM_BOTH_METHOD,
        label="Focus bottom (oba z rozkładu)",
        choose=_choose_focus_bottom_both,
    ),
    FOCUS_BOTTOM_ONE_METHOD: MatchmakingMethod(
        key=FOCUS_BOTTOM_ONE_METHOD,
        label="Focus bottom (jeden + losowy)",
        choose=_choose_focus_bottom_one,
    ),
    FOCUS_MIDDLE_BOTH_METHOD: MatchmakingMethod(
        key=FOCUS_MIDDLE_BOTH_METHOD,
        label="Focus middle (oba z rozkładu)",
        choose=_choose_focus_middle_both,
    ),
    FOCUS_MIDDLE_ONE_METHOD: MatchmakingMethod(
        key=FOCUS_MIDDLE_ONE_METHOD,
        label="Focus middle (jeden + losowy)",
        choose=_choose_focus_middle_one,
    ),
}


def get_matchmaking_methods() -> Tuple[MatchmakingMethod, ...]:
    """Return all registered matchmaking methods in display order."""
    return tuple(MATCHMAKING_METHODS.values())


def get_matchmaking_method(method_key: str) -> MatchmakingMethod:
    """Return the registered method for key or raise ValueError."""
    try:
        return MATCHMAKING_METHODS[method_key]
    except KeyError as exc:
        raise ValueError(f"Nieznana metoda matchmakingu: {method_key}") from exc


def choose_pair(
    candidates: Sequence[PairCandidate],
    pair_count_provider: Optional[PairCountProvider] = None,
    rng: Optional[random.Random] = None,
    lookahead: int = 2,
    exclude_pair: Optional[Pair] = None,
    method_key: str = DEFAULT_MATCHMAKING_METHOD,
    state: Optional[MatchmakingState] = None,
) -> Optional[Pair]:
    """Choose a pair using the registered matchmaking method."""
    method = get_matchmaking_method(method_key)
    return method.choose(
        candidates,
        pair_count_provider=pair_count_provider,
        rng=rng,
        lookahead=lookahead,
        exclude_pair=exclude_pair,
        **({"state": state} if method_key == MINI_TOURNAMENT_METHOD else {}),
    )
