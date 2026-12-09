import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.common.ilb_metadata import read_ilb_comment
from itunes_tools.common.mp4_boxes import MP4Handler
from itunes_tools.common.song_tags import SongTags
from itunes_tools.common.tags import PictureInfo, TagFrame
from itunes_tools.librarian.song_details import MetadataStatus, SongDetails
from itunes_tools.librarian.song_queue import SongFile
from itunes_tools.librarian.ui.song_view import (
    MetadataStatusIndicator,
    SongView,
    file_values,
    format_duration,
    frames_text,
    picture_text,
    song_artwork_pixmap,
)

pytestmark = pytest.mark.usefixtures("qt_application")

LOCATION = Path(r"D:\Music\Song.m4a")


def make_details(song, file_info=None, file_error=None, status=MetadataStatus.GREY, computed_hash=None):
    return SongDetails(
        song=song,
        file_info=file_info,
        file_error=file_error,
        ilb=read_ilb_comment(song.comment),
        computed_hash=computed_hash,
        status=status,
    )


def test_shows_itunes_and_file_blocks(tmp_path, make_song, make_file_info):
    song = make_song(1, name="Song", artist="Artist", duration=215, location=LOCATION)
    file_info = make_file_info(
        LOCATION,
        picture_hashes=["abc"],
        comment_frames=[TagFrame(key="©cmt", value="old comment")],
        other_frames=[TagFrame(key="----:com.apple.iTunes:iTunSMPB", value="0000")],
    )
    view = SongView(ArtworkCache(tmp_path))

    view.show_details(make_details(song, file_info=file_info))

    assert view.itunes_block.value("Name") == "Song"
    assert view.itunes_block.value("Duration") == "3:35"
    assert view.itunes_block.value("Year") == "—"  # 0 means not set
    assert view.file_block.value("Codec") == "AAC LC"
    assert view.file_block.value("Bitrate") == "256 kbps"
    assert view.file_block.value("Pictures") == "1: image/jpeg 600×600 (1 KB)"
    assert view.frames_box.toPlainText() == "©cmt = old comment\n----:com.apple.iTunes:iTunSMPB = 0000"
    assert view.ilb_block.value("Metadata") == "not managed"


def test_shows_mp4_brands_and_handlers(make_file_info):
    file_info = make_file_info(
        LOCATION,
        major_brand="M4A",
        compatible_brands=["isom", "mp42"],
        handlers=[
            MP4Handler(path="moov.trak.mdia.hdlr", handler_type="soun", name="ISO Media file produced by Google Inc."),
            MP4Handler(path="moov.udta.meta.hdlr", handler_type="mdir", name=""),
        ],
    )

    values = file_values(file_info)

    assert values["Brands"] == "M4A (compatible: isom, mp42)"
    assert values["Handlers"] == "soun: ISO Media file produced by Google Inc.\nmdir: —"


def test_shows_mp3_encoder_and_id3v1_and_apev2_after_other_frames(make_file_info):
    file_info = make_file_info(
        Path(r"D:\Music\Song.mp3"),
        format="MP3",
        encoder="LAME 3.99.1+",
        other_frames=[TagFrame(key="TIT2", value="Title")],
        id3v1_fields=[TagFrame(key="COMM", value="Downloaded via example")],
        ape_items=[TagFrame(key="Comment", value="(myzuka.ru)")],
    )

    assert file_values(file_info)["Encoder"] == "LAME 3.99.1+"
    assert frames_text(file_info) == ("TIT2 = Title\nID3v1 COMM = Downloaded via example\nAPEv2 Comment = (myzuka.ru)")


def test_hides_brands_and_handlers_of_mp3_files(make_file_info):
    values = file_values(make_file_info(Path(r"D:\Music\Song.mp3"), format="MP3"))

    assert "Brands" not in values
    assert "Handlers" not in values


def test_picture_without_known_size_shows_type_and_bytes():
    picture = PictureInfo(mime_type="image/gif", size_bytes=2048, picture_hash="x", width=None, height=None)

    assert picture_text(picture) == "image/gif (2 KB)"


def test_shows_file_error_instead_of_file_info(tmp_path, make_song):
    view = SongView(ArtworkCache(tmp_path))

    view.show_details(make_details(make_song(1, location=LOCATION), file_error="The audio file is gone"))

    assert view.file_block.value("File") == str(LOCATION)
    assert view.file_block.value("Error") == "The audio file is gone"
    assert view.frames_box.toPlainText() == ""


def test_shows_managed_ilb_metadata(tmp_path, make_song):
    comment = json.dumps({"ilb": 1, "h": "stored", "sp": "spotify-id", "note": "live version"})
    song = make_song(1, comment=comment)
    view = SongView(ArtworkCache(tmp_path))

    view.show_details(make_details(song, status=MetadataStatus.YELLOW, computed_hash="current"))

    assert view.ilb_block.value("Metadata") == "managed, version 1"
    assert view.ilb_block.value("Spotify") == "spotify-id"
    assert view.ilb_block.value("Note") == "live version"
    assert view.ilb_block.value("Stored hash") == "stored"
    assert view.ilb_block.value("Current hash") == "current"


def test_custom_song_without_spotify_link(tmp_path, make_song):
    view = SongView(ArtworkCache(tmp_path))

    view.show_details(make_details(make_song(1, comment='{"ilb":1,"h":"x","custom":true}')))

    assert view.ilb_block.value("Spotify") == "custom (not on Spotify)"


def test_status_indicator_names_the_status():
    indicator = MetadataStatusIndicator()

    indicator.set_status(MetadataStatus.GREEN)

    assert "Managed and intact" in indicator.text()
    assert indicator.toolTip() == "Metadata status: green"


@pytest.mark.parametrize(("seconds", "expected"), [(0, "0:00"), (59.6, "1:00"), (215, "3:35")])
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected


def make_file_details(path, tags, file_info=None, file_error=None, picture_data=None):
    song_file = SongFile(path=path, modified=datetime(2026, 12, 1, tzinfo=UTC), tags=tags)
    return SongDetails(
        song=song_file,
        file_info=file_info,
        file_error=file_error,
        ilb=read_ilb_comment(""),
        computed_hash=None,
        status=MetadataStatus.RED,
        picture_data=picture_data,
    )


def test_file_not_in_itunes_shows_its_own_tags(tmp_path, make_file_info):
    path = tmp_path / "new.m4a"
    tags = SongTags(name="Снег", artist="Band", year=2024, track_number=3)
    view = SongView(ArtworkCache(tmp_path))

    view.show_details(make_file_details(path, tags, file_info=make_file_info(path, duration_seconds=235.9)))

    assert view.itunes_block.value("Name") == "Снег"
    assert view.itunes_block.value("Artist") == "Band"
    assert view.itunes_block.value("Album") == "—"
    assert view.itunes_block.value("Year") == "2024"
    assert view.itunes_block.value("Track") == "3"
    assert view.itunes_block.value("Duration") == "3:56"  # the file's own duration
    assert view.itunes_block.value("Date added") == "not in iTunes"
    assert view.file_block.value("File") == str(path)
    assert view.ilb_block.value("Metadata") == "not managed"


def test_unreadable_file_not_in_itunes_shows_its_path_and_error(tmp_path):
    path = tmp_path / "broken.m4a"
    view = SongView(ArtworkCache(tmp_path))

    view.show_details(make_file_details(path, SongTags(), file_error="Cannot read it"))

    assert view.itunes_block.value("Duration") == "—"
    assert view.file_block.value("File") == str(path)
    assert view.file_block.value("Error") == "Cannot read it"


def test_file_not_in_itunes_shows_its_embedded_picture(tmp_path):
    image = QImage(10, 10, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    assert image.save(str(tmp_path / "cover.png"))
    details = make_file_details(tmp_path / "new.m4a", SongTags(), picture_data=(tmp_path / "cover.png").read_bytes())

    pixmap = song_artwork_pixmap(ArtworkCache(tmp_path), details, 20)

    assert pixmap.toImage().pixelColor(10, 10) == QColor("red")
