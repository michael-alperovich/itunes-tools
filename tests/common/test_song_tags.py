import pytest
from mutagen.id3 import ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK
from mutagen.mp4 import MP4Tags

from itunes_tools.common.song_tags import SongTags, leading_number, song_tags_from_id3, song_tags_from_mp4


def test_reads_every_field_from_id3_frames():
    tags = ID3()
    tags.add(TIT2(encoding=3, text=["Снег"]))
    tags.add(TPE1(encoding=3, text=["Artist"]))
    tags.add(TALB(encoding=3, text=["Album"]))
    tags.add(TPE2(encoding=3, text=["Album Artist"]))
    tags.add(TCON(encoding=3, text=["Rock"]))
    tags.add(TDRC(encoding=3, text=["2001-05-04"]))
    tags.add(TRCK(encoding=3, text=["3/12"]))
    tags.add(TPOS(encoding=3, text=["2"]))

    assert song_tags_from_id3(tags) == SongTags(
        name="Снег",
        artist="Artist",
        album="Album",
        album_artist="Album Artist",
        genre="Rock",
        year=2001,
        track_number=3,
        disc_number=2,
    )


def test_missing_id3_frames_and_tags_are_unset():
    assert song_tags_from_id3(ID3()) == SongTags()
    assert song_tags_from_id3(None) == SongTags()


def test_reads_every_field_from_mp4_atoms():
    tags = MP4Tags()
    tags["©nam"] = ["Title"]
    tags["©ART"] = ["Artist"]
    tags["©alb"] = ["Album"]
    tags["aART"] = ["Album Artist"]
    tags["©gen"] = ["Pop"]
    tags["©day"] = ["1999-01-01T08:00:00Z"]
    tags["trkn"] = [(4, 10)]
    tags["disk"] = [(1, 2)]

    assert song_tags_from_mp4(tags) == SongTags(
        name="Title",
        artist="Artist",
        album="Album",
        album_artist="Album Artist",
        genre="Pop",
        year=1999,
        track_number=4,
        disc_number=1,
    )


def test_missing_mp4_atoms_and_tags_are_unset():
    tags = MP4Tags()
    tags["©too"] = ["Lavf58.45.100"]  # all the example downloads carry

    assert song_tags_from_mp4(tags) == SongTags()
    assert song_tags_from_mp4(None) == SongTags()


def test_unreadable_year_becomes_zero():
    tags = MP4Tags()
    tags["©day"] = ["sometime"]

    assert song_tags_from_mp4(tags).year == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [("3", 3), ("3/12", 3), (" 7 / 9", 7), ("", 0), ("/12", 0), ("A1", 0), ("-2", 0)],
)
def test_leading_number(text, expected):
    assert leading_number(text) == expected
