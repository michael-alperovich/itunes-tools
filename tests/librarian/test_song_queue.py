import os
from datetime import UTC, datetime

import pytest

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.exceptions import ItunesComError, TagReadError
from itunes_tools.common.itunes_client import ItunesClient
from itunes_tools.common.song_tags import SongTags
from itunes_tools.librarian.exceptions import QueueLoadError
from itunes_tools.librarian.song_queue import (
    QueueKind,
    SongFile,
    entry_artist,
    entry_title,
    load_folder_queue,
    load_playlist_queue,
)

# Folder queues sort by date modified; tests set it explicitly as seconds since the epoch.
OLDEST = 1_700_000_000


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


def make_file(folder, name: str, modified: float):
    """Create a placeholder audio file (the fake tag client never opens it) with this date modified."""
    path = folder / name
    path.write_bytes(b"")
    os.utime(path, (modified, modified))
    return path


def test_folder_queue_takes_audio_files_oldest_modified_first(tmp_path, fake_tag_client, make_file_info):
    newest = make_file(tmp_path, "a newest.mp3", OLDEST + 20)
    oldest = make_file(tmp_path, "b oldest.m4a", OLDEST)
    middle = make_file(tmp_path, "c middle.M4A", OLDEST + 10)  # suffixes in any case
    for path in (newest, oldest, middle):
        fake_tag_client.results[path] = make_file_info(path, song_tags=SongTags(name=f"Song {path.stem}"))

    queue = load_folder_queue(tmp_path, fake_tag_client)

    assert queue.kind == QueueKind.FOLDER
    assert queue.name == tmp_path.name
    assert [song.path for song in queue.songs] == [oldest, middle, newest]
    assert queue.songs[0] == SongFile(
        path=oldest, modified=datetime.fromtimestamp(OLDEST, tz=UTC), tags=SongTags(name="Song b oldest")
    )


def test_folder_queue_skips_subfolders_and_other_files(tmp_path, fake_tag_client, make_file_info):
    song = make_file(tmp_path, "song.m4a", OLDEST)
    fake_tag_client.results[song] = make_file_info(song)
    make_file(tmp_path, "cover.jpg", OLDEST)
    make_file(tmp_path, "notes.txt", OLDEST)
    added = tmp_path / "__itunes-tools-added__"
    added.mkdir()
    make_file(added, "imported.m4a", OLDEST)
    (tmp_path / "folder.mp3").mkdir()  # a folder named like an audio file

    queue = load_folder_queue(tmp_path, fake_tag_client)

    assert [song_file.path for song_file in queue.songs] == [song]


def test_files_modified_together_keep_name_order(tmp_path, fake_tag_client, make_file_info):
    paths = [make_file(tmp_path, name, OLDEST) for name in ("B.m4a", "a.m4a", "c.mp3")]
    for path in paths:
        fake_tag_client.results[path] = make_file_info(path)

    queue = load_folder_queue(tmp_path, fake_tag_client)

    assert [song_file.path.name for song_file in queue.songs] == ["a.m4a", "B.m4a", "c.mp3"]


def test_file_with_unreadable_tags_is_queued_with_the_error(tmp_path, fake_tag_client):
    path = make_file(tmp_path, "broken.m4a", OLDEST)
    fake_tag_client.results[path] = TagReadError(path, "not an MP4 file")

    queue = load_folder_queue(tmp_path, fake_tag_client)

    assert queue.songs[0].tags == SongTags()
    assert "not an MP4 file" in queue.songs[0].tag_error


def test_empty_folder_gives_an_empty_queue(tmp_path, fake_tag_client):
    assert load_folder_queue(tmp_path, fake_tag_client).songs == []


def test_missing_folder_raises(tmp_path, fake_tag_client):
    with pytest.raises(QueueLoadError, match="no folder"):
        load_folder_queue(tmp_path / "gone", fake_tag_client)


def test_listing_errors_are_wrapped_with_their_cause(tmp_path, fake_tag_client, monkeypatch):
    error = PermissionError("access denied")

    def failing_iterdir(self):
        raise error

    monkeypatch.setattr(type(tmp_path), "iterdir", failing_iterdir)

    with pytest.raises(QueueLoadError, match="access denied") as error_info:
        load_folder_queue(tmp_path, fake_tag_client)

    assert error_info.value.__cause__ is error


def test_entry_title_and_artist(make_song, tmp_path):
    song = make_song(1, name="Name", artist="Artist")
    untitled = SongFile(path=tmp_path / "Some download.m4a", modified=datetime.now(UTC), tags=SongTags())
    tagged = SongFile(path=tmp_path / "x.mp3", modified=datetime.now(UTC), tags=SongTags(name="Tagged", artist="Band"))

    assert (entry_title(song), entry_artist(song)) == ("Name", "Artist")
    assert (entry_title(untitled), entry_artist(untitled)) == ("Some download", "")
    assert (entry_title(tagged), entry_artist(tagged)) == ("Tagged", "Band")
