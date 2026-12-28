"""Domyślne wartości konfiguracyjne bez zależności od `.env`, Tk ani Spotify.

Wszystkie moduły (ELO, seeding, repozytorium, publisher, UI) korzystają z tych
stałych, żeby wartości startowe i progi nie były powielane w kodzie.
"""

INITIAL_RATING = 1500.0
MIN_GAMES = 10

# Playback "Od 1/4": start od tego procenta dlugosci utworu (floor ms).
PLAY_QUARTER_START_PERCENT = 27

MINI_TOURNAMENT_TRACK_COUNT = 8
MINI_TOURNAMENT_GAMES = MINI_TOURNAMENT_TRACK_COUNT / 2 * 4
KEEP_ONE_PROBABILITY = 1.0

# Tryby Focus: jaka część rankingu (od góry/dołu/środka) ma odpowiadać za
# jaką część ważonych wyborów utworu.
FOCUS_BAND_FRACTION = 0.2
FOCUS_BAND_SHARE = 0.8

K_YOUNG = 40.0
K_MID = 20.0
K_OLD = 10.0
YOUNG_UNTIL = 20
MID_UNTIL = 40

# Remisy: efektywne K = K(games) * DRAW_K_MULTIPLIER. Gdy roznica
# zaokraglonych ratingow (tak jak w UI) jest >= DRAW_MIN_RATING_DIFF,
# zmiana kazdej strony ma co najmniej DRAW_MIN_CHANGE punktu (z zachowaniem znaku).
DRAW_K_MULTIPLIER = 2.0
DRAW_MIN_RATING_DIFF = 2
DRAW_MIN_CHANGE = 1.0

# Dolny limit ratingu startowego przy seedzie pozycyjnym (F9).
SEED_MIN_RATING = 0.0

# Separatory końcowego segmentu tytułu (dywiz, półpauza, pauza) oraz słowa,
# których obecność w takim segmencie albo w nawiasie okrągłym pozwala ukryć
# ten fragment na potrzeby prezentacji (tylko UI; baza zachowuje pełny tytuł).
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
