"""Pure ELO rating math (no I/O)."""

from dataclasses import dataclass
from typing import Optional

from defaults import (
    DRAW_K_MULTIPLIER,
    DRAW_MIN_CHANGE,
    DRAW_MIN_RATING_DIFF,
    INITIAL_RATING,
    K_MID,
    K_OLD,
    K_YOUNG,
    MID_UNTIL,
    MIN_GAMES,
    YOUNG_UNTIL,
)


@dataclass(frozen=True)
class EloConfig:
    """Tunable ELO parameters: starting rating, K-factor thresholds and draw rules."""
    initial_rating: float = INITIAL_RATING
    min_games: int = MIN_GAMES
    k_young: float = K_YOUNG
    k_mid: float = K_MID
    k_old: float = K_OLD
    young_until: int = YOUNG_UNTIL
    mid_until: int = MID_UNTIL
    draw_k_multiplier: float = DRAW_K_MULTIPLIER
    draw_min_rating_diff: int = DRAW_MIN_RATING_DIFF
    draw_min_change: float = DRAW_MIN_CHANGE


@dataclass(frozen=True)
class EloUpdate:
    """Result of one ELO calculation: new ratings, K-factors, expectations and scores."""
    rating_a: float
    rating_b: float
    k_a: float
    k_b: float
    expected_a: float
    expected_b: float
    score_a: float
    score_b: float


def round_rating(rating: float) -> int:
    """ELO as an integer for UI presentation: half away from zero, -0 normalized to 0."""
    value = float(rating)
    #rounded = round(rating, 1)
    rounded = int(value + 0.5) if value >= 0 else int(value - 0.5)
    return 0 if rounded == 0 else rounded


def expected_score(rating_a: float, rating_b: float) -> float:
    """Expected score of track A against B using the standard ELO formula."""
    return 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / 400.0))


def k_factor(games_played: int, config: EloConfig) -> float:
    """K-factor based on the number of games played by the track (before the match)."""
    if games_played < config.young_until:
        return config.k_young
    if games_played < config.mid_until:
        return config.k_mid
    return config.k_old


def _enforce_min_draw_change(
    delta: float,
    minimum: float,
    rating: float,
    opponent_rating: float,
) -> float:
    """Raise |delta| for a draw to the minimum while preserving the change direction."""
    if minimum <= 0 or abs(delta) >= minimum:
        return delta
    if delta > 0:
        return minimum
    if delta < 0:
        return -minimum
    if rating < opponent_rating:
        return minimum
    if rating > opponent_rating:
        return -minimum
    return 0.0


def update_ratings(
    rating_a: float,
    games_a: int,
    rating_b: float,
    games_b: int,
    winner_is_a: Optional[bool],
    config: EloConfig,
) -> EloUpdate:
    """Return new ratings and computation components for a match A vs B.

    For a draw the effective K is multiplied by `draw_k_multiplier`. If the
    difference between ratings rounded as shown in the UI is at least
    `draw_min_rating_diff`, each side changes by at least `draw_min_change`
    (preserving sign: the favorite loses points, the underdog gains them).
    """
    expected_a = expected_score(rating_a, rating_b)
    expected_b = 1.0 - expected_a
    is_draw = winner_is_a is None
    score_a = 0.5 if is_draw else 1.0 if winner_is_a else 0.0
    score_b = 1.0 - score_a
    k_a = k_factor(games_a, config)
    k_b = k_factor(games_b, config)
    if is_draw:
        k_a *= config.draw_k_multiplier
        k_b *= config.draw_k_multiplier
    delta_a = k_a * (score_a - expected_a)
    delta_b = k_b * (score_b - expected_b)
    if is_draw:
        rounded_diff = abs(round_rating(rating_a) - round_rating(rating_b))
        if rounded_diff >= config.draw_min_rating_diff:
            delta_a = _enforce_min_draw_change(
                delta_a, config.draw_min_change, rating_a, rating_b
            )
            delta_b = _enforce_min_draw_change(
                delta_b, config.draw_min_change, rating_b, rating_a
            )
    new_a = rating_a + delta_a
    new_b = rating_b + delta_b
    return EloUpdate(
        rating_a=new_a,
        rating_b=new_b,
        k_a=k_a,
        k_b=k_b,
        expected_a=expected_a,
        expected_b=expected_b,
        score_a=score_a,
        score_b=score_b,
    )
