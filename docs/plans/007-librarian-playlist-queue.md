# 007 – iLibrarian: step through an iTunes playlist (UC-9)

**Mode:** Default (agent implements, developer reviews `git diff`; nothing committed).
**Status:** Complete **Issue:** UC-9 (#10). **Branch:** `feature/ilibrarian-display` (PR 1 of 5, ADR 001).

## Context

ADR 001 merges the verifier and importer into iLibrarian. PR 1 is the read-only display (UC-9 – UC-12);
this plan delivers its first use case: load an iTunes playlist as a queue and show one song at a time
with all its metadata (artwork, iTunes, file info and iLB blocks, metadata status), with a player that
stops at the song's end. It also lays the foundations the rest of PR 1 builds on: the `librarian`
package with its Qt-free process layer (D18), `common/tags.py` reading with `mutagen`, and `IlbMetadata`
reading and hashing (D4, D5).

## Scope

**In**
- `mutagen` dependency; `common/tags.py` (read-only tag client); `common/ilb_metadata.py` (model,
  parsing, hashes).
- `Song.comment` read through COM.
- `itunes_tools.librarian`: Qt-free processes (load a playlist queue, read song details, metadata
  status) and `librarian/ui/` (window, queue control, song view, iTunes worker).
- `PlayerWidget`: option to disable previous/next; load a song without playing it.
- README (iLibrarian section, replacing the verifier/importer entries per D1), CLAUDE.md current state,
  plan index.

**Out** (later plans of PR 1 and later PRs): folder and library queues (UC-10, UC-11), state file
(UC-12), any editing or writing, save status (S), song toolbar buttons, online lookup block, warnings
panel (PR 4), `library_index.py` (UC-11). Toolbar shows only *Load playlist* (no "coming soon" buttons).

## Approach

### Common module
- **`models.py`:** `Song.comment: str = Field(default="", …)`. The default keeps existing sorter files
  (format version 2) valid; no version bump. `ItunesClient._song_from_com` reads `track_com.Comment`.
- **`tags.py`** (new, Qt-free): `TagClient.read_file_info(path: Path) -> FileInfo`, supporting `.mp3`
  (`mutagen.mp3.MP3`) and `.m4a` (`mutagen.mp4.MP4`). Pydantic models:
  - `FileInfo`: path, format (`"MP3"`, `"MPEG-4 audio"`), codec (e.g. `AAC LC`, `ALAC`, `MPEG-1 Layer 3`),
    bitrate (kbps), sample rate (Hz), channels, actual duration (seconds, float, from `mutagen` stream
    info; the ffmpeg full decode of D14 comes with PR 4), `pictures: list[PictureInfo]`,
    `comment_frames: list[TagFrame]`, `other_frames: list[TagFrame]`.
  - `PictureInfo`: MIME type, byte size, `picture_hash`. `TagFrame`: key (ID3 frame id like
    `COMM:iTunNORM:eng`, `PRIV:…`; MP4 atom like `©cmt`, `----:com.apple.iTunes:iTunSMPB`) and a
    display value (binary shown as `<N bytes>`, long text truncated).
  - Comment frames: ID3 `COMM:*`, MP4 `©cmt`. Other frames: everything else except pictures (`APIC`,
    `covr`).
  - Exceptions in `common/exceptions.py`: `TagClientError` base, `AudioFileNotFoundError`,
    `UnsupportedAudioFormatError`, `TagReadError` (wraps `mutagen.MutagenError` as `__cause__`).
- **`ilb_metadata.py`** (new, Qt-free):
  - `ILB_METADATA_VERSION = 1`; `IlbMetadata` with the D4 aliases (`ilb`, `h`, `ph`, `sp`, `custom`,
    `note`, `ack`), `populate_by_name=True`, `extra="forbid"`.
  - `read_ilb_comment(comment: str) -> IlbComment` with `state: IlbCommentState` (`NOT_MANAGED`,
    `UNKNOWN_VERSION`, `MANAGED`), `metadata: IlbMetadata | None`, `version: int | None`. Invalid JSON or
    model → `NOT_MANAGED`; a JSON object with an integer `ilb` above the known version → `UNKNOWN_VERSION`.
  - `HashedFields` model (name, artist, album, album artist, year, genre, track and disc numbers, picture
    hash) with `from_song(song, picture_hash)`; `compute_metadata_hash(fields) -> str`: SHA-256 of
    `json.dumps(fields.model_dump(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))`, first
    16 hex digits. `hash_picture(data: bytes) -> str`: SHA-256, first 16 hex digits (same convention as
    `h`; assumption, recorded in the README contract section in PR 2 when first written).

### Librarian package (`src/itunes_tools/librarian/`, Qt-free except `ui/`)
- `exceptions.py`: `LibrarianError`; `QueueLoadError` wraps `ItunesClientError` (original as `__cause__`)
  and covers "playlist not found by name".
- `song_queue.py`: `QueueKind` (`PLAYLIST` only for now), `SongQueue` (kind, name, songs: `list[Song]`).
  `load_playlist_queue(client, artwork_cache, playlist_name) -> SongQueue`: `list_playlists` lookup,
  `get_playlist_by_id`, `artwork_cache.fill` (same steps as the sorter's `capture_playlist`), songs in
  playlist order.
- `song_details.py`: `MetadataStatus` (`RED`, `GREY`, `YELLOW`, `GREEN` per D5; RED used from UC-10),
  `SongDetails` (song, `file_info | None`, `file_error: str | None`, `ilb: IlbComment`,
  `computed_hash: str | None`, status). `read_song_details(song, tag_client) -> SongDetails`: reads the
  file (a `TagClientError` becomes `file_error`, not an exception: the song is still shown), parses the
  comment, computes the hash with the file's first picture hash (empty when no picture). Status: not
  managed or unknown version → GREY; hash matches `h` → GREEN; else YELLOW. When the file cannot be
  read, the stored `ph` stands in for the picture hash, so name/artist/… are still verified (a missing
  file is a red warning in PR 4).

### Player (`common/widgets/player.py`)
- Constructor flag `navigation_enabled: bool = True`; `_show_song` keeps previous/next disabled when
  false. The sorter is unchanged.
- `load(song)`: shows and loads the song without playing, so the play button starts it. Implemented by
  giving `_start` an `autoplay` parameter. iLibrarian never connects `songFinished`, so playback stops at
  the end.

### Window (`librarian/ui/`)
- `itunes_worker.py`: `LibrarianItunesWorker(QObject)` in a `QThread`, its own `ItunesClient`, slots
  `listPlaylists` and `loadPlaylist(name)` (calls `load_playlist_queue`), signals `playlistsListed`,
  `queueLoaded(object)`, `progress`, `failed`; same pattern and error handling as the sorter's worker.
- `queue_control.py`: `QueueControl(QWidget)`: bold source name; previous button, `n / N` label, search
  box, next button. Search is a `QLineEdit` with a `QCompleter` over a `QStandardItemModel` of
  "Name – Artist" rows carrying their position (`UserRole`), case-insensitive *contains* matching;
  choosing a row emits `positionRequested(int)`. Buttons disabled at the ends and with no queue.
- `song_view.py`: `MetadataStatusIndicator` (coloured dot + label, tooltip with D5 meaning) and
  `SongView` (in a `QScrollArea`): `QGroupBox` blocks side by side, read-only `QFormLayout` labels
  (selectable text):
  - Artwork: `load_artwork_pixmap` from `ArtworkCache` (~300 px).
  - iTunes: name, artist, album, album artist, year, genre, track, disc, duration, date added (local
    time).
  - File info: path, format, codec, bitrate, sample rate, channels, actual duration, pictures (count,
    MIME, size), comment frames, other frames (a read-only list); or the file error.
  - iLB: state (managed / not managed / unknown version N), Spotify link (`sp` / custom / unknown), note,
    dismissed warnings, stored and computed hash.
- `main_window.py`: toolbar *Load playlist* (lists playlists via the worker, `QInputDialog.getItem` as in
  the sorter); queue control; status indicator; player (`navigation_enabled=False`); song view; messages
  pane (as in the sorter; the warnings panel replaces it in PR 4). Moving to a song stops the player,
  calls `read_song_details` in the UI thread (local tag read, fast), updates the view, and `load`s the
  song into the player. Loading a new queue starts at song 1; an empty playlist shows an empty view.
- `__main__.py`: like the sorter's.

### Tests
- `tests/data/silence.mp3`, `silence.m4a`: 1 s silent files generated once with ffmpeg (command in
  `tests/data/README.md`); tests copy them to `tmp_path` and add tags with `mutagen`.
- `tests/common/test_tags.py`, `test_ilb_metadata.py`; additions to `test_models.py` (comment default,
  old dump without comment) and `test_itunes_client.py` (comment read; `make_com_track` gets `Comment`).
- `tests/librarian/test_song_queue.py`, `test_song_details.py` with fake `ItunesClient`, `TagClient` and
  `ArtworkCache` fixtures (`tests/conftest.py`, since conftest is not importable).
- `tests/librarian/ui/`: wiring only — queue control (label, end buttons, completer jump), song view shows
  fields, main window moves between songs with a fake details source.
- `tests/common/widgets/test_player.py`: navigation disabled; `load` does not play.

## Steps

1. Plan record and index; add `mutagen` (`uv add mutagen`).
2. `Song.comment` + client read + tests.
3. `common/tags.py` with fixtures and tests.
4. `common/ilb_metadata.py` with tests.
5. `librarian` Qt-free layer (`exceptions`, `song_queue`, `song_details`) with tests.
6. Player changes with tests.
7. `librarian/ui/` window, queue control, song view, worker, `__main__`; wiring tests.
8. README, CLAUDE.md current state, plan status; full validation and manual run.

## Acceptance criteria

- `uv run --directory src python -m itunes_tools.librarian` opens the window; *Load playlist* lists iTunes
  playlists and loads the chosen one as the queue.
- Queue control shows the playlist name and `n / N`; previous/next move one song and are disabled at the
  ends; typing in the search box offers matching songs and choosing one jumps to it.
- The song view shows artwork, iTunes, file info and iLB blocks, read-only, and the metadata status grey,
  yellow or green per D5. An unreadable or missing file shows an error in the file info block.
- The player plays the current song and stops at its end; its previous/next are disabled.
- No metadata is written anywhere; the sorter still works with its existing files.
- Unit tests, `ruff format --check`, `ruff check` and `pre-commit` pass.

## Validation

- `uv run pytest`, `uv run ruff format --check --diff .`, `uv run ruff check .`,
  `uv run pre-commit run --all-files` (with `UV_PROJECT_ENVIRONMENT=D:\venv\itunes-tools`).
- Manual, with iTunes running: load a playlist with `.m4a` and `.mp3` songs; step through it, jump by
  search; check a song with tracking frames shows them under file info; a song with a missing file; play
  a song to its end; close while playing. Since no song has iLB metadata yet, also check YELLOW/GREEN
  with a hand-written comment on a test song (developer sets the JSON in iTunes' comment field).
- Sorter smoke test: open an existing sorter file.

## Open questions

None.

## Amendments

### 2026-12-09 – Implementation details

- **What changed:**
  - The short hash is `short_sha256` in `common/utils.py`, used by both `tags.py` (picture hashes) and
    `ilb_metadata.py` (metadata hash), instead of a `hash_picture` in `ilb_metadata.py`, so the tag client
    does not depend on iLB code.
  - `IlbMetadata.version` is strict, so `{"ilb": true}` is not read as version 1.
  - ID3 `PRIV` and `UFID` frames are shown by owner only (`PRIV:www.amazon.com`), since `mutagen` keys
    them by their raw data too.
  - Queue tests use the existing COM fakes with a real `ItunesClient` and `ArtworkCache` instead of a new
    fake client; song details and window tests use a new `FakeTagClient` fixture and a `make_file_info`
    factory in `tests/conftest.py`. The worker has its own tests (`tests/librarian/ui/test_itunes_worker.py`).
  - Song view values are cut off rather than widening their block (full text in the tooltip), after a
    layout check with `spikes/librarian_layout.py`, which renders the window offscreen.
- **Why:** found during implementation.
- **Effect on acceptance criteria / validation:** none.

### 2026-12-09 – Container metadata and picture dimensions

- **What changed:** the file info block also shows, for `.m4a` files, the file type brands (`ftyp`: major
  and compatible brands) and every handler box (`hdlr`: type and name, such as
  `soun: ISO Media file produced by Google Inc.`), and each picture's dimensions (`image/png 600×600
  (636 KB)`). New Qt-free modules: `common/mp4_boxes.py` (`read_mp4_boxes`, reads boxes with `mutagen`'s
  atom parser) and `common/image_header.py` (`image_dimensions`, PNG and JPEG headers, no new dependency).
  `FileInfo` gains `major_brand`, `compatible_brands` and `handlers`; `PictureInfo` gains `width` and
  `height` (`None` for other formats). MP3 files hide the two new rows.
- **Why:** requested by the developer after comparing a song with ffmpeg's output: handler names and brands
  are not tags, so `mutagen`'s tag reader never saw them, yet they carry download fingerprints. The picture
  size is needed by the artwork checks later anyway.
- **Effect on acceptance criteria / validation:** the file info block criterion now includes brands,
  handlers and picture dimensions; covered by `tests/common/test_image_header.py`, new cases in
  `test_tags.py` and `tests/librarian/ui/test_song_view.py`, and a check against a real library file.

### 2026-12-09 – MP3 ID3v1, APEv2 and LAME header; MP4 flag atoms

- **What changed:** for MP3 files the tag client also reads the ID3v1 tag and the APEv2 tag
  (`common/mp3_extra_tags.py`: `read_id3v1`, `read_apev2`) and the encoder from the LAME header. ID3v2 is
  loaded with `load_v1=False`, so `mutagen` no longer merges ID3v1 fields into the ID3v2 frames.
  `FileInfo` gains `id3v1_fields`, `ape_items` and `encoder`. The song view shows an *Encoder* row and lists
  the ID3v1 and APEv2 values after the other tag frames, prefixed `ID3v1` and `APEv2`. Bug fix: MP4 flag
  atoms (`cpil`, `pgap`) are a single `bool` in `mutagen`, which made `TagClient` raise `TypeError` on
  compilation songs (121 in the library).
- **Why:** a read-only scan of the library (`spikes/scan_source_metadata.py`) found 68 MP3 files with
  ID3v1 tags (often "Downloaded via …" comments) and a few with APEv2 tags, both invisible before, and
  hit the flag atom crash.
- **Effect on acceptance criteria / validation:** the file info block criterion now includes ID3v1, APEv2
  and the LAME encoder; covered by `tests/common/test_mp3_extra_tags.py` and new cases in `test_tags.py`
  and `tests/librarian/ui/test_song_view.py`. ID3v1 text is decoded as Latin-1, as the format defines, so
  tags written in a Cyrillic code page show garbled. `tags.py` is now about 300 lines, above the 250-line
  guideline.
