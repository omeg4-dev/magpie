"""Putting an entry back on the clipboard.

The one thing the viewer exists to do, so the shape of the wl-copy call is
worth pinning down: the wrong mime turns a copied PNG into a paste of binary
rubbish in the next text field.
"""

from magpie.paste import path_to_clipboard, to_clipboard

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


class Recorder:
    """Stands in for wl-copy."""

    def __init__(self):
        self.calls = []

    def __call__(self, argv, data):
        self.calls.append((argv, data))
        return 0


def test_text_goes_back_as_text(store):
    entry = store.add(b"a copied line", "text/plain")
    run = Recorder()
    to_clipboard(store, entry, run)

    argv, data = run.calls[0]
    assert data == b"a copied line"
    assert argv[:1] == ["wl-copy"] and "text/plain" in argv


def test_an_image_goes_back_as_its_own_type(store):
    entry = store.add(PNG, "image/png")
    run = Recorder()
    to_clipboard(store, entry, run)

    argv, data = run.calls[0]
    assert data == PNG and "image/png" in argv


def test_the_charset_is_not_passed_through_as_a_type(store):
    # wl-copy wants a mime type, not a mime header.
    entry = store.add(b"hello", "text/plain;charset=utf-8")
    run = Recorder()
    to_clipboard(store, entry, run)

    assert "text/plain;charset=utf-8" not in run.calls[0][0]
    assert "text/plain" in run.calls[0][0]


def test_a_screenshot_is_copied_from_the_file_on_disk(store, tmp_path):
    shot = tmp_path / "shot.png"
    shot.write_bytes(PNG)
    entry = store.add_file(shot, source="screenshot", mime="image/png")
    run = Recorder()
    to_clipboard(store, entry, run)

    assert run.calls[0][1] == PNG


def test_copying_does_not_mark_the_clipboard_sensitive(store):
    # The watcher drops sensitive offers, so a copy from the viewer that set
    # that flag would vanish from the history the moment it was made.
    entry = store.add(b"hello", "text/plain")
    run = Recorder()
    to_clipboard(store, entry, run)

    assert "--sensitive" not in run.calls[0][0]


def test_it_says_whether_it_worked(store):
    entry = store.add(b"hello", "text/plain")
    assert to_clipboard(store, entry, lambda argv, data: 0) is True
    assert to_clipboard(store, entry, lambda argv, data: 1) is False


def test_a_missing_file_is_a_failure_not_a_crash(store, tmp_path):
    shot = tmp_path / "shot.png"
    shot.write_bytes(PNG)
    entry = store.add_file(shot, source="screenshot", mime="image/png")
    shot.unlink()

    assert to_clipboard(store, entry, Recorder()) is False


def test_a_copy_command_failure_is_a_failure_not_a_crash(store):
    entry = store.add(b"hello", "text/plain")

    def unavailable(_argv, _data):
        raise OSError("wl-copy is unavailable")

    assert to_clipboard(store, entry, unavailable) is False


def test_a_screenshots_path_goes_out_as_text(store, tmp_path):
    shot = tmp_path / "shot.png"
    shot.write_bytes(PNG)
    entry = store.add_file(shot, source="screenshot", mime="image/png")
    run = Recorder()

    assert path_to_clipboard(store, entry, run) is True
    argv, data = run.calls[0]
    assert data == str(shot.resolve()).encode()
    assert "text/plain" in argv


def test_an_entry_without_a_file_has_no_path_to_copy(store):
    entry = store.add(b"hello", "text/plain")
    run = Recorder()

    assert path_to_clipboard(store, entry, run) is False
    assert run.calls == []


def test_a_copied_screenshot_finds_its_file_by_content(store, tmp_path):
    # Taking a screenshot puts it on the clipboard, where it is a blob with no
    # path. The same bytes are in the folder, and that is the path you want.
    shot = tmp_path / "shot.png"
    shot.write_bytes(PNG)
    store.add_file(shot, source="screenshot", mime="image/png")
    copied = store.add(PNG, "image/png")
    run = Recorder()

    assert path_to_clipboard(store, copied, run) is True
    assert run.calls[0][1] == str(shot.resolve()).encode()


def test_a_picture_that_exists_nowhere_else_has_no_path(store):
    copied = store.add(PNG, "image/png")
    assert store.file_for(copied) is None


def test_a_screenshot_not_indexed_yet_is_found_in_its_folder(store, tmp_path):
    # The folder is indexed hourly; a screenshot is copied the second it is
    # taken. The file is there, the store just has not been told.
    import time
    copied = store.add(PNG, "image/png")
    month = time.strftime("%Y-%m", time.localtime(copied.first_seen_ms / 1000))
    shot = tmp_path / month / "fresh.png"
    shot.parent.mkdir()
    shot.write_bytes(PNG)
    run = Recorder()

    assert store.file_for(copied) is None
    assert path_to_clipboard(store, copied, run, folder=tmp_path) is True
    assert run.calls[0][1] == str(shot.resolve()).encode()
    assert store.file_for(copied) == str(shot.resolve())  # now indexed


def test_a_different_file_of_the_same_size_is_not_taken_for_it(store, tmp_path):
    import time
    copied = store.add(PNG, "image/png")
    month = time.strftime("%Y-%m", time.localtime(copied.first_seen_ms / 1000))
    other = tmp_path / month / "other.png"
    other.parent.mkdir()
    other.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x01" * 40)

    assert store.file_for(copied, tmp_path) is None
