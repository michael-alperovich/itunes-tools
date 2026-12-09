from itunes_tools.common.artwork_cache import ArtworkCache
from itunes_tools.librarian.ui.itunes_worker import LibrarianItunesWorker


def test_worker_lists_playlist_names_sorted_case_insensitively(tmp_path, fake_itunes, make_com_playlist):
    fake_itunes.set_playlists(make_com_playlist(0, 1, "beta"), make_com_playlist(0, 2, "Alpha"))
    worker = LibrarianItunesWorker(ArtworkCache(tmp_path))
    listed = []
    worker.playlistsListed.connect(listed.append)

    worker.listPlaylists()

    assert listed == [["Alpha", "beta"]]


def test_worker_loads_a_playlist_as_a_queue(tmp_path, fake_itunes, make_com_track, make_com_playlist):
    track = make_com_track(0, 1, name="Only song")
    fake_itunes.set_library_tracks(track)
    fake_itunes.set_playlists(make_com_playlist(0, 9, "Mix", tracks=[track]))
    worker = LibrarianItunesWorker(ArtworkCache(tmp_path))
    loaded = []
    worker.queueLoaded.connect(loaded.append)

    worker.loadPlaylist("Mix")

    [queue] = loaded
    assert queue.name == "Mix"
    assert [song.name for song in queue.songs] == ["Only song"]


def test_worker_reports_a_missing_playlist(tmp_path, fake_itunes):
    worker = LibrarianItunesWorker(ArtworkCache(tmp_path))
    failures = []
    worker.failed.connect(failures.append)

    worker.loadPlaylist("Gone")

    assert failures == ["There is no playlist named 'Gone' in iTunes."]
