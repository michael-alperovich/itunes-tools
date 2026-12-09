import shutil
from pathlib import Path

import pytest
from mutagen.apev2 import APEv2
from mutagen.id3 import APIC, COMM, ID3, PRIV, TIT2, WXXX
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

from itunes_tools.common.exceptions import AudioFileNotFoundError, TagReadError, UnsupportedAudioFormatError
from itunes_tools.common.mp4_boxes import MP4Handler
from itunes_tools.common.song_tags import SongTags
from itunes_tools.common.tags import (
    MAX_DISPLAY_VALUE_LENGTH,
    PictureInfo,
    TagClient,
    TagFrame,
    lame_header_text,
)
from itunes_tools.common.utils import short_sha256

DATA_FOLDER = Path(__file__).parent.parent / "data"
# Just enough of each format's header to read the dimensions: JPEG 640 x 480, PNG 600 x 600.
JPEG_BYTES = b"\xff\xd8" + b"\xff\xc0\x00\x11\x08\x01\xe0\x02\x80" + b"\x00" * 12
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00\x00\x02\x58" * 2 + b"\x08\x06\x00\x00\x00"


@pytest.fixture
def mp3_path(tmp_path: Path) -> Path:
    """A copy of the silent MP3 fixture, without tags, that the test may tag."""
    return Path(shutil.copy(DATA_FOLDER / "silence.mp3", tmp_path / "song.mp3"))


@pytest.fixture
def m4a_path(tmp_path: Path) -> Path:
    """A copy of the silent AAC fixture, without tags, that the test may tag."""
    return Path(shutil.copy(DATA_FOLDER / "silence.m4a", tmp_path / "song.m4a"))


def test_reads_mp3_stream_properties(mp3_path):
    info = TagClient().read_file_info(mp3_path)

    assert info.path == mp3_path
    assert info.format == "MP3"
    assert info.codec == "MPEG-1 Layer 3"
    assert info.bitrate_kbps == 128
    assert info.sample_rate_hz == 44100
    assert info.channels == 2
    assert info.duration_seconds == pytest.approx(1, abs=0.1)
    assert (info.pictures, info.comment_frames, info.other_frames) == ([], [], [])
    assert (info.major_brand, info.compatible_brands, info.handlers) == (None, [], [])


def test_reads_m4a_stream_properties(m4a_path):
    info = TagClient().read_file_info(m4a_path)

    assert info.format == "MPEG-4 audio"
    assert info.codec == "AAC LC"
    assert info.sample_rate_hz == 44100
    assert info.channels == 2
    assert info.duration_seconds == pytest.approx(1, abs=0.1)
    assert (info.pictures, info.comment_frames, info.other_frames) == ([], [], [])


def test_reads_m4a_brands_and_handler_boxes(m4a_path):
    # The fixture was written by ffmpeg, which names its audio handler "SoundHandler".
    info = TagClient().read_file_info(m4a_path)

    assert info.major_brand == "M4A"
    assert info.compatible_brands == ["M4A", "isom", "iso2"]
    assert info.handlers == [
        MP4Handler(path="moov.trak.mdia.hdlr", handler_type="soun", name="SoundHandler"),
        MP4Handler(path="moov.udta.meta.hdlr", handler_type="mdir", name=""),
    ]


def test_sorts_mp3_frames_into_pictures_comments_and_others(mp3_path):
    tags = ID3()
    tags.add(TIT2(encoding=3, text=["Title"]))
    tags.add(COMM(encoding=3, lang="eng", desc="iTunNORM", text=["0000 0001"]))
    tags.add(COMM(encoding=3, lang="eng", desc="", text=["Downloaded from somewhere"]))
    tags.add(PRIV(owner="www.amazon.com", data=b"\x00\x01\x02"))
    tags.add(WXXX(encoding=3, desc="", url="https://example.com"))
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=JPEG_BYTES))
    tags.save(mp3_path)

    info = TagClient().read_file_info(mp3_path)

    assert info.pictures == [
        PictureInfo(
            mime_type="image/jpeg",
            size_bytes=len(JPEG_BYTES),
            picture_hash=short_sha256(JPEG_BYTES),
            width=640,
            height=480,
        )
    ]
    assert info.comment_frames == [
        TagFrame(key="COMM::eng", value="Downloaded from somewhere"),
        TagFrame(key="COMM:iTunNORM:eng", value="0000 0001"),
    ]
    assert info.other_frames == [
        TagFrame(key="PRIV:www.amazon.com", value="<3 bytes>"),  # owner only, not the raw data
        TagFrame(key="TIT2", value="Title"),
        TagFrame(key="WXXX:", value="https://example.com"),
    ]


def test_sorts_m4a_atoms_into_pictures_comments_and_others(m4a_path):
    audio = MP4(m4a_path)
    audio["©nam"] = ["Title"]
    audio["©cmt"] = ['{"ilb":1}']
    audio["trkn"] = [(4, 12)]
    audio["----:com.apple.iTunes:iTunSMPB"] = [MP4FreeForm(b" 00000000 00000840")]
    audio["----:com.apple.iTunes:binary"] = [MP4FreeForm(b"\xff\xfe\x00")]
    audio["covr"] = [
        MP4Cover(JPEG_BYTES, imageformat=MP4Cover.FORMAT_JPEG),
        MP4Cover(PNG_BYTES, imageformat=MP4Cover.FORMAT_PNG),
    ]
    audio.save()

    info = TagClient().read_file_info(m4a_path)

    assert [picture.mime_type for picture in info.pictures] == ["image/jpeg", "image/png"]
    assert info.pictures[1].picture_hash == short_sha256(PNG_BYTES)
    assert (info.pictures[1].width, info.pictures[1].height) == (600, 600)
    assert info.comment_frames == [TagFrame(key="©cmt", value='{"ilb":1}')]
    assert info.other_frames == [
        TagFrame(key="----:com.apple.iTunes:binary", value="<3 bytes>"),
        TagFrame(key="----:com.apple.iTunes:iTunSMPB", value=" 00000000 00000840"),
        TagFrame(key="trkn", value="4/12"),
        TagFrame(key="©nam", value="Title"),
    ]


def test_cuts_long_values_for_display(mp3_path):
    tags = ID3()
    tags.add(TIT2(encoding=3, text=["x" * (MAX_DISPLAY_VALUE_LENGTH + 50)]))
    tags.save(mp3_path)

    [frame] = TagClient().read_file_info(mp3_path).other_frames

    assert frame.value == "x" * MAX_DISPLAY_VALUE_LENGTH + "…"


def test_extension_is_case_insensitive(tmp_path):
    path = Path(shutil.copy(DATA_FOLDER / "silence.mp3", tmp_path / "SONG.MP3"))

    assert TagClient().read_file_info(path).format == "MP3"


def test_missing_file_raises(tmp_path):
    with pytest.raises(AudioFileNotFoundError):
        TagClient().read_file_info(tmp_path / "missing.mp3")


def test_unsupported_extension_raises(tmp_path):
    path = tmp_path / "song.flac"
    path.write_bytes(b"fLaC")

    with pytest.raises(UnsupportedAudioFormatError):
        TagClient().read_file_info(path)


@pytest.mark.parametrize("name", ["broken.mp3", "broken.m4a"])
def test_invalid_file_raises_tag_read_error_with_cause(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"not audio at all")

    with pytest.raises(TagReadError) as error_info:
        TagClient().read_file_info(path)

    assert error_info.value.__cause__ is not None


def test_m4a_flag_atoms_are_single_booleans(m4a_path):
    # mutagen stores cpil (compilation) and pgap (gapless album) as a bool, not a list.
    audio = MP4(m4a_path)
    audio["cpil"] = True
    audio["pgap"] = False
    audio.save()

    frames = TagClient().read_file_info(m4a_path).other_frames

    assert TagFrame(key="cpil", value="True") in frames
    assert TagFrame(key="pgap", value="False") in frames


def test_mp3_id3v1_and_apev2_are_read_apart_from_id3v2(mp3_path):
    # Files end with the APEv2 tag, then the ID3v1 tag. APEv2.save does not keep an ID3v1 tag behind it,
    # so the APEv2 tag is written first.
    ape = APEv2()
    ape["Comment"] = "(myzuka.ru)"
    ape.save(mp3_path)
    # A raw ID3v1.1 tag: TAG, title, artist, album, year, comment, zero byte, track, genre.
    id3v1 = b"TAG" + b"\x00" * 94 + b"Downloaded via example".ljust(28, b"\x00") + b"\x00\x00\xff"
    with mp3_path.open("ab") as file:
        file.write(id3v1)

    info = TagClient().read_file_info(mp3_path)

    # mutagen would merge ID3v1 into the ID3v2 frames; the client keeps them apart.
    assert info.comment_frames == []
    assert info.other_frames == []
    assert info.id3v1_fields == [TagFrame(key="COMM", value="Downloaded via example")]
    assert info.ape_items == [TagFrame(key="Comment", value="(myzuka.ru)")]


def test_m4a_has_no_mp3_only_tags(m4a_path):
    info = TagClient().read_file_info(m4a_path)

    assert (info.id3v1_fields, info.ape_items, info.encoder) == ([], [], None)


@pytest.mark.parametrize(
    ("encoder_info", "encoder_settings", "expected"),
    [("LAME 3.99.1+", "-V 0", "LAME 3.99.1+ -V 0"), ("LAME 3.98", "", "LAME 3.98"), ("", "", None)],
)
def test_lame_header_text(encoder_info, encoder_settings, expected):
    assert lame_header_text(encoder_info, encoder_settings) == expected


def test_reads_mp3_song_tags(mp3_path):
    tags = ID3()
    tags.add(TIT2(encoding=3, text=["Title"]))
    tags.save(mp3_path)

    info = TagClient().read_file_info(mp3_path)

    assert info.song_tags == SongTags(name="Title")


def test_reads_m4a_song_tags(m4a_path):
    audio = MP4(m4a_path)
    audio["©ART"] = ["Artist"]
    audio["trkn"] = [(5, 0)]
    audio.save()

    info = TagClient().read_file_info(m4a_path)

    assert info.song_tags == SongTags(artist="Artist", track_number=5)


def test_reads_first_mp3_picture(mp3_path):
    assert TagClient().read_picture(mp3_path) is None

    tags = ID3()
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="front", data=JPEG_BYTES))
    tags.add(APIC(encoding=3, mime="image/png", type=4, desc="back", data=PNG_BYTES))
    tags.save(mp3_path)

    assert TagClient().read_picture(mp3_path) == JPEG_BYTES


def test_reads_first_m4a_picture(m4a_path):
    assert TagClient().read_picture(m4a_path) is None

    audio = MP4(m4a_path)
    audio["covr"] = [MP4Cover(PNG_BYTES, imageformat=MP4Cover.FORMAT_PNG)]
    audio.save()

    assert TagClient().read_picture(m4a_path) == PNG_BYTES


def test_read_picture_errors(tmp_path):
    with pytest.raises(AudioFileNotFoundError):
        TagClient().read_picture(tmp_path / "gone.m4a")
    unsupported = tmp_path / "song.wav"
    unsupported.write_bytes(b"RIFF")
    with pytest.raises(UnsupportedAudioFormatError):
        TagClient().read_picture(unsupported)
    invalid = tmp_path / "song.m4a"
    invalid.write_bytes(b"not an mp4")
    with pytest.raises(TagReadError):
        TagClient().read_picture(invalid)
