import json

import pytest

from itunes_tools.common.ilb_metadata import (
    ILB_METADATA_VERSION,
    HashedFields,
    IlbCommentState,
    IlbMetadata,
    compute_metadata_hash,
    read_ilb_comment,
)

HASHED_FIELDS = HashedFields(
    name="Æon",
    artist="Artist",
    album="Album",
    album_artist="Album Artist",
    year=2020,
    genre="Pop",
    track_number=1,
    disc_number=1,
    picture_hash="0123456789abcdef",
)


def test_reads_full_metadata_from_short_keys():
    comment = json.dumps(
        {
            "ilb": 1,
            "h": "aaaa",
            "ph": "bbbb",
            "sp": "4uLU6hMCjMI75M1A2tKUQC",
            "custom": False,
            "note": "n",
            "ack": ["x"],
        }
    )

    result = read_ilb_comment(comment)

    assert result.state == IlbCommentState.MANAGED
    assert result.version == 1
    assert result.metadata == IlbMetadata(
        version=1,
        metadata_hash="aaaa",
        picture_hash="bbbb",
        spotify_track_id="4uLU6hMCjMI75M1A2tKUQC",
        note="n",
        dismissed=["x"],
    )


def test_optional_keys_default_to_unlinked_and_empty():
    metadata = read_ilb_comment('{"ilb":1,"h":"aaaa"}').metadata

    assert metadata == IlbMetadata(version=1, metadata_hash="aaaa")
    assert (metadata.picture_hash, metadata.spotify_track_id, metadata.custom) == ("", None, False)


@pytest.mark.parametrize(
    "comment",
    [
        pytest.param("", id="empty"),
        pytest.param("Bought at a record shop", id="plain-text"),
        pytest.param("[1, 2]", id="json-array"),
        pytest.param('{"h":"aaaa"}', id="no-version"),
        pytest.param('{"ilb":1}', id="no-hash"),
        pytest.param('{"ilb":1,"h":"aaaa","extra":1}', id="unknown-key"),
        pytest.param('{"ilb":0,"h":"aaaa"}', id="version-zero"),
        pytest.param('{"ilb":true,"h":"aaaa"}', id="boolean-version"),
    ],
)
def test_anything_else_is_not_managed(comment):
    result = read_ilb_comment(comment)

    assert result.state == IlbCommentState.NOT_MANAGED
    assert result.metadata is None


def test_newer_version_is_reported_without_parsing():
    result = read_ilb_comment(json.dumps({"ilb": ILB_METADATA_VERSION + 1, "new_field": 1}))

    assert result.state == IlbCommentState.UNKNOWN_VERSION
    assert result.version == ILB_METADATA_VERSION + 1
    assert result.metadata is None


def test_metadata_serializes_with_short_keys():
    metadata = IlbMetadata(version=1, metadata_hash="aaaa", spotify_track_id="id")

    assert metadata.model_dump(by_alias=True, exclude_defaults=True) == {"ilb": 1, "h": "aaaa", "sp": "id"}


def test_metadata_hash_is_16_hex_digits_and_stable():
    metadata_hash = compute_metadata_hash(HASHED_FIELDS)

    assert len(metadata_hash) == 16
    assert int(metadata_hash, 16) >= 0
    assert compute_metadata_hash(HASHED_FIELDS.model_copy()) == metadata_hash


def test_metadata_hash_matches_documented_canonical_json():
    # Pins the format: changing it would invalidate every stored hash.
    assert compute_metadata_hash(HASHED_FIELDS) == "942541ed4ff525db"  # computed independently with hashlib


@pytest.mark.parametrize("field", ["name", "artist", "album", "album_artist", "genre", "picture_hash"])
def test_metadata_hash_changes_with_each_text_field(field):
    changed = HASHED_FIELDS.model_copy(update={field: "changed"})

    assert compute_metadata_hash(changed) != compute_metadata_hash(HASHED_FIELDS)


@pytest.mark.parametrize("field", ["year", "track_number", "disc_number"])
def test_metadata_hash_changes_with_each_number_field(field):
    changed = HASHED_FIELDS.model_copy(update={field: 99})

    assert compute_metadata_hash(changed) != compute_metadata_hash(HASHED_FIELDS)


def test_hashed_fields_from_song(make_song):
    song = make_song(1, name="Æon")

    fields = HashedFields.from_song(song, picture_hash="abc")

    assert fields.name == "Æon"
    assert fields.album == song.album
    assert fields.picture_hash == "abc"
