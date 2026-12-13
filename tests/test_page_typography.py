from datetime import date
from unittest.mock import Mock

import flet as ft
import pytest

from models.entities import AppState, DailyNote
from ui.pages.help_view import HelpPage
from ui.pages.note_editor_view import NoteEditorView
from ui.pages.notes_view import NotesView
from ui.pages.stats_view import StatsPage


def test_recent_note_markdown_fits_its_card():
    view = NotesView(Mock(), AppState(), Mock(), Mock(), Mock())
    day = view._expanded_date = date(2026, 2, 3)
    card = view._build_note_card(DailyNote(day, "# Heading\n\nSome text."))
    header, markdown, _ = card.content.controls
    title = next(control for control in header.controls if isinstance(control, ft.Text))
    styles = markdown.md_style_sheet
    sizes = [getattr(styles, f"h{level}_text_style").size for level in range(1, 7)]
    assert sizes == sorted(sizes, reverse=True)
    assert title.size >= sizes[0] >= sizes[-1] >= styles.p_text_style.size
    assert styles.p_text_style.size >= markdown.code_style_sheet.code_text_style.size


@pytest.mark.parametrize("mobile", [True, False])
def test_note_editor_text_fits_its_heading(mobile):
    view = NoteEditorView(Mock(), AppState(is_mobile=mobile), Mock(), Mock(), Mock())
    page = view.build()
    title = next(control for control in page.controls[0].controls if isinstance(control, ft.Text))
    for field in (view._note_field, view._refine_field):
        assert title.size >= field.text_size >= field.hint_style.size


def test_help_sections_and_stat_cards_keep_their_titles_largest():
    help_page = HelpPage(Mock(), Mock()).build()
    sections = [
        section.content.controls
        for card in help_page.controls if isinstance(card, ft.Container) and isinstance(card.content, ft.Column)
        for section in card.content.controls if isinstance(section, ft.Container) and isinstance(section.content, ft.Column)
    ]
    assert sections
    for title, *descriptions in sections:
        assert all(title.size >= description.size for description in descriptions)

    stats = StatsPage(Mock(), AppState(), Mock(), Mock(), Mock())
    try:
        card = stats._build_stat_card(ft.Icons.TIMER, "blue", "Time", "2 h", "Tracked")
        _, title, value, subtitle = card.content.controls
        assert title.size >= value.size >= subtitle.size
    finally:
        stats.cleanup()
