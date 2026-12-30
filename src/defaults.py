"""Default configuration values with no dependency on `.env`, Tk or Spotify.

All modules (ELO, seeding, repository, publisher, UI) use these constants
so starting values and thresholds are not duplicated in code.
"""

INITIAL_RATING = 1500.0
MIN_GAMES = 20

# "From 1/4" playback: start at this percentage of track length (floor ms).
PLAY_QUARTER_START_PERCENT = 27

# Playback offsets: "From 1:00" seek target and the minimum track length
# that allows it (unknown length, i.e. duration_ms <= 0, is allowed).
PLAY_FROM_START_MS = 0
PLAY_FROM_MINUTE_MS = 60_000
MIN_TRACK_DURATION_FOR_MINUTE_SEEK_MS = 75_000

# Repeated votes within this many seconds are ignored (double-click guard).
VOTE_DEBOUNCE_SECONDS = 0.15

MINI_TOURNAMENT_TRACK_COUNT = 8
MINI_TOURNAMENT_GAMES = MINI_TOURNAMENT_TRACK_COUNT / 2 * 4
KEEP_ONE_PROBABILITY = 1.0

# Focus modes: which part of the ranking (top/bottom/middle) should account for
# which share of weighted track picks.
FOCUS_BAND_FRACTION = 0.2
FOCUS_BAND_SHARE = 0.8

K_YOUNG = 40.0
K_MID = 20.0
K_OLD = 10.0
YOUNG_UNTIL = 15
MID_UNTIL = 30

# Draws: effective K = K(games) * DRAW_K_MULTIPLIER. When the difference
# of rounded ratings (as shown in the UI) is >= DRAW_MIN_RATING_DIFF,
# each side changes by at least DRAW_MIN_CHANGE points (preserving sign).
DRAW_K_MULTIPLIER = 1.5
DRAW_MIN_RATING_DIFF = 2
DRAW_MIN_CHANGE = 1.0

# Undo: the latest comparison can be undone only within this many minutes.
UNDO_WINDOW_MINUTES = 10

# Lower bound for the initial rating in positional seeding (F9).
SEED_MIN_RATING = 0.0

# Separators of a trailing title segment (hyphen, en dash, em dash) and words
# whose presence in such a segment or in parentheses allows hiding
# that fragment for presentation (UI only; the database keeps the full title).
TITLE_SANITIZE_DASHES = (" - ", " – ", " — ")
TITLE_SANITIZE_WORDS = (
    "edit",
    "remix",
    "remaster",
    "remastered",
    "feat",
    "feat.",
    "version",
    "mix",
)
