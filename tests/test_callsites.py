"""Which logger calls the static checks see, and what they know about each one."""

from __future__ import annotations

import sys
import types
from importlib.machinery import ModuleSpec
from pathlib import Path

import pytest

from storylog.callsites import LogCall, iter_modules, scan_module


def scan(tmp_path: Path, source: str) -> list[LogCall]:
    path = tmp_path / "jobs.py"
    path.write_text(source, encoding="utf-8")
    return scan_module(path, "jobs")


class TestWhichCallsCount:
    def test_a_logger_can_be_an_attribute(self, tmp_path: Path) -> None:
        [call] = scan(tmp_path, "self.logger.info('hello')\n")
        assert call.is_string

    def test_an_object_that_only_might_be_a_logger_is_left_out(self, tmp_path: Path) -> None:
        assert scan(tmp_path, "loggers['jobs'].info('hello')\n") == []

    @pytest.mark.parametrize("arguments", ["", "*parts"])
    def test_a_call_without_a_visible_message_is_left_out(
        self, tmp_path: Path, arguments: str
    ) -> None:
        assert scan(tmp_path, f"logger.info({arguments})\n") == []

    def test_the_message_can_be_a_keyword(self, tmp_path: Path) -> None:
        [call] = scan(tmp_path, "logger.info(msg='hello')\n")
        assert call.is_string


@pytest.mark.parametrize(
    ("arguments", "level"),
    [
        pytest.param("30, 'hello'", 30, id="a number"),
        pytest.param("logging.WARNING, 'hello'", 30, id="a name from logging"),
        pytest.param("WARNING, 'hello'", 30, id="an imported name"),
        pytest.param("level=logging.ERROR, msg='hello'", 40, id="a keyword"),
        pytest.param("pick_level(), 'hello'", None, id="only known when it runs"),
    ],
)
def test_the_level_of_a_log_call(tmp_path: Path, arguments: str, level: int | None) -> None:
    [call] = scan(tmp_path, f"logger.log({arguments})\n")
    assert call.level == level


class TestWhereAnEventComesFrom:
    def test_an_import_under_another_name(self, tmp_path: Path) -> None:
        source = "import shop.telemetry.events as ev\nlogger.info(ev.OrderPlaced())\n"
        [call] = scan(tmp_path, source)
        assert call.constructor == "shop.telemetry.events.OrderPlaced"

    def test_a_star_import_hides_it(self, tmp_path: Path) -> None:
        source = "from shop.telemetry.events import *\nlogger.info(OrderPlaced())\n"
        [call] = scan(tmp_path, source)
        assert call.constructor != "shop.telemetry.events.OrderPlaced"


class TestWhatCanBeScanned:
    def test_a_single_module(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        path = tmp_path / "one_module.py"
        path.write_text("", encoding="utf-8")
        monkeypatch.syspath_prepend(tmp_path)
        assert list(iter_modules("one_module")) == [("one_module", path, False)]

    def test_a_package_that_is_not_installed_is_named(self) -> None:
        with pytest.raises(ModuleNotFoundError, match="cannot find 'not_installed'"):
            list(iter_modules("not_installed"))

    def test_a_module_made_while_running_has_no_source(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        module = types.ModuleType("made_up")
        module.__spec__ = ModuleSpec("made_up", None)
        monkeypatch.setitem(sys.modules, "made_up", module)
        with pytest.raises(ModuleNotFoundError, match="'made_up' has no source file"):
            list(iter_modules("made_up"))
