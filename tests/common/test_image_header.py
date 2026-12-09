import struct

import pytest

from itunes_tools.common.image_header import image_dimensions

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_header(width: int, height: int) -> bytes:
    return PNG_SIGNATURE + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x06\x00\x00\x00"


def jpeg_segment(marker: int, payload: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


def jpeg_header(width: int, height: int, frame_marker: int = 0xC0) -> bytes:
    app0 = jpeg_segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    huffman_table = jpeg_segment(0xC4, b"\x00" * 17)  # C4 lies in the frame-marker range but is not a frame
    frame = jpeg_segment(frame_marker, b"\x08" + struct.pack(">HH", height, width) + b"\x03" + b"\x00" * 9)
    return b"\xff\xd8" + app0 + huffman_table + frame


def test_png_dimensions():
    assert image_dimensions(png_header(600, 400)) == (600, 400)


@pytest.mark.parametrize("frame_marker", [0xC0, 0xC2], ids=["baseline", "progressive"])
def test_jpeg_dimensions_skip_other_segments(frame_marker):
    assert image_dimensions(jpeg_header(1400, 1200, frame_marker)) == (1400, 1200)


def test_jpeg_with_fill_bytes_before_a_marker():
    data = jpeg_header(10, 20)
    data = data[:2] + b"\xff" + data[2:]

    assert image_dimensions(data) == (10, 20)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"GIF89a\x01\x00\x01\x00", id="other-format"),
        pytest.param(b"", id="empty"),
        pytest.param(PNG_SIGNATURE + b"\x00\x00", id="truncated-png"),
        pytest.param(b"\xff\xd8\xff\xe0\x00\x10JFIF", id="jpeg-without-frame"),
        pytest.param(b"\xff\xd8garbage-here", id="broken-jpeg"),
    ],
)
def test_unknown_or_broken_images_have_no_dimensions(data):
    assert image_dimensions(data) is None
