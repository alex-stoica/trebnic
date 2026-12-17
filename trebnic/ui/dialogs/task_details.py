"""One draft-based editor for task metadata, usable at phone widths."""
from datetime import date
import flet as ft

from config import COLORS
from database import DatabaseError
from database.helpers import TaskEditConflict
from events import AppEvent, event_bus
from i18n import format_date, format_number, format_points, t
from services.crypto import LOCKED_PLACEHOLDER
from services.notification_service import NotificationBackend, notification_service
from ui.components.project_controls import project_dropdown
from ui.formatters import TimeFormatter
from ui.helpers import form_dropdown, picker_date


class TaskDetailsPanel:
    def __init__(self, page, state, service, task, snack):
        self.page, self.state, self.service, self.task, self.snack = page, state, service, task, snack
        self.original = task.editable_metadata()
        self.title = ft.TextField(label=t("details_title"), value=task.title,
            multiline=True, max_lines=3)
        self.estimate = ft.TextField(label=t("details_estimate"),
            value=format_number(task.estimated_seconds / 60, 2).rstrip("0").rstrip(".,") if task.estimated_seconds else "",
            hint_text=t("not_estimated"), keyboard_type=ft.KeyboardType.NUMBER, expand=True)
        self.due = task.due_date
        self._schedule_before_reading = None
        self.reading = ft.Switch(label=t("reading_mode"), value=bool(task.reading_since), on_change=self.change_reading)
        self.due_button = ft.TextButton(self._due_label(), icon=ft.Icons.CALENDAR_TODAY, on_click=self.pick_date)
        self.project = project_dropdown(state.projects, task.project_id)
        self.notes = ft.TextField(label=t("details_notes"), value=task.notes, multiline=True,
            min_lines=3, max_lines=6, hint_text=t("details_notes_hint"))
        self.repeat = ft.Switch(label=t("details_repeat"), value=task.recurrent, on_change=self.change_repeat)
        self.frequency = form_dropdown(label=t("frequency_label"), value=task.recurrence_frequency.value,
            options=[ft.DropdownOption(key=k, text=t("details_" + k)) for k in ("days", "weeks", "months")],
            on_select=self.change_repeat)
        self.interval = ft.TextField(label=t("repeat_every"), value=str(task.recurrence_interval),
            keyboard_type=ft.KeyboardType.NUMBER, width=100)
        self.days = self._day_checks(task.recurrence_weekdays)
        self.weekdays = self._day_row(self.days)
        self.weekdays.visible = task.recurrence_frequency.value == "weeks"
        self.from_completion = ft.Switch(label=t("details_from_completion"), value=task.recurrence_from_completion)
        self.until = ft.TextField(label=t("details_until"),
            value=task.recurrence_end_date.isoformat() if task.recurrence_end_date else "",
            hint_text=t("details_until_hint"))
        self.recurrence_fields = ft.Column([
            ft.Row([self.interval, self.frequency]), self.weekdays, self.from_completion, self.until,
            ft.Text(t("details_recurrence_hint"), size=12, color=COLORS["done_text"]),
        ], visible=task.recurrent, spacing=10, tight=True)
        self.reminder = ft.TextField(label=t("details_reminder_time"), value=task.reminder_time or "",
            hint_text="19:00", keyboard_type=ft.KeyboardType.DATETIME)
        self.reminder_days = self._day_checks(task.reminder_weekdays)
        self.error = ft.Text("", color=COLORS["danger"], visible=False)
        action_style = ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=12, vertical=4),
            text_style=ft.TextStyle(size=14), visual_density=ft.VisualDensity.COMPACT)
        self.save_button = ft.FilledButton(t("save"), on_click=self.save, height=34, style=action_style)
        self.cancel_button = ft.TextButton(t("cancel"), height=34, style=action_style,
            on_click=lambda e: self.page.pop_dialog())

    def _day_checks(self, selected):
        return [ft.Checkbox(value=i in selected, width=28, height=28,
            tooltip=t("recurrence_day_" + key), visual_density=ft.VisualDensity.COMPACT)
            for i, key in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))]

    def _day_row(self, checks):
        return ft.Row([ft.Column([
            ft.Text(t("recurrence_day_" + key), size=12), check,
        ], width=38, spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
            for key, check in zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), checks)],
            wrap=True, spacing=4, run_spacing=4)

    def _due_label(self):
        return format_date(self.due, "%d.%m.%Y") if self.due else t("details_no_date")

    def set_date(self, value):
        self.due = value
        self.due_button.content = self._due_label()
        self.page.update()

    def pick_date(self, e):
        picker = ft.DatePicker(value=self.due or date.today(), first_date=date(2000, 1, 1),
            last_date=date(2100, 12, 31))
        def changed(ev):
            self.set_date(picker_date(ev.control.value))
        picker.on_change = changed
        self.page.show_dialog(picker)

    def change_repeat(self, e):
        self.recurrence_fields.visible = self.repeat.value
        self.weekdays.visible = self.frequency.value == "weeks"
        self.page.update()

    def change_reading(self, e):
        if self.original["reading_since"]:
            return
        if self.reading.value:
            if self._schedule_before_reading is not None:
                return
            self._schedule_before_reading = (
                self.due, self.repeat.value, self.reminder.value,
                tuple(day.value for day in self.reminder_days),
            )
            due, repeat, reminder, days = None, False, "", (False,) * len(self.reminder_days)
        elif self._schedule_before_reading is not None:
            due, repeat, reminder, days = self._schedule_before_reading
            self._schedule_before_reading = None
        else:
            return
        self.repeat.value = self.recurrence_fields.visible = repeat
        self.reminder.value = reminder
        for control, value in zip(self.reminder_days, days):
            control.value = value
        self.set_date(due)

    def open(self):
        from services.scoring import completion_points
        if self.task.title == LOCKED_PLACEHOLDER:
            return
        spent = TimeFormatter.seconds_to_display(self.task.spent_seconds)
        content = ft.Column([
            ft.Container(content=self.title, padding=ft.Padding.only(top=8)),
            ft.Text(t("score_task_reward").format(points=format_points(completion_points(self.task)),
                count=self.task.postponements), size=12, color=COLORS["done_text"]),
            ft.Container(content=ft.Row([
                ft.Icon(ft.Icons.TIMER_OUTLINED, color=COLORS["accent"]),
                ft.Text(t("details_worked").format(time=spent), weight=ft.FontWeight.W_600, expand=True),
            ]), bgcolor=COLORS["input_bg"], padding=12, border_radius=10),
            ft.Row([self.estimate, ft.IconButton(ft.Icons.CLEAR, tooltip=t("not_estimated"),
                on_click=self.clear_estimate)]),
            ft.Text(t("details_estimate_hint"), size=12, color=COLORS["done_text"]),
            self.reading,
            ft.Row([self.due_button, ft.TextButton(t("details_no_date"), on_click=lambda e: self.set_date(None))], wrap=True),
            ft.Row([self.project]), self.notes, self.repeat, self.recurrence_fields,
            self.reminder, ft.Text(t("details_reminder_hint"), size=12, color=COLORS["done_text"]),
            self._day_row(self.reminder_days), self.error,
        ], tight=True, spacing=12, scroll=ft.ScrollMode.AUTO)
        height = max(220, min(620, (self.page.height or 800) - 220))
        self.dialog = ft.AlertDialog(modal=True,
            title=ft.Text(t("task_details"), size=20, weight=ft.FontWeight.W_600),
            title_padding=ft.Padding.only(left=16, right=16, top=16, bottom=4),
            content=ft.Container(content=content, width=460, height=height),
            actions=[self.cancel_button, self.save_button],
            actions_padding=ft.Padding.only(left=16, right=16, top=8, bottom=12),
            inset_padding=ft.Padding.all(16), content_padding=ft.Padding.all(16))
        self.page.show_dialog(self.dialog)

    def clear_estimate(self, e):
        self.estimate.value = ""
        self.page.update()

    async def save(self, e):
        if self.save_button.disabled:
            return
        try:
            raw = (self.estimate.value or "").strip().replace(",", ".")
            try:
                seconds = round(float(raw) * 60) if raw else 0
                if raw and seconds <= 0:
                    raise ValueError()
            except (ValueError, OverflowError):
                raise ValueError("details_invalid_estimate")
            try:
                interval = int(self.interval.value) if self.repeat.value else 1
            except ValueError:
                raise ValueError("details_invalid_interval")
            try:
                until = date.fromisoformat(self.until.value.strip()) if self.repeat.value and self.until.value.strip() else None
            except ValueError:
                raise ValueError("details_invalid_until")
            self.save_button.disabled = self.cancel_button.disabled = True
            self.page.update()
            await self.service.update_task_details(self.task, original=self.original, title=self.title.value or "",
                estimated_seconds=seconds, due_date=self.due, project_id=self.project.value or None,
                notes=self.notes.value or "", recurrent=bool(self.repeat.value), reading=self.reading.value,
                frequency=self.frequency.value, interval=interval,
                weekdays=[i for i, control in enumerate(self.days) if control.value],
                from_completion=bool(self.from_completion.value), until=until,
                reminder_time=(self.reminder.value or "").strip() or None,
                reminder_weekdays=[i for i, control in enumerate(self.reminder_days) if control.value])
        except (ValueError, DatabaseError) as exc:
            key = "details_edit_conflict" if isinstance(exc, TaskEditConflict) else "details_save_failed"
            self.error.value = t(str(exc)) if isinstance(exc, ValueError) else t(key)
            self.error.visible = True
            self.save_button.disabled = self.cancel_button.disabled = False
            self.page.update()
            return
        self.page.pop_dialog()
        event_bus.emit(AppEvent.TASK_UPDATED, self.task)
        event_bus.emit(AppEvent.REFRESH_UI)
        if (self.task.reminder_time and not self.original.get("reminder_time")
                and notification_service.backend == NotificationBackend.FLET_EXTENSION):
            if not self.state.notifications_enabled:
                self.snack.show(t("alarm_disabled"))
                return
            if await notification_service.check_exact_access() is False:
                self.snack.show(t("alarm_saved"), action_label=t("alarm_access"),
                                on_action=lambda: self.page.run_task(notification_service.request_exact_alarm_permission))
                return
        self.snack.show(t("details_saved"))
