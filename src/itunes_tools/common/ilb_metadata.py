"""iLibrarian's custom metadata: versioned JSON stored as a song's whole comment (ADR 001, D4).

This module reads that JSON and computes the hashes that tell whether a song's metadata was changed
outside iLibrarian. Writing it comes with iLibrarian's editing. It is Qt-free and shared, since the
Spotify sync application will read the Spotify link too.

Short keys keep the comment compact: ``{"ilb":1,"h":"…","ph":"…","sp":"…"}``.
"""

import json
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from itunes_tools.common.models import Song
from itunes_tools.common.utils import short_sha256

ILB_METADATA_VERSION = 1
"""The newest schema version this application knows. Comments of a newer version are never overwritten."""


class IlbMetadata(BaseModel):
    """The JSON iLibrarian keeps in a managed song's comment. Fields use the short aliases when serialized."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    # Strict: JSON true would otherwise pass as version 1.
    version: int = Field(alias="ilb", ge=1, strict=True, description="Schema version, starting at 1.")
    metadata_hash: str = Field(alias="h", description="Hash of the hashed fields (HashedFields) at the last save.")
    picture_hash: str = Field(
        default="", alias="ph", description="Hash of the embedded picture's bytes; empty when there is none."
    )
    spotify_track_id: str | None = Field(
        default=None, alias="sp", description="The Spotify track ID (not URL); None when not linked."
    )
    custom: bool = Field(default=False, description="True for songs deliberately not on Spotify.")
    note: str = Field(default="", description="Free-form user comment.")
    dismissed: list[str] = Field(default_factory=list, alias="ack", description="IDs of dismissed yellow warnings.")


class IlbCommentState(StrEnum):
    """What a song's comment holds, as far as iLibrarian is concerned."""

    NOT_MANAGED = "not managed"
    """Empty, not JSON, or not valid iLB metadata."""
    UNKNOWN_VERSION = "unknown version"
    """iLB metadata of a newer version than this application knows; reported and never overwritten."""
    MANAGED = "managed"
    """Valid iLB metadata of a known version."""


class IlbComment(BaseModel):
    """The result of reading a song's comment."""

    state: IlbCommentState
    metadata: IlbMetadata | None = Field(default=None, description="The metadata; set only when MANAGED.")
    version: int | None = Field(default=None, description="The version found; set for MANAGED and UNKNOWN_VERSION.")


def read_ilb_comment(comment: str) -> IlbComment:
    """Read iLB metadata from a song's comment. Never raises: anything unreadable means "not managed"."""
    try:
        data = json.loads(comment)
    except ValueError:  # includes an empty comment
        return IlbComment(state=IlbCommentState.NOT_MANAGED)
    if not isinstance(data, dict):
        return IlbComment(state=IlbCommentState.NOT_MANAGED)

    version = data.get("ilb")
    # bool is an int subclass, but {"ilb": true} is not a version.
    if isinstance(version, int) and not isinstance(version, bool) and version > ILB_METADATA_VERSION:
        return IlbComment(state=IlbCommentState.UNKNOWN_VERSION, version=version)

    try:
        metadata = IlbMetadata.model_validate(data)
    except ValidationError:
        return IlbComment(state=IlbCommentState.NOT_MANAGED)
    return IlbComment(state=IlbCommentState.MANAGED, metadata=metadata, version=metadata.version)


class HashedFields(BaseModel):
    """The song fields covered by the metadata hash (D4). Playlists and the comment are not hashed."""

    name: str
    artist: str
    album: str
    album_artist: str
    year: int
    genre: str
    track_number: int
    disc_number: int
    picture_hash: str

    @classmethod
    def from_song(cls, song: Song, picture_hash: str) -> HashedFields:
        """Take the hashed fields from a song's iTunes metadata and the hash of its embedded picture."""
        return cls(
            name=song.name,
            artist=song.artist,
            album=song.album,
            album_artist=song.album_artist,
            year=song.year,
            genre=song.genre,
            track_number=song.track_number,
            disc_number=song.disc_number,
            picture_hash=picture_hash,
        )


def compute_metadata_hash(fields: HashedFields) -> str:
    """Return the metadata hash: the short SHA-256 of the fields' canonical JSON.

    Canonical JSON: keys sorted, no whitespace, non-ASCII characters kept as UTF-8. Changing this
    changes every stored hash, so it needs a new schema version.
    """
    canonical_json = json.dumps(fields.model_dump(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return short_sha256(canonical_json.encode("utf-8"))
