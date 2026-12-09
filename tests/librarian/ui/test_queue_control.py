import pytest
from PySide6.QtCore import QModelIndex, Qt

from itunes_tools.librarian.song_queue import QueueKind, SongQueue
from itunes_tools.librarian.ui.queue_control import QueueControl

pytestmark = pytest.mark.usefixtures("qt_application")


@pytest.fixture
def queue(make_song) -> SongQueue:
    songs = [make_song(1, name="Alpha"), make_song(2, name="Beta", artist="Band"), make_song(3, name="Gamma")]
    return SongQueue(kind=QueueKind.PLAYLIST, name="Mix", songs=songs)


def test_empty_control_offers_no_moves():
    control = QueueControl()

    assert control._position_label.text() == "0 / 0"
    assert not control._previous_button.isEnabled()
    assert not control._next_button.isEnabled()
    assert not control._search_edit.isEnabled()


def test_shows_queue_name_and_position(queue):
    control = QueueControl()

    control.set_queue(queue)
    control.set_position(1)

    assert control._name_label.text() == "Mix (playlist)"
    assert control._position_label.text() == "2 / 3"
    assert control._previous_button.isEnabled() and control._next_button.isEnabled()


@pytest.mark.parametrize(("position", "previous_enabled", "next_enabled"), [(0, False, True), (2, True, False)])
def test_buttons_are_disabled_at_the_ends(queue, position, previous_enabled, next_enabled):
    control = QueueControl()
    control.set_queue(queue)

    control.set_position(position)

    assert control._previous_button.isEnabled() == previous_enabled
    assert control._next_button.isEnabled() == next_enabled


def test_buttons_request_neighbouring_positions(queue):
    control = QueueControl()
    control.set_queue(queue)
    control.set_position(1)
    requested = []
    control.positionRequested.connect(requested.append)

    control._previous_button.click()
    control._next_button.click()

    assert requested == [0, 2]


def test_search_finds_songs_by_any_part_of_name_or_artist_and_requests_their_position(queue):
    control = QueueControl()
    control.set_queue(queue)
    requested = []
    control.positionRequested.connect(requested.append)
    completer = control._search_edit.completer()

    completer.setCompletionPrefix("band")
    matches = completer.completionModel()

    assert matches.rowCount() == 1
    assert matches.index(0, 0).data() == "2. Beta – Band"
    completer.activated[QModelIndex].emit(matches.index(0, 0))
    assert requested == [1]


def test_search_is_case_insensitive(queue):
    control = QueueControl()
    control.set_queue(queue)
    completer = control._search_edit.completer()

    completer.setCompletionPrefix("GAMMA")

    assert completer.completionModel().rowCount() == 1
    assert completer.caseSensitivity() == Qt.CaseSensitivity.CaseInsensitive
