"""Image dimensions read from PNG and JPEG headers, without decoding the image or using Qt.

Used by the tag client to report the size of embedded pictures. Other formats are reported as unknown.
"""

import struct

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_START_OF_IMAGE = b"\xff\xd8"
# JPEG "start of frame" markers carry the dimensions; C4 (Huffman tables), C8 (reserved) and CC
# (arithmetic coding conditioning) share the range but are not frames.
JPEG_START_OF_FRAME_MARKERS = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
# Markers without a length field: TEM, restart markers RST0 to RST7, SOI and EOI.
JPEG_STANDALONE_MARKERS = {0x01, *range(0xD0, 0xDA)}


def image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Return an image's (width, height) in pixels from its PNG or JPEG header.

    :return: The dimensions, or ``None`` when the data is neither PNG nor JPEG or the header is broken.
    """
    if data.startswith(PNG_SIGNATURE):
        return _png_dimensions(data)
    if data.startswith(JPEG_START_OF_IMAGE):
        return _jpeg_dimensions(data)
    return None


def _png_dimensions(data: bytes) -> tuple[int, int] | None:
    """Read the IHDR chunk, which the PNG format requires to come first, right after the signature."""
    # Signature (8 bytes), chunk length (4), chunk type (4), then width and height as big-endian uint32.
    if len(data) < 24 or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    """Walk the JPEG segments until a start-of-frame segment, which holds the height and width."""
    offset = len(JPEG_START_OF_IMAGE)
    while offset + 4 <= len(data):
        if data[offset] != 0xFF:
            return None  # not at a marker: the data is broken
        marker = data[offset + 1]
        if marker == 0xFF:  # fill byte before a marker
            offset += 1
            continue
        if marker in JPEG_STANDALONE_MARKERS:
            offset += 2
            continue
        (segment_length,) = struct.unpack(">H", data[offset + 2 : offset + 4])
        if marker in JPEG_START_OF_FRAME_MARKERS:
            # Segment: length (2), sample precision (1), height (2), width (2), ...
            if offset + 9 > len(data):
                return None
            height, width = struct.unpack(">HH", data[offset + 5 : offset + 9])
            return width, height
        offset += 2 + segment_length
    return None
