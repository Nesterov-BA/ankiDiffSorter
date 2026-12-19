"""Headless fixtures for the core and its Anki collection integration."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

sys.modules.setdefault("aqt", types.SimpleNamespace(mw=None))


@pytest.fixture
def collection(tmp_path, monkeypatch):
    from anki.collection import Collection
    from src import get_diff
    from tests.fake_collection import FakeProgress

    col = Collection(str(tmp_path / "test.anki2"))
    window = types.SimpleNamespace(col=col, progress=FakeProgress())
    monkeypatch.setattr(get_diff, "mw", window)
    try:
        yield col
    finally:
        col.close()


@pytest.fixture(scope="module")
def controller():
    from src.mecab_controller import MecabController
    from src.mecab_controller.basic_mecab_controller import MecabProcessError

    try:
        mecab = MecabController()
        mecab.translate("テスト")
    except MecabProcessError as error:
        pytest.skip(f"MeCab cannot run: {error}")
    return mecab
