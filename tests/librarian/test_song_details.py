import json
from datetime import UTC, datetime
from pathlib import Path

from itunes_tools.common.exceptions import TagReadError
from itunes_tools.common.ilb_metadata import HashedFields, IlbCommentState, compute_metadata_hash
from itunes_tools.common.song_tags import SongTags
from itunes_tools.librarian.song_details import MetadataStatus, read_entry_details, read_song_details
from itunes_tools.librarian.song_queue import SongFile

LOCATION = Path(r"D:\Music\Song.m4a")
NEW_FILE = Path(r"D:\Downloads\queue\New.m4a")


def make_song_file(path: Path = NEW_FILE) -> SongFile:
    return SongFile(path=path, modified=datetime(2026, 12, 1, tzinfo=UTC), tags=SongTags(name="New"))


def managed_comment(song_without_comment, picture_hash: str, stored_picture_hash: str | None = None) -> str:
    """Return iLB JSON whose hash matches ``song_without_comment`` with this picture hash."""
    metadata_hash = compute_metadata_hash(HashedFields.from_song(song_without_comment, picture_hash))
    ph = picture_hash if stored_picture_hash is None else stored_picture_hash
    return json.dumps({"ilb": 1, "h": metadata_hash, "ph": ph})


def test_song_without_ilb_metadata_is_grey(make_song, fake_tag_client, make_file_info):
    song = make_song(1, location=LOCATION, comment="Some old comment")
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION)

    details = read_song_details(song, fake_tag_client)

    assert details.status == MetadataStatus.GREY
    assert details.ilb.state == IlbCommentState.NOT_MANAGED
    assert details.computed_hash is None
    assert details.file_info == make_file_info(LOCATION)
    assert details.file_error is None


def test_song_of_unknown_ilb_version_is_grey(make_song, fake_tag_client, make_file_info):
    song = make_song(1, location=LOCATION, comment='{"ilb":99}')
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION)

    details = read_song_details(song, fake_tag_client)

    assert details.status == MetadataStatus.GREY
    assert details.ilb.state == IlbCommentState.UNKNOWN_VERSION


def test_intact_song_is_green(make_song, fake_tag_client, make_file_info):
    comment = managed_comment(make_song(1), picture_hash="pic1")
    song = make_song(1, location=LOCATION, comment=comment)
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION, picture_hashes=["pic1", "pic2"])

    details = read_song_details(song, fake_tag_client)

    assert details.status == MetadataStatus.GREEN
    assert details.computed_hash == json.loads(comment)["h"]


def test_song_without_picture_hashes_an_empty_picture_hash(make_song, fake_tag_client, make_file_info):
    song = make_song(1, location=LOCATION, comment=managed_comment(make_song(1), picture_hash=""))
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION)

    assert read_song_details(song, fake_tag_client).status == MetadataStatus.GREEN


def test_song_changed_in_itunes_is_yellow(make_song, fake_tag_client, make_file_info):
    comment = managed_comment(make_song(1, name="Old name"), picture_hash="")
    song = make_song(1, name="New name", location=LOCATION, comment=comment)
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION)

    details = read_song_details(song, fake_tag_client)

    assert details.status == MetadataStatus.YELLOW
    assert details.computed_hash != json.loads(comment)["h"]


def test_changed_picture_is_yellow(make_song, fake_tag_client, make_file_info):
    song = make_song(1, location=LOCATION, comment=managed_comment(make_song(1), picture_hash="pic1"))
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION, picture_hashes=["other"])

    assert read_song_details(song, fake_tag_client).status == MetadataStatus.YELLOW


def test_unreadable_file_is_reported_and_stored_picture_hash_is_used(make_song, fake_tag_client):
    song = make_song(1, location=LOCATION, comment=managed_comment(make_song(1), picture_hash="pic1"))
    fake_tag_client.results[LOCATION] = TagReadError(LOCATION, "broken")

    details = read_song_details(song, fake_tag_client)

    assert details.file_info is None
    assert details.file_error == f"Cannot read tags of {LOCATION}: broken"
    assert details.status == MetadataStatus.GREEN


def test_song_without_file_is_reported(make_song, fake_tag_client):
    details = read_song_details(make_song(1, location=None), fake_tag_client)

    assert details.file_info is None
    assert details.file_error == "iTunes has no file for this song."


def test_file_not_in_itunes_is_red_with_its_picture(fake_tag_client, make_file_info):
    fake_tag_client.results[NEW_FILE] = make_file_info(NEW_FILE, picture_hashes=["abc"])
    fake_tag_client.pictures[NEW_FILE] = b"picture"

    details = read_entry_details(make_song_file(), fake_tag_client)

    assert details.song == make_song_file()
    assert details.status == MetadataStatus.RED
    assert details.file_info == make_file_info(NEW_FILE, picture_hashes=["abc"])
    assert details.file_error is None
    assert details.picture_data == b"picture"
    assert details.ilb.state == IlbCommentState.NOT_MANAGED
    assert details.computed_hash is None


def test_unreadable_file_not_in_itunes_is_red_with_the_error(fake_tag_client):
    fake_tag_client.results[NEW_FILE] = TagReadError(NEW_FILE, "broken")

    details = read_entry_details(make_song_file(), fake_tag_client)

    assert details.status == MetadataStatus.RED
    assert details.file_info is None
    assert "broken" in details.file_error
    assert details.picture_data is None


def test_library_songs_are_read_as_before(make_song, fake_tag_client, make_file_info):
    song = make_song(1, location=LOCATION)
    fake_tag_client.results[LOCATION] = make_file_info(LOCATION)
    fake_tag_client.pictures[LOCATION] = b"not used: library artwork comes from the cache"

    details = read_entry_details(song, fake_tag_client)

    assert details == read_song_details(song, fake_tag_client)
    assert details.status == MetadataStatus.GREY
    assert details.picture_data is None
