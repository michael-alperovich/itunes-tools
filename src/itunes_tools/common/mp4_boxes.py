"""Metadata of an MP4 (``.m4a``) file that lives in container boxes rather than in tags.

``mutagen`` reads tags only from ``moov.udta.meta.ilst``. Two other boxes also say something about where a
file came from, and are shown by the tag client: the file type box (``ftyp``) with its brands, and the
handler boxes (``hdlr``), whose free-text name is often set by the tool that wrote the file.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from mutagen.mp4 import Atom, Atoms
from pydantic import BaseModel, Field

MAX_HANDLER_NAME_LENGTH = 200


class MP4Handler(BaseModel):
    """One handler box (``hdlr``): what a track or the metadata box holds, and a name chosen by its writer."""

    path: str = Field(description="Where the box is, such as moov.trak.mdia.hdlr (a track) or moov.udta.meta.hdlr.")
    handler_type: str = Field(description="The four-character type: soun (audio), mdir (iTunes metadata)...")
    name: str = Field(description="The free-text name the writing tool chose; often empty.")


class MP4Boxes(BaseModel):
    """The container metadata of an MP4 file."""

    major_brand: str | None = Field(description="The major brand, such as 'M4A'; None without an ftyp box.")
    compatible_brands: list[str] = Field(description="The compatible brands, in file order.")
    handlers: list[MP4Handler] = Field(description="Every handler box, in file order.")


def read_mp4_boxes(path: Path) -> MP4Boxes:
    """Read the brands and handler boxes of an MP4 file.

    :raises mutagen.MutagenError: if the box structure is broken.
    :raises OSError: if the file cannot be read.
    :raises struct.error: if a box is too short.
    """
    with path.open("rb") as file:
        atoms = Atoms(file)
        major_brand, compatible_brands = _read_brands(atoms, file)
        handlers = [
            _read_handler(handler_path, atom, file)
            for top_level_atom in atoms.atoms
            for handler_path, atom in _find_atoms(top_level_atom, b"hdlr", parent_path="")
        ]
    return MP4Boxes(major_brand=major_brand, compatible_brands=compatible_brands, handlers=handlers)


def _read_brands(atoms: Atoms, file: BinaryIO) -> tuple[str | None, list[str]]:
    """Read the ``ftyp`` box: major brand (4 bytes), minor version (4), then compatible brands (4 each)."""
    ftyp_atoms = [atom for atom in atoms.atoms if atom.name == b"ftyp"]
    if not ftyp_atoms:
        return None, []
    _ok, data = ftyp_atoms[0].read(file)
    major_brand = _four_cc(data[0:4])
    compatible_brands = [_four_cc(data[offset : offset + 4]) for offset in range(8, len(data) - 3, 4)]
    return major_brand, compatible_brands


def _find_atoms(atom: Atom, name: bytes, parent_path: str) -> Iterator[tuple[str, Atom]]:
    """Yield ``(path, atom)`` for every atom called ``name`` at or below ``atom``, with dotted paths."""
    path = f"{parent_path}.{_four_cc(atom.name)}" if parent_path else _four_cc(atom.name)
    if atom.name == name:
        yield path, atom
    for child in atom.children or []:
        yield from _find_atoms(child, name, path)


def _read_handler(path: str, atom: Atom, file: BinaryIO) -> MP4Handler:
    """Read a ``hdlr`` box: version and flags (4), pre-defined (4), type (4), reserved (12), then the name.

    The name is a null-terminated UTF-8 string (in old QuickTime files, a length-prefixed one, whose length
    byte is then shown as a stray character).
    """
    _ok, data = atom.read(file)
    name = data[24:].split(b"\x00", 1)[0].decode("utf-8", errors="replace")
    if len(name) > MAX_HANDLER_NAME_LENGTH:
        name = name[:MAX_HANDLER_NAME_LENGTH] + "…"
    return MP4Handler(path=path, handler_type=_four_cc(data[8:12]), name=name)


def _four_cc(data: bytes) -> str:
    """Return a four-character code as text, without padding spaces ("M4A " is shown as "M4A")."""
    return data.decode("latin-1").strip()
