## itunes-tools 

This is a project that provides several applications for managing iTunes library.
Applications will be implemented using Python and PySide6 (Qt for Python). WinCom API will be used for communication with iTunes.
Pydantic will b

Applications will include:
- iTunes playlist manual sorter (see *Playlist sorter* below)
- iLibrarian: metadata editor, verifier and new song importer (in progress; see *iLibrarian* below)
- iTunes to Spotify sync (bidirectional; planned)

### Vision

The applications work towards one mostly automated path from Spotify to the iPhone:

1. **Spotify sync** (CLI) produces a diff: songs added on Spotify that are missing from iTunes.
2. The user supplies the purchased song files, and the **iLibrarian** CLI imports them, filling in their
   metadata from Spotify.
3. The library is pushed to the iPhone by iTunes Wi-Fi sync, with the phone on the home network through a
   VPN.

The windowed applications cover the same ground interactively, for songs that need a human decision.

### Design principles

**The UI orchestrates; it does not implement.** Windows, dialogs and widgets gather the user's input, call
the components that do the work and show the results. The work itself (iTunes through COM, audio tags,
files, online services, ffmpeg) lives in UI-independent components, each behind a reusable client with a
typed interface, such as `ItunesClient`.

- **Every process can run without a UI.** A multi-step process, such as importing a song or committing a
  playlist, is a plain function or class that a Qt worker, a CLI command and an unattended script all
  call. No step of a process exists only in a UI handler.
- **Clients know nothing about the UI.** They take and return Pydantic models and raise their own
  exception types; they never import Qt, show dialogs or ask the user. A choice the UI asks the user for
  is a parameter.
- **Shared clients live in `itunes_tools.common`**, so every application (and its CLI) reuses them instead
  of reimplementing them. Application packages hold their UI and their app-specific processes.
- Components and processes are unit-tested without Qt.

### iTunes library contract

The applications rely on the iTunes library following the rules below. When a rule is broken, the
applications stop with an error that explains what to fix in iTunes, rather than guessing.
Custom metadata conventions will be documented here as they are introduced.

**Constraints**

- **Unique playlist names.** No two playlists, including folders and smart playlists, may share a
  name. Names are compared exactly, so `Rock` and `rock` are different names.
  Violations raise `DuplicatePlaylistNameError`, which lists the names to rename. The sorter keeps
  the rule when committing: a new playlist's name must not be taken (`PlaylistNameTakenError`).
- **Don't edit a playlist while sorting it.** The sorter reads a playlist's songs and their metadata
  from iTunes once, when the playlist is opened, and works from that copy (saved in its YAML file)
  without iTunes. Changes made in iTunes meanwhile are not seen until the playlist is refreshed in
  the sorter. This rule is not checked; committing a sorted playlist that contains a song since
  deleted from iTunes fails with `TrackNotFoundError`, listing the songs to drop by refreshing.

**Custom metadata**

None yet.

### Configuration

| Environment variable     | Default | Purpose                                                   |
|--------------------------|---------|-----------------------------------------------------------|
| `ITUNES_TOOLS_LOG_LEVEL` | `DEBUG` | Log level for the applications (`INFO`, `WARNING`, ...). |

The log level is case-insensitive. An unknown value falls back to `DEBUG` and logs a warning.

File locations are constants in `src/itunes_tools/common/config.py`:

| Constant             | Value                                 | Purpose                                     |
|----------------------|---------------------------------------|---------------------------------------------|
| `ITUNES_FOLDER`      | `D:\OneDrive\Music\iTunes`            | The iTunes library folder                   |
| `ITUNES_LIBRARY_XML` | `ITUNES_FOLDER\iTunes Music Library.xml` | iTunes' XML export of the library           |
| `ITUNES_LIBRARY_ITL` | `ITUNES_FOLDER\iTunes Library.itl`    | The iTunes database (never written)         |
| `APP_FOLDER`         | `ITUNES_FOLDER\itunes-tools`          | Data written by these applications          |
| `IMAGE_CACHE_FOLDER` | `APP_FOLDER\image-cache`              | Album artwork exported from iTunes          |
| `SORTER_FOLDER`      | `APP_FOLDER\sorter`                   | Where the sorter's save dialog opens first  |

The image cache holds one file per song, named after its persistent ID (`<ID>.png`, `.jpg`, ...,
or `<ID>.none` for a song without artwork). It is filled when a playlist's metadata is read from
iTunes and refreshed when a song changes in iTunes. It can be deleted at any time; it is rebuilt
the next time a playlist is opened.

### Playlist sorter

Run it from the repository root (see *Setup* below):

```powershell
uv run --directory src python -m itunes_tools.sorter
```

**Import from iTunes** lists the iTunes playlists, reads the chosen one with all its song metadata and
artwork, and shows its songs. A save dialog then asks where to store the playlist's *sorter file*,
suggesting `SORTER_FOLDER\<playlist name>.yaml`. The sorter file is a YAML dump of the whole playlist
(every song's metadata, in sorting order), so a saved session needs no iTunes to reopen.

The **player** above the list plays the songs' audio files directly (Qt Multimedia), without iTunes. It
shows the song's artwork, title, artist and album, a seek bar with elapsed and remaining time, and
previous / play-pause / next buttons with a volume slider. A speaker icon marks the playing song's row.
When a song ends, the next song in the current sorting order plays and the list scrolls to it; songs
iTunes has no file for are skipped with a message. Each row has two quick play buttons: *Play from the
beginning* and *Play the last 10 seconds* (which then continues into the next song, to hear the
transition).

**Groups** are temporary containers that help sorting; they exist only in the sorter, never in iTunes.
A group holds songs (never other groups) and can be collapsed. The playlist order is always the list read
top to bottom with every group's songs in place, collapsed or not: the player, *Save* and *Commit* follow
it. **Add group** asks for a name and inserts an empty group above the current row (above the current
song's group, if it is in one), or at the end when no row is current. **Add season groups** asks for a
range of years and adds empty groups `Winter 2017`, `Spring 2017`, `Summer 2017`, `Fall 2017`,
`Winter 2018`, … at the same place; Winter is named after the year holding most of its months (Winter
2017 is December 2016 – February 2017). Group names are unique; existing season groups are skipped. Each
song's *Move to a group* button opens a search box over the group names and moves the song to the end of
the chosen group (all selected songs, when the clicked song is selected). Each group has *Rename* and
*Delete* buttons; deleting a group leaves its songs at its place, in order. Groups are saved in the
sorter file as ranges of its (still flat) track list.

**Moving songs and groups.** Click selects a row, Shift+click a range of songs, Ctrl+click adds or
removes a song; Ctrl+A selects every visible song. Only songs are multi-selected: a group is selected
by a plain click, on its own. Drag the selection to move it, in playlist order:

- between any two rows: at the top level, or inside a group (into, out of and between groups);
- onto a group's row: to the end of that group (hovering a collapsed group while dragging opens it);
- just below an expanded group's header: to the start of that group.

A group moves with its songs and only between top-level rows (below its last song means after a group).
**Ctrl+X** cuts the selection and **Ctrl+V** moves it above the current row, which is handy for long
distances: songs go above the current song (inside its group, if any) or above the current group's
header; a group goes above the current row's top-level item. **Esc** cancels a cut.

**Open** loads a saved sorter file, without iTunes. **Save** writes the songs in their current order
back to the sorter file the playlist was opened from or last saved to (it asks for a location only if
there is none yet).

**Commit to iTunes** asks for the name of a new playlist, saves the sorter file, then creates the
playlist in iTunes with the songs in the current sorting order. The original playlist is left as it
is. The name must not be used by any existing playlist; a taken name is rejected and nothing is
created.

### iLibrarian

iLibrarian merges the planned metadata verifier and new song importer into one application. It shows all
metadata of one song at a time and steps through a queue: an iTunes playlist, a folder of new songs to
import, or library songs whose iLibrarian metadata is missing or was changed outside it. Its goal is tidy
metadata that matches Spotify, for the planned sync. A CLI will run the same import unattended (step 2 of
the *Vision*).

Run it from the repository root (see *Setup* below):

```powershell
uv run --directory src python -m itunes_tools.librarian
```

So far it only displays (UC-9 to UC-11); nothing is written to iTunes or to files:

- **Load playlist** lists the iTunes playlists and loads the chosen one as the queue, caching its artwork
  like the sorter. The queue control shows the playlist name and the position `n / N`; the arrows move to
  the previous or next song, and the search box jumps to a song by any part of its name or artist.
- **Load folder** loads the `.m4a` and `.mp3` files directly in a folder of new songs, oldest date modified
  first; subfolders (such as `__itunes-tools-added__`) are skipped. These files are not in iTunes, so the
  iTunes fields show the file's own tags, and a file without a title tag is listed by its file name.
- **Load library queue** re-scans the whole library through iTunes, reading every song's file too, and
  queues the songs to adopt: grey and yellow ones (see below), oldest date added first, with their artwork
  cached. The messages pane shows the scan's progress; it takes a few seconds for a thousand songs, more
  the first time, while the artwork cache fills.
- The **song view** shows the artwork, the iTunes fields, the file's own information read with `mutagen`
  (format, codec, bitrate, sample rate, duration, pictures, and every tag frame, including comments and
  tracking data), and the iLibrarian metadata kept in the song's comment.
- The **metadata status** is red for a file not in iTunes, grey when the song has no valid iLibrarian
  metadata, yellow when its fields or picture changed outside iLibrarian, and green when it is intact.
- The **player** plays the current song and stops at its end; its previous and next buttons are disabled.

The design and its decisions are in [ADR 001](docs/adrs/001-ilibrarian.md). The use cases (UC-9 to UC-26)
are GitHub issues with the `librarian` label (#10 to #27), which are their source of truth; the ADR only
links to them. The ADR also lists the library contract rules and the custom metadata format iLibrarian will
add to the sections above when it starts writing metadata.

### Development

Requires Windows, Python 3.14 and [uv](https://docs.astral.sh/uv/). Run the commands below from the
repository root in PowerShell.

**Setup**

The project's virtual environment lives outside the repository. Set its location once per shell
before running any `uv` command (skip this to use uv's default `.venv` instead):

```powershell
$env:UV_PROJECT_ENVIRONMENT = 'D:\venv\itunes-tools'
uv sync --locked
uv run pre-commit install
```

`pre-commit install` adds a git hook that checks formatting and imports on every commit. It reports
problems without changing files, so fix them with the commands below and commit again.

**Testing**

Tests use pytest and live under `tests/`, mirroring `src/`. Unit tests replace iTunes COM with
fakes from `tests/conftest.py`. Integration tests carry the `itunes` marker, need a real iTunes,
and are skipped by default. They are read-only, but they start iTunes if it is not running.

| Command                     | Runs                                |
|-----------------------------|-------------------------------------|
| `uv run pytest`             | Unit tests only (the default)       |
| `uv run pytest -m itunes`   | iTunes integration tests only       |
| `uv run pytest -m ""`       | All tests                           |

**Formatting and imports**

[Ruff](https://docs.astral.sh/ruff/) formats code and optimizes imports (sorts them and removes
unused ones), configured in `pyproject.toml` to follow PyCharm's defaults with 120-column lines.
To make PyCharm's own *Reformat Code* agree with Ruff, enable Ruff under
**Settings → Python → Tools → Ruff**.

| Command                                | Does                                          |
|----------------------------------------|-----------------------------------------------|
| `uv run ruff format .`                 | Format all files                              |
| `uv run ruff check --fix .`            | Sort imports and remove unused ones           |
| `uv run ruff format --check --diff .`  | Show formatting problems without fixing them  |
| `uv run ruff check .`                  | Show import problems without fixing them      |
| `uv run pre-commit run --all-files`    | Run the commit hooks on every tracked file    |
