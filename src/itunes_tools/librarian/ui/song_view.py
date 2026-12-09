"""The read-only song view: artwork, iTunes, file info and iLB blocks, and the metadata status indicator.

The widgets only display a ``SongDetails``; reading the file and working out the status is done by
``read_song_details``.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.ilb_metadata import IlbComment, IlbCommentState
from itunes_tools.common.models import Song
from itunes_tools.common.song_tags import SongTags
from itunes_tools.common.tags import FileInfo, PictureInfo
from itunes_tools.common.widgets.artwork import artwork_pixmap_from_data, load_artwork_pixmap
from itunes_tools.librarian.song_details import MetadataStatus, SongDetails
from itunes_tools.librarian.song_queue import SongFile

ARTWORK_SIZE = 300
FRAMES_BOX_HEIGHT = 160
NOT_SET = "—"
NOT_IN_ITUNES = "not in iTunes"

STATUS_COLORS = {
    MetadataStatus.RED: "#d32f2f",
    MetadataStatus.GREY: "#9e9e9e",
    MetadataStatus.YELLOW: "#f9a825",
    MetadataStatus.GREEN: "#2e7d32",
}
STATUS_TEXTS = {
    MetadataStatus.RED: "Not in iTunes",
    MetadataStatus.GREY: "Not managed: no valid iLB metadata",
    MetadataStatus.YELLOW: "Changed outside iLibrarian",
    MetadataStatus.GREEN: "Managed and intact",
}

ITUNES_ROWS = ["Name", "Artist", "Album", "Album artist", "Year", "Genre", "Track", "Disc", "Duration", "Date added"]
FILE_ROWS = [
    "File",
    "Format",
    "Brands",
    "Handlers",
    "Codec",
    "Encoder",
    "Bitrate",
    "Sample rate",
    "Channels",
    "Duration",
    "Pictures",
    "Error",
]
ILB_ROWS = ["Metadata", "Spotify", "Note", "Dismissed", "Stored hash", "Current hash", "Picture hash"]


class MetadataStatusIndicator(QLabel):
    """The metadata status (M): a coloured dot and its meaning (ADR 001, D5)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.set_status(None)

    def set_status(self, status: MetadataStatus | None) -> None:
        if status is None:
            self.clear()
            self.setToolTip("")
            return
        color = STATUS_COLORS[status]
        self.setText(f'<span style="color:{color}; font-size:large">●</span> {STATUS_TEXTS[status]}')
        self.setToolTip(f"Metadata status: {status}")


class InfoBlock(QGroupBox):
    """A titled block of read-only rows, each a label and a selectable value."""

    def __init__(self, title: str, row_names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self._layout = QFormLayout(self)
        self._value_labels: dict[str, QLabel] = {}
        for row_name in row_names:
            value_label = QLabel()
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value_label.setWordWrap(True)
            # Ignored width: a long value without spaces (a file path) is cut off instead of widening the
            # block; its tooltip shows all of it.
            value_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._layout.addRow(f"{row_name}:", value_label)
            self._value_labels[row_name] = value_label

    def set_values(self, values: dict[str, str]) -> None:
        """Show the given values; rows not in ``values`` are hidden, so a block shows only what applies."""
        for row_name, value_label in self._value_labels.items():
            value = values.get(row_name)
            self._layout.setRowVisible(value_label, value is not None)
            value_label.setText(value or "")
            value_label.setToolTip(value or "")

    def value(self, row_name: str) -> str:
        """Return the text shown in a row; for tests and for copying."""
        return self._value_labels[row_name].text()


class SongView(QWidget):
    """All metadata of one song, in blocks side by side: artwork, iTunes, file info and iLB."""

    def __init__(self, artwork_cache: ArtworkCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._artwork_cache = artwork_cache

        self._artwork_label = QLabel()
        self._artwork_label.setFixedSize(ARTWORK_SIZE, ARTWORK_SIZE)
        self._artwork_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        artwork_block = QGroupBox("Artwork")
        QVBoxLayout(artwork_block).addWidget(self._artwork_label)

        self.itunes_block = InfoBlock("iTunes", ITUNES_ROWS)
        self.file_block = InfoBlock("File info", FILE_ROWS)
        # Every tag frame besides the fields above: comments, tracking data, encoder settings...
        self.frames_box = QPlainTextEdit()
        self.frames_box.setReadOnly(True)
        self.frames_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.frames_box.setFixedHeight(FRAMES_BOX_HEIGHT)
        self.frames_box.setToolTip(
            "Comment frames first, then every other tag frame except pictures, then ID3v1 and APEv2 tags"
        )
        file_column = QVBoxLayout()
        file_column.addWidget(self.file_block)
        file_column.addWidget(QLabel("Tag frames:"))
        file_column.addWidget(self.frames_box)
        file_column.addStretch()
        self.ilb_block = InfoBlock("iLibrarian", ILB_ROWS)

        layout = QHBoxLayout(self)
        layout.addWidget(artwork_block, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.itunes_block, stretch=1, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(file_column, stretch=1)
        layout.addWidget(self.ilb_block, stretch=1, alignment=Qt.AlignmentFlag.AlignTop)

        self.show_details(None)

    def show_details(self, details: SongDetails | None) -> None:
        """Show a song's details, or empty blocks when ``details`` is ``None``."""
        self.setEnabled(details is not None)
        if details is None:
            self._artwork_label.clear()
            self.itunes_block.set_values({})
            self.file_block.set_values({})
            self.frames_box.clear()
            self.ilb_block.set_values({})
            return

        self._artwork_label.setPixmap(song_artwork_pixmap(self._artwork_cache, details, ARTWORK_SIZE))
        self.itunes_block.set_values(itunes_values(details))
        if details.file_info is not None:
            self.file_block.set_values(file_values(details.file_info))
            self.frames_box.setPlainText(frames_text(details.file_info))
        else:
            location = details.song.path if isinstance(details.song, SongFile) else details.song.location
            self.file_block.set_values(
                {"File": str(location) if location is not None else NOT_SET, "Error": details.file_error or ""}
            )
            self.frames_box.clear()
        self.ilb_block.set_values(ilb_values(details.ilb, details.computed_hash))


def song_artwork_pixmap(artwork_cache: ArtworkCache, details: SongDetails, size: int) -> QPixmap:
    """Return the artwork of a library song from the artwork cache, or of a file from its embedded picture."""
    if isinstance(details.song, SongFile):
        return artwork_pixmap_from_data(details.picture_data, size)
    return load_artwork_pixmap(artwork_cache, details.song, size)


def itunes_values(details: SongDetails) -> dict[str, str]:
    """Return the iTunes block's rows: a library song's iTunes fields, or a new file's own tags.

    For a file not in iTunes, the duration is the file's and *Date added* says it is not in iTunes.
    Unset numbers (0) and texts show as a dash.
    """
    song = details.song
    if isinstance(song, SongFile):
        fields: Song | SongTags = song.tags
        file_info = details.file_info
        duration = format_duration(file_info.duration_seconds) if file_info is not None else NOT_SET
        date_added = NOT_IN_ITUNES
    else:
        fields = song
        duration = format_duration(song.duration)
        date_added = f"{song.date_added.astimezone():%Y-%m-%d %H:%M}"
    return {
        "Name": fields.name or NOT_SET,
        "Artist": fields.artist or NOT_SET,
        "Album": fields.album or NOT_SET,
        "Album artist": fields.album_artist or NOT_SET,
        "Year": str(fields.year) if fields.year else NOT_SET,
        "Genre": fields.genre or NOT_SET,
        "Track": str(fields.track_number) if fields.track_number else NOT_SET,
        "Disc": str(fields.disc_number) if fields.disc_number else NOT_SET,
        "Duration": duration,
        "Date added": date_added,
    }


def file_values(file_info: FileInfo) -> dict[str, str]:
    """Return the file info block's rows. Brands and handlers exist only for MP4 files; MP3 files hide them."""
    pictures = ", ".join(picture_text(picture) for picture in file_info.pictures)
    values = {
        "File": str(file_info.path),
        "Format": file_info.format,
        "Codec": file_info.codec,
        "Bitrate": f"{file_info.bitrate_kbps} kbps",
        "Sample rate": f"{file_info.sample_rate_hz} Hz",
        "Channels": str(file_info.channels),
        "Duration": format_duration(file_info.duration_seconds),
        "Pictures": f"{len(file_info.pictures)}: {pictures}" if pictures else "none",
    }
    if file_info.major_brand is not None:
        values["Brands"] = f"{file_info.major_brand} (compatible: {', '.join(file_info.compatible_brands) or NOT_SET})"
    if file_info.encoder is not None:
        values["Encoder"] = file_info.encoder
    if file_info.handlers:
        # One line per handler box: its type and the name its writer chose, such as "soun: SoundHandler".
        values["Handlers"] = "\n".join(
            f"{handler.handler_type}: {handler.name or NOT_SET}" for handler in file_info.handlers
        )
    return values


def picture_text(picture: PictureInfo) -> str:
    """Return a picture as "image/png 600×600 (636 KB)"; the size is left out when it is unknown."""
    dimensions = f" {picture.width}×{picture.height}" if picture.width is not None else ""
    return f"{picture.mime_type}{dimensions} ({picture.size_bytes / 1024:.0f} KB)"


def frames_text(file_info: FileInfo) -> str:
    """Return the tag frames as ``key = value`` lines.

    Comment frames come first, then the other frames, then an MP3's ID3v1 and APEv2 tags, whose keys are
    prefixed with their tag system ("ID3v1 TIT2", "APEv2 Comment").
    """
    lines = [f"{frame.key} = {frame.value}" for frame in file_info.comment_frames + file_info.other_frames]
    lines += [f"ID3v1 {field.key} = {field.value}" for field in file_info.id3v1_fields]
    lines += [f"APEv2 {item.key} = {item.value}" for item in file_info.ape_items]
    return "\n".join(lines)


def ilb_values(ilb: IlbComment, computed_hash: str | None) -> dict[str, str]:
    """Return the iLB block's rows: only the state unless the song is managed."""
    if ilb.state == IlbCommentState.UNKNOWN_VERSION:
        return {"Metadata": f"version {ilb.version}, newer than this application knows"}
    if ilb.state == IlbCommentState.NOT_MANAGED or ilb.metadata is None:
        return {"Metadata": "not managed"}

    metadata = ilb.metadata
    if metadata.spotify_track_id is not None:
        spotify = metadata.spotify_track_id
    elif metadata.custom:
        spotify = "custom (not on Spotify)"
    else:
        spotify = "unknown"
    return {
        "Metadata": f"managed, version {metadata.version}",
        "Spotify": spotify,
        "Note": metadata.note or NOT_SET,
        "Dismissed": ", ".join(metadata.dismissed) or NOT_SET,
        "Stored hash": metadata.metadata_hash,
        "Current hash": computed_hash or NOT_SET,
        "Picture hash": metadata.picture_hash or NOT_SET,
    }


def format_duration(seconds: float) -> str:
    """Return a duration as ``m:ss``, rounded to whole seconds."""
    minutes, whole_seconds = divmod(round(seconds), 60)
    return f"{minutes}:{whole_seconds:02d}"
