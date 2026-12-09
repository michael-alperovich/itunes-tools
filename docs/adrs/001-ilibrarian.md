# ADR 001 – iLibrarian: architecture and use cases

**Status:** Accepted (2026-12-09).

**Supersedes:** the separate *iTunes metadata verifier* and *iTunes new song importer* applications listed
in `README.md`.

## Context

The verifier and the importer both read and write iTunes and audio file metadata, so they are merged into
one application, **iLibrarian** (iLB). Its purpose is to keep every song's metadata tidy, so that songs
can be matched with Spotify for the planned iTunes/Spotify sync.

The application shows all metadata of **one song at a time** and steps through a **queue** of songs: a
folder of files waiting to be imported, an iTunes playlist, or library songs that need attention.

This ADR covers the windowed application only. Following the *Design principles* in `README.md`, the
window orchestrates and does not implement: every action it offers is a Qt-free process over reusable
clients (D18), so later work can run the same processes without the UI.

### Window layout

```
| Load playlist | Load folder | Load library queue | Load state | Save state | Open editor |   state toolbar
|                         NAME (playlist, folder or queue kind)                            |   queue control
|                         <-   (n / N)  [jump to song…]   ->                               |
| (M) (S) | Save song | Discard changes | Replace file | Clear tracking & comments | Playlists… |  song toolbar
|                         player (next/previous disabled, stops at song end)               |
| artwork block | iTunes block | file info block | iLB block | online lookup block |        song view
| red warnings                                                                             |   warnings
| yellow warnings                                                                          |
```

- **(M)** metadata status and **(S)** save status: see D5.
- **Save song** always ends with the song in iTunes: for a file not in iTunes it imports it (D9).
- **Artwork block:** current picture; *Pick file*, *Paste from clipboard*, *Paste from URL*, *Pull from
  album*.
- **iTunes block:** editable song fields (name, artist, album, album artist, year, genre, track and disc
  numbers) and read-only ones (iTunes duration, date added). For a song not in iTunes, the values come from
  the file's tags.
- **File info block** (read-only): format and encoding, bitrate, sample rate, actual duration, comment
  frames, other tag frames ("hidden metadata").
- **iLB block:** Spotify link or *custom* flag, free-form note, dismissed warnings.
- **Online lookup block:** provider selector, candidates, per-field *Send to song* and *Send all*.

## Decisions

### D1 – One application, package `itunes_tools.librarian`

iLibrarian replaces the verifier and the importer. Its code lives in `src/itunes_tools/librarian/` and
runs with `uv run --directory src python -m itunes_tools.librarian`. The package's own modules hold its
Qt-free processes, checks and models (D18); `librarian/ui/` holds the window, widgets and Qt workers, and
is the only part that imports Qt. Code another application will need
(custom metadata model, tag access, metadata providers, library index, ffmpeg wrapper) goes in
`itunes_tools.common`. `README.md` is updated by the first pull request that ships the application.

### D2 – iLibrarian writes all metadata

iLibrarian is always the writer of song metadata:

- **Songs in iTunes:** fields are written through iTunes COM (`ItunesClient`); iTunes writes the tags to
  the file itself, so the database and the file stay in step.
- **Files not in iTunes:** tags are written with `mutagen`.
- **Exception:** a library song's file is written with `mutagen` only for what COM cannot do (removing
  tracking frames, D10; file changes, D16), followed by `UpdateInfoFromFile()` so iTunes reads the file
  again. A library song is never edited with `mutagen` alone.

The goal of editing is metadata that matches Spotify's (names, artists, album), so the sync application
can pair songs.

### D3 – Custom metadata keeps no copies of iTunes data

Playlist membership and the ROOT playlist order live only in iTunes. *Add to playlist* is fire and forget:
iLibrarian adds the song and records nothing; iTunes handles later playlist renames.

The **ROOT playlist** is a regular playlist, configured by name (`ROOT_PLAYLIST_NAME` in
`common/config.py`), that holds every managed song in the order it became managed. A song is appended to
the end of ROOT when it is imported (D9) or when an existing library song is saved by iLibrarian for the
first time (adoption, D7). A song already in ROOT keeps its place.

### D4 – Custom metadata: versioned JSON in the comment field

A Pydantic model, `IlbMetadata` in `common/ilb_metadata.py`, defines the JSON stored as the song's whole
comment. It is serialized compactly with short field names (aliases):

| Key      | Field              | Meaning                                                                    |
|----------|--------------------|----------------------------------------------------------------------------|
| `ilb`    | `version`          | Schema version, starting at 1                                              |
| `h`      | `metadata_hash`    | Hash of the hashed fields (below), written by iLibrarian on every save     |
| `ph`     | `picture_hash`     | Hash of the embedded picture's bytes; empty when the song has no picture   |
| `sp`     | `spotify_track_id` | Spotify track ID (not URL); absent when not linked                         |
| `custom` | `custom`           | True for songs deliberately not on Spotify (custom edits)                  |
| `note`   | `note`             | Free-form user comment                                                     |
| `ack`    | `dismissed`        | IDs of dismissed yellow warnings (D14)                                     |

- **Hashed fields:** name, artist, album, album artist, year, genre, track number, disc number and the
  picture hash. Hash: SHA-256 of their canonical JSON, first 16 hex digits. Playlists and the comment are
  not hashed.
- **Picture hash** is computed from the image bytes embedded in the file (read with `mutagen`), not from
  artwork exported through COM, which may be re-encoded. It is derived data, not a copy (D3): it lets the
  library index (D12) find an album's picture without opening files.
- **Spotify link** has three states: linked (`sp`), custom (`custom`), unknown (neither).
- **Reading:** a comment that is not valid `IlbMetadata` means "not managed". A newer `version` than the
  application knows is reported and never overwritten. Older versions are migrated on save.
- Keeping the JSON in the comment makes it readable through COM and from the library XML (D12).

### D5 – Two song indicators: metadata status and save status

**Metadata status (M):**

| Colour | Meaning                                                                  |
|--------|--------------------------------------------------------------------------|
| Red    | Not in iTunes (a file from a folder queue)                               |
| Grey   | In iTunes, no valid iLB metadata (not managed)                           |
| Yellow | In iTunes, iLB metadata present but the hash does not match (mutated)    |
| Green  | In iTunes, managed and intact                                            |

"Mutated" means the song was changed outside iLibrarian. It is a yellow warning with an *Accept* fix that
recomputes the hash.

**Save status (S):** shows unsaved edits for the current song. Leaving a song with unsaved edits asks
*Save*, *Discard* or *Cancel*.

### D6 – iTunes library contract additions

Added to the *iTunes library contract* in `README.md` by the pull request that first relies on each:

- **iTunes copies imported files.** *Copy files to iTunes Media folder when adding to library* is on.
  After each import, iLibrarian checks that the new track's location is outside the queue folder; if not,
  the import stops with an error and the source file is not moved.
- **The library XML is shared.** *Share iTunes Library XML with other applications* is on, so
  `ITUNES_LIBRARY_XML` exists and is current (D12).
- **The comment belongs to iLibrarian** for managed songs (D4).
- **The ROOT playlist exists**, a regular playlist named `ROOT_PLAYLIST_NAME`.

### D7 – Queue sources

The queue is a snapshot built when it is loaded (or when the state file is loaded, D8):

- **iTunes playlist:** its songs in playlist order.
- **Folder:** audio files (`.m4a`, `.mp3`) directly in the folder, oldest *date modified* first.
  Subfolders, including `__itunes-tools-added__`, are not included.
- **Library songs with missing or mutated metadata:** grey or yellow songs (D5), found through the library
  index (D12), oldest *Date Added* first. This is the adoption path for the existing library; an adopted
  song goes to the end of ROOT on its first save (D3).

The queue control shows the source name, the position (n / N), previous and next buttons, and a search box
to jump to a song. Because ROOT order is import order, the user controls it by choosing which song to
import next.

### D8 – State file

A small YAML file holds the queue source (kind plus playlist name, folder path or nothing) and the current
position (index, plus the song's persistent ID or file path). On load the queue is rebuilt from the source
and the position is found by identity, falling back to the index. Default folder: `APP_FOLDER\librarian`.

### D9 – Saving a file not in iTunes imports it

*Save song* on a file not in iTunes runs a single process (D18), `import_song`:

1. Write the edited tags and iLB metadata to the file (`mutagen`).
2. Add the file to the library through COM (`AddFile`), waiting for the operation to finish.
3. Check the copy rule (D6); stop with an error if it is broken.
4. Append the track to the ROOT playlist and add it to any playlists chosen in the playlist selector.
5. Move the source file to `__itunes-tools-added__` in the queue folder (a move of a non-library file,
   not a rename, so it is consistent with the no-rename rule).

A failure stops the flow before the move. A partly imported song is caught by the duplicate check (D14).

### D10 – Clearing tracking data and foreign comments

*Clear tracking & comments* keeps iTunes' own frames (`COMM:iTunNORM`, `COMM:iTunSMPB`, gapless and
normalization atoms) and the iLB comment, and removes purchase and account data (ID3 `PRIV`, `WXXX`; M4A
`apID`, `ownr`, `purd` and similar), downloader URLs and other comments. The keep-list and remove-list live
in `common/tags.py`. The file is backed up first (D11).

### D11 – Backups before destructive writes

Before tracking cleanup or any file change (D16), the original file is copied to `APP_FOLDER\backups\`.
Backups are removed manually.

### D12 – Library index from the iTunes library XML

`common/library_index.py` reads `ITUNES_LIBRARY_XML` (no COM, no file access) into an index of songs by
persistent ID with name, artist, album, album artist, comment (hence iLB metadata) and location. It serves
the library queue (D7), the album picture lookup (D15) and the typo and duplicate checks (D14). iTunes
rewrites the XML shortly after changes; iLibrarian updates its in-memory index after its own saves.

### D13 – Online metadata providers

- `MetadataProvider` (abstract): `search(name, artist) -> list[Candidate]` and `fetch(id) -> TrackInfo`.
  Providers only talk to their service.
- `CandidateMatcher`: ranks candidates from any provider by fuzzy similarity of normalized name, artist
  and duration (`rapidfuzz`).
- Providers: **Spotify** (primary; client credentials from `SPOTIFY_CLIENT_ID` and
  `SPOTIFY_CLIENT_SECRET` environment variables, never in the repository), then **iTunes Search API** and
  **Deezer** (no authentication). MusicBrainz with Cover Art Archive is optional later.
- Responses are cached as JSON files in `APP_FOLDER\api-cache`, keyed by provider and normalized query or
  ID.
- Providers live in `common/providers/`, because the Spotify sync application will reuse them.

### D14 – Warnings

Each check is a small Qt-free class returning findings: a level (red or yellow), a stable ID, a message
and an optional fix, which names a process (D18) rather than a UI handler. Running all checks on a song is
itself a process; the warnings panel only shows its findings. Yellow findings can be dismissed; the dismissal is stored in the iLB metadata (`ack`).
Thresholds are parameters in `common/config.py` (D17).

**Red**

- Metadata not in iLB format, unreadable, or of an unknown version.
- Tracking data or foreign comments present (fix: D10).
- iTunes duration differs from the actual duration by more than `DURATION_TOLERANCE_SECONDS`, measured by
  a full ffmpeg decode (fix: `UpdateInfoFromFile()`).
- The song's file is missing.

**Yellow**

- Metadata mutated outside iLibrarian (fix: *Accept*).
- Picture below `ARTWORK_MIN_SIZE`, not square, or larger than `ARTWORK_MAX_SIZE` (D15).
- Possible audio quality issue: bitrate below `MIN_BITRATE_KBPS` or sample rate below
  `MIN_SAMPLE_RATE_HZ`.
- More than one picture in the song; more than one picture hash in the album.
- Possible duplicate: normalized name and artist equal, durations within `DUPLICATE_DURATION_TOLERANCE_SECONDS`.
- Possible album or artist typo: similarity ratio of normalized text (case, diacritics, "The", "&"/"and",
  "feat.") at or above `TYPO_SIMILARITY_THRESHOLD`, not a fixed edit distance.
- ID3v1 tags present; required field empty; file name not following iTunes' pattern (warn only, never
  rename).

### D15 – Artwork

One picture per song, stored as JPEG at `ARTWORK_JPEG_QUALITY`: square, at least `ARTWORK_MIN_SIZE`, scaled
down to `ARTWORK_MAX_SIZE` when larger. Sources: file, clipboard, URL, an online provider, or *Pull from
album*: the picture of another managed song with the same album artist and album, found by picture hash in
the library index.

### D16 – File changes: replace, trim, pitch, speed

All operations that change a song's audio keep its file name (no renaming), back up the old file first
(D11), write the song's metadata (tags, artwork, iLB comment) onto the result with `mutagen`, and, for
library songs, call `UpdateInfoFromFile()` so iTunes picks up the new duration.

- **Replace file** (song toolbar): a file picker chooses a new audio file, for example the full version of
  a song in place of a cut radio edit. The old file's metadata is forced onto a copy of the new audio,
  written next to the old file under the old file name with the new file's extension. When the format is
  the same, that is the old path. When it differs (an `.mp3` for an `.m4a` song), the old file goes to the
  backups and the iTunes track is pointed at the new file by setting its `Location` through COM; a queue
  entry for a file not in iTunes is pointed at it too. The chosen file itself is left untouched.
- **Editor** (state toolbar, *Open editor*): a separate window for the current song, backed by ffmpeg:
  waveform display, trim (start from, end at; no cutting from the middle), pitch and speed. A preview plays
  before the change is applied. Results are re-encoded with the source codec (mostly AAC in `.m4a`, where
  the quality loss is acceptable).

Replacing, trimming and changing pitch or speed are processes (D18) over the ffmpeg client
(`common/audio.py`), which also produces the waveform as plain data. The editor window only paints that
data, plays previews and collects the parameters.

### D17 – Threading, configuration and dependencies

- COM, network and ffmpeg work runs outside the UI thread, each worker thread with its own `ItunesClient`
  (existing rule).
- The player reuses `PlayerWidget`, with previous/next disabled and no automatic next song.
- Tunable parameters are constants in `common/config.py`, with these initial values:

  | Constant                              | Value  |
  |---------------------------------------|--------|
  | `ROOT_PLAYLIST_NAME`                  | `ROOT` |
  | `ARTWORK_MIN_SIZE`                    | 600    |
  | `ARTWORK_MAX_SIZE`                    | 1400   |
  | `ARTWORK_JPEG_QUALITY`                | 90     |
  | `MIN_BITRATE_KBPS`                    | 192    |
  | `MIN_SAMPLE_RATE_HZ`                  | 44100  |
  | `DURATION_TOLERANCE_SECONDS`          | 2      |
  | `DUPLICATE_DURATION_TOLERANCE_SECONDS`| 3      |
  | `TYPO_SIMILARITY_THRESHOLD`           | 0.85   |

- New dependencies, each added by the pull request that first needs it: `mutagen` (tags), `httpx` (HTTP),
  `rapidfuzz` (fuzzy matching). ffmpeg and ffprobe are external binaries, located through `common/config.py`.

### D18 – Qt-free processes over reusable clients

The window only orchestrates (see *Design principles* in `README.md`). Everything it does is reachable
without Qt, so later work can run the same processes without the UI.

- **Clients.** Each underlying component sits behind a reusable client with typed (Pydantic) inputs and
  outputs and its own exceptions, and never imports Qt:
  - `ItunesClient`, extended to write song fields, add files, add songs to playlists, set a track's
    location, set artwork and call `UpdateInfoFromFile()`;
  - the tag client in `common/tags.py` (`mutagen`);
  - `LibraryIndex` (D12);
  - the `MetadataProvider` classes and `CandidateMatcher` (D13);
  - the ffmpeg client in `common/audio.py`;
  - the backup store (D11).

  Clients another application may need live in `itunes_tools.common`.
- **Processes.** Every action of the window is a function or class in `itunes_tools.librarian`, outside
  `librarian/ui/`. It receives the clients it uses as parameters and returns Pydantic results. This covers:
  - building a queue (D7) and reading and writing the state file (D8);
  - reading a song's full metadata;
  - saving a song (D2 – D4), including `import_song` (D9) and playlist changes (D3);
  - clearing tracking data (D10);
  - artwork normalization and the album lookup (D15);
  - online lookup and applying a candidate (D13);
  - running the checks and their fixes (D14);
  - replacing and processing audio (D16).
- **Edits are data.** The window collects a song's edits in a Pydantic `SongChanges` (changed fields,
  picture, iLB fields, playlists) and passes it to the save process. A non-empty `SongChanges` is what the
  save status shows (D5).
- **Decisions are parameters.** Processes never ask the user anything. Every choice the window asks for
  (which file, which candidate, which album picture, *Save* / *Discard* / *Cancel*) is made in the UI and
  passed in. A process missing a decision raises an error instead of guessing.
- **Progress and errors.** Long processes report progress through a plain callback parameter, not Qt
  signals. Failures raise exceptions deriving from `LibrarianError`; client exceptions are wrapped with
  the original as `__cause__`, as `ItunesClient` does with COM errors. Qt workers turn callbacks into
  signals and show errors in the window.
- **Threads.** Qt workers call processes from their own thread with their own clients (D17).
- **Tests.** Clients, processes and checks are unit-tested with fake clients and without Qt. UI tests
  cover only the wiring.

## Use cases

Numbered after the sorter's UC-1 to UC-8 and grouped by the pull request that delivers them. Each is
a GitHub issue with the `librarian` label (#10 to #27); issue numbers are one above the UC numbers.

### PR 1 – Read-only display

**UC-9 (#10): Step through an iTunes playlist.** As a user, I want to load an iTunes playlist as a queue and see
one song at a time with all its metadata.

1. *Load playlist* lists the iTunes playlists and loads the chosen one as the queue.
2. The queue control shows the playlist name, n / N, previous and next buttons, and a search box to jump
   to a song.
3. The song view shows the artwork, iTunes, file info and iLB blocks (read-only) and the metadata status
   (D5).
4. The player plays the current song and stops at its end; previous/next are disabled.

**UC-10 (#11): Step through a folder of new songs.** As a user, I want to load a folder of audio files waiting
to be imported.

1. *Load folder* builds the queue from the folder's `.m4a` and `.mp3` files, oldest date modified first,
   without subfolders.
2. For a file not in iTunes, the iTunes block shows the file's tags; the metadata status is red.

**UC-11 (#12): Queue of library songs with missing or mutated metadata.** As a user, I want to adopt my existing
library song by song.

1. *Load library queue* builds the queue from the library index (D12): songs whose metadata status is grey
   or yellow, oldest Date Added first.
2. A song saved during the session stays in the queue until the queue is rebuilt.

**UC-12 (#13): Save and load the queue state.** As a user, I want to resume where I stopped.

1. *Save state* writes the queue source and position to a YAML file (D8).
2. *Load state* rebuilds the queue from its source and returns to the saved song, or the nearest position
   when the song is gone.

### PR 2 – Editing and custom metadata

**UC-13 (#14): Edit and save song metadata.** As a user, I want to edit a song's fields and save or discard the
changes.

1. Editable fields of the iTunes block can be changed; the save status shows unsaved changes.
2. *Save song* writes through COM for library songs and with `mutagen` for files (D2).
3. *Discard changes* restores the last saved values.
4. Leaving a song with unsaved changes asks *Save*, *Discard* or *Cancel*.

**UC-14 (#15): iLB custom metadata.** As a user, I want saved songs to be managed by iLibrarian.

1. Saving writes the iLB JSON (D4) with the metadata and picture hashes.
2. The iLB block edits the note and the *custom* flag; the metadata status is green, grey or yellow as in
   D5.
3. A mutated song offers *Accept*, which recomputes the hash.
4. The first save of a library song that is not managed yet appends it to the end of ROOT (D3).

**UC-15 (#16): Save a new song to iTunes.** As a user, I want saving a file from a folder queue to put it in
iTunes.

1. *Save song* on a file not in iTunes imports it as in D9: tags, add, copy check, ROOT playlist, move to
   `__itunes-tools-added__`.
2. A broken copy rule stops the import with an error that explains the iTunes setting to change.
3. The queue entry then shows the library song (metadata status green).

**UC-16 (#17): Add a song to playlists.** As a user, I want to add the current song to more playlists.

1. *Playlists…* lists every playlist that can hold songs (smart playlists and folders cannot), with the
   song's current playlists checked.
2. Checking a playlist adds the song to it; unchecking removes it (fire and forget, D3). For a file not in
   iTunes, the choice is applied when it is imported.

**UC-17 (#18): Clear tracking data and foreign comments.** As a user, I want to remove tracking data from a song.

1. The button removes the frames on the remove-list and keeps those on the keep-list (D10).
2. The file is backed up first (D11); a library song is then re-read by iTunes.

**UC-18 (#19): Set a song's artwork.** As a user, I want to replace a song's artwork.

1. *Pick file*, *Paste from clipboard* and *Paste from URL* set the picture.
2. The picture is normalized (D15) and replaces all pictures of the song on save.

**UC-19 (#20): Pull artwork from the album.** As a user, I want to reuse the picture of the album's other songs.

1. *Pull from album* is enabled when a managed song with the same album artist and album has a picture.
2. When the album has several picture hashes, the user picks one.

### PR 3 – Online lookup

**UC-20 (#21): Look up a song on Spotify.** As a user, I want to fill in metadata from Spotify.

1. The lookup searches by the current name and artist and lists candidates ranked by similarity (D13).
2. *Send to song* copies one field; *Send all* copies name, artist, album, album artist, year, track and
   disc numbers and the picture.
3. Choosing a candidate links the song (`sp`); *Custom* marks it as not on Spotify.
4. Responses are cached (D13).

**UC-21 (#22): Fallback providers.** As a user, I want results from other sources when Spotify has none.

1. A provider selector offers iTunes Search and Deezer.
2. The same candidate list and send actions work for every provider.

### PR 4 – Warnings

**UC-22 (#23): Warnings panel and red checks.** As a user, I want to see what is wrong with the current song.

1. Red and yellow findings are listed in their sections; a finding with a fix shows a fix button.
2. The red checks of D14 run when a song is shown and after it is saved.

**UC-23 (#24): Yellow checks.** As a user, I want hints about possible problems.

1. The yellow checks of D14 run as in UC-22.
2. A yellow finding can be dismissed; the dismissal is saved with the song.

### PR 5 – Song file changes

**UC-24 (#25): Replace a song's file.** As a user, I want to swap a song's audio for a better version while
keeping its metadata.

1. *Replace file* opens a file picker for the new audio file.
2. The old file goes to the backup folder; the new audio takes its place with the old metadata (D16).
3. A new file of another format keeps the old file name with its own extension, and the iTunes track
   points at it.
4. A library song shows the new duration from iTunes after the replacement.

**UC-25 (#26): Waveform and trim.** As a user, I want to trim unwanted parts at a song's start and end.

1. *Open editor* shows the song's waveform with start and end markers.
2. A preview plays the trimmed result; *Apply* writes it as in D16.

**UC-26 (#27): Pitch and speed.** As a user, I want to change a song's pitch and speed.

1. Pitch and speed controls change the preview.
2. *Apply* writes the result as in D16, together with any trim.

## Suggested pull requests

One branch and pull request per domain. A pull request may carry several plans (one per use case or pair)
so each step stays reviewable in `git diff` before it is committed to the branch.

| PR | Domain                      | Use cases    | Introduces                                                                          |
|----|-----------------------------|--------------|-------------------------------------------------------------------------------------|
| 1  | Read-only display           | UC-9 – UC-12 | Qt-free process layer and its fake clients for tests (D18), window, queue model and control, song view, player reuse, `common/tags.py` (reading, `mutagen`), `IlbMetadata` (reading), `common/library_index.py`, state file |
| 2  | Editing and custom metadata | UC-13 – UC-19 | Writing through COM and `mutagen`, iLB metadata writing, import, ROOT, playlists, tag cleanup, backups, artwork; library contract updates (D6) |
| 3  | Online lookup               | UC-20, UC-21 | `common/providers/`, `CandidateMatcher`, cache, `httpx`, `rapidfuzz`                |
| 4  | Warnings                    | UC-22, UC-23 | Check framework, warnings panel, `common/audio.py` (ffmpeg duration)                 |
| 5  | Song file changes           | UC-24 – UC-26 | File replacement, editor window, waveform drawing, ffmpeg processing               |

PR 1 comes first and PR 2 second; PRs 3 to 5 depend only on them and can come in any order. PR 2 is the
largest; splitting it into plans of UC-13 – UC-15, UC-16 – UC-17 and UC-18 – UC-19 keeps each review
small. PR 1 and the editor part of PR 5 (new Qt work: the window, custom waveform painting) are good
Learning-mode candidates.

## Open questions

None.
