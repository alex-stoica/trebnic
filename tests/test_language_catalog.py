import ast
import re
from datetime import date
from pathlib import Path
from string import Formatter

import pytest

import i18n
from formatters import TimeFormatter


def test_catalog_has_matching_languages_and_format_fields():
    folder = Path(i18n.__file__).parent
    tree = ast.parse((folder / "i18n.py").read_text(encoding="utf-8"))
    catalog = next(n.value for n in tree.body if isinstance(n, ast.AnnAssign)
                   and isinstance(n.target, ast.Name) and n.target.id == "_TRANSLATIONS")
    assert len(catalog.keys) == len(i18n._TRANSLATIONS)
    for key, texts in i18n._TRANSLATIONS.items():
        assert set(texts) == {"en", "ro"} and all(texts.values()), key
        assert all("\\n" not in text and not re.search(r"\n\s*:", text) for text in texts.values()), key
        forms = [sorted(field for _, field, _, _ in Formatter().parse(text) if field is not None)
                 for text in texts.values()]
        assert forms[0] == forms[1], key
    files = list(folder.glob("*.py"))
    for package in folder.iterdir():
        if (package / "__init__.py").is_file():
            files.extend(package.rglob("*.py"))
    for file in files:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8-sig"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "t"
                    and node.args and isinstance(node.args[0], ast.Constant)):
                assert node.args[0].value in i18n._TRANSLATIONS, (file.name, node.lineno)


@pytest.mark.parametrize(("language", "duration", "stamp", "number"), [
    ("en", "2 hrs", "Monday, Nov 30, 2026", "1.5"),
    ("ro", "2 ore", "luni, 30 nov. 2026", "1,5"),
])
def test_locale_controls_dates_durations_and_decimals(monkeypatch, language, duration, stamp, number):
    monkeypatch.setattr(i18n, "_current_language", language)
    assert TimeFormatter.minutes_to_display(120) == duration
    assert i18n.format_date(date(2026, 11, 30), "%A, %b %d, %Y") == stamp
    assert i18n.format_number(1.5) == number
