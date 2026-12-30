# Playlist ELO sorter

[Polish version](README%20-%20pl.md)

Playlist ELO sorter helps you organize your Spotify playlist according to your preferences. You compare tracks in pairs, choosing the one you like more. The app builds a ranking ([ELO](https://en.wikipedia.org/wiki/Elo_rating_system)), which you can then save to Spotify.

Progress is saved locally after every comparison, so you can stop working and come back to it later.

## Requirements

- Windows and Python 3.11.
- Access to the Spotify API: [Spotify Developer Dashboard](https://developer.spotify.com/dashboard).
- A Spotify Premium account and the Spotify app running on your phone or computer — only if you want to use playback.

Comparing tracks and building the ranking work without Spotify Premium. Updating the playlist on Spotify requires an account with permission to edit playlists.

## First launch

1. Copy `.env.example` and name the copy `.env`.
2. Fill in the Spotify API details in `.env`: `SPOTIPY_CLIENT_ID`, `SPOTIPY_CLIENT_SECRET`, and `SPOTIPY_CLIENT_URL`.
3. Install the dependencies and run the app:

   ```powershell
   python -m pip install -r requirements.txt
   python main.py
   ```

On first launch, a browser window opens where you need to sign in to Spotify and allow the app to access your playlists.

## How to use the app

### 1. Choose a playlist

After startup you will see your playlists. Click **Select** to start sorting the selected playlist. If the list has been updated in the meantime, use the **Refresh** button.

The options above the list are:

- **Pre-sorted** (off by default) — if the playlist has no comparison history yet, gives tracks initial ratings (ELO) according to their order on the playlist. If comparison history already exists for the selected playlist, this option is ignored and the saved ratings are used.
- **Duplicates by name** (on by default) — treats tracks with different Spotify IDs but the same title, artists, and duration as one track. Unchecking groups tracks only by their Spotify ID.
- **Remove missing tracks from database** (off by default) — permanently removes tracks that are no longer on the Spotify playlist from the local database, together with their ratings and comparison history.

Changes to these options apply until the app is closed. Clickable **?** next to each option shows a short description.

The **Search playlists** field lets you find a playlist by part of its name (case-insensitive, with Polish characters supported). `Enter` moves to the next match, and `Shift+Enter` moves to the previous one.

### 2. Compare tracks

In the sorting view you will see two track cards. Choose the one you think is better:

- **Choose** or `←` / `→` — choose the left or right track.
- **Draw** or `↓` — when both tracks are equally good.
- **Undo** or `Ctrl` + `Z` — undo the last comparison.

After each choice, the next pair appears and the ranking is updated immediately.

A draw affects ratings more strongly than in the standard ELO system; when the ratings differ by at least 2 points, the favourite loses at least 1 point and the underdog gains at least 1 point.

**Undo** restores the previous ratings and pair. It works up to 10 minutes after the comparison (configurable in `defaults.py`), as long as both tracks are still on the playlist. You can undo consecutive comparisons as long as they meet these conditions. **Mark for removal** marks are not changed by undo. After a failed attempt, the button is disabled until the next vote. In mini-tournament mode, undo does not restore the tournament schedule, so later pairs may differ.

Each card shows the current ELO and the number of games under the title and duration, e.g. `1500 (5)`.

**Pairing** lets you choose how the next matchups are selected:

- **Mini-tournament (default)** — selects a group of tracks with the fewest games and plays pairs within that group. After the planned number of games it picks a new group; it tries not to repeat pairs when possible.
- **New tracks** — picks a track with the fewest games and a random opponent.
- **Fewest games** — first tracks with the fewest games, then pairs played less often and with similar ELO.
- **Random** — picks pairs at random.
- **Keep one** — keeps one track from the previous pair and randomly picks its next opponent.
- **Focus top / bottom / middle** — prefer tracks from the top, bottom, or middle of the ranking (by default, 1/5 of the list accounts for 80% of weighted picks (configurable in `defaults.py`), but every track has a chance). Each mode has two variants: **both from the distribution** or **one + random**.

The progress bar shows how many tracks have reached the minimum number of comparisons (10 by default). Once the threshold is reached, the **Ready to sort!** status appears — you can keep comparing to refine the results. The percentage only grows until every track reaches the threshold.

The **ELO ranking** panel on the left shows the current order that will be saved to Spotify. The colors mean: green — winner of the last comparison, red — loser, yellow — track with no comparisons, neutral — the rest. Each track shows its full record `ELO (games - W|L|D)`, e.g. `1520 (10 - 4|3|3)` — wins are green, losses red, and draws yellow. In **Pre-sorted** mode, the ranking also shows the position change relative to the start: `+N` (moved up, green), `-N` (moved down, red), `0` (unchanged).

In the ranking panel header there is a **Search tracks** field. Type part of the artist or title (case-insensitive, with Polish characters supported) and press `Enter` to go to the next match; `Shift+Enter` goes to the previous one. Changing the text clears the highlight, and no matches are indicated by a red field border. When the cursor is in the search field, arrows and other shortcuts edit the text and do not vote, draw, or play.

On each card you can check **Mark for removal**. The choice is saved together with your vote or draw; a marked track still takes part in comparisons and its name is struck through in the ranking. It will be removed from the playlist when you update it on Spotify. You can clear marks with the **Reset marks 'for removal'** button.

### 3. Playback (optional)

Each card has playback buttons, and the header contains a shared **Pause** button, the **Auto-pause** option, and the playback status:

- **▶ From 0:00** — start playback from the beginning of the track.
- **▶ From 1:00** — start playback from the first minute (disabled for tracks shorter than 75 seconds).
- **▶ From ¼** — start playback from about one quarter of the track's length.
- **Auto-pause** (on by default) — stops playback after a vote or draw.
- **Pause** or `↑` — manually stop playback.

Spotify must be open on an active device (phone or computer); the app picks the device automatically and remembers the last one. Playback requires a Spotify Premium account.

Classic local files and tracks unavailable in your Spotify market cannot be played through Spotify, and their playback buttons are disabled. Unavailable tracks show a message on the card; you can still compare them and save them to the playlist. Playback errors do not block comparisons.

### 4. Update the playlist on Spotify

When you think the ranking is ready, click **Update on Spotify**. The button is highlighted once the threshold is reached (configurable in `defaults.py`), but you can use it at any time.

- The app orders tracks according to the ranking and removes all occurrences of tracks marked for removal. Duplicate tracks go at the end of the playlist.
- Marked local files and other items that cannot be removed through Spotify stay on the playlist and remain marked — you need to remove them manually.
- Before saving, the app refreshes the playlist and takes changes into account: new tracks get an initial rating, and removed tracks disappear (with **Remove missing tracks from database** enabled, they are also permanently removed from the local database).
- In **Pre-sorted** mode, publishing changes the order on Spotify, but the `+N`/`-N`/`0` indicators still refer to the original starting position.
- Changes apply only to the current playlist.
- After a successful update, the button is disabled until the next comparison; after an error, you can try again right away. While updating, voting, playback, and closing the window are blocked.

### 5. Reset ratings and marks

- **Reset ratings** — starts the ranking from scratch: clears comparison history and restores tracks to their starting state (default or according to playlist order in **Pre-sorted** mode). Before resetting, a backup is created in `data/backups/`. The reset does not change the playlist on Spotify or other playlists.
- **Reset marks 'for removal'** — clears only **Mark for removal** marks on the current playlist. Ratings and comparison history stay unchanged.

If **Auto-pause** is enabled, resetting ratings also stops playback.

### 6. Import comparisons from other playlists

The **Import comparisons from other playlists** button copies comparison results saved for other playlists into the currently open playlist.

- Only comparisons whose both tracks are on the current playlist are copied. Tracks are matched by Spotify ID, aliases, and — when **Duplicates by name** is enabled — by title, artists, and duration.
- The comparison result (winner or draw) is preserved, and the ELO ratings of the current playlist are recalculated from its current values.
- Clicking again does not duplicate comparisons that were already imported. Changes apply only to the current playlist in the local database; the order on Spotify does not change. Before importing new comparisons, a backup is created.
- The button is disabled while publishing.

### 7. Settings and help

- **Open this playlist on startup** — on the next launch, the app opens this playlist immediately, skipping the playlist list. **Back to playlists** returns to the list and turns this option off.
- **EN | PL** — changes the interface language. The app starts in English by default.
- **Tooltips** — enables or disables the hover tooltips shown when you hover the mouse over buttons.
- Clickable **?** next to options and buttons opens a pinned description.

## Keyboard shortcuts

All shortcuts are defined in `ui/shortcuts.py`.

| Shortcut | Action |
|---|---|
| `←` / `→` | Choose the left / right track |
| `↓` | Draw |
| `↑` | Pause playback |
| `Ctrl` + `Z` | Undo the last comparison |
| `Shift` + `←` / `→` | Play the left / right track from 0:00 |
| `Ctrl` + `←` / `→` | Play the left / right track from 1:00 |
| `Alt` + `←` / `→` | Play the left / right track from ¼ of its length |
| `Enter` | In the search field: next match |
| `Shift` + `Enter` | In the search field: previous match |
| `Esc` | Close the pinned **?** description or remove focus from the search field |
| `Ctrl` + `Backspace` / `Delete` | In the search field: delete the word to the left / right |

When the cursor is in the search field, keys edit the text and do not vote, draw, or play.

## Data and progress

Settings, comparison history, backups, and covers are stored in the local database in the `data/` directory. This lets you close the app and continue sorting later.
