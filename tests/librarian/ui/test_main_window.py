import os
from pathlib import Path

import pytest

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.song_tags import SongTags
from itunes_tools.librarian.song_queue import QueueKind, SongQueue
from itunes_tools.librarian.ui.main_window import MainWindow

pytestmark = pytest.mark.usefixtures("qt_application")


@pytest.fixture
def window(tmp_path, fake_tag_client):
    window = MainWindow(ArtworkCache(tmp_path), fake_tag_client)
    window.player._volume_slider.setValue(0)
    yield window
    window.close()  # stops the worker thread


@pytest.fixture
def queue(make_song) -> SongQueue:
    songs = [make_song(1, name="First", location=Path(r"D:\Music\1.m4a")), make_song(2, name="Second")]
    return SongQueue(kind=QueueKind.PLAYLIST, name="Mix", songs=songs)


def test_loaded_queue_shows_its_first_song(window, queue, fake_tag_client, make_file_info):
    fake_tag_client.results[Path(r"D:\Music\1.m4a")] = make_file_info(Path(r"D:\Music\1.m4a"))

    window.show_queue(queue)

    assert window.windowTitle() == "iLibrarian – Mix"
    assert window.queue_control._position_label.text() == "1 / 2"
    assert window.song_view.itunes_block.value("Name") == "First"
    assert window.song_view.file_block.value("Codec") == "AAC LC"
    assert "Not managed" in window.status_indicator.text()
    assert window.player.current_song() == queue.songs[0]


def test_moving_shows_the_requested_song_without_playing_it(window, queue):
    window.show_queue(queue)

    window.queue_control.positionRequested.emit(1)

    assert window.queue_control._position_label.text() == "2 / 2"
    assert window.song_view.itunes_block.value("Name") == "Second"
    assert window.song_view.file_block.value("Error") == "iTunes has no file for this song."
    assert window.player.current_song() == queue.songs[1]


def test_player_navigation_is_disabled(window, queue):
    window.show_queue(queue)

    assert not window.player._next_button.isEnabled()
    assert not window.player._previous_button.isEnabled()


def test_empty_queue_shows_nothing(window):
    window.show_queue(SongQueue(kind=QueueKind.PLAYLIST, name="Empty", songs=[]))

    assert window.queue_control._position_label.text() == "0 / 0"
    assert window.status_indicator.text() == ""
    assert window.player.current_song() is None


def test_loaded_folder_shows_its_oldest_file_in_red_and_loads_it_into_the_player(
    window, tmp_path, fake_tag_client, make_file_info
):
    folder = tmp_path / "new songs"
    folder.mkdir()
    for name, modified in (("newer.m4a", 2_000_000_000), ("older.m4a", 1_000_000_000)):
        path = folder / name
        path.write_bytes(b"")
        os.utime(path, (modified, modified))
        fake_tag_client.results[path] = make_file_info(path, song_tags=SongTags(artist=f"Artist of {name}"))

    window.load_folder(folder)

    assert window.windowTitle() == "iLibrarian – new songs"
    assert window.queue_control._position_label.text() == "1 / 2"
    assert window.song_view.itunes_block.value("Name") == "—"
    assert window.song_view.itunes_block.value("Artist") == "Artist of older.m4a"
    assert "Not in iTunes" in window.status_indicator.text()
    assert window.player.current_song() is None  # a file, not an iTunes song
    assert window.player._title_label.text() == "older"  # no title tag: the file name
    assert window.player._play_pause_button.isEnabled()


def test_missing_folder_is_reported(window, tmp_path):
    window.load_folder(tmp_path / "gone")

    assert "Error: There is no folder" in window._messages.toPlainText()
    assert window.queue_control._position_label.text() == "0 / 0"
