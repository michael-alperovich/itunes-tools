import shutil
from pathlib import Path

import pytest
from mutagen.apev2 import APEv2, APEValue

from itunes_tools.common.mp3_extra_tags import read_apev2, read_id3v1

DATA_FOLDER = Path(__file__).parent.parent / "data"


@pytest.fixture
def mp3_path(tmp_path: Path) -> Path:
    return Path(shutil.copy(DATA_FOLDER / "silence.mp3", tmp_path / "song.mp3"))


def test_untagged_file_has_no_id3v1_or_apev2(mp3_path):
    assert read_id3v1(mp3_path) == []
    assert read_apev2(mp3_path) == []


def append_id3v1(path: Path, title: str = "", artist: str = "", comment: str = "") -> None:
    """Append a raw ID3v1.1 tag: TAG, title, artist, album (30 bytes each), year (4), comment (28),
    zero byte, track number, genre."""

    def field(text: str, size: int) -> bytes:
        return text.encode("latin-1").ljust(size, b"\x00")

    tag = b"TAG" + field(title, 30) + field(artist, 30) + field("", 30) + field("", 4)
    tag += field(comment, 28) + b"\x00\x00" + b"\xff"  # no track number, no genre
    with path.open("ab") as file:
        file.write(tag)


def test_reads_non_empty_id3v1_fields(mp3_path):
    append_id3v1(mp3_path, title="Title", artist="Artist", comment="Downloaded via example")

    fields = read_id3v1(mp3_path)

    assert fields == [("TIT2", "Title"), ("TPE1", "Artist"), ("COMM", "Downloaded via example")]


def test_short_file_has_no_id3v1(tmp_path):
    path = tmp_path / "tiny.mp3"
    path.write_bytes(b"TAG")

    assert read_id3v1(path) == []


def test_reads_apev2_text_and_binary_items(mp3_path):
    tag = APEv2()
    tag["Comment"] = "(myzuka.ru)"
    tag["Artist"] = "First\x00Second"
    tag["Cover Art (Front)"] = APEValue(b"cover.jpg\x00\xff\xd8 image", 1)  # 1: binary
    tag.save(mp3_path)

    items = dict(read_apev2(mp3_path))

    assert items["Comment"] == "(myzuka.ru)"
    assert items["Artist"] == "First; Second"
    assert items["Cover Art (Front)"] == "<18 bytes>"
