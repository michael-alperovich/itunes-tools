"""iTunes work for iLibrarian's window, done outside the UI thread.

Like the sorter's worker, ``LibrarianItunesWorker`` lives in its own ``QThread`` and the window talks to
it only through signals (queued connections), so its slots run in the worker thread. The slots only call
processes of ``itunes_tools.librarian`` and turn their results and errors into signals.
"""

from PySide6.QtCore import QObject, Signal, Slot

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.exceptions import ItunesClientError
from itunes_tools.common.itunes_client import ItunesClient
from itunes_tools.common.logger import get_logger
from itunes_tools.common.tags import TagClient
from itunes_tools.librarian.exceptions import LibrarianError
from itunes_tools.librarian.library_queue import load_library_queue
from itunes_tools.librarian.song_queue import load_playlist_queue

logger = get_logger(__name__)


class LibrarianItunesWorker(QObject):
    """Runs iTunes jobs in the thread it was moved to.

    Every job ends with exactly one result signal (``playlistsListed`` or ``queueLoaded``) or ``failed``,
    so the window knows when it may start the next job.

    The ``ItunesClient`` is created on the first job, inside the worker thread, because a client is bound
    to the thread that first uses it.
    """

    playlistsListed = Signal(list)  # list[str], playlist names sorted for display
    queueLoaded = Signal(object)  # SongQueue
    progress = Signal(str)  # a message for the user
    failed = Signal(str)  # a message for the user

    def __init__(self, artwork_cache: ArtworkCache, tag_client: TagClient, parent: QObject | None = None):
        """
        :param tag_client: Reads song files during the library scan. It keeps no state, so the window may
            share its own.
        """
        super().__init__(parent)
        self._artwork_cache = artwork_cache
        self._tag_client = tag_client
        self._client: ItunesClient | None = None

    @Slot()
    def listPlaylists(self) -> None:
        """Emit the names of the iTunes playlists, or ``failed``."""
        self.progress.emit("Reading the playlist list from iTunes…")
        try:
            playlist_names = list(self._get_client().list_playlists())
        except ItunesClientError as error:
            self.failed.emit(str(error))
            return
        except Exception:
            logger.exception("Unexpected error while listing playlists")
            self.failed.emit("Unexpected error while listing playlists; see the log for details.")
            return
        self.playlistsListed.emit(sorted(playlist_names, key=str.casefold))

    @Slot(str)
    def loadPlaylist(self, playlist_name: str) -> None:
        """Build a queue from the named playlist and emit it, or ``failed``."""
        self.progress.emit(f"Loading {playlist_name!r} and its artwork from iTunes…")
        try:
            queue = load_playlist_queue(self._get_client(), self._artwork_cache, playlist_name)
        except LibrarianError as error:
            self.failed.emit(str(error))
            return
        except Exception:
            logger.exception("Unexpected error while loading playlist %r", playlist_name)
            self.failed.emit(f"Unexpected error while loading {playlist_name!r}; see the log for details.")
            return
        self.queueLoaded.emit(queue)

    @Slot()
    def loadLibraryQueue(self) -> None:
        """Re-scan the library, emitting progress messages, and emit the queue of songs to adopt, or ``failed``."""
        try:
            queue = load_library_queue(self._get_client(), self._tag_client, self._artwork_cache, self.progress.emit)
        except LibrarianError as error:
            self.failed.emit(str(error))
            return
        except Exception:
            logger.exception("Unexpected error while loading the library queue")
            self.failed.emit("Unexpected error while loading the library queue; see the log for details.")
            return
        self.queueLoaded.emit(queue)

    def _get_client(self) -> ItunesClient:
        if self._client is None:
            self._client = ItunesClient()
        return self._client
