import asyncio
import json
import logging
import tomllib
from pathlib import Path
import flet as ft
from datetime import date, datetime
from typing import Callable, Optional

logger = logging.getLogger(__name__)

from config import (
    COLORS,
    color_scheme_roles,
    BORDER_RADIUS,
    PageType,
    PermissionResult,
    FONT_SIZE_BASE,
    FONT_SIZE_LG,
    FONT_SIZE_SM,
    DIALOG_WIDTH_MD,
    SPACING_XS,
    SPACING_SM,
    SPACING_MD,
    SPACING_LG,
    SPACING_2XL,
    PADDING_SM,
    PADDING_MD,
    PADDING_LG,
    PADDING_XL,
    PADDING_2XL,
)
from models.entities import AppState, Task
from database import BackupPasswordRequired, DatabaseError, db
from services.auth import SETTING_ENCRYPTION_ENABLED, SETTING_FIELDS_MIGRATED
from services.logic import TaskService
from services.crypto import LOCKED_PLACEHOLDER
from services.notification_service import notification_service, NotificationBackend, OverdueDigestResult
from services.settings_service import SettingsService
from services.stats import stats_service
from ui.helpers import danger_btn, seconds_to_time, SnackService
from ui.dialogs.base import open_dialog
from events import event_bus, AppEvent
from i18n import LANGUAGES, format_date, get_language, set_language, t
from ui.components.progress_card import progress_card


def app_version_label() -> str:
    app_dir = Path(__file__).resolve().parents[2]
    project = app_dir.parent / "pyproject.toml"
    if project.is_file():
        with project.open("rb") as source:
            metadata = tomllib.load(source)
        return t("app_version").format(version=metadata["project"]["version"],
                                       build=metadata["tool"]["flet"]["build_number"])
    info = json.loads((app_dir / "_build_info.json").read_text(encoding="utf-8"))
    return t("app_version").format(**info)


class ProfilePage:
    def __init__(
        self,
        page: ft.Page,
        state: AppState,
        task_service: TaskService,
        settings_service: SettingsService,
        snack: SnackService,
        navigate: Callable[[PageType], None],
    ) -> None:
        self.page = page
        self.state = state
        self.task_service = task_service
        self.settings_service = settings_service
        self.snack = snack
        self.navigate = navigate
        self._color_scheme_lock = asyncio.Lock()
        self._alarm_status = None
        self._avatar_path: Optional[str] = None
        self._avatar_icon: Optional[ft.Icon] = None
        self._avatar_image: Optional[ft.Image] = None
        self._file_picker = ft.FilePicker()
        self.page.services.append(self._file_picker)

    def cleanup(self) -> None:
        """Remove file picker from page services. Call when the page is destroyed."""
        if self._file_picker in self.page.services:
            self.page.services.remove(self._file_picker)

    def _on_avatar_click(self, e: ft.ControlEvent) -> None:
        """Open file picker to select avatar image."""
        async def _pick_avatar() -> None:
            files = await self._file_picker.pick_files(
                allowed_extensions=["png", "jpg", "jpeg", "gif", "webp"],
                dialog_title=t("select_profile_photo"),
            )
            if files and len(files) > 0:
                self._avatar_path = files[0].path
                if self._avatar_icon and self._avatar_image:
                    self._avatar_icon.visible = False
                    self._avatar_image.src = self._avatar_path
                    self._avatar_image.visible = True
                    self.page.update()
        self.page.run_task(_pick_avatar)

    def _build_language_toggle(self) -> ft.Container:
        buttons = {}

        def select(language: str) -> None:
            if get_language() == language:
                return
            self.state.language = language
            set_language(language)
            for key, button in buttons.items():
                button.bgcolor = COLORS["accent"] if key == language else "transparent"
                button.content.controls[1].color = COLORS["on_accent"] if key == language else None
            event_bus.emit(AppEvent.LANGUAGE_CHANGED)

            async def persist() -> None:
                try:
                    await db.set_setting("language", language)
                except DatabaseError as ex:
                    self.snack.show(f"{t('failed')}: {ex}", COLORS["danger"])
            self.page.run_task(persist)

        flags = Path(__file__).resolve().parents[1] / "flags"
        for language, country in (("en", "gb"), ("ro", "ro")):
            option = LANGUAGES[language]
            buttons[language] = ft.Container(
                content=ft.Row([
                    ft.Image(src=(flags / f"{country}.png").read_bytes(), width=22, height=15,
                             fit=ft.BoxFit.CONTAIN, exclude_from_semantics=True),
                    ft.Text(option["code"], size=12, weight="bold",
                            color=COLORS["on_accent"] if get_language() == language else None),
                ], spacing=SPACING_SM, tight=True),
                tooltip=option["name"],
                padding=ft.Padding.symmetric(horizontal=PADDING_MD, vertical=PADDING_LG),
                border_radius=12, ink=True,
                bgcolor=COLORS["accent"] if get_language() == language else "transparent",
                on_click=lambda e, lang=language: select(lang),
            )
        return ft.Container(
            content=ft.Row(list(buttons.values()), spacing=SPACING_XS, tight=True),
            bgcolor=COLORS["input_bg"], border_radius=16, padding=2,
        )

    def _export_data(self, e: ft.ControlEvent) -> None:
        """Export all app data to a JSON file."""
        async def _do_export() -> None:
            try:
                data = await db.export_all()
                settings = data["settings"]
                if settings.get(SETTING_ENCRYPTION_ENABLED) and not settings.get(SETTING_FIELDS_MIGRATED):
                    self.snack.show(t("notif_unlock_first"), COLORS["danger"])
                    return
                result = await self._file_picker.save_file(
                    dialog_title=t("export_data"),
                    file_name=f"trebnic_backup_{datetime.now():%Y%m%d_%H%M%S}.json",
                    file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=["json"],
                    src_bytes=json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"),
                )
                if result:
                    self.snack.show(f"{t('exported_to')} {result}")
            except (DatabaseError, OSError, ValueError, RuntimeError):
                self.snack.show(t("export_failed"), COLORS["danger"])

        self.page.run_task(_do_export)

    def _import_data(self, e: ft.ControlEvent) -> None:
        """Import app data from a JSON backup file."""
        async def _do_import() -> None:
            try:
                files = await self._file_picker.pick_files(
                    file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=["json"],
                    dialog_title=t("import_data"), with_data=True,
                )
                if not files:
                    return
                data = json.loads(files[0].bytes or b"")
                db.validate_backup_shape(data, allow_legacy=True)
            except (OSError, RuntimeError, ValueError):
                self.snack.show(t("backup_invalid"), COLORS["danger"])
                return

            password = ft.TextField(label=t("backup_password"), password=True,
                                    can_reveal_password=True, visible=False)
            protection = ft.Text(t("backup_restore_protection"), size=FONT_SIZE_SM, visible=False)

            async def confirm_import(ce: ft.ControlEvent) -> None:
                if confirm.disabled:
                    return
                confirm.disabled = cancel.disabled = True
                self.page.update()
                try:
                    await db.import_all(
                        projects=data["projects"], tasks=data["tasks"],
                        time_entries=data.get("time_entries", []), daily_notes=data.get("daily_notes", []),
                        settings=data.get("settings", {}), stored_fields=db.backup_uses_stored_fields(data),
                        backup_password=password.value or None,
                    )
                    await self.task_service.reload_state_async()
                except BackupPasswordRequired:
                    if password.visible:
                        password.error = t("incorrect_password" if password.value else "please_enter_password")
                    password.value = ""
                    password.visible = protection.visible = True
                    confirm.disabled = cancel.disabled = False
                    self.page.update()
                    return
                except DatabaseError:
                    close()
                    self.snack.show(t("import_failed"), COLORS["danger"])
                    return
                close()
                event_bus.emit(AppEvent.DATA_RESET)
                self.snack.show(t("import_success"))

            confirm = danger_btn(t("import_data"), confirm_import)
            cancel = ft.TextButton(t("cancel"), on_click=lambda _: close())
            _, close = open_dialog(
                self.page,
                t("import_confirm_title"),
                ft.Container(
                    width=DIALOG_WIDTH_MD,
                    content=ft.Column([ft.Text(t("import_confirm_body")), password, protection],
                                      tight=True, scroll=ft.ScrollMode.AUTO),
                ),
                lambda _: [cancel, confirm],
            )

        self.page.run_task(_do_import)

    def _build_data_management_section(self) -> ft.Container:
        def action(label: str, description: str, icon, callback) -> ft.ListTile:
            return ft.ListTile(
                leading=ft.Icon(icon, color=COLORS["accent"], size=22),
                title=ft.Text(t(label), size=FONT_SIZE_LG, weight=ft.FontWeight.W_600),
                subtitle=ft.Text(t(description), size=12, color=COLORS["done_text"]),
                trailing=ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18),
                content_padding=ft.Padding.symmetric(horizontal=0, vertical=PADDING_SM),
                min_leading_width=24, horizontal_spacing=SPACING_LG,
                on_click=callback,
            )

        return ft.Container(
            content=ft.Column([
                ft.Text(t("data_management"), weight="bold", size=16),
                action("export_data", "backup_export_hint", ft.Icons.FILE_DOWNLOAD_OUTLINED, self._export_data),
                ft.Divider(height=1, color=COLORS["border"]),
                action("import_data", "backup_import_hint", ft.Icons.FILE_UPLOAD_OUTLINED, self._import_data),
            ], spacing=SPACING_SM),
            bgcolor=COLORS["card"], padding=PADDING_2XL, border_radius=BORDER_RADIUS,
        )

    def _open_reset_dialog(self, e: ft.ControlEvent) -> None:
        keyword = t("reset_keyword")
        reset_btn = danger_btn(t("reset_everything"), lambda e: None)
        reset_btn.disabled = True

        def on_input_change(e: ft.ControlEvent) -> None:
            typed = (e.control.value or "").strip()
            reset_btn.disabled = typed != keyword
            reset_btn.update()

        confirm_field = ft.TextField(
            hint_text=t("type_reset_to_confirm").format(keyword=keyword),
            text_size=FONT_SIZE_BASE,
            hint_style=ft.TextStyle(size=FONT_SIZE_BASE),
            border_color=COLORS["border"],
            bgcolor=COLORS["input_bg"],
            border_radius=BORDER_RADIUS,
            text_align=ft.TextAlign.CENTER,
            on_change=on_input_change,
        )

        def confirm(e: ft.ControlEvent) -> None:
            async def _reset() -> None:
                try:
                    await self.task_service.reset()
                except DatabaseError as ex:
                    self.snack.show(t("factory_reset_failed").format(error=ex), COLORS["danger"])
                    return
                close()
                event_bus.emit(AppEvent.DATA_RESET)
                self.snack.show(t("all_data_reset"), COLORS["danger"])
            self.page.run_task(_reset)

        reset_btn.on_click = confirm

        content = ft.Container(
            width=DIALOG_WIDTH_MD,
            content=ft.Column(
                [
                    ft.Icon(
                        ft.Icons.WARNING_AMBER_ROUNDED,
                        size=48,
                        color=COLORS["danger"],
                    ),
                    ft.Text(
                        t("cannot_be_undone"),
                        size=FONT_SIZE_LG,
                        weight="bold",
                        color=COLORS["danger"],
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Text(
                        t("all_data_deleted"),
                        size=FONT_SIZE_BASE,
                        text_align=ft.TextAlign.CENTER,
                        color=COLORS["done_text"],
                    ),
                    confirm_field,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=SPACING_2XL,
            ),
        )

        _, close = open_dialog(
            self.page,
            t("factory_reset_title"),
            content,
            lambda c: [
                ft.TextButton(t("cancel"), on_click=c),
                reset_btn,
            ],
        )

    async def _save_color_scheme(self, scheme: str) -> None:
        async with self._color_scheme_lock:
            if self.state.color_scheme != scheme:
                await db.set_setting("color_scheme", scheme)
                self.state.color_scheme = scheme
                event_bus.emit(AppEvent.COLOR_SCHEME_CHANGED, scheme)

    def _build_color_scheme_picker(self, on_change) -> ft.SegmentedButton:
        return ft.SegmentedButton(
            segments=[
                ft.Segment(value="classic", label=t("scheme_classic")),
                ft.Segment(value="petrol_gold", label=t("scheme_petrol_gold")),
            ],
            selected=[self.state.color_scheme], on_change=on_change,
            style=ft.ButtonStyle(
                color={ft.ControlState.SELECTED: COLORS["bg"], ft.ControlState.DEFAULT: COLORS["white"]},
                bgcolor={ft.ControlState.SELECTED: COLORS["accent"], ft.ControlState.DEFAULT: COLORS["input_bg"]},
                padding=ft.Padding.symmetric(horizontal=PADDING_MD),
                text_style=ft.TextStyle(size=FONT_SIZE_BASE),
            ),
        )

    def show_alarm_access(self, allowed: Optional[bool]) -> None:
        if self._alarm_status is None:
            return
        status, button = self._alarm_status.controls
        status.value = t("alarm_unknown" if allowed is None else "alarm_exact" if allowed else "alarm_approximate")
        button.visible = allowed is not True
        if self._alarm_status.parent is not None:
            self._alarm_status.update()

    async def _request_alarm_access(self, e):
        await notification_service.request_exact_alarm_permission()
        self.show_alarm_access(notification_service.exact_access)

    def _build_preferences_section(self) -> ft.Container:
        """Persist preferences when they change."""
        switches = []

        def display_scheme() -> None:
            scheme_picker.selected = [self.state.color_scheme]
            accent = color_scheme_roles(self.state.color_scheme)["primary_fixed"]
            for switch in switches:
                switch.active_color = accent
            self.page.update()

        async def change_scheme(e: ft.ControlEvent) -> None:
            try:
                await self._save_color_scheme(e.data[0])
            except DatabaseError as ex:
                self.snack.show(f"{t('failed')}: {ex}", COLORS["danger"])
            display_scheme()

        scheme_picker = self._build_color_scheme_picker(change_scheme)

        def on_email_change(e: ft.ControlEvent) -> None:
            self.state.email_weekly_stats = e.control.value

            async def _do() -> None:
                try:
                    await db.set_setting("email_weekly_stats", e.control.value)
                except DatabaseError as ex:
                    self.snack.show(f"{t('failed')}: {ex}", COLORS["danger"])
            self.page.run_task(_do)

        email_cb = ft.Checkbox(
            value=self.state.email_weekly_stats,
            label=t("email_weekly_stats"),
            label_style=ft.TextStyle(size=FONT_SIZE_LG),
            on_change=on_email_change,
        )

        notification_sub_controls = ft.Column(spacing=SPACING_SM)

        async def _save_notification_setting(key, value):
            await db.set_setting(key, value)
            if await notification_service.reschedule_digests() is False:
                self.snack.show(t("notification_retry"), COLORS["danger"])

        def _persist(db_key: str, value: object) -> None:
            async def _do() -> None:
                try:
                    await _save_notification_setting(db_key, value)
                except (DatabaseError, OSError, RuntimeError) as ex:
                    self.snack.show(f"{t('failed')}: {ex}", COLORS["danger"])
            self.page.run_task(_do)

        def on_notifications_toggle(e: ft.ControlEvent) -> None:
            async def _toggle() -> None:
                if e.control.value:
                    result = await notification_service.request_permission()
                    if result == PermissionResult.DENIED:
                        e.control.value = False
                        self.snack.show(t("notification_permission_denied"), COLORS["danger"])
                        self.page.update()
                        return
                    self.snack.show(t("notification_permission_granted"))
                self.state.notifications_enabled = e.control.value
                notification_sub_controls.visible = e.control.value
                try:
                    try:
                        await _save_notification_setting("notifications_enabled", e.control.value)
                    except (DatabaseError, TypeError, ValueError, OSError, RuntimeError) as ex:
                        # Don't let a failed reschedule revert the user's UI choice —
                        # visibility + DB write must stick even if the alarm scheduling
                        # extension throws. Log and surface as a snack.
                        logger.exception("notifications toggle: reschedule failed")
                        self.snack.show(f"{t('failed')}: {ex}", COLORS["danger"])
                finally:
                    self.page.update()
            self.page.run_task(_toggle)

        def on_send_overdue_now(e: ft.ControlEvent) -> None:
            backend = notification_service.backend
            if backend == NotificationBackend.NONE:
                self.snack.show(t("test_notification_unavailable"), COLORS["danger"])
                return

            async def _send() -> None:
                try:
                    result = await notification_service.send_overdue_digest_now()
                    if result is OverdueDigestResult.FAILED:
                        self.snack.show(t(result.value), COLORS["danger"])
                    else:
                        self.snack.show(t(result.value))
                except (OSError, RuntimeError, ValueError) as ex:
                    self.snack.show(t("error_generic").format(error=ex), COLORS["danger"])
            self.page.run_task(_send)

        def time_button(time_key: str, label: str) -> ft.TextButton:
            def change_time(e: ft.ControlEvent) -> None:
                selected = e.control.value
                if selected is None:
                    return
                setattr(self.state, time_key, selected)
                button.content = selected.strftime("%H:%M")
                self.page.update()
                _persist(time_key, button.content)

            def pick_time(e: ft.ControlEvent) -> None:
                self.page.show_dialog(ft.TimePicker(
                    value=getattr(self.state, time_key),
                    hour_format=ft.TimePickerHourFormat.H24,
                    help_text=label, cancel_text=t("cancel"), confirm_text=t("save"),
                    on_change=change_time,
                ))

            button = ft.TextButton(
                getattr(self.state, time_key).strftime("%H:%M"), tooltip=label, on_click=pick_time,
                style=ft.ButtonStyle(
                    color=COLORS["accent"], bgcolor=COLORS["card_hover"],
                    text_style=ft.TextStyle(size=FONT_SIZE_BASE),
                    padding=ft.Padding.symmetric(horizontal=PADDING_MD),
                ),
            )
            return button

        def preference_row(label_key: str, enabled_key: str, *, time_key: str = "",
                           on_toggle=None) -> ft.Row:
            label = t(label_key)
            captions = ft.Column([ft.Text(label, size=FONT_SIZE_LG)], spacing=SPACING_XS, expand=True)
            controls = [captions]

            def change_enabled(e: ft.ControlEvent) -> None:
                setattr(self.state, enabled_key, e.control.value)
                _persist(enabled_key, e.control.value)

            if time_key:
                captions.controls.append(ft.Text(t(f"{label_key}_desc"), size=11, color=COLORS["done_text"]))

                controls.append(time_button(time_key, label))

            switch = ft.Switch(
                value=getattr(self.state, enabled_key), tooltip=label,
                active_color=color_scheme_roles(self.state.color_scheme)["primary_fixed"],
                on_change=on_toggle or change_enabled,
            )
            switches.append(switch)
            controls.append(ft.Container(
                theme_mode=ft.ThemeMode.DARK,
                dark_theme=ft.Theme(use_material3=False),
                content=switch,
            ))
            return ft.Row(controls, spacing=SPACING_SM, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        sleep_times = ft.Column([
            ft.Row([ft.Text(t(key), size=FONT_SIZE_BASE, expand=True), time_button(key, t(key))])
            for key in ("quiet_hours_start", "quiet_hours_end")
        ], visible=self.state.quiet_hours_enabled, spacing=SPACING_XS)

        def toggle_sleep_hours(e: ft.ControlEvent) -> None:
            self.state.quiet_hours_enabled = sleep_times.visible = e.control.value
            self.page.update()
            _persist("quiet_hours_enabled", e.control.value)

        notification_sub_controls.controls = [
            preference_row("quiet_hours_enabled", "quiet_hours_enabled", on_toggle=toggle_sleep_hours),
            sleep_times,
            preference_row("task_nudges", "task_nudges_enabled", time_key="task_nudge_time"),
            preference_row("reading_suggestions", "reading_suggestions_enabled"),
            preference_row("daily_digest", "daily_digest_enabled", time_key="daily_digest_time"),
            preference_row("evening_preview", "evening_preview_enabled", time_key="evening_preview_time"),
            preference_row("overdue_nudge", "overdue_nudge_enabled", time_key="overdue_nudge_time"),
            ft.TextButton(
                t("send_overdue_digest_now"),
                icon=ft.Icons.NOTIFICATIONS_ACTIVE,
                on_click=on_send_overdue_now,
            ),
        ]
        if notification_service.backend == NotificationBackend.FLET_EXTENSION:
            self._alarm_status = ft.Column([
                ft.Text(size=FONT_SIZE_LG),
                ft.TextButton(t("alarm_access"), icon=ft.Icons.ALARM, on_click=self._request_alarm_access),
            ], spacing=SPACING_SM)
            self.show_alarm_access(notification_service.exact_access)
            notification_sub_controls.controls.insert(0, self._alarm_status)
        notification_sub_controls.visible = self.state.notifications_enabled

        def reset_defaults(e: ft.ControlEvent) -> None:
            email_cb.value = False
            self.state.default_estimated_minutes = 15
            self.state.email_weekly_stats = False
            if get_language() != "en":
                self.state.language = "en"
                set_language("en")
                event_bus.emit(AppEvent.LANGUAGE_CHANGED)
            self.page.update()

            async def _persist_reset() -> None:
                try:
                    await self._save_color_scheme("classic")
                    display_scheme()
                    await db.set_setting("default_estimated_minutes", 15)
                    await db.set_setting("email_weekly_stats", False)
                    await db.set_setting("language", self.state.language)
                except DatabaseError as ex:
                    self.snack.show(f"{t('failed')}: {ex}", COLORS["danger"])
            self.page.run_task(_persist_reset)

        return ft.Container(
            content=ft.Column(
                [
                    ft.Text(t("preferences"), weight="bold", size=16),
                    ft.Divider(height=SPACING_SM, color=COLORS["border"]),
                    ft.Row([ft.Text(t("color_scheme"), size=FONT_SIZE_LG), scheme_picker],
                           spacing=SPACING_MD, run_spacing=SPACING_XS, wrap=True),
                    email_cb,
                    preference_row("notifications_enabled", "notifications_enabled", on_toggle=on_notifications_toggle),
                    notification_sub_controls,
                    ft.Divider(height=SPACING_SM, color=COLORS["border"]),
                    ft.Row(
                        [
                            ft.TextButton(
                                t("reset_defaults"),
                                on_click=reset_defaults,
                                style=ft.ButtonStyle(color=COLORS["done_text"]),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                ],
                spacing=SPACING_MD,
            ),
            bgcolor=COLORS["card"],
            padding=PADDING_2XL,
            border_radius=BORDER_RADIUS,
        )

    def _project_time_summary(self) -> str:
        project_ids = {project.id for project in self.state.projects}
        stats = [row for row in stats_service.calculate_project_stats(
            self.state.tasks, self.state.done_tasks, self.state.projects
        ) if row.project_id in project_ids]
        highest = max((row.tracked_seconds for row in stats), default=0)
        if highest <= 0:
            return t("profile_no_project_time")
        leaders = sorted(
            (t("encrypted") if row.project_name == LOCKED_PLACEHOLDER else row.project_name
             for row in stats if row.tracked_seconds == highest), key=str.casefold,
        )
        duration = seconds_to_time(highest)
        if len(leaders) == 1:
            return f"{leaders[0]} · {duration}"
        return t("profile_tied_time").format(projects=", ".join(leaders), duration=duration)

    def _show_completions(self, completed: list[Task]) -> None:
        projects = {p.id: p.name for p in self.state.projects}
        rows = []
        def completion_order(item: Task) -> tuple[float, int]:
            return (item.completed_at.timestamp() if item.completed_at else float("-inf"), item.id or 0)

        for task in sorted(completed, key=completion_order, reverse=True):
            project = projects.get(task.project_id, t("unassigned"))
            locked = project == LOCKED_PLACEHOLDER
            title = t("encrypted") if locked or task.title == LOCKED_PLACEHOLDER else task.title
            when = format_date(task.completed_at, "%b %d, %Y") if task.completed_at else t("missing_completion_date")
            rows.append(ft.ListTile(
                title=ft.Text(title, size=FONT_SIZE_LG),
                subtitle=ft.Text(f"{when} · {t('encrypted') if locked else project}", size=FONT_SIZE_BASE),
            ))
        open_dialog(
            self.page, f"{t('tasks_completed')} ({len(rows)})",
            ft.Container(width=DIALOG_WIDTH_MD, height=min(560, (self.page.height or 640) * 0.6),
                         content=ft.ListView(controls=rows)),
            lambda close: [ft.TextButton(t("close"), on_click=close)],
        )

    def build(self) -> ft.Column:
        completed = [task for task in self.state.done_tasks if not task.is_failed]
        back_btn = ft.IconButton(
            ft.Icons.ARROW_BACK,
            on_click=lambda e: self.navigate(PageType.TASKS),
            icon_color=COLORS["accent"],
        )
        language_toggle = self._build_language_toggle()
        header = ft.Row(
            [
                back_btn,
                ft.Text(t("profile"), size=24, weight="bold"),
                ft.Container(expand=True),
                language_toggle,
            ],
        )

        self._avatar_icon = ft.Icon(
            ft.Icons.ACCOUNT_CIRCLE,
            size=64,
            color=COLORS["accent"],
            visible=self._avatar_path is None,
        )
        self._avatar_image = ft.Image(
            src=self._avatar_path or "",
            width=64,
            height=64,
            fit=ft.BoxFit.COVER,
            border_radius=32,
            visible=self._avatar_path is not None,
        )
        avatar_section = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Stack(
                            [
                                self._avatar_icon,
                                self._avatar_image,
                            ],
                        ),
                        on_click=self._on_avatar_click,
                        ink=True,
                        border_radius=32,
                    ),
                    ft.Text(t("user"), size=18, weight="bold"),
                    ft.Text(app_version_label(), size=FONT_SIZE_SM, color=COLORS["done_text"]),
                    ft.Text(
                        t("tap_photo_to_change"),
                        size=11,
                        color=COLORS["done_text"],
                    ),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=SPACING_SM,
            ),
            alignment=ft.Alignment(0, 0),
            padding=PADDING_LG,
        )

        account_age_card = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.CALENDAR_TODAY, color=COLORS["accent"], size=18),
                    ft.Column(
                        [
                            ft.Text(t("account_age"), weight="bold", size=13),
                            ft.Text(
                                f"{t('since')} {format_date(self.state.account_created or date.today(), '%b %d, %Y')}",
                                color=COLORS["done_text"],
                                size=12,
                            ),
                        ],
                        spacing=SPACING_XS,
                        expand=True,
                    ),
                ],
                spacing=SPACING_LG,
            ),
            bgcolor=COLORS["card"],
            padding=PADDING_XL,
            border_radius=BORDER_RADIUS,
        )

        tasks_completed_card = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.CHECK_CIRCLE, color=COLORS["green"], size=18),
                    ft.Column(
                        [
                            ft.Text(t("tasks_completed"), weight="bold", size=13),
                            ft.Text(
                                str(len(completed)),
                                color=COLORS["done_text"],
                                size=12,
                            ),
                        ],
                        spacing=SPACING_XS,
                        expand=True,
                    ),
                ],
                spacing=SPACING_LG,
            ),
            bgcolor=COLORS["card"],
            padding=PADDING_XL,
            border_radius=BORDER_RADIUS,
            on_click=(lambda _: self._show_completions(completed)) if completed else None,
            ink=bool(completed),
        )

        if completed:
            tasks_completed_card.content.controls.append(ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18))
        most_active_card = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.FOLDER, color=COLORS["blue"], size=18),
                    ft.Column(
                        [
                            ft.Text(t("most_active_project"), weight="bold", size=13),
                            ft.Text(
                                self._project_time_summary(),
                                color=COLORS["done_text"],
                                size=12,
                            ),
                        ],
                        spacing=SPACING_XS,
                        expand=True,
                    ),
                ],
                spacing=SPACING_LG,
            ),
            bgcolor=COLORS["card"],
            padding=PADDING_XL,
            border_radius=BORDER_RADIUS,
        )

        preferences_section = self._build_preferences_section()
        data_management_section = self._build_data_management_section()

        reset_btn_container = ft.Container(
            content=danger_btn(
                t("factory_reset"),
                self._open_reset_dialog,
                icon=ft.Icons.RESTORE,
            ),
            alignment=ft.Alignment(0, 0),
        )

        return ft.Column(
            [
                header,
                progress_card(self.state.tasks, self.state.done_tasks),
                avatar_section,
                ft.Divider(height=SPACING_LG, color=COLORS["border"]),
                account_age_card,
                tasks_completed_card,
                most_active_card,
                ft.Divider(height=SPACING_2XL, color="transparent"),
                preferences_section,
                ft.Divider(height=SPACING_2XL, color="transparent"),
                data_management_section,
                ft.Divider(height=SPACING_2XL, color="transparent"),
                reset_btn_container,
            ],
            spacing=SPACING_MD,
        )
