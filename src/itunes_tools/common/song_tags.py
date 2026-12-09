"""The song fields iTunes shows (name, artist, album...), read from a file's own tags.

iTunes reads these fields from the tags when it imports a file, so they are what a file not yet in iTunes
would show. ``tags.py`` fills ``FileInfo.song_tags`` with the functions here, one per tag system.
"""

from mutagen.id3 import ID3
from mutagen.mp4 import MP4Tags
from pydantic import BaseModel, Field

ID3_TEXT_FRAMES = {
    "name": "TIT2",
    "artist": "TPE1",
    "album": "TALB",
    "album_artist": "TPE2",
    "genre": "TCON",
}
ID3_YEAR_FRAME = "TDRC"
ID3_TRACK_FRAME = "TRCK"
ID3_DISC_FRAME = "TPOS"

MP4_TEXT_ATOMS = {
    "name": "©nam",
    "artist": "©ART",
    "album": "©alb",
    "album_artist": "aART",
    "genre": "©gen",
}
MP4_YEAR_ATOM = "©day"
MP4_TRACK_ATOM = "trkn"
MP4_DISC_ATOM = "disk"


class SongTags(BaseModel):
    """The iTunes block's fields as a file's tags give them, with ``Song``'s conventions for unset values."""

    name: str = Field(default="", description="The title; empty when not tagged.")
    artist: str = Field(default="", description="The artist; empty when not tagged.")
    album: str = Field(default="", description="The album; empty when not tagged.")
    album_artist: str = Field(default="", description="The album artist; empty when not tagged.")
    genre: str = Field(default="", description="The genre; empty when not tagged.")
    year: int = Field(default=0, ge=0, description="The release year; 0 when not tagged or unreadable.")
    track_number: int = Field(default=0, ge=0, description="The track number; 0 when not tagged or unreadable.")
    disc_number: int = Field(default=0, ge=0, description="The disc number; 0 when not tagged or unreadable.")


def song_tags_from_id3(tags: ID3 | None) -> SongTags:
    """Read the song fields from an MP3's ID3v2 frames.

    Numbers that cannot be read become 0; the raw frame still shows among the file's tag frames.
    """
    if tags is None:
        return SongTags()
    values: dict[str, str | int] = {}
    for field_name, frame_id in ID3_TEXT_FRAMES.items():
        values[field_name] = _id3_text(tags, frame_id)
    values["year"] = leading_number(_id3_text(tags, ID3_YEAR_FRAME)[:4])  # "2001-05-04" -> 2001
    values["track_number"] = leading_number(_id3_text(tags, ID3_TRACK_FRAME))  # "3/12" -> 3
    values["disc_number"] = leading_number(_id3_text(tags, ID3_DISC_FRAME))
    return SongTags.model_validate(values)


def song_tags_from_mp4(tags: MP4Tags | None) -> SongTags:
    """Read the song fields from an ``.m4a`` file's atoms.

    Numbers that cannot be read become 0; the raw atom still shows among the file's tag frames.
    """
    if tags is None:
        return SongTags()
    values: dict[str, str | int] = {}
    for field_name, atom in MP4_TEXT_ATOMS.items():
        values[field_name] = _mp4_text(tags, atom)
    values["year"] = leading_number(_mp4_text(tags, MP4_YEAR_ATOM)[:4])  # "2001-05-04T07:00:00Z" -> 2001
    values["track_number"] = _mp4_pair_first(tags, MP4_TRACK_ATOM)
    values["disc_number"] = _mp4_pair_first(tags, MP4_DISC_ATOM)
    return SongTags.model_validate(values)


def leading_number(text: str) -> int:
    """Return the number before an optional "/total" ("3/12" -> 3), or 0 when there is none."""
    number_text = text.split("/", maxsplit=1)[0].strip()
    return int(number_text) if number_text.isdecimal() else 0


def _id3_text(tags: ID3, frame_id: str) -> str:
    """Return a text frame's first value, or an empty string when the file has no such frame."""
    frame = tags.get(frame_id)
    if frame is None or not frame.text:
        return ""
    return str(frame.text[0])  # TDRC holds an ID3TimeStamp; str() gives its text


def _mp4_text(tags: MP4Tags, atom: str) -> str:
    values = tags.get(atom)
    return str(values[0]) if values else ""


def _mp4_pair_first(tags: MP4Tags, atom: str) -> int:
    """Return the number of a (number, total) atom such as ``trkn``, or 0 when the file has none."""
    values = tags.get(atom)
    if not values or not isinstance(values[0], tuple) or not values[0]:
        return 0
    return max(0, int(values[0][0]))
