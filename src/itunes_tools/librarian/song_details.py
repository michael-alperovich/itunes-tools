"""Everything iLibrarian shows about one song, and its metadata status (ADR 001, D4 and D5)."""

from enum import StrEnum

from pydantic import BaseModel, Field

from itunes_tools.common.exceptions import TagClientError
from itunes_tools.common.ilb_metadata import (
    HashedFields,
    IlbComment,
    IlbCommentState,
    compute_metadata_hash,
    read_ilb_comment,
)
from itunes_tools.common.models import Song
from itunes_tools.common.tags import FileInfo, TagClient
from itunes_tools.librarian.song_queue import QueueEntry, SongFile


class MetadataStatus(StrEnum):
    """The metadata status indicator (M) of D5."""

    RED = "red"
    """Not in iTunes: a file from a folder queue (UC-10)."""
    GREY = "grey"
    """In iTunes, without valid iLB metadata: not managed."""
    YELLOW = "yellow"
    """In iTunes, managed, but the metadata hash does not match: changed outside iLibrarian."""
    GREEN = "green"
    """In iTunes, managed and intact."""


class SongDetails(BaseModel):
    """A song's iTunes metadata (or a new file's own tags), its file's properties and tags, its iLB metadata
    and its status."""

    song: QueueEntry = Field(description="The library song, or the file not in iTunes.")
    file_info: FileInfo | None = Field(description="What the file says; None when it cannot be read.")
    file_error: str | None = Field(description="Why the file cannot be read; None when it was read.")
    ilb: IlbComment = Field(description="The iLB metadata read from the song's comment.")
    computed_hash: str | None = Field(description="The metadata hash of the current values; None when not managed.")
    status: MetadataStatus = Field(description="The metadata status indicator.")
    picture_data: bytes | None = Field(
        default=None,
        description="The embedded picture of a file not in iTunes; None for library songs, whose artwork is "
        "in the artwork cache, and for files without a picture.",
    )


def read_entry_details(entry: QueueEntry, tag_client: TagClient) -> SongDetails:
    """Read the details of any queue entry: a library song or a file not in iTunes."""
    if isinstance(entry, SongFile):
        return read_song_file_details(entry, tag_client)
    return read_song_details(entry, tag_client)


def read_song_file_details(song_file: SongFile, tag_client: TagClient) -> SongDetails:
    """Read a file that is not in iTunes. Its status is always red (D5) and it has no iLB metadata yet.

    A file that cannot be read is reported in ``file_error``, not raised, so the song can still be shown.
    """
    file_info: FileInfo | None = None
    file_error: str | None = None
    picture_data: bytes | None = None
    try:
        file_info = tag_client.read_file_info(song_file.path)
        picture_data = tag_client.read_picture(song_file.path)
    except TagClientError as error:
        file_error = str(error)
    return SongDetails(
        song=song_file,
        file_info=file_info,
        file_error=file_error,
        ilb=read_ilb_comment(""),
        computed_hash=None,
        status=MetadataStatus.RED,
        picture_data=picture_data,
    )


def read_song_details(song: Song, tag_client: TagClient) -> SongDetails:
    """Read a library song's file and iLB metadata and work out its metadata status.

    A file that cannot be read is reported in ``file_error``, not raised, so the song can still be shown.

    The hash covers the iTunes fields and the hash of the file's first picture. When the file cannot be
    read, the stored picture hash stands in for it, so the other fields are still verified; the missing
    file is a warning of its own (D14).
    """
    file_info: FileInfo | None = None
    file_error: str | None = None
    if song.location is None:
        file_error = "iTunes has no file for this song."
    else:
        try:
            file_info = tag_client.read_file_info(song.location)
        except TagClientError as error:
            file_error = str(error)

    ilb = read_ilb_comment(song.comment)
    if ilb.state != IlbCommentState.MANAGED:
        return SongDetails(
            song=song,
            file_info=file_info,
            file_error=file_error,
            ilb=ilb,
            computed_hash=None,
            status=MetadataStatus.GREY,
        )

    stored = ilb.metadata
    assert stored is not None, "MANAGED comments always carry their metadata"
    if file_info is None:
        picture_hash = stored.picture_hash
    elif file_info.pictures:
        picture_hash = file_info.pictures[0].picture_hash
    else:
        picture_hash = ""
    computed_hash = compute_metadata_hash(HashedFields.from_song(song, picture_hash))
    status = MetadataStatus.GREEN if computed_hash == stored.metadata_hash else MetadataStatus.YELLOW
    return SongDetails(
        song=song,
        file_info=file_info,
        file_error=file_error,
        ilb=ilb,
        computed_hash=computed_hash,
        status=status,
    )
