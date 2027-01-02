"""`scripts/check_slop.py`: what a branch adds, and never a pass it did not earn."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[4]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_slop", REPO / "scripts" / "check_slop.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


slop = _load()


def _repeated(count: int) -> dict[str, object]:
    return {
        "lint": "repeated-logic",
        "key": "a % PAGE",
        "message": f"`a % PAGE` is written out in {count} places",
    }


def test_one_more_copy_of_a_known_expression_is_added() -> None:
    assert slop.added([_repeated(3)], [_repeated(4)]) == [_repeated(4)]


def test_a_finding_the_base_has_is_not_added() -> None:
    assert slop.added([_repeated(3)], [_repeated(3)]) == []
    assert slop.added([_repeated(3)], [_repeated(2)]) == []


def test_findings_that_share_a_key_are_each_held_to_their_own_place_count() -> None:
    base = [_repeated(14), _repeated(3)]
    assert slop.added(base, [_repeated(3), _repeated(14)]) == []
    assert slop.added(base, [_repeated(14), _repeated(4)]) == [_repeated(4)]
    assert slop.added(base, [*base, _repeated(2)]) == [_repeated(2)]


def test_a_finding_the_base_lacks_is_added() -> None:
    cycle = {"lint": "module-cycle", "key": "a,b", "message": "2 modules in `x` use each other"}
    assert slop.added([_repeated(3)], [_repeated(3), cycle]) == [cycle]


@pytest.mark.parametrize(
    ("message", "count"),
    [
        ('`" ".join(a)` is written out in 12 places', 12),
        ('`x.serving` and 1 function more are all `"""A copy of 7 settings"""`', 1),
        ("`Tool::policy` is known outside `Tool`: 4 places in 2 modules", 4),
        ("3 modules in `dw_x` use each other in a circle", 1),
    ],
)
def test_places_are_read_from_each_lints_own_words(message: str, count: int) -> None:
    assert slop.places({"message": message}) == count


def test_a_machine_that_cannot_run_it_is_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(slop.platform, "system", lambda: "Windows")
    monkeypatch.setattr(slop.shutil, "which", lambda _name: None)
    monkeypatch.setattr(slop, "export_base", lambda *_: None)
    monkeypatch.setattr(slop, "export_working_tree", lambda *_: None)
    monkeypatch.setattr(slop, "git", lambda *_: b"abc")
    monkeypatch.setattr(sys, "argv", ["check_slop.py"])
    assert slop.main() == 2
    assert "NOT RUN" in capsys.readouterr().err


def test_an_archive_that_is_not_the_pinned_one_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class Answer:
        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return b"another archive"

    monkeypatch.setattr(slop.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(slop.urllib.request, "urlopen", lambda *_a, **_k: Answer())
    with pytest.raises(slop.NotRunError, match="not the archive pinned"):
        slop.binary(slop.LINUX_X86)
    assert not list(tmp_path.rglob("deslop-please"))
