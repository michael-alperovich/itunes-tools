"""The queue of songs iLibrarian steps through, and building it from its source (ADR 001, D7).

A queue is a snapshot taken when it is loaded; later changes to its source show only after loading it
again.
"""

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.exceptions import ItunesClientError, TagClientError
from itunes_tools.common.itunes_client import ItunesClient
from itunes_tools.common.models import Song
from itunes_tools.common.song_tags import SongTags
from itunes_tools.common.tags import M4A_SUFFIX, MP3_SUFFIX, TagClient
from itunes_tools.librarian.exceptions import QueueLoadError

FOLDER_QUEUE_SUFFIXES = (M4A_SUFFIX, MP3_SUFFIX)
"""The audio files a folder queue takes, compared in lower case."""


class QueueKind(StrEnum):
    """Where a queue's songs come from."""

    PLAYLIST = "playlist"
    FOLDER = "folder"
    LIBRARY = "library"
    """Library songs with missing or mutated metadata (``library_queue.load_library_queue``)."""


class SongFile(BaseModel):
    """An audio file that is not in iTunes, such as a new song in a folder queue."""

    path: Path = Field(description="The audio file.")
    modified: datetime = Field(description="When the file was last modified, in UTC; folder queues sort by it.")
    tags: SongTags = Field(description="The song fields from the file's tags; empty when they cannot be read.")
    tag_error: str | None = Field(default=None, description="Why the tags cannot be read; None when they were.")

    @property
    def title(self) -> str:
        """The tagged name, or the file name without its extension, as iTunes names an untitled import."""
        return self.tags.name or self.path.stem


type QueueEntry = Song | SongFile
"""One song of a queue: a library song, or a file not in iTunes."""


class SongQueue(BaseModel):
    """The songs to step through, in order, and where they came from."""

    kind: QueueKind = Field(description="The kind of source.")
    name: str = Field(description="The source's name for display, such as the playlist or folder name.")
    songs: list[QueueEntry] = Field(description="The songs in queue order.")


def entry_title(entry: QueueEntry) -> str:
    """Return a queue entry's name for display; a file without a title tag shows its file name."""
    if isinstance(entry, SongFile):
        return entry.title
    return entry.name


def entry_artist(entry: QueueEntry) -> str:
    """Return a queue entry's artist for display; empty when unknown."""
    if isinstance(entry, SongFile):
        return entry.tags.artist
    return entry.artist


def load_playlist_queue(client: ItunesClient, artwork_cache: ArtworkCache, playlist_name: str) -> SongQueue:
    """Build a queue from an iTunes playlist: its songs in playlist order, with their artwork cached.

    Playlists are found by name, which the iTunes library contract keeps unique.

    :raises QueueLoadError: if no playlist has this name, or iTunes cannot be read.
    """
    try:
        playlist_id = client.list_playlists().get(playlist_name)
        if playlist_id is None:
            raise QueueLoadError(f"There is no playlist named {playlist_name!r} in iTunes.")
        playlist = client.get_playlist_by_id(playlist_id)
        artwork_cache.fill(playlist.tracks, client)
    except ItunesClientError as error:
        raise QueueLoadError(f"Cannot load the playlist {playlist_name!r}: {error}") from error
    return SongQueue(kind=QueueKind.PLAYLIST, name=playlist.name, songs=playlist.tracks)


def load_folder_queue(folder: Path, tag_client: TagClient) -> SongQueue:
    """Build a queue from the ``.m4a`` and ``.mp3`` files directly in ``folder``, oldest modified first.

    Subfolders, such as ``__itunes-tools-added__`` where imported files go, are not searched. Files
    modified at the same time keep file name order. Each file's song fields are read from its tags; a file
    whose tags cannot be read is still queued, with empty tags and the reason in ``tag_error``.

    :raises QueueLoadError: if the folder does not exist or cannot be listed.
    """
    if not folder.is_dir():
        raise QueueLoadError(f"There is no folder {str(folder)!r}.")
    try:
        paths = [path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in FOLDER_QUEUE_SUFFIXES]
        modified_times = {path: path.stat().st_mtime for path in paths}
    except OSError as error:
        raise QueueLoadError(f"Cannot read the folder {str(folder)!r}: {error}") from error

    paths.sort(key=lambda path: (modified_times[path], path.name.casefold()))
    song_files = [_read_song_file(path, modified_times[path], tag_client) for path in paths]
    return SongQueue(kind=QueueKind.FOLDER, name=folder.name, songs=song_files)


def _read_song_file(path: Path, modified_time: float, tag_client: TagClient) -> SongFile:
    modified = datetime.fromtimestamp(modified_time, tz=UTC)
    try:
        tags = tag_client.read_file_info(path).song_tags
    except TagClientError as error:
        return SongFile(path=path, modified=modified, tags=SongTags(), tag_error=str(error))
    return SongFile(path=path, modified=modified, tags=tags)
