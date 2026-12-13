import asyncio
import flet as ft
from datetime import date
from typing import Callable, List, Optional

from config import (
    COLORS, PageType, SPACING_SM, SPACING_MD, SPACING_XL,
    PADDING_LG, PADDING_XL, PADDING_3XL,
)
from database import DatabaseError
from i18n import format_date, t
from models.entities import AppState, DailyNote
from services.daily_notes_service import DailyNoteService
from ui.helpers import SnackService, markdown_text

HISTORY_PAGE_SIZE = 50

class NotesView:
    """Notes list page — read-only view of today's note and recent notes.

    Tapping any note opens the full-screen NoteEditorView via navigate callback.
    """

    def __init__(
        self,
        page: ft.Page,
        state: AppState,
        daily_notes_service: DailyNoteService,
        snack: SnackService,
        navigate: Callable[[PageType], None],
    ) -> None:
        self.page = page
        self.state = state
        self._svc = daily_notes_service
        self.snack = snack
        self.navigate = navigate
        self._recent_notes: List[DailyNote] = []
        self._history_lock = asyncio.Lock()
        self._expanded_date: Optional[date] = None
        self._build_controls()

    def _build_controls(self) -> None:
        self._placeholder = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.EDIT_NOTE, color=COLORS["accent"], size=20),
                    ft.Text(t("tap_to_write"), size=14, color=COLORS["done_text"]),
                    ft.Container(expand=True),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=COLORS["done_text"]),
                ],
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=14),
            border_radius=8,
            bgcolor=COLORS["card"],
            on_click=lambda e: self.open_editor(date.today()),
            ink=True,
            visible=True,
        )

        self._note_markdown = markdown_text("")

        self._note_display = ft.Container(
            content=ft.Column(
                [self._note_markdown],
                scroll=ft.ScrollMode.AUTO,
            ),
            bgcolor=COLORS["input_bg"],
            border=ft.Border.all(1, COLORS["border"]),
            border_radius=8,
            padding=PADDING_LG,
            visible=False,
            on_click=lambda e: self.open_editor(date.today()),
            ink=True,
        )

        self._recent_list = ft.Column(controls=[], spacing=SPACING_MD)
        self._older_button = ft.TextButton(on_click=self._load_older, visible=False)

        self._empty_recent = ft.Container(
            content=ft.Column(
                [
                    ft.Icon(ft.Icons.NOTES, size=24, color=COLORS["done_text"]),
                    ft.Text(t("no_notes_yet"), size=14, color=COLORS["done_text"], weight="bold"),
                    ft.Text(t("no_notes_yet_desc"), size=13, color=COLORS["done_text"]),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=SPACING_MD,
            ),
            alignment=ft.Alignment(0, 0),
            padding=ft.Padding.only(top=PADDING_3XL),
            visible=True,
        )

    def open_editor(self, note_date: date) -> None:
        self.state.editing_note_date = note_date
        self.navigate(PageType.NOTE_EDITOR)

    async def _load_today_note(self) -> None:
        if self._svc is None:
            return
        try:
            note = await self._svc.get_note(date.today())
        except DatabaseError:
            self.snack.show(t("notes_load_failed"), COLORS["danger"])
            return

        if note and note.content.strip():
            self._note_markdown.value = note.content
            self._note_display.visible = True
            self._placeholder.visible = False
        else:
            self._note_display.visible = False
            self._placeholder.visible = True

    async def _load_recent_notes(self, *, older: bool = False) -> None:
        if self._svc is None:
            return
        async with self._history_lock:
            if older and not self._older_button.visible:
                return
            before = self._recent_notes[-1].date if older else None
            limit = HISTORY_PAGE_SIZE if older else max(HISTORY_PAGE_SIZE, len(self._recent_notes))
            today = date.today()
            try:
                notes = await self._svc.get_recent_notes(limit + 2, before=before)
            except DatabaseError:
                self.snack.show(t("notes_load_failed"), COLORS["danger"])
                if not older:
                    self._recent_notes.clear()
                    self._older_button.visible = False
                    self._render_recent()
                return
            history = [note for note in notes if note.date != today]
            self._older_button.visible = len(history) > limit
            if not older:
                self._recent_notes.clear()
            self._recent_notes.extend(history[:limit])
            self._render_recent()

    async def _load_older(self, e: ft.ControlEvent) -> None:
        if self._older_button.disabled:
            return
        self._older_button.disabled = True
        try:
            await self._load_recent_notes(older=True)
        finally:
            self._older_button.disabled = False
            self.page.update()

    def _render_recent(self) -> None:
        self._recent_list.controls = [self._build_note_card(note) for note in self._recent_notes]
        self._empty_recent.visible = not self._recent_notes

    def _build_note_card(self, note: DailyNote) -> ft.Container:
        is_expanded = self._expanded_date == note.date
        preview_text = note.content[:120].replace("\n", " ")
        if len(note.content) > 120:
            preview_text += "..."

        date_label = format_date(note.date, "%A, %b %d, %Y")

        children: List[ft.Control] = [
            ft.Row(
                [
                    ft.Icon(ft.Icons.CALENDAR_TODAY, size=14, color=COLORS["accent"]),
                    ft.Text(date_label, size=14, weight="bold"),
                    ft.Container(expand=True),
                    ft.Icon(
                        ft.Icons.EXPAND_LESS if is_expanded else ft.Icons.EXPAND_MORE,
                        size=18,
                        color=COLORS["done_text"],
                    ),
                ],
            ),
        ]

        if is_expanded:
            children.append(markdown_text(note.content, heading_size=14))
            children.append(ft.Row(
                [
                    ft.Container(expand=True),
                    ft.IconButton(
                        icon=ft.Icons.EDIT_OUTLINED,
                        icon_color=COLORS["accent"],
                        tooltip=t("edit"),
                        icon_size=18,
                        on_click=lambda e, n=note: self.open_editor(n.date),
                    ),
                ],
                spacing=0,
            ))
        else:
            children.append(ft.Text(
                preview_text,
                size=13,
                color=COLORS["done_text"],
                max_lines=2,
                overflow=ft.TextOverflow.ELLIPSIS,
            ))

        return ft.Container(
            content=ft.Column(children, spacing=SPACING_SM),
            padding=ft.Padding.all(PADDING_XL),
            border_radius=8,
            bgcolor=COLORS["card"],
            on_click=lambda e, d=note.date: self._toggle_expand(d),
            ink=True,
        )

    def _toggle_expand(self, note_date: date) -> None:
        if self._expanded_date == note_date:
            self._expanded_date = None
        else:
            self._expanded_date = note_date
        self._render_recent()
        self.page.update()

    def refresh(self) -> None:
        self.page.run_task(self._refresh_async)

    async def _refresh_async(self) -> None:
        await self._load_today_note()
        await self._load_recent_notes()
        self.page.update()

    def build(self) -> ft.Column:
        self._older_button.content = t("older_notes")
        today_section = ft.Container(
            content=ft.Column(
                [
                    ft.Text(t("todays_note"), size=16, weight="bold"),
                    self._placeholder,
                    self._note_display,
                ],
                spacing=SPACING_MD,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=ft.Padding.symmetric(horizontal=4, vertical=10),
        )

        recent_section = ft.Column(
            [
                ft.Text(t("recent_notes"), size=16, weight="bold", color=COLORS["done_text"]),
                ft.Divider(height=SPACING_MD, color="transparent"),
                self._empty_recent,
                self._recent_list,
                self._older_button,
            ],
        )

        return ft.Column(
            controls=[
                today_section,
                ft.Divider(color=COLORS["border"]),
                recent_section,
            ],
            spacing=SPACING_XL,
            scroll=ft.ScrollMode.AUTO,
        )
