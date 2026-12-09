"""The tag systems an MP3 file may carry besides ID3v2: an ID3v1 tag and an APEv2 tag.

Both sit at the end of the file and are often left behind by rippers and download sites (comments such as
"Downloaded via …", URLs, ReplayGain values). ``mutagen``'s ``MP3`` reads only ID3v2, and by default merges
ID3v1 fields into it; the tag client turns that off and reads both here, so the user sees where each value
comes from.

Values are returned as ``(key, text)`` pairs for display; binary values are shown by their size.
"""

from pathlib import Path

from mutagen.apev2 import APENoHeaderError, APEv2
from mutagen.id3 import ParseID3v1

ID3V1_SIZE = 128
ID3V1_MARKER = b"TAG"
# APE value kinds (mutagen.apev2.TEXT, BINARY, EXTERNAL).
APE_BINARY = 1


def read_id3v1(path: Path) -> list[tuple[str, str]]:
    """Return the ID3v1 tag's non-empty fields as ``(ID3v2 frame ID, text)`` pairs, such as ``("TIT2", "Title")``.

    :return: The fields, or an empty list when the file has no ID3v1 tag.
    :raises OSError: if the file cannot be read.
    """
    with path.open("rb") as file:
        file.seek(0, 2)
        if file.tell() < ID3V1_SIZE:
            return []
        file.seek(-ID3V1_SIZE, 2)
        data = file.read(ID3V1_SIZE)
    if not data.startswith(ID3V1_MARKER):
        return []
    frames = ParseID3v1(data) or {}
    fields = []
    for frame_id, frame in frames.items():
        text = "; ".join(str(item) for item in frame.text).strip()
        if text:
            fields.append((frame_id, text))
    return fields


def read_apev2(path: Path) -> list[tuple[str, str]]:
    """Return the APEv2 tag's items as ``(key, text)`` pairs; binary items (such as cover art) by their size.

    :return: The items, or an empty list when the file has no APEv2 tag.
    :raises mutagen.MutagenError: if the tag is broken.
    """
    try:
        tag = APEv2(path)
    except APENoHeaderError:
        return []
    items = []
    for key, value in tag.items():
        if value.kind == APE_BINARY:
            items.append((key, f"<{len(value.value)} bytes>"))
        else:
            # Text items may hold several values, separated by NUL characters.
            items.append((key, "; ".join(str(value).split("\x00"))))
    return items
