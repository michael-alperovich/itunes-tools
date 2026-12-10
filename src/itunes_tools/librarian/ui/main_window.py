"""iLibrarian's main window: one song at a time from a queue (ADR 001).

Top to bottom: the toolbar, the queue control, the metadata status, the player, the song view and the
messages pane. *Load playlist* (UC-9), *Load folder* (UC-10) and *Load library queue* (UC-11) work; the
state file and editing follow in later plans. The warnings panel replaces the messages pane with PR 4.

iTunes work (listing playlists, loading one, re-scanning the library) runs in ``LibrarianItunesWorker`` on
its own thread, one job at a time. The library scan also reads every song's file, in that same thread. File work is local and quick, so it runs here, in the UI thread: reading a song's file when the
song is shown, and reading the tags of a folder's few new songs when the folder is loaded.

The player plays only the current song and stops at its end: its *Next* and *Previous* buttons are
disabled, since the queue control moves between songs.
"""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QInputDialog,
    QMainWindow,
    QPlainTextEdit,
    QScrollArea,
    QStyle,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.logger import get_logger
from itunes_tools.common.tags import TagClient
from itunes_tools.common.widgets.artwork import artwork_pixmap_from_data
from itunes_tools.common.widgets.player import ARTWORK_SIZE as PLAYER_ARTWORK_SIZE
from itunes_tools.common.widgets.player import PlayerWidget
from itunes_tools.librarian.exceptions import LibrarianError
from itunes_tools.librarian.song_details import SongDetails, read_entry_details
from itunes_tools.librarian.song_queue import SongFile, SongQueue, load_folder_queue
from itunes_tools.librarian.ui.itunes_worker import LibrarianItunesWorker
from itunes_tools.librarian.ui.queue_control import QueueControl
from itunes_tools.librarian.ui.song_view import MetadataStatusIndicator, SongView

logger = get_logger(__name__)

MESSAGES_HEIGHT = 90


class MainWindow(QMainWindow):
    # Requests for the worker thread. Emitting a signal queues the call in the worker's event loop;
    # calling the worker's slots directly would run them here, in the UI thread.
    _listPlaylistsRequested = Signal()
    _loadPlaylistRequested = Signal(str)
    _loadLibraryQueueRequested = Signal()

    def __init__(self, artwork_cache: ArtworkCache | None = None, tag_client: TagClient | None = None) -> None:
        """
        :param artwork_cache: The artwork cache; the default folder when ``None``. Tests pass their own.
        :param tag_client: The tag client; a new ``TagClient`` when ``None``. Tests pass a fake.
        """
        super().__init__()
        self.setWindowTitle("iLibrarian")
        self.resize(1400, 800)

        self._artwork_cache = artwork_cache if artwork_cache is not None else ArtworkCache()
        self._tag_client = tag_client if tag_client is not None else TagClient()
        # The queue being stepped through and the 0-based position of the current song in it.
        self._queue: SongQueue | None = None
        self._position = 0
        # True while the worker runs a job; the worker handles one job at a time.
        self._itunes_busy = False
        # Where the folder dialog starts: the last folder loaded, or the dialog's default at first.
        self._last_folder: Path | None = None

        self.queue_control = QueueControl()
        self.status_indicator = MetadataStatusIndicator()
        self.player = PlayerWidget(self._artwork_cache, navigation_enabled=False)
        self.song_view = SongView(self._artwork_cache)

        self._create_toolbar()
        self.setCentralWidget(self._create_central_widget())
        self._connect_widgets()
        self._start_worker()
        self._show_message(
            "Ready. Use 'Load playlist' to step through an iTunes playlist, 'Load folder' for new songs, or "
            "'Load library queue' for library songs to adopt."
        )

    # --- Layout -------------------------------------------------------------------------------------

    def _create_toolbar(self) -> None:
        toolbar = QToolBar("State toolbar", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.addToolBar(toolbar)

        tooltip = "Load an iTunes playlist as the queue of songs to step through"
        self.load_playlist_action = QAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown), "Load playlist", self
        )
        self.load_playlist_action.setToolTip(tooltip)
        self.load_playlist_action.setStatusTip(tooltip)
        self.load_playlist_action.triggered.connect(self._on_load_playlist_triggered)
        toolbar.addAction(self.load_playlist_action)

        tooltip = "Load a folder of new songs (.m4a, .mp3) as the queue, oldest modified first"
        self.load_folder_action = QAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon), "Load folder", self
        )
        self.load_folder_action.setToolTip(tooltip)
        self.load_folder_action.setStatusTip(tooltip)
        self.load_folder_action.triggered.connect(self._on_load_folder_triggered)
        toolbar.addAction(self.load_folder_action)

        tooltip = "Re-scan the iTunes library and queue the songs not managed yet or changed outside iLibrarian"
        self.load_library_queue_action = QAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload), "Load library queue", self
        )
        self.load_library_queue_action.setToolTip(tooltip)
        self.load_library_queue_action.setStatusTip(tooltip)
        self.load_library_queue_action.triggered.connect(self._on_load_library_queue_triggered)
        toolbar.addAction(self.load_library_queue_action)

    def _create_central_widget(self) -> QWidget:
        # The song view scrolls when the window is smaller than its blocks.
        song_scroll_area = QScrollArea()
        song_scroll_area.setWidget(self.song_view)
        song_scroll_area.setWidgetResizable(True)
        song_scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self._messages = QPlainTextEdit()
        self._messages.setReadOnly(True)
        self._messages.setFixedHeight(MESSAGES_HEIGHT)

        layout = QVBoxLayout()
        layout.addWidget(self.queue_control)
        layout.addWidget(self.status_indicator)
        layout.addWidget(self.player)
        layout.addWidget(song_scroll_area, stretch=1)
        layout.addWidget(self._messages)

        central = QWidget()
        central.setLayout(layout)
        return central

    def _connect_widgets(self) -> None:
        self.queue_control.positionRequested.connect(self.show_position)
        self.player.playbackFailed.connect(self._show_message)

    # --- Worker thread ------------------------------------------------------------------------------

    def _start_worker(self) -> None:
        """Create the iTunes worker in its own thread, running for the window's lifetime."""
        self._worker_thread = QThread(self)
        # No parent: an object with a parent cannot be moved to another thread.
        self._worker = LibrarianItunesWorker(self._artwork_cache, self._tag_client)
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.finished.connect(self._worker.deleteLater)

        self._listPlaylistsRequested.connect(self._worker.listPlaylists)
        self._loadPlaylistRequested.connect(self._worker.loadPlaylist)
        self._loadLibraryQueueRequested.connect(self._worker.loadLibraryQueue)
        self._worker.playlistsListed.connect(self._on_playlists_listed)
        self._worker.queueLoaded.connect(self.show_queue)
        self._worker.progress.connect(self._show_message)
        self._worker.failed.connect(self._on_worker_failed)

        self._worker_thread.start()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Stop the player and the worker thread before the window goes away.

        ``quit`` ends the thread's event loop once the current job (if any) has finished.
        """
        self.player.stop()
        self._worker_thread.quit()
        self._worker_thread.wait()
        super().closeEvent(event)

    def _set_itunes_busy(self, busy: bool) -> None:
        """Mark whether a worker job runs, disabling the iTunes actions meanwhile."""
        self._itunes_busy = busy
        self.load_playlist_action.setEnabled(not busy)
        self.load_library_queue_action.setEnabled(not busy)

    @Slot(str)
    def _on_worker_failed(self, message: str) -> None:
        self._show_message(f"Error: {message}")
        self._set_itunes_busy(False)

    # --- Load playlist ------------------------------------------------------------------------------

    @Slot()
    def _on_load_playlist_triggered(self) -> None:
        self._set_itunes_busy(True)  # one job at a time; cleared when the load ends
        self._listPlaylistsRequested.emit()

    @Slot(list)
    def _on_playlists_listed(self, playlist_names: list[str]) -> None:
        playlist_name, accepted = QInputDialog.getItem(self, "Load playlist", "Playlist:", playlist_names, 0, False)
        if not accepted:
            self._show_message("Loading cancelled.")
            self._set_itunes_busy(False)
            return
        self._loadPlaylistRequested.emit(playlist_name)

    # --- Load library queue -------------------------------------------------------------------------

    @Slot()
    def _on_load_library_queue_triggered(self) -> None:
        self._set_itunes_busy(True)  # one job at a time; cleared when the queue arrives or loading fails
        self._loadLibraryQueueRequested.emit()

    # --- Load folder --------------------------------------------------------------------------------

    @Slot()
    def _on_load_folder_triggered(self) -> None:
        start_folder = str(self._last_folder) if self._last_folder is not None else ""
        folder_name = QFileDialog.getExistingDirectory(self, "Load folder of new songs", start_folder)
        if not folder_name:
            self._show_message("Loading cancelled.")
            return
        self.load_folder(Path(folder_name))

    def load_folder(self, folder: Path) -> None:
        """Make the audio files in ``folder`` the queue; an error goes to the messages pane."""
        self._last_folder = folder
        try:
            queue = load_folder_queue(folder, self._tag_client)
        except LibrarianError as error:
            self._show_message(f"Error: {error}")
            return
        self.show_queue(queue)

    # --- Showing the queue --------------------------------------------------------------------------

    @Slot(object)
    def show_queue(self, queue: SongQueue) -> None:
        """Make ``queue`` the current queue and show its first song.

        A queue from the iTunes worker ends its job; a folder queue arrives while the worker is idle.
        """
        self._set_itunes_busy(False)
        self._queue = queue
        self.queue_control.set_queue(queue)
        self.setWindowTitle(f"iLibrarian – {queue.name}")
        self._show_message(f"Loaded {queue.name!r} with {len(queue.songs)} songs.")
        if queue.songs:
            self.show_position(0)
        else:
            self.player.stop()
            self.status_indicator.set_status(None)
            self.song_view.show_details(None)

    @Slot(int)
    def show_position(self, position: int) -> None:
        """Show the song at 0-based ``position`` of the queue and load it into the player, stopped."""
        assert self._queue is not None and 0 <= position < len(self._queue.songs), "the control offers valid moves"
        self._position = position
        details = read_entry_details(self._queue.songs[position], self._tag_client)
        self.queue_control.set_position(position)
        self.status_indicator.set_status(details.status)
        self.song_view.show_details(details)
        self._load_into_player(details)

    def _load_into_player(self, details: SongDetails) -> None:
        """Load a library song, or a file not in iTunes with its own tags and picture, without playing it."""
        song = details.song
        if not isinstance(song, SongFile):
            self.player.load(song)
            return
        artwork = artwork_pixmap_from_data(details.picture_data, PLAYER_ARTWORK_SIZE)
        # New downloads often have no artist or album tag; show only what the file has.
        subtitle = " – ".join(part for part in (song.tags.artist, song.tags.album) if part)
        self.player.load_file(song.path, song.title, subtitle, artwork)

    # --- Messages -----------------------------------------------------------------------------------

    @Slot(str)
    def _show_message(self, message: str) -> None:
        """Append a timestamped line to the messages pane and the log."""
        logger.info(message)
        self._messages.appendPlainText(f"{datetime.now():%H:%M:%S}  {message}")
