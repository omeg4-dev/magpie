"""The file a dragged picture turns into: its name may not depend on what a program claims about its type."""

import os

import pytest

pytest.importorskip("PySide6")

from magpie.store import Store  # noqa: E402
from magpie.window.drag import file_for  # noqa: E402
from magpie.window.shelf import Shelf  # noqa: E402


@pytest.mark.parametrize(("mime", "ending"), [
    ("image/png", "png"), ("image/jpeg", "jpg"), ("image/svg+xml", "svg"), ("image/png;x=1", "png"), ("image/x/../../../../evil", "bin"),
    ("image/../../evil", "bin"), ("image/", "bin"), ("image/a b", "bin"), ("image/" + "a" * 300, "bin")])
def test_it_stays_in_its_folder(tmp_path, monkeypatch, mime, ending):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "run").mkdir()
    store = Store(tmp_path / "store")
    store.add(b"\x89PNG not really", mime)
    path = file_for(store, Shelf(store).items[0])
    assert path is not None and path.suffix == "." + ending
    assert path.resolve().parent == (tmp_path / "run" / f"magpie-drag-{os.getuid()}").resolve()
    assert [p.name for p in (tmp_path / "run").rglob("*") if p.is_file()] == [path.name]
