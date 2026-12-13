import flet as ft
import httpx
from datetime import date, datetime
from typing import Callable, Optional, Union

from config import COLORS, FONT_SIZE_BASE, FONT_SIZE_LG, FONT_SIZE_XL, SNACK_DURATION_MS
from database import db
from i18n import t
from ui.formatters import TimeFormatter


def guard_task_action(action, *, generation=None, on_stale=None):
    if generation is None:
        generation = db.data_generation

    async def guarded(*args):
        async with db.generation_lock:
            if generation == db.data_generation:
                return await action(*args)
            if on_stale:
                on_stale()

    return guarded


class DictationDraft:
    def __init__(self, field: ft.TextField):
        self.field = field
        self.prefix = field.value or ""
        self.preview: str | None = self.prefix

    def apply(self, text: str) -> None:
        if self.preview != (self.field.value or ""):
            self.preview = None
            return
        words = text.strip()
        if words:
            space = " " if self.prefix and not self.prefix[-1].isspace() and words[0] not in ".,!?;:" else ""
            self.preview = self.prefix + space + words
            self.field.value = self.preview
            self.field.update()


def form_dropdown(*, value, options, label=None, on_select=None) -> ft.Dropdown:
    return ft.Dropdown(
        value=value, options=options, label=label, on_select=on_select,
        expand=True, filled=True, fill_color=COLORS["input_bg"],
        bgcolor=COLORS["card"], border_color=COLORS["border"], border_radius=8,
        content_padding=ft.Padding.symmetric(horizontal=12, vertical=14),
        menu_height=320,
    )


def picker_date(value: date) -> date:
    if isinstance(value, datetime):
        return value.astimezone().date() if value.tzinfo is not None else value.date()
    return value


def markdown_text(value: str, *, heading_size: int = FONT_SIZE_XL,
                  extension_set=ft.MarkdownExtensionSet.GITHUB_WEB) -> ft.Markdown:
    body = ft.TextStyle(size=FONT_SIZE_BASE)
    heading = ft.TextStyle(size=heading_size, weight=ft.FontWeight.BOLD)
    subheading = ft.TextStyle(size=FONT_SIZE_LG, weight=ft.FontWeight.BOLD)
    minor_heading = ft.TextStyle(size=FONT_SIZE_BASE, weight=ft.FontWeight.BOLD)
    code = ft.TextStyle(size=FONT_SIZE_BASE, font_family="monospace")
    styles = ft.MarkdownStyleSheet(
        h1_text_style=heading, h2_text_style=subheading, h3_text_style=subheading,
        h4_text_style=minor_heading, h5_text_style=minor_heading, h6_text_style=minor_heading,
        p_text_style=body, blockquote_text_style=body, img_text_style=body,
        table_head_text_style=minor_heading, table_body_text_style=body,
        list_bullet_text_style=body, checkbox_text_style=body, code_text_style=code,
    )
    return ft.Markdown(value, selectable=True, extension_set=extension_set,
                       md_style_sheet=styles, code_style_sheet=styles, latex_style=body)


def friendly_http_error(exc: Union[Exception, str]) -> str:
    """Classify an HTTP exception or error string into a user-friendly translated message."""
    if isinstance(exc, httpx.TimeoutException):
        return t("error_timeout")
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code == 401:
            return t("invalid_api_key")
        if code == 403:
            return t("error_forbidden")
        if code == 429:
            return t("error_rate_limit")
        if 500 <= code < 600:
            return t("error_server")
        return t("error_unknown_http")
    if isinstance(exc, httpx.ConnectError):
        return t("error_connection")

    text = str(exc).lower()
    if "timeout" in text:
        return t("error_timeout")
    if "401" in text or "authentication" in text:
        return t("invalid_api_key")
    if "403" in text:
        return t("error_forbidden")
    if "429" in text:
        return t("error_rate_limit")
    if "connect" in text or "getaddrinfo" in text:
        return t("error_connection")
    if any(f"{c}" in text for c in range(500, 600)):
        return t("error_server")
    return t("error_unknown_http")


def format_duration(minutes: int) -> str:
    """Format duration - delegates to TimeFormatter."""
    return TimeFormatter.minutes_to_display(minutes)


def seconds_to_time(seconds: int) -> str:
    """Format seconds - delegates to TimeFormatter."""
    return TimeFormatter.seconds_to_display(seconds)


def format_timer_display(seconds: int) -> str:
    """Format timer display - delegates to TimeFormatter."""
    return TimeFormatter.seconds_to_timer(seconds)



def accent_btn(text: str, on_click: Callable[[ft.ControlEvent], None]) -> ft.Button:
    return ft.Button(
        text,
        on_click=on_click,
        bgcolor=COLORS["accent"],
        color=COLORS["on_accent"],
    )


def danger_btn(
    text: str,
    on_click: Callable[[ft.ControlEvent], None],
    icon: Optional[str] = None,
) -> ft.Button:
    return ft.Button(
        text,
        on_click=on_click,
        bgcolor=COLORS["danger"],
        color=COLORS["white"],
        icon=icon,
    )


class SnackService:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.snack = ft.SnackBar(
            content=ft.Text(""),
            bgcolor=COLORS["card"],
            duration=SNACK_DURATION_MS,
        )
        page.overlay.append(self.snack)

    def show(
        self,
        message: str,
        color: Optional[str] = None,
        update: bool = True,
        action_label: Optional[str] = None,
        on_action: Optional[Callable] = None,
    ) -> None:
        self.snack.open = False
        foreground = COLORS["on_accent"] if color == COLORS["accent"] else COLORS["white"]
        self.snack.content = ft.Text(message, color=foreground)
        self.snack.bgcolor = color or COLORS["card"]
        # Optional action button (e.g. "Add time" after completing a task).
        self.snack.action = action_label
        self.snack.on_action = (lambda e: on_action()) if on_action else None
        self.snack.open = True
        if update:
            self.page.update()
