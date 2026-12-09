"""Reading audio file tags with ``mutagen``, without iTunes.

``TagClient`` is the shared, Qt-free tag client of ADR 001 (D18). It currently reads only: the stream
properties of a file, its pictures and every tag frame, so an application can show what a file carries
besides the fields iTunes displays ("hidden metadata"). Writing tags comes with iLibrarian's editing.

For ``.m4a`` files it also reads two kinds of metadata that are not tags but boxes of the MP4 container:
the file type brands (``ftyp``) and the handler names (``hdlr``). Tools that wrote the file often leave
their name there, such as "ISO Media file produced by Google Inc.".

For ``.mp3`` files it also reads the ID3v1 and APEv2 tags (see ``mp3_extra_tags``) and the encoder named
in the LAME header of the first audio frame.

Supported formats are ``.mp3`` (ID3 tags) and ``.m4a`` (MP4 atoms), the two formats in the library.
"""

import struct
from pathlib import Path

import mutagen
from mutagen.id3 import ID3, Frame
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Tags
from pydantic import BaseModel, Field

from itunes_tools.common.exceptions import AudioFileNotFoundError, TagReadError, UnsupportedAudioFormatError
from itunes_tools.common.image_header import image_dimensions
from itunes_tools.common.mp3_extra_tags import read_apev2, read_id3v1
from itunes_tools.common.mp4_boxes import MP4Handler, read_mp4_boxes
from itunes_tools.common.song_tags import SongTags, song_tags_from_id3, song_tags_from_mp4
from itunes_tools.common.utils import short_sha256

MP3_SUFFIX = ".mp3"
M4A_SUFFIX = ".m4a"

ID3_COMMENT_PREFIX = "COMM"
ID3_PICTURE_PREFIX = "APIC"
MP4_COMMENT_KEY = "©cmt"
MP4_PICTURE_KEY = "covr"
MP4_COVER_MIME_TYPES = {13: "image/jpeg", 14: "image/png"}  # MP4Cover.FORMAT_JPEG, FORMAT_PNG
UNKNOWN_MIME_TYPE = "application/octet-stream"

MAX_DISPLAY_VALUE_LENGTH = 200
"""Longer frame values (lyrics, long comments) are cut off for display."""


class PictureInfo(BaseModel):
    """One picture embedded in an audio file."""

    mime_type: str = Field(description="The image's MIME type as the tag declares it, such as image/jpeg.")
    size_bytes: int = Field(ge=0, description="The size of the image data in bytes.")
    picture_hash: str = Field(description="The first 16 hex digits of the SHA-256 of the image data.")
    width: int | None = Field(description="The width in pixels; None when the image is not PNG or JPEG.")
    height: int | None = Field(description="The height in pixels; None when the image is not PNG or JPEG.")


class TagFrame(BaseModel):
    """One tag frame (ID3) or atom (MP4), as text for display."""

    key: str = Field(description="The frame's key, such as COMM:iTunNORM:eng, PRIV:owner or ----:com.apple.iTunes:x.")
    value: str = Field(description="The value as text: binary data as '<N bytes>', long text cut off.")


class FileInfo(BaseModel):
    """What an audio file says about itself, read without iTunes."""

    path: Path = Field(description="The audio file.")
    format: str = Field(description="The container format: 'MP3' or 'MPEG-4 audio'.")
    song_tags: SongTags = Field(
        default_factory=SongTags, description="The song fields (name, artist...) as the file's tags give them."
    )
    codec: str = Field(description="The audio codec, such as 'AAC LC', 'ALAC' or 'MPEG-1 Layer 3'.")
    bitrate_kbps: int = Field(ge=0, description="The average bitrate in kbit/s.")
    sample_rate_hz: int = Field(ge=0, description="The sample rate in Hz.")
    channels: int = Field(ge=0, description="The number of audio channels.")
    duration_seconds: float = Field(ge=0, description="The duration from the stream headers, in seconds.")
    pictures: list[PictureInfo] = Field(description="Embedded pictures, in tag order.")
    major_brand: str | None = Field(default=None, description="The MP4 major brand, such as 'M4A'; None for MP3.")
    compatible_brands: list[str] = Field(default_factory=list, description="The MP4 compatible brands; empty for MP3.")
    handlers: list[MP4Handler] = Field(default_factory=list, description="The MP4 handler boxes; empty for MP3.")
    comment_frames: list[TagFrame] = Field(description="Comment frames (ID3 COMM, MP4 ©cmt), sorted by key.")
    other_frames: list[TagFrame] = Field(description="Every other frame except pictures, sorted by key.")
    id3v1_fields: list[TagFrame] = Field(
        default_factory=list, description="The MP3's ID3v1 fields, keyed by ID3v2 frame ID (TIT2...); empty for MP4."
    )
    ape_items: list[TagFrame] = Field(default_factory=list, description="The MP3's APEv2 items; empty for MP4.")
    encoder: str | None = Field(
        default=None, description="The encoder and settings from an MP3's LAME header, such as 'LAME 3.99.1+'."
    )


class TagClient:
    """Reads tags and stream properties of ``.mp3`` and ``.m4a`` files with ``mutagen``."""

    def read_file_info(self, path: Path) -> FileInfo:
        """Read a file's stream properties, pictures and tag frames.

        :raises AudioFileNotFoundError: if the file does not exist.
        :raises UnsupportedAudioFormatError: if the file is not ``.mp3`` or ``.m4a``.
        :raises TagReadError: if the file cannot be read or is not a valid file of its format.
        """
        if not path.is_file():
            raise AudioFileNotFoundError(path)
        suffix = path.suffix.lower()
        if suffix == MP3_SUFFIX:
            # load_v1=False: read ID3v1 separately instead of merging its fields into the ID3v2 frames.
            file_info = _read_mp3(path, _open(MP3, path, load_v1=False))
            return _add_mp3_extra_tags(path, file_info)
        if suffix == M4A_SUFFIX:
            file_info = _read_m4a(path, _open(MP4, path))
            return _add_mp4_boxes(path, file_info)
        raise UnsupportedAudioFormatError(path)

    def read_picture(self, path: Path) -> bytes | None:
        """Return the data of the file's first embedded picture, or ``None`` when it has none.

        For showing the artwork of a file that is not in iTunes, so has no ``ArtworkCache`` entry.

        :raises AudioFileNotFoundError: if the file does not exist.
        :raises UnsupportedAudioFormatError: if the file is not ``.mp3`` or ``.m4a``.
        :raises TagReadError: if the file cannot be read or is not a valid file of its format.
        """
        if not path.is_file():
            raise AudioFileNotFoundError(path)
        suffix = path.suffix.lower()
        if suffix == MP3_SUFFIX:
            id3_tags: ID3 | None = _open(MP3, path, load_v1=False).tags
            pictures = id3_tags.getall(ID3_PICTURE_PREFIX) if id3_tags is not None else []
            return pictures[0].data if pictures else None
        if suffix == M4A_SUFFIX:
            mp4_tags: MP4Tags | None = _open(MP4, path).tags
            covers = mp4_tags.get(MP4_PICTURE_KEY) if mp4_tags is not None else None
            return bytes(covers[0]) if covers else None
        raise UnsupportedAudioFormatError(path)


def _open[AudioFile: mutagen.FileType](file_class: type[AudioFile], path: Path, **load_options: bool) -> AudioFile:
    """Open ``path`` with a ``mutagen`` file class, turning its errors into ``TagReadError``.

    :param load_options: Options for the file class's ``load``, such as ``load_v1`` for MP3.
    """
    try:
        return file_class(path, **load_options)
    except (mutagen.MutagenError, OSError) as error:
        raise TagReadError(path, str(error) or type(error).__name__) from error


def _read_mp3(path: Path, audio: MP3) -> FileInfo:
    pictures: list[PictureInfo] = []
    comment_frames: list[TagFrame] = []
    other_frames: list[TagFrame] = []
    tags: ID3 | None = audio.tags
    for key, frame in tags.items() if tags is not None else []:
        if key.startswith(ID3_PICTURE_PREFIX):
            pictures.append(_picture_info(frame.mime, frame.data))
        elif key.startswith(ID3_COMMENT_PREFIX):
            comment_frames.append(TagFrame(key=key, value=_id3_frame_value(frame)))
        else:
            other_frames.append(TagFrame(key=_id3_display_key(key, frame), value=_id3_frame_value(frame)))

    info = audio.info
    return FileInfo(
        path=path,
        format="MP3",
        song_tags=song_tags_from_id3(tags),
        # Version is 1, 2 or 2.5; :g drops the ".0" of the float versions.
        codec=f"MPEG-{info.version:g} Layer {info.layer}",
        bitrate_kbps=round(info.bitrate / 1000),
        sample_rate_hz=info.sample_rate,
        channels=info.channels,
        duration_seconds=info.length,
        pictures=pictures,
        comment_frames=sorted(comment_frames, key=_frame_key),
        other_frames=sorted(other_frames, key=_frame_key),
        encoder=lame_header_text(info.encoder_info, info.encoder_settings),
    )


def lame_header_text(encoder_info: str, encoder_settings: str) -> str | None:
    """Return the encoder and its settings from an MP3's LAME header, or ``None`` when there is none.

    ``mutagen`` reports both as empty strings for files without a LAME header (ffmpeg writes "Lavc"
    instead, which ``mutagen`` ignores).
    """
    text = f"{encoder_info} {encoder_settings}".strip()
    return text or None


def _add_mp3_extra_tags(path: Path, file_info: FileInfo) -> FileInfo:
    """Return ``file_info`` with the MP3's ID3v1 and APEv2 tags.

    :raises TagReadError: if either tag cannot be read.
    """
    try:
        id3v1_fields = read_id3v1(path)
        ape_items = read_apev2(path)
    except (mutagen.MutagenError, OSError) as error:
        raise TagReadError(path, str(error) or type(error).__name__) from error
    return file_info.model_copy(
        update={
            "id3v1_fields": [TagFrame(key=key, value=_display_text(value)) for key, value in id3v1_fields],
            "ape_items": [TagFrame(key=key, value=_display_text(value)) for key, value in ape_items],
        }
    )


def _read_m4a(path: Path, audio: MP4) -> FileInfo:
    pictures: list[PictureInfo] = []
    comment_frames: list[TagFrame] = []
    other_frames: list[TagFrame] = []
    tags: MP4Tags | None = audio.tags
    for key, values in tags.items() if tags is not None else []:
        if key == MP4_PICTURE_KEY:
            for cover in values:
                mime_type = MP4_COVER_MIME_TYPES.get(cover.imageformat, UNKNOWN_MIME_TYPE)
                pictures.append(_picture_info(mime_type, bytes(cover)))
        elif key == MP4_COMMENT_KEY:
            comment_frames.append(TagFrame(key=key, value=_mp4_atom_value(values)))
        else:
            other_frames.append(TagFrame(key=key, value=_mp4_atom_value(values)))

    info = audio.info
    return FileInfo(
        path=path,
        format="MPEG-4 audio",
        song_tags=song_tags_from_mp4(tags),
        codec=info.codec_description or info.codec,
        bitrate_kbps=round(info.bitrate / 1000),
        sample_rate_hz=info.sample_rate,
        channels=info.channels,
        duration_seconds=info.length,
        pictures=pictures,
        comment_frames=sorted(comment_frames, key=_frame_key),
        other_frames=sorted(other_frames, key=_frame_key),
    )


def _picture_info(mime_type: str, data: bytes) -> PictureInfo:
    dimensions = image_dimensions(data)
    width, height = dimensions if dimensions is not None else (None, None)
    return PictureInfo(
        mime_type=mime_type, size_bytes=len(data), picture_hash=short_sha256(data), width=width, height=height
    )


def _add_mp4_boxes(path: Path, file_info: FileInfo) -> FileInfo:
    """Return ``file_info`` with the brands and handler boxes of an MP4 file.

    :raises TagReadError: if the box structure cannot be read.
    """
    try:
        boxes = read_mp4_boxes(path)
    except (mutagen.MutagenError, OSError, struct.error) as error:
        raise TagReadError(path, str(error) or type(error).__name__) from error
    return file_info.model_copy(
        update={
            "major_brand": boxes.major_brand,
            "compatible_brands": boxes.compatible_brands,
            "handlers": boxes.handlers,
        }
    )


def _frame_key(frame: TagFrame) -> str:
    return frame.key


def _id3_display_key(key: str, frame: Frame) -> str:
    """Return a frame's key for display.

    ``mutagen`` keys ``PRIV`` and ``UFID`` frames by owner *and* raw data, which is unreadable, so those
    are shown by owner only.
    """
    owner = getattr(frame, "owner", None)
    if owner is not None:
        return f"{frame.FrameID}:{owner}"
    return key


def _id3_frame_value(frame: Frame) -> str:
    """Return an ID3 frame's value as text: its text, its URL, or the size of its binary data."""
    text = getattr(frame, "text", None)
    if text is not None:
        return _display_text("; ".join(str(item) for item in text))
    url = getattr(frame, "url", None)
    if url is not None:
        return _display_text(url)
    data = getattr(frame, "data", None)
    if isinstance(data, bytes):  # PRIV, GEOB, ...: opaque data, often tracking or purchase records
        return _binary_size(data)
    return _display_text(frame.pprint())


def _mp4_atom_value(values: list | bool) -> str:
    """Return an MP4 atom's values as text, joined with "; ".

    Free-form (``----``) atoms hold bytes: shown as text when they are UTF-8, otherwise by their size.
    Track and disc numbers are (number, total) pairs. Flag atoms (``cpil``, ``pgap``, ``pcst``) are a single
    ``bool`` rather than a list.
    """
    if isinstance(values, bool):
        values = [values]
    parts = []
    for value in values:
        if isinstance(value, bytes):
            try:
                parts.append(value.decode("utf-8"))
            except UnicodeDecodeError:
                parts.append(_binary_size(value))
        elif isinstance(value, tuple):
            parts.append("/".join(str(item) for item in value))
        else:
            parts.append(str(value))
    return _display_text("; ".join(parts))


def _binary_size(data: bytes) -> str:
    return f"<{len(data)} bytes>"


def _display_text(text: str) -> str:
    if len(text) <= MAX_DISPLAY_VALUE_LENGTH:
        return text
    return text[:MAX_DISPLAY_VALUE_LENGTH] + "…"
