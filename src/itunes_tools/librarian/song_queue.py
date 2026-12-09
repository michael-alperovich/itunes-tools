"""The queue of songs iLibrarian steps through, and building it from its source (ADR 001, D7).

A queue is a snapshot taken when it is loaded; later changes to its source show only after loading it
again.
"""

from enum import StrEnum

from pydantic import BaseModel, Field

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.exceptions import ItunesClientError
from itunes_tools.common.itunes_client import ItunesClient
from itunes_tools.common.models import Song
from itunes_tools.librarian.exceptions import QueueLoadError


class QueueKind(StrEnum):
    """Where a queue's songs come from. Folders and the library queue follow with UC-10 and UC-11."""

    PLAYLIST = "playlist"


class SongQueue(BaseModel):
    """The songs to step through, in order, and where they came from."""

    kind: QueueKind = Field(description="The kind of source.")
    name: str = Field(description="The source's name for display, such as the playlist name.")
    songs: list[Song] = Field(description="The songs in queue order.")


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
