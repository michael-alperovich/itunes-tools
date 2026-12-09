import pytest

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.exceptions import ItunesComError
from itunes_tools.common.itunes_client import ItunesClient
from itunes_tools.librarian.exceptions import QueueLoadError
from itunes_tools.librarian.song_queue import QueueKind, load_playlist_queue


def test_loads_playlist_songs_in_order_and_caches_their_artwork(
    fake_itunes, make_com_playlist, make_com_track, make_artwork, tmp_path
):
    tracks = [make_com_track(0, 2, name="Second", artworks=[make_artwork()]), make_com_track(0, 1, name="First")]
    fake_itunes.set_playlists(make_com_playlist(9, 9, name="Mix", tracks=tracks))
    fake_itunes.set_library_tracks(*tracks)  # artwork is exported from the library's tracks
    artwork_cache = ArtworkCache(tmp_path)

    queue = load_playlist_queue(ItunesClient(), artwork_cache, "Mix")

    assert queue.kind == QueueKind.PLAYLIST
    assert queue.name == "Mix"
    assert [song.name for song in queue.songs] == ["Second", "First"]
    assert artwork_cache.get_path(queue.songs[0]) is not None


def test_unknown_playlist_name_raises(fake_itunes, make_com_playlist, tmp_path):
    fake_itunes.set_playlists(make_com_playlist(9, 9, name="Mix"))

    with pytest.raises(QueueLoadError, match="no playlist named 'Gone'"):
        load_playlist_queue(ItunesClient(), ArtworkCache(tmp_path), "Gone")


def test_client_errors_are_wrapped_with_their_cause(monkeypatch, tmp_path):
    client = ItunesClient()
    error = ItunesComError("list playlists")

    def failing_list_playlists():
        raise error

    monkeypatch.setattr(client, "list_playlists", failing_list_playlists)

    with pytest.raises(QueueLoadError) as error_info:
        load_playlist_queue(client, ArtworkCache(tmp_path), "Mix")

    assert error_info.value.__cause__ is error
