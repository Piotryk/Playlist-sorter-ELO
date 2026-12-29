import tests  # noqa: F401
import unittest

from spotify_service import build_playlist_items


def track(track_id, name="Song", uri=None, artists=None, images=None, duration_ms=200000, is_local=False):
    return {
        "id": track_id,
        "uri": uri if uri is not None else (f"spotify:track:{track_id}" if track_id else None),
        "name": name,
        "artists": artists if artists is not None else [{"name": "Artist"}],
        "album": {"images": images if images is not None else [{"url": "http://img/front"}]},
        "duration_ms": duration_ms,
        "is_local": is_local,
    }


class PlaylistParsingTest(unittest.TestCase):
    def test_old_and_new_wrapper_formats(self):
        raw = [
            {"track": track("T1", name="Song A", artists=[{"name": "Artist 1"}, {"name": "Artist 2"}], images=[{"url": "http://img/big"}, {"url": "http://img/small"}])},
            {"item": track("T2", name="Song B", artists=[{"name": "Artist 3"}], images=[], duration_ms=50000)},
        ]
        items = build_playlist_items(raw)
        self.assertEqual(len(items), 2)
        first, second = items

        self.assertEqual(first.position, 0)
        self.assertEqual(first.item_key, "T1#1")
        self.assertEqual(first.track_key, "T1")
        self.assertEqual(first.track_id, "T1")
        self.assertEqual(first.uri, "spotify:track:T1")
        self.assertEqual(first.name, "Song A")
        self.assertEqual(first.artists, "Artist 1, Artist 2")
        self.assertEqual(first.image_url, "http://img/big")
        self.assertEqual(first.duration_ms, 200000)
        self.assertFalse(first.is_local)
        self.assertFalse(first.is_duplicate)

        self.assertEqual(second.position, 1)
        self.assertEqual(second.item_key, "T2#1")
        self.assertEqual(second.track_key, "T2")
        self.assertEqual(second.artists, "Artist 3")
        self.assertIsNone(second.image_url)
        self.assertEqual(second.duration_ms, 50000)
        self.assertFalse(second.is_duplicate)

    def test_duplicate_track_ids_are_collapsed(self):
        raw = [
            {"track": track("T1", name="First occurrence")},
            {"track": track("T1", name="Second occurrence")},
            {"track": track("T2", name="Other")},
        ]
        items = build_playlist_items(raw)
        self.assertEqual([it.item_key for it in items], ["T1#1", "T1#2", "T2#1"])
        self.assertEqual([it.track_key for it in items], ["T1", "T1", "T2"])
        self.assertEqual([it.is_duplicate for it in items], [False, True, False])
        self.assertEqual([it.position for it in items], [0, 1, 2])
        self.assertEqual(len({it.item_key for it in items}), 3)

    def test_duplicates_by_name_group_different_ids_with_same_metadata(self):
        raw = [
            {"track": track("T1", name="Song", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T2", name="Song", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T3", name="Other", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T4", name="Song", artists=[{"name": "Artist"}], duration_ms=200001)},
            {"track": track("T5", name="Song", artists=[{"name": "Other"}], duration_ms=200000)},
        ]
        items = build_playlist_items(raw)
        self.assertEqual(
            [it.track_key for it in items],
            ["T1", "T1", "T3", "T4", "T5"],
        )
        self.assertEqual(
            [it.item_key for it in items],
            ["T1#1", "T1#2", "T3#1", "T4#1", "T5#1"],
        )
        self.assertEqual(
            [it.is_duplicate for it in items],
            [False, True, False, False, False],
        )
        duplicate = items[1]
        self.assertEqual(duplicate.track_id, "T2")
        self.assertEqual(duplicate.uri, "spotify:track:T2")
        self.assertEqual(duplicate.alias_track_keys, ("T2",))

    def test_duplicates_by_name_can_be_disabled(self):
        raw = [
            {"track": track("T1", name="Song", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T2", name="Song", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T1", name="Song", artists=[{"name": "Artist"}], duration_ms=200000)},
        ]
        items = build_playlist_items(raw, match_duplicates_by_name=False)
        self.assertEqual(
            [it.track_key for it in items], ["T1", "T2", "T1"]
        )
        self.assertEqual(
            [it.item_key for it in items], ["T1#1", "T2#1", "T1#2"]
        )
        self.assertEqual([it.is_duplicate for it in items], [False, False, True])

    def test_repeated_id_with_changed_metadata_does_not_poison_group(self):
        raw = [
            {"track": track("T1", name="Old", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T1", name="New", artists=[{"name": "Artist"}], duration_ms=200000)},
            {"track": track("T2", name="New", artists=[{"name": "Artist"}], duration_ms=200000)},
        ]
        items = build_playlist_items(raw)
        self.assertEqual([it.track_key for it in items], ["T1", "T1", "T2"])
        self.assertEqual([it.is_duplicate for it in items], [False, True, False])

    def test_placeholder_items_are_not_grouped_by_name(self):
        raw = [
            {"track": {"id": "T1", "uri": "spotify:track:T1", "is_local": False}},
            {"track": {"id": "T2", "uri": "spotify:track:T2", "name": "", "artists": [], "duration_ms": 0}},
            {"track": None},
            {"track": None},
        ]
        items = build_playlist_items(raw)
        self.assertEqual([it.is_duplicate for it in items], [False, False, False, False])
        self.assertNotEqual(items[0].track_key, items[1].track_key)
        self.assertNotEqual(items[2].track_key, items[3].track_key)

    def test_fetch_playlist_forwards_name_duplicate_option(self):
        raw_tracks = [
            track("T1", name="Same", artists=[{"name": "Artist"}], duration_ms=200000),
            track("T2", name="Same", artists=[{"name": "Artist"}], duration_ms=200000),
        ]

        class FakeClient:
            def playlist(self, playlist_id):
                return {"name": "Lista", "snapshot_id": "S"}

            def playlist_items(self, playlist_id, **kwargs):
                return {
                    "items": [{"track": item} for item in raw_tracks],
                    "next": None,
                    "total": 2,
                }

        service = SpotifyService.__new__(SpotifyService)
        service._client = FakeClient()
        enabled = service.fetch_playlist("PL1")
        disabled = service.fetch_playlist(
            "PL1", match_duplicates_by_name=False
        )
        self.assertEqual(
            [(it.track_key, it.is_duplicate) for it in enabled.items],
            [("T1", False), ("T1", True)],
        )
        self.assertEqual(
            [(it.track_key, it.is_duplicate) for it in disabled.items],
            [("T1", False), ("T2", False)],
        )

    def test_local_track_has_local_key_no_cover_and_name(self):
        local_uri = "spotify:local:Artist:Album:Local%20Title:180"
        local = track(
            None,
            name="Local Title",
            uri=local_uri,
            artists=[{"name": "Local Artist"}],
            images=[{"url": "http://should/not/be/used"}],
            duration_ms=180000,
            is_local=True,
        )
        items = build_playlist_items([
            {"track": local},
            {"track": local},
            {"track": track("T1")},
        ])
        first, second, third = items
        self.assertTrue(first.is_local)
        self.assertEqual(first.track_key, "local:" + local_uri)
        self.assertEqual(first.item_key, "local:" + local_uri + "#1")
        self.assertIsNone(first.track_id)
        self.assertEqual(first.uri, local_uri)
        self.assertEqual(first.name, "Local Title")
        self.assertEqual(first.artists, "Local Artist")
        self.assertIsNone(first.image_url)
        self.assertEqual(first.duration_ms, 180000)
        self.assertFalse(first.is_duplicate)
        self.assertTrue(second.is_duplicate)
        self.assertEqual(second.track_key, first.track_key)
        self.assertEqual(second.item_key, "local:" + local_uri + "#2")
        self.assertEqual(third.track_key, "T1")

    def test_missing_fields_use_fallbacks(self):
        raw = [
            {"track": {"id": "T1", "uri": "spotify:track:T1", "is_local": False}},
            {"track": {"id": "T2", "uri": "spotify:track:T2", "name": "", "artists": [], "album": None, "duration_ms": "bad"}},
        ]
        items = build_playlist_items(raw)
        self.assertEqual(items[0].name, "")
        self.assertEqual(items[0].artists, "")
        self.assertEqual(items[0].primary_artist, "")
        self.assertIsNone(items[0].image_url)
        self.assertEqual(items[0].duration_ms, 0)
        self.assertEqual(items[1].name, "")
        self.assertEqual(items[1].artists, "")
        self.assertEqual(items[1].primary_artist, "")
        self.assertEqual(items[1].duration_ms, 0)

    def test_primary_artist_keeps_commas_and_uses_first_api_artist(self):
        raw = [
            {
                "track": {
                    "id": "T1",
                    "uri": "spotify:track:T1",
                    "name": "See You Again",
                    "artists": [{"name": "Tyler, The Creator"}],
                    "duration_ms": 200000,
                }
            },
            {
                "track": {
                    "id": "T2",
                    "uri": "spotify:track:T2",
                    "name": "Boogie Wonderland",
                    "artists": [
                        {"name": "Earth, Wind & Fire"},
                        {"name": "The Emotions"},
                    ],
                    "duration_ms": 200000,
                }
            },
        ]
        items = build_playlist_items(raw)
        self.assertEqual(items[0].artists, "Tyler, The Creator")
        self.assertEqual(items[0].primary_artist, "Tyler, The Creator")
        self.assertEqual(items[1].artists, "Earth, Wind & Fire, The Emotions")
        self.assertEqual(items[1].primary_artist, "Earth, Wind & Fire")

    def test_unavailable_item_does_not_crash_and_keeps_position(self):
        raw = [
            {"track": track("T1", name="First", duration_ms=100000)},
            {},
            {"track": None},
            {"track": track("T2", name="Second", duration_ms=200000)},
        ]
        items = build_playlist_items(raw)
        self.assertEqual(len(items), 4)
        self.assertEqual([it.position for it in items], [0, 1, 2, 3])
        self.assertEqual(items[0].track_key, "T1")
        self.assertEqual(items[3].track_key, "T2")
        self.assertEqual(items[1].name, "")
        self.assertEqual(items[2].name, "")
        self.assertTrue(items[1].track_key.startswith("unavailable:"))
        self.assertTrue(items[2].track_key.startswith("unavailable:"))
        self.assertIsNone(items[1].uri)
        self.assertIsNone(items[2].uri)
        self.assertEqual(len({it.item_key for it in items}), 4)

    def test_wrapper_level_is_local_is_honored(self):
        raw = [{"is_local": True, "track": {"name": "Local", "uri": "spotify:local:X:Y:Z:10", "duration_ms": 10000}}]
        items = build_playlist_items(raw)
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0].is_local)
        self.assertEqual(items[0].track_key, "local:spotify:local:X:Y:Z:10")
        self.assertEqual(items[0].artists, "")
        self.assertEqual(items[0].primary_artist, "")
        self.assertIsNone(items[0].image_url)

    def test_local_file_episode_uses_show_name_and_episode_image(self):
        raw = [
            {
                "track": {
                    "id": "EP1",
                    "uri": "spotify:episode:EP1",
                    "name": "Norweski Ogrodnik",
                    "type": "episode",
                    "duration_ms": 361395,
                    "artists": None,
                    "images": [{"url": "http://img/episode"}, {"url": "http://img/small"}],
                    "show": {
                        "name": "Local Files",
                        "publisher": "Piotryk",
                        "images": [{"url": "http://img/show"}],
                    },
                }
            },
            {
                "track": {
                    "id": "EP2",
                    "uri": "spotify:episode:EP2",
                    "name": "Podcast Odcinek",
                    "type": "episode",
                    "duration_ms": 1000,
                    "show": {
                        "name": "",
                        "publisher": "Wydawca",
                        "images": [{"url": "http://img/show2"}],
                    },
                }
            },
            {
                "track": {
                    "id": "EP3",
                    "uri": "spotify:episode:EP3",
                    "name": "Bez show",
                    "type": "episode",
                    "duration_ms": 1000,
                }
            },
        ]
        items = build_playlist_items(raw)
        first, second, third = items
        self.assertEqual(first.track_key, "EP1")
        self.assertEqual(first.uri, "spotify:episode:EP1")
        self.assertEqual(first.artists, "Local Files")
        self.assertEqual(first.primary_artist, "Local Files")
        self.assertEqual(first.image_url, "http://img/episode")
        self.assertFalse(first.is_local)
        self.assertEqual(first.duration_ms, 361395)
        self.assertEqual(second.artists, "Wydawca")
        self.assertEqual(second.primary_artist, "Wydawca")
        self.assertEqual(second.image_url, "http://img/show2")
        self.assertEqual(third.artists, "")
        self.assertEqual(third.primary_artist, "")
        self.assertIsNone(third.image_url)

    def test_episode_with_artists_keeps_them_and_album_images_win(self):
        raw = [
            {
                "track": {
                    "id": "EP4",
                    "uri": "spotify:episode:EP4",
                    "name": "Z Artysta",
                    "type": "episode",
                    "artists": [{"name": "Gosc"}],
                    "images": [{"url": "http://img/ep"}],
                    "show": {"name": "Show", "images": [{"url": "http://img/show"}]},
                }
            },
            {
                "track": {
                    "id": "T1",
                    "uri": "spotify:track:T1",
                    "name": "Song",
                    "artists": [{"name": "Artist"}],
                    "album": {"images": []},
                    "images": [{"url": "http://img/track"}],
                }
            },
        ]
        items = build_playlist_items(raw)
        self.assertEqual(items[0].artists, "Gosc")
        self.assertEqual(items[0].image_url, "http://img/ep")
        self.assertEqual(items[1].artists, "Artist")
        self.assertEqual(items[1].image_url, "http://img/track")

    def test_relinked_track_uses_linked_from_as_identity_and_keeps_alias(self):
        relinked = track("RELINKED", name="Inis Mona")
        relinked["linked_from"] = {
            "id": "ORIGINAL",
            "uri": "spotify:track:ORIGINAL",
        }
        relinked["is_playable"] = True
        relinked_without_uri = track("RELINKED2", name="Only ID")
        relinked_without_uri["linked_from"] = {"id": "ORIGINAL2"}

        items = build_playlist_items(
            [
                {"track": relinked},
                {"track": track("ORIGINAL", name="Inis Mona")},
                {"track": relinked_without_uri},
                {"track": track("OTHER")},
            ]
        )

        first, duplicate, derived_uri, other = items
        self.assertEqual(first.track_key, "ORIGINAL")
        self.assertEqual(first.track_id, "ORIGINAL")
        self.assertEqual(first.uri, "spotify:track:ORIGINAL")
        self.assertEqual(first.alias_track_keys, ("RELINKED",))
        self.assertIs(first.is_playable, True)
        self.assertEqual(duplicate.track_key, "ORIGINAL")
        self.assertEqual(duplicate.item_key, "ORIGINAL#2")
        self.assertTrue(duplicate.is_duplicate)
        self.assertEqual(derived_uri.track_key, "ORIGINAL2")
        self.assertEqual(derived_uri.uri, "spotify:track:ORIGINAL2")
        self.assertEqual(derived_uri.alias_track_keys, ("RELINKED2",))
        self.assertEqual(other.alias_track_keys, ())

    def test_parses_playability_and_restriction_reason(self):
        unavailable = track("T1")
        unavailable["is_playable"] = False
        unavailable["restrictions"] = {"reason": "market"}
        available = track("T2")
        available["is_playable"] = True
        wrapper_level = {"is_playable": False, "restrictions": {"reason": "Market"}}
        wrapper_level["track"] = track("T3")

        items = build_playlist_items(
            [
                {"track": unavailable},
                {"track": available},
                wrapper_level,
                {"track": track("T4")},
            ]
        )

        self.assertIs(items[0].is_playable, False)
        self.assertEqual(items[0].restriction_reason, "market")
        self.assertIs(items[1].is_playable, True)
        self.assertIsNone(items[1].restriction_reason)
        self.assertIs(items[2].is_playable, False)
        self.assertEqual(items[2].restriction_reason, "market")
        self.assertIsNone(items[3].is_playable)
        self.assertIsNone(items[3].restriction_reason)


from spotify_service import SpotifyService, build_playlist_summaries


class FakeLibraryClient:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def current_user_playlists(self, limit, offset):
        self.calls.append(("first", limit, offset))
        return self.pages[0]

    def next(self, page):
        self.calls.append(("next",))
        index = self.pages.index(page) + 1
        return self.pages[index] if index < len(self.pages) else None


class PlaylistSummaryParsingTest(unittest.TestCase):
    def test_parses_name_count_owner_and_cover(self):
        raw = [
            {
                "id": "PL1",
                "name": "Moja lista",
                "tracks": {"total": 42},
                "owner": {"display_name": "Piotr", "id": "piotr"},
                "images": [{"url": "http://img/big"}, {"url": "http://img/small"}],
            },
            {
                "id": "PL2",
                "name": "",
                "tracks": {"total": "7"},
                "owner": {"id": "other"},
                "images": [],
            },
        ]
        summaries = build_playlist_summaries(raw)
        self.assertEqual(len(summaries), 2)
        first, second = summaries
        self.assertEqual(first.playlist_id, "PL1")
        self.assertEqual(first.name, "Moja lista")
        self.assertEqual(first.track_count, 42)
        self.assertEqual(first.owner, "Piotr")
        self.assertEqual(first.image_url, "http://img/big")
        self.assertEqual(second.playlist_id, "PL2")
        self.assertEqual(second.name, "PL2")
        self.assertEqual(second.track_count, 7)
        self.assertEqual(second.owner, "other")
        self.assertIsNone(second.image_url)

    def test_missing_fields_and_invalid_items_are_tolerated(self):
        add = {
            "id": "PL_ADD",
            "name": "Discover",
            "items": {"total": 10},
            "owner": {"display_name": "Spotify"},
        }
        summaries = build_playlist_summaries(
            [None, "junk", {"name": "no id"}, add]
        )
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        self.assertEqual(summary.playlist_id, "PL_ADD")
        self.assertEqual(summary.track_count, 10)
        self.assertIsNone(summary.image_url)

    def test_service_paginates_playlists(self):
        page1 = {
            "items": [{"id": "PL1", "name": "Pierwsza", "tracks": {"total": 2}}],
            "next": "http://next",
            "total": 2,
        }
        page2 = {
            "items": [{"id": "PL2", "name": "Druga", "tracks": {"total": 3}}],
            "next": None,
            "total": 2,
        }
        service = SpotifyService.__new__(SpotifyService)
        service._client = FakeLibraryClient([page1, page2])
        events = []
        result = service.list_user_playlists(
            on_progress=lambda loaded, total: events.append((loaded, total))
        )
        self.assertEqual([p.playlist_id for p in result], ["PL1", "PL2"])
        self.assertEqual(service._client.calls, [("first", 50, 0), ("next",)])
        self.assertEqual(events, [(0, 2), (1, 2), (2, 2)])

    def test_service_playlist_progress_total_comes_only_from_api(self):
        page1 = {
            "items": [{"id": "PL1", "name": "Pierwsza"}],
            "next": "http://next",
        }
        page2 = {
            "items": [{"id": "PL2", "name": "Druga"}],
            "next": None,
        }
        service = SpotifyService.__new__(SpotifyService)
        service._client = FakeLibraryClient([page1, page2])
        events = []
        service.list_user_playlists(
            on_progress=lambda loaded, total: events.append((loaded, total))
        )
        self.assertEqual(events, [(0, None), (1, None), (2, None)])

    def test_fetch_playlist_reports_loaded_and_total_items(self):
        class FakePlaylistClient:
            def __init__(self):
                self.pages = [
                    {
                        "items": [
                            {"track": {"id": "T1", "uri": "spotify:track:T1", "name": "A"}},
                            {"track": {"id": "T2", "uri": "spotify:track:T2", "name": "B"}},
                        ],
                        "next": "http://next",
                        "total": 3,
                    },
                    {
                        "items": [
                            {"track": {"id": "T3", "uri": "spotify:track:T3", "name": "C"}}
                        ],
                        "next": None,
                        "total": 3,
                    },
                ]
                self.calls = []

            def playlist(self, playlist_id):
                self.calls.append(("meta", playlist_id))
                return {
                    "name": "Moja lista",
                    "snapshot_id": "SNAP",
                    "tracks": {"total": 3},
                }

            def playlist_items(self, playlist_id, **kwargs):
                self.calls.append(("items", playlist_id, kwargs.get("offset")))
                return self.pages[0]

            def next(self, page):
                index = self.pages.index(page) + 1
                return self.pages[index] if index < len(self.pages) else None

        service = SpotifyService.__new__(SpotifyService)
        service._client = FakePlaylistClient()
        events = []
        data = service.fetch_playlist(
            "PL1",
            on_progress=lambda loaded, total: events.append((loaded, total)),
        )
        self.assertEqual(data.name, "Moja lista")
        self.assertEqual([item.track_key for item in data.items], ["T1", "T2", "T3"])
        self.assertEqual(events, [(0, 3), (2, 3), (3, 3)])

    def test_fetch_playlist_progress_falls_back_to_items_total(self):
        class FakeClient:
            def playlist(self, playlist_id):
                return {"name": "Bez tracks.total", "snapshot_id": None}

            def playlist_items(self, playlist_id, **kwargs):
                return {
                    "items": [{"track": {"id": "T1", "name": "A"}}],
                    "next": None,
                    "total": 1,
                }

        service = SpotifyService.__new__(SpotifyService)
        service._client = FakeClient()
        events = []
        service.fetch_playlist(
            "PL1",
            on_progress=lambda loaded, total: events.append((loaded, total)),
        )
        self.assertEqual(events, [(0, None), (1, 1)])

    def test_fetch_playlist_passes_user_market_and_parses_playability(self):
        class FakeClient:
            def __init__(self):
                self.pages = [
                    {
                        "items": [
                            {
                                "track": {
                                    "id": "T1",
                                    "uri": "spotify:track:T1",
                                    "name": "Unavailable",
                                    "is_playable": False,
                                    "restrictions": {"reason": "market"},
                                }
                            }
                        ],
                        "next": "http://next?market=PL",
                        "total": 2,
                        "market": "PL",
                    },
                    {
                        "items": [
                            {
                                "track": {
                                    "id": "T2",
                                    "uri": "spotify:track:T2",
                                    "name": "Available",
                                    "is_playable": True,
                                }
                            }
                        ],
                        "next": None,
                        "total": 2,
                    },
                ]
                self.me_calls = 0
                self.items_calls = []
                self.next_pages = []

            def me(self):
                self.me_calls += 1
                return {"country": "pl"}

            def playlist(self, playlist_id):
                return {
                    "name": "Lista",
                    "snapshot_id": "SNAP",
                    "tracks": {"total": 2},
                }

            def playlist_items(self, playlist_id, **kwargs):
                self.items_calls.append(kwargs)
                return self.pages[0]

            def next(self, page):
                self.next_pages.append(page)
                index = self.pages.index(page) + 1
                return self.pages[index] if index < len(self.pages) else None

        client = FakeClient()
        service = SpotifyService.__new__(SpotifyService)
        service._client = client
        data = service.fetch_playlist("PL1")

        self.assertEqual(client.me_calls, 1)
        self.assertEqual(len(client.items_calls), 1)
        self.assertEqual(client.items_calls[0]["market"], "PL")
        self.assertEqual(len(client.next_pages), 1)
        self.assertEqual(
            [(item.track_key, item.is_playable, item.restriction_reason) for item in data.items],
            [("T1", False, "market"), ("T2", True, None)],
        )
        # The playback cache is already filled with playlist data.
        self.assertIn("spotify:track:T1", service._playability_cache)
        self.assertIsNone(service._playability_cache["spotify:track:T2"])

    def test_fetch_playlist_without_market_signal_does_not_fail(self):
        class FakeClient:
            def me(self):
                raise RuntimeError("profile unavailable")

            def playlist(self, playlist_id):
                return {"name": "Lista", "snapshot_id": None}

            def playlist_items(self, playlist_id, **kwargs):
                self.kwargs = kwargs
                return {
                    "items": [{"track": {"id": "T1", "name": "A"}}],
                    "next": None,
                    "total": 1,
                }

        client = FakeClient()
        service = SpotifyService.__new__(SpotifyService)
        service._client = client
        data = service.fetch_playlist("PL1")

        self.assertNotIn("market", client.kwargs)
        self.assertIsNone(data.items[0].is_playable)



if __name__ == "__main__":
    unittest.main()
