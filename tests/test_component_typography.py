from unittest.mock import Mock

import pytest

from config import FONT_SIZE_LG
from ui.app_initializer import AppInitializer
from ui.components import duration_knob
from ui.components.progress_card import progress_card


def test_fields_and_pickers_preserve_label_hierarchy():
    page = Mock()
    AppInitializer(page)._setup_page()
    theme = page.theme
    decoration = theme.input_decoration_theme
    label = min(decoration.label_style.size, decoration.floating_label_style.size * 0.75)
    assert label >= max(theme.text_field_theme.text_style.size, theme.dropdown_theme.text_style.size,
                        decoration.hint_style.size)
    calendar = theme.date_picker_theme
    assert calendar.header_help_text_style.size >= calendar.header_headline_text_style.size >= calendar.day_text_style.size
    clock = theme.time_picker_theme
    assert clock.help_text_style.size >= clock.hour_minute_text_style.size >= clock.dial_text_style.size


def test_score_value_fits_its_section():
    header, _, _, _, balance, score, breakdown, rules = progress_card([], []).content.controls
    level = header.controls[1]
    assert level.size >= balance.size >= score.size >= max(breakdown.size, rules.size)


@pytest.mark.parametrize("circular", [True, False])
def test_duration_value_fits_the_estimate_heading(monkeypatch, circular):
    monkeypatch.setattr(duration_knob, "CIRCULAR_SLIDER_AVAILABLE", circular)
    knob = duration_knob.DurationKnob()
    value = knob._circular.inner_text_size if circular else knob._duration_text.size
    assert value <= FONT_SIZE_LG
