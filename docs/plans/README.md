# Plans

Implementation and learning plans, as described in `CLAUDE.md` (*Plan records*).
Statuses: `Draft` → `Approved` → `In progress` → `Ready for review` → `Complete` (or `Paused`, `Superseded`).

| Plan | Purpose | Mode | Status | Committed |
|------|---------|------|--------|-----------|
| [001](001-itunes-client-for-sorter.md) | Finish `ItunesClient` for the sorter: richer `Song`, config paths, offline artwork cache, `create_playlist` | Default | Complete | Yes |
| [002](002-sorter-mvp-window.md) | Sorter MVP: main window, song list, import from iTunes and saving a full-dump YAML sorter file (UC-1, UC-4) | Default | Complete | Yes |
| [003](003-player-and-quick-play.md) | Shared player widget; sorter plays songs in sorting order, speaker icon on the playing row, quick play row buttons (UC-5, UC-6) | Default | Complete | Yes |
| [004](004-open-save-and-commit.md) | Sorter *Open* / *Save* of sorter files and *Commit to iTunes* as a new playlist (UC-2, UC-3) | Default | Complete | Yes |
| [005](005-groups.md) | Sorter groups: add, rename, delete, season groups, move a song to a group, saved in the sorter file (UC-7) | Default | Complete | Yes |
| [006](006-selection-and-drag-drop.md) | Sorter selection (click, Shift, Ctrl; songs only), drag and drop of songs and groups, cut and paste, multi-song *Move to group* (UC-8) | Default | Complete | Yes |
| [007](007-librarian-playlist-queue.md) | iLibrarian: load an iTunes playlist as a queue and show one song at a time, read-only, with metadata status and player; `common/tags.py`, `IlbMetadata` reading (UC-9) | Default | Complete | No |
| [008](008-librarian-folder-queue.md) | iLibrarian: load a folder of new songs as a queue; file tags in the iTunes block, red status, playing files not in iTunes (UC-10) | Default | Complete | No |
| [009](009-librarian-library-queue.md) | iLibrarian: queue of library songs with missing or mutated metadata, re-scanned through COM and the files (UC-11) | Default | Complete | No |
