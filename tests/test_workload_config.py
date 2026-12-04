from pathlib import Path
from typing import Any

import pytest
from workload_fakes import write_config

from ai_coach.workload.config import (
    ScreenConfig,
    WorkloadConfigError,
    default_config,
    load_config,
    title_patterns,
)

FULL = """
[calendar]
work = ["Работа"]
personal = ["Дом ", "Семья"]
hobby = ["Хобби"]
rest = ["Отдых"]
ignore = ["Праздники"]

[paths]
todo = "/synthetic/todo.json"
hb_watch = "/synthetic/hb-watch"
"""


@pytest.fixture(autouse=True)
def clean_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AI_COACH_WORKLOAD_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def test_categories_come_from_config(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", FULL))
    assert config.category("Работа") == "work"
    assert config.category("Семья") == "personal"
    assert config.category("Хобби") == "hobby"
    assert config.category("Отдых") == "rest"


def test_ignored_calendar_is_ignore(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", FULL))
    assert config.category("Праздники") == "ignore"


def test_unmarked_calendar_is_unknown(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", FULL))
    assert config.category("Неразмеченный") == "unknown"


def test_names_are_compared_by_strip(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", FULL))
    assert config.category("Дом") == "personal"
    assert config.category("  Работа  ") == "work"


def test_paths_come_from_config(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", FULL))
    assert config.todo_path == Path("/synthetic/todo.json")
    assert config.hb_watch_path == Path("/synthetic/hb-watch")


def test_config_without_paths_uses_defaults(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", '[calendar]\nwork = ["A"]\n'))
    home = tmp_path / "home"
    assert config.todo_path == home / ".claude" / "todo.json"
    assert config.hb_watch_path == home / "bin" / "hb-watch"


def test_claude_projects_path_is_expanded(tmp_path: Path) -> None:
    text = '[paths]\nclaude_projects = "~/synthetic-claude"\n'
    config = load_config(write_config(tmp_path / "w.toml", text))
    assert config.claude_projects_path == tmp_path / "home" / "synthetic-claude"


def test_claude_projects_path_defaults_to_claude_projects(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", '[calendar]\nwork = ["A"]\n'))
    assert config.claude_projects_path == tmp_path / "home" / ".claude" / "projects"


def test_no_file_gives_default_claude_projects_path(tmp_path: Path) -> None:
    config = load_config(tmp_path / "missing.toml")
    assert config.claude_projects_path == tmp_path / "home" / ".claude" / "projects"


def test_config_with_calendars_is_configured(tmp_path: Path) -> None:
    assert load_config(write_config(tmp_path / "w.toml", FULL)).has_calendar


def test_config_with_only_paths_has_no_calendar(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", '[paths]\ntodo = "/synthetic/t.json"\n'))
    assert not config.has_calendar


def test_no_file_means_no_calendar_and_default_paths(tmp_path: Path) -> None:
    config = load_config(tmp_path / "missing.toml")
    assert not config.has_calendar
    assert config.todo_path == tmp_path / "home" / ".claude" / "todo.json"
    assert config.hb_watch_path == tmp_path / "home" / "bin" / "hb-watch"


def test_default_config_has_empty_calendar_marks_and_ignore() -> None:
    config = default_config()
    assert (config.categories, config.ignore) == ({}, frozenset())


def test_no_file_gives_unknown_category_for_any_calendar(tmp_path: Path) -> None:
    assert load_config(tmp_path / "missing.toml").category("Работа") == "unknown"


def test_config_file_is_read_as_utf8_whatever_the_locale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Path.read_text

    def ascii_by_default(self: Path, encoding: str | None = None, errors: str | None = None) -> str:
        return real(self, encoding=encoding or "ascii", errors=errors)

    path = write_config(tmp_path / "w.toml", FULL)
    monkeypatch.setattr(Path, "read_text", ascii_by_default)
    assert load_config(path).category("Работа") == "work"


def test_broken_toml_is_clear_error(tmp_path: Path) -> None:
    path = write_config(tmp_path / "w.toml", "[calendar\nwork = ")
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def screen_of(tmp_path: Path, text: str) -> ScreenConfig:
    config = load_config(write_config(tmp_path / "s.toml", text))
    assert config.screen is not None
    return config.screen


def test_no_screen_section_means_no_screen(tmp_path: Path) -> None:
    assert load_config(write_config(tmp_path / "w.toml", FULL)).screen is None


def test_no_file_means_no_screen(tmp_path: Path) -> None:
    assert load_config(tmp_path / "missing.toml").screen is None


def test_empty_screen_section_is_configured_with_defaults(tmp_path: Path) -> None:
    screen = screen_of(tmp_path, "[screen]\n")
    assert screen.url == "http://127.0.0.1:5600"
    assert screen.work == screen.hobby == screen.browser == screen.meeting == frozenset()
    assert screen.title == {}


def test_screen_url_comes_from_config(tmp_path: Path) -> None:
    assert screen_of(tmp_path, '[screen]\nurl = "http://127.0.0.1:5999"\n').url == (
        "http://127.0.0.1:5999"
    )


def test_screen_apps_are_lowercased(tmp_path: Path) -> None:
    screen = screen_of(
        tmp_path,
        '[screen]\nwork = ["Alpha Editor"]\nhobby = ["BetaGame"]\n'
        'browser = ["Gamma Browser"]\nmeeting = ["DeltaCall"]\n',
    )
    assert screen.work == {"alpha editor"}
    assert screen.hobby == {"betagame"}
    assert screen.browser == {"gamma browser"}
    assert screen.meeting == {"deltacall"}


def test_meeting_names_keep_case_for_the_server_query(tmp_path: Path) -> None:
    screen = screen_of(tmp_path, '[screen]\nmeeting = ["DeltaCall", "epsilon"]\n')
    assert screen.meeting_names == ("DeltaCall", "epsilon")


def test_screen_title_rules_are_read(tmp_path: Path) -> None:
    text = '[screen.title.alpha]\nwork = ["proj-a", "proj-b"]\nhobby = ["fun"]\n'
    assert screen_of(tmp_path, text).title == {
        "alpha": {"work": ["proj-a", "proj-b"], "hobby": ["fun"]}
    }


def test_screen_title_with_one_class_is_allowed(tmp_path: Path) -> None:
    title = screen_of(tmp_path, '[screen.title.alpha]\nwork = ["x"]\n').title
    assert title["alpha"].get("hobby", []) == []


def test_screen_title_app_keeps_case_as_in_toml(tmp_path: Path) -> None:
    assert list(screen_of(tmp_path, '[screen.title.AlphaEdit]\nwork = ["x"]\n').title) == [
        "AlphaEdit"
    ]


def test_screen_does_not_break_calendar_and_paths(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "w.toml", FULL + '\n[screen]\nwork = ["a"]\n'))
    assert config.category("Работа") == "work"
    assert config.todo_path == Path("/synthetic/todo.json")


def test_screen_bad_regex_is_config_error(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", "[screen.title.alpha]\nwork = ['(unclosed']\n")
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def test_screen_bad_regex_in_hobby_is_config_error(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", "[screen.title.alpha]\nhobby = ['ok', '[bad']\n")
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def test_screen_quote_in_regex_is_config_error(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", "[screen.title.alpha]\nwork = ['a\"b']\n")
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def test_screen_unknown_key_in_title_is_config_error(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", '[screen.title.alpha]\nwork = ["x"]\nrest = ["y"]\n')
    with pytest.raises(WorkloadConfigError):
        load_config(path)


@pytest.mark.parametrize("key", ["work", "hobby", "browser", "meeting"])
def test_screen_apps_must_be_a_list(tmp_path: Path, key: str) -> None:
    path = write_config(tmp_path / "s.toml", f'[screen]\n{key} = "alpha"\n')
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def test_screen_apps_must_be_strings(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", "[screen]\nwork = [1, 2]\n")
    with pytest.raises(WorkloadConfigError):
        load_config(path)


@pytest.mark.parametrize("cat", ["work", "hobby"])
def test_screen_title_rules_must_be_a_list(tmp_path: Path, cat: str) -> None:
    path = write_config(tmp_path / "s.toml", f'[screen.title.alpha]\n{cat} = "x"\n')
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def test_screen_url_must_be_a_string(tmp_path: Path) -> None:
    with pytest.raises(WorkloadConfigError):
        load_config(write_config(tmp_path / "s.toml", "[screen]\nurl = 5600\n"))


def test_screen_title_app_must_be_a_table(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", '[screen.title]\nalpha = "x"\n')
    with pytest.raises(WorkloadConfigError):
        load_config(path)


def test_broken_toml_with_screen_section_is_clear_error(tmp_path: Path) -> None:
    with pytest.raises(WorkloadConfigError):
        load_config(write_config(tmp_path / "s.toml", "[screen\nwork = "))


def test_env_overrides_default_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_config(tmp_path / "env.toml", FULL)
    monkeypatch.setenv("AI_COACH_WORKLOAD_CONFIG", str(path))
    assert load_config().category("Работа") == "work"


def test_env_pointing_to_missing_file_means_no_calendar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AI_COACH_WORKLOAD_CONFIG", str(tmp_path / "nope.toml"))
    assert not load_config().has_calendar


def test_default_location_is_in_home_config_dir(tmp_path: Path) -> None:
    folder = tmp_path / "home" / ".config" / "ai-coach"
    folder.mkdir(parents=True)
    write_config(folder / "workload.toml", FULL)
    assert load_config().category("Работа") == "work"


def test_title_patterns_returns_the_list() -> None:
    assert title_patterns({"work": ["a", "b"]}, "alpha", "work") == ["a", "b"]


def test_title_patterns_without_class_is_empty() -> None:
    assert title_patterns({}, "alpha", "work") == []


def test_title_patterns_quote_is_config_error() -> None:
    with pytest.raises(WorkloadConfigError, match="кавычка"):
        title_patterns({"work": ['a"b']}, "alpha", "work")


def test_title_patterns_bad_regex_is_config_error() -> None:
    with pytest.raises(WorkloadConfigError, match="плохая regex"):
        title_patterns({"work": ["("]}, "alpha", "work")


def test_title_patterns_not_a_list_is_config_error() -> None:
    with pytest.raises(WorkloadConfigError, match="списком строк"):
        title_patterns({"hobby": "x"}, "alpha", "hobby")


# --- [calendar.demand] ---

DEMAND_CAL = '[calendar]\nwork = ["Работа"]\npersonal = ["Дом"]\n'


def test_calendar_demand_challenge_matches_title_ignoring_case(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = ["воркшоп", "design"]\n'
    config = load_config(write_config(tmp_path / "c.toml", text))
    assert config.demand("work", "Design review") == "challenge"
    assert config.demand("work", "ВОРКШОП по плану") == "challenge"
    assert config.demand("work", "Дизайн DESIGN") == "challenge"


def test_calendar_demand_pattern_is_case_insensitive_without_flag(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = ["design"]\n'
    config = load_config(write_config(tmp_path / "c.toml", text))
    assert config.demand("work", "DESIGN sync") == "challenge"


def test_calendar_demand_work_without_match_is_hindrance(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = ["design"]\n'
    config = load_config(write_config(tmp_path / "c.toml", text))
    assert config.demand("work", "Синк") == "hindrance"


def test_calendar_demand_without_section_is_hindrance_for_work(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "c.toml", DEMAND_CAL))
    assert config.demand("work", "Синк") == "hindrance"
    assert config.demand_rules == {}


@pytest.mark.parametrize("category", ["personal", "hobby", "rest", "unknown", "ignore"])
def test_calendar_demand_not_work_is_none(tmp_path: Path, category: str) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = ["design"]\n'
    config = load_config(write_config(tmp_path / "c.toml", text))
    assert config.demand(category, "Design review") is None


def test_calendar_demand_title_none_gives_default(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = [".*"]\n'
    config = load_config(write_config(tmp_path / "c.toml", text))
    assert config.demand("work", None) == "hindrance"
    assert config.demand("work", "") == "hindrance"


def test_calendar_demand_empty_challenge_list_has_no_rules(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path / "c.toml", DEMAND_CAL + "[calendar.demand]\n"))
    assert config.demand_rules == {}
    assert config.demand("work", "x") == "hindrance"


@pytest.mark.parametrize("key", ["hindrance", "other"])
def test_calendar_demand_foreign_key_is_config_error(tmp_path: Path, key: str) -> None:
    text = DEMAND_CAL + f'[calendar.demand]\n{key} = ["x"]\n'
    with pytest.raises(WorkloadConfigError, match=key):
        load_config(write_config(tmp_path / "c.toml", text))


def test_calendar_demand_quote_is_config_error(tmp_path: Path) -> None:
    text = DEMAND_CAL + "[calendar.demand]\nchallenge = ['a\"b']\n"
    with pytest.raises(WorkloadConfigError, match=r"^Конфиг нагрузки: кавычка .*поддерживается\.$"):
        load_config(write_config(tmp_path / "c.toml", text))


def test_calendar_demand_bad_regex_is_config_error(tmp_path: Path) -> None:
    text = DEMAND_CAL + "[calendar.demand]\nchallenge = ['(unclosed']\n"
    with pytest.raises(WorkloadConfigError, match="плохая regex"):
        load_config(write_config(tmp_path / "c.toml", text))


def test_calendar_demand_inline_case_flag_is_config_error(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = ["(?i)x"]\n'
    with pytest.raises(WorkloadConfigError, match="calendar.demand.challenge"):
        load_config(write_config(tmp_path / "c.toml", text))


def test_calendar_demand_must_be_a_list_of_strings(tmp_path: Path) -> None:
    for value in ('"x"', "[1]"):
        text = DEMAND_CAL + f"[calendar.demand]\nchallenge = {value}\n"
        with pytest.raises(WorkloadConfigError):
            load_config(write_config(tmp_path / "c.toml", text))


def test_calendar_demand_list_error_names_the_key(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = "x"\n'
    with pytest.raises(WorkloadConfigError, match=r"calendar\.demand\.challenge должен"):
        load_config(write_config(tmp_path / "c.toml", text))


def test_calendar_demand_does_not_break_categories(tmp_path: Path) -> None:
    text = DEMAND_CAL + '[calendar.demand]\nchallenge = ["x"]\n'
    config = load_config(write_config(tmp_path / "c.toml", text))
    assert config.category("Работа") == "work"
    assert config.category("Дом") == "personal"
    assert config.has_calendar


# --- [screen] challenge / hindrance ---


def screen_cfg(tmp_path: Path, text: str) -> ScreenConfig:
    screen = load_config(write_config(tmp_path / "d.toml", text)).screen
    assert screen is not None
    return screen


def weather_cfg(tmp_path: Path, text: str) -> Any:
    return load_config(write_config(tmp_path / "w.toml", text)).weather


def test_weather_section_gives_config(tmp_path: Path) -> None:
    from ai_coach.workload.config import WeatherConfig

    config = weather_cfg(tmp_path, "[weather]\nlatitude = 52.5234\nlongitude = 13.4114\n")
    assert config == WeatherConfig(52.5234, 13.4114)


def test_weather_no_section_is_none(tmp_path: Path) -> None:
    assert weather_cfg(tmp_path, FULL) is None


def test_weather_limits_are_inclusive(tmp_path: Path) -> None:
    from ai_coach.workload.config import WeatherConfig

    config = weather_cfg(tmp_path, "[weather]\nlatitude = -90.0\nlongitude = 180.0\n")
    assert config == WeatherConfig(-90.0, 180.0)


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ('[weather]\nlatitude = "52.5"\nlongitude = 13.4\n', "weather.latitude"),
        ("[weather]\nlatitude = 52.5\nlongitude = true\n", "weather.longitude"),
        ("[weather]\nlatitude = 120.0\nlongitude = 13.4\n", "weather.latitude"),
        ("[weather]\nlatitude = 90.5\nlongitude = 13.4\n", "weather.latitude"),
        ("[weather]\nlatitude = 52.5\nlongitude = -180.5\n", "weather.longitude"),
        ("[weather]\nlatitude = nan\nlongitude = 13.4\n", "weather.latitude"),
        ("[weather]\nlatitude = 52.5\nlongitude = nan\n", "weather.longitude"),
        ("[weather]\nlongitude = 13.4\n", "weather.latitude"),
        ("[weather]\nlatitude = 52.5\n", "weather.longitude"),
    ],
)
def test_weather_bad_section_is_config_error(tmp_path: Path, text: str, key: str) -> None:
    with pytest.raises(WorkloadConfigError, match=key):
        weather_cfg(tmp_path, text)


def test_screen_demand_lists_are_lowercased(tmp_path: Path) -> None:
    screen = screen_cfg(
        tmp_path,
        '[screen]\nwork = ["A", "B"]\nmeeting = ["M"]\nchallenge = ["a"]\nhindrance = ["B", "m"]\n',
    )
    assert screen.challenge == frozenset({"a"})
    assert screen.hindrance == frozenset({"b", "m"})


def test_screen_demand_without_keys_is_empty(tmp_path: Path) -> None:
    screen = screen_cfg(tmp_path, '[screen]\nwork = ["a"]\n')
    assert screen.challenge == frozenset()
    assert screen.hindrance == frozenset()


def test_screen_demand_in_both_lists_is_config_error(tmp_path: Path) -> None:
    text = '[screen]\nwork = ["Alpha", "Beta"]\nchallenge = ["Alpha"]\nhindrance = ["ALPHA"]\n'
    with pytest.raises(WorkloadConfigError, match="alpha") as err:
        load_config(write_config(tmp_path / "d.toml", text))
    assert "challenge" in str(err.value)
    assert "hindrance" in str(err.value)


@pytest.mark.parametrize("key", ["challenge", "hindrance"])
def test_screen_demand_unknown_app_is_config_error(tmp_path: Path, key: str) -> None:
    text = f'[screen]\nwork = ["alpha"]\nhobby = ["game"]\n{key} = ["game"]\n'
    with pytest.raises(WorkloadConfigError, match="game"):
        load_config(write_config(tmp_path / "d.toml", text))


@pytest.mark.parametrize("key", ["challenge", "hindrance"])
def test_screen_demand_allows_meeting_and_title_apps(tmp_path: Path, key: str) -> None:
    text = (
        f'[screen]\nmeeting = ["Call"]\n{key} = ["call", "Editor"]\n'
        '[screen.title.editor]\nwork = ["x"]\n'
    )
    assert getattr(screen_cfg(tmp_path, text), key) == frozenset({"call", "editor"})


@pytest.mark.parametrize("key", ["challenge", "hindrance"])
def test_screen_demand_must_be_a_list(tmp_path: Path, key: str) -> None:
    path = write_config(tmp_path / "d.toml", f'[screen]\nwork = ["a"]\n{key} = "a"\n')
    with pytest.raises(WorkloadConfigError):
        load_config(path)


@pytest.mark.parametrize("key", ["challenge", "hindrance"])
def test_screen_demand_list_error_names_the_key(tmp_path: Path, key: str) -> None:
    path = write_config(tmp_path / "d.toml", f'[screen]\nwork = ["a"]\n{key} = "a"\n')
    with pytest.raises(WorkloadConfigError) as err:
        load_config(path)
    assert str(err.value) == f"Конфиг нагрузки: screen.{key} должен быть списком строк."


def test_screen_apps_list_error_names_the_key(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", '[screen]\nwork = "a"\n')
    with pytest.raises(WorkloadConfigError) as err:
        load_config(path)
    assert str(err.value) == "Конфиг нагрузки: screen.work должен быть списком строк."


def test_screen_url_error_text(tmp_path: Path) -> None:
    path = write_config(tmp_path / "s.toml", "[screen]\nurl = 5600\n")
    with pytest.raises(WorkloadConfigError) as err:
        load_config(path)
    assert str(err.value) == "Конфиг нагрузки: screen.url должен быть строкой."


@pytest.mark.parametrize("key", ["challenge", "hindrance"])
def test_screen_demand_must_be_strings(tmp_path: Path, key: str) -> None:
    path = write_config(tmp_path / "d.toml", f'[screen]\nwork = ["a"]\n{key} = [1]\n')
    with pytest.raises(WorkloadConfigError):
        load_config(path)
