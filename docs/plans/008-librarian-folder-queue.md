# 008 – iLibrarian: step through a folder of new songs (UC-10)

**Mode:** Default (agent implements, developer reviews `git diff`; nothing committed).
**Status:** Complete **Issue:** UC-10 (#11). **Branch:** `feature/ilibrarian-display` (PR 1 of 5, ADR 001).

## Context

Plan 007 delivered the playlist queue (UC-9). UC-10 adds the second queue source of D7: a folder of audio
files waiting to be imported. These files are not in iTunes, so there is no `Song` for them: no persistent
ID, no date added, no cached artwork. Everything the window shows for them comes from the file itself, and
their metadata status is red (D5).

Acceptance criteria (from the issue):

1. *Load folder* builds the queue from the folder's `.m4a` and `.mp3` files, oldest date modified first.
2. Subfolders, including `__itunes-tools-added__`, are not included.
3. For a file not in iTunes, the iTunes block shows the file's own tags and the metadata status is red.

The real example folder `C:\Users\malperovich\Downloads\song_queue` holds three `.m4a` files with almost
no tags (only `©too`, the encoder; one has a cover). So "the file's own tags" is often empty: the queue,
search box and player fall back to the file name, as iTunes does when it imports a file without a title.

## Scope

**In**
- Reading the song fields (name, artist, album, album artist, genre, year, track, disc) from a file's tags,
  and its first embedded picture.
- A folder queue: `QueueKind.FOLDER`, a `SongFile` queue entry, `load_folder_queue`.
- Details of a `SongFile` with status RED; the song view's iTunes and artwork blocks for files.
- *Load folder* toolbar action; the player plays a file that is not in iTunes.
- README, CLAUDE.md current state, plan index.

**Out**
- Checking whether a folder file is already in iTunes (needs the library index, UC-11 / D12; a duplicate is
  a warning in PR 4). Every folder file is red, as D5 defines.
- iLB metadata in a file's own comment (a file gets iLB metadata when it is saved, PR 2). The iLB block shows
  "not managed".
- Moving files to `__itunes-tools-added__` (D9, PR 2), the state file (UC-12), editing.
- Watching the folder for changes: the queue is a snapshot (D7).

## Approach

### Common module
- **`common/song_tags.py`** (new, Qt-free; `tags.py` is already about 300 lines): `SongTags` Pydantic model
  with the iTunes block's editable fields and the same defaults as `Song` (empty text, 0 for unset numbers).
  - `song_tags_from_id3(tags)`: `TIT2`, `TPE1`, `TALB`, `TPE2`, `TCON`, `TDRC` (year from the timestamp),
    `TRCK`, `TPOS` (`"3/12"` → 3).
  - `song_tags_from_mp4(tags)`: `©nam`, `©ART`, `©alb`, `aART`, `©gen`, `©day` (first 4 digits), `trkn`,
    `disk` (first of the pair).
  - Unparsable numbers become 0 rather than an error: the value is still visible in the tag frames list.
- **`common/tags.py`:**
  - `FileInfo.song_tags: SongTags` (default empty), filled by `_read_mp3` and `_read_m4a`.
  - `TagClient.read_picture(path) -> bytes | None`: the first embedded picture's data (`APIC` / `covr`),
    for showing the artwork of a file that has no `ArtworkCache` entry. Same errors as `read_file_info`.
- **`common/widgets/artwork.py`:** `artwork_pixmap_from_data(data: bytes | None, size) -> QPixmap`, sharing
  the scaling and grey placeholder with `load_artwork_pixmap`.
- **`common/widgets/player.py`:** `load_file(path, title, subtitle, artwork: QPixmap)`: shows and loads a file
  that is not an iTunes `Song`, without playing. `current_song()` is `None` meanwhile and `songFinished` is
  not emitted for it (the sorter never calls it; iLibrarian does not use `songFinished`). Play/pause and the
  error message check the loaded media and a stored title instead of `self._song`. The `Song` API is
  unchanged.
  - Alternative considered: a common "playable" model for `Song` and files. It touches the sorter and the
    artwork cache for little gain now; `load_file` keeps the change local.

### Librarian package (Qt-free)
- **`song_queue.py`:**
  - `QueueKind.FOLDER = "folder"`.
  - `SongFile(BaseModel)`: `path`, `modified: datetime` (UTC), `tags: SongTags`, `tag_error: str | None`;
    property `title` (`tags.name` or the file name without extension).
  - `type QueueEntry = Song | SongFile`; `SongQueue.songs: list[QueueEntry]` (field name kept).
  - `entry_title(entry)` / `entry_artist(entry)` helpers for the queue control and player text.
  - `load_folder_queue(folder: Path, tag_client: TagClient) -> SongQueue`: the files directly in `folder`
    with suffix `.m4a` or `.mp3` (any case), oldest `st_mtime` first, file name breaking ties; directories
    are skipped, so `__itunes-tools-added__` and other subfolders are not included. Tags are read with
    `tag_client.read_file_info` (a `TagClientError` leaves the tags empty and is kept in `tag_error`; the
    song view shows the full error). Queue name: the folder's name. A missing folder or an `OSError` while
    listing raises `QueueLoadError` (original as `__cause__`).
- **`song_details.py`:**
  - `SongDetails.song: QueueEntry`; new field `picture_data: bytes | None` (default `None`; set only for
    files, since library songs use the artwork cache).
  - `read_song_file_details(song_file, tag_client) -> SongDetails`: reads file info and picture (errors go to
    `file_error`, as for library songs), `ilb` = not managed, `computed_hash=None`, status RED.
  - `read_entry_details(entry, tag_client)`: dispatches to `read_song_details` or `read_song_file_details`;
    the window calls this one.

### Window (`librarian/ui/`)
- **`main_window.py`:** toolbar *Load folder* (`QFileDialog.getExistingDirectory`, starting at the last
  folder loaded in this run). The folder is read in the UI thread: listing and reading tags of the few
  files waiting to be imported is local and quick, like reading the current song's file already is. A
  `QueueLoadError` goes to the messages pane. `show_position` calls `read_entry_details`, then
  `player.load(song)` for a `Song` or `player.load_file(...)` for a `SongFile`. *Load folder* is not disabled
  while the iTunes worker is busy, but a queue arriving from the worker afterwards replaces it (as now).
- **`queue_control.py`:** search rows use `entry_title` / `entry_artist`.
- **`song_view.py`:** `itunes_values` takes a `QueueEntry` (and the file's duration for files):
  for a `SongFile` the rows come from `SongTags`, *Duration* from the file, and *Date added* reads
  "not in iTunes". The artwork block uses `artwork_pixmap_from_data(details.picture_data)` for files.

### Tests
- **Unit (fakes):** `tests/common/test_song_tags.py` (ID3 and MP4 mapping, `"3/12"`, bad numbers, missing
  frames); `test_tags.py` (`song_tags` filled from tagged `silence.mp3` / `.m4a` copies, `read_picture`);
  `tests/librarian/test_song_queue.py` (folder queue with placeholder files in `tmp_path`, mtimes set with
  `os.utime`, a `__itunes-tools-added__` subfolder and a `.txt` file ignored, upper-case suffix, tag error,
  missing folder) with `FakeTagClient` (gains `pictures: dict[Path, bytes]` for `read_picture`);
  `test_song_details.py` (RED, file error, picture data); UI wiring: song view shows file tags and
  "not in iTunes", queue control titles fall back to the file name, main window shows a folder queue with
  status red and loads the player with `load_file`; player `load_file` does not play and enables play.
- **Real files:** no end-to-end test in pytest. The example folder is used only for ad-hoc checks of what
  real files look like, with a throwaway script in `spikes/` (`spikes/folder_queue_check.py`), which runs
  the real `TagClient` through `load_folder_queue` and `read_entry_details` and renders the window offscreen.

## Steps

1. Plan record and index.
2. `common/song_tags.py`, `FileInfo.song_tags`, `TagClient.read_picture`, with tests.
3. `song_queue.py` folder queue and `song_details.py` file details, with tests.
4. Player `load_file`, artwork from data, with tests.
5. Window: *Load folder*, queue control and song view for files; wiring tests.
6. Ad-hoc check on the example folder (spike); README (iLibrarian section), CLAUDE.md current state, plan status.
7. Full validation; manual run on the example folder.

## Acceptance criteria

- The three issue criteria above.
- Library songs (playlist queue) look and behave as before.
- A folder file's player shows its title (or file name) and plays it; its embedded cover shows in the
  artwork block and the player.
- Unit tests, `ruff format --check`, `ruff check` and `pre-commit` pass.

## Validation

- `uv run pytest`, `uv run ruff format --check --diff .`,
  `uv run ruff check .`, `uv run pre-commit run --all-files` (with `UV_PROJECT_ENVIRONMENT=D:\venv\itunes-tools`).
- Manual: *Load folder* on the example folder: three songs, oldest first (the Cyrillic "Снег" cover first,
  "Загадка" last); names fall back to file names; status red; "Загадка" shows its cover; play a song.
  Add a subfolder with an `.m4a` in it and check it is not listed. Then *Load playlist* still works.
  The agent can render the window offscreen (as `spikes/librarian_layout.py` does); playing audio needs
  the developer.

## Open questions

None. Decided with the developer: no end-to-end test in pytest (real files only for ad-hoc checks in
`spikes/`); the folder is read in the UI thread.

## Amendments

### 2026-12-09 – Implementation details

- **What changed:**
  - The player's second line for a file shows only the artist and album it has (no lone "–"), since the
    example downloads have neither.
  - `SongDetails.picture_data` is read only for files; `read_song_file_details` reports a picture read error
    in `file_error` like any other read error.
  - The ad-hoc check script is `spikes/folder_queue_check.py`; it prints what is read from each file and
    saves a window screenshot per song.
- **Why:** found during implementation and the check on the example folder.
- **Effect on acceptance criteria / validation:** none.
