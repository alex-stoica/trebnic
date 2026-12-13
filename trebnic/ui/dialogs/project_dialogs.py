import flet as ft
from typing import Callable, Optional

from config import (
    COLORS,
    FONT_SIZE_MD,
    ICON_SIZE_MD,
    ICON_SIZE_XL,
    PROJECT_ICONS,
    PROJECT_COLORS,
    DIALOG_WIDTH_SM,
    DIALOG_WIDTH_MD,
    ICON_PICKER_HEIGHT,
    COLOR_PICKER_HEIGHT,
    ICON_GRID_RUNS_COUNT,
    ICON_GRID_MAX_EXTENT,
    ICON_GRID_SPACING,
    FONT_SIZE_LG,
    FONT_SIZE_3XL,
    FONT_SIZE_5XL,
    BORDER_RADIUS_MD,
    SPACING_SM,
    SPACING_MD,
    SPACING_LG,
    SPACING_XL,
    SPACING_2XL,
    PADDING_MD,
    PADDING_XL,
)
from database import DatabaseError
from models.entities import AppState, Project
from project_colors import available_color, color_key
from services.crypto import LOCKED_PLACEHOLDER
from services.project_service import ProjectService
from services.state_manager import StateManager
from ui.components.project_controls import project_edge, project_label
from ui.helpers import accent_btn, danger_btn, SnackService
from ui.dialogs.dialog_state import IconPickerState, ColorPickerState
from events import event_bus, AppEvent
from i18n import t


class IconPickerController:
    """Controller for the icon picker sub-dialog."""

    def __init__(
        self,
        page: ft.Page,
        state: IconPickerState,
        on_confirm: Callable[[str], None],
        on_back: Callable[[], None],
    ) -> None:
        self.page = page
        self.state = state
        self.on_confirm = on_confirm
        self.on_back = on_back
        self._preview_text: Optional[ft.Text] = None
        self._grid: Optional[ft.GridView] = None

    def _on_icon_tap(self, icon: str) -> None:
        """Handle icon selection."""
        self.state.select(icon)
        if self._preview_text:
            self._preview_text.value = icon
        if self._grid:
            for ctrl in self._grid.controls:
                ctrl.bgcolor = (
                    COLORS["accent"] if ctrl.data == icon else COLORS["card"]
                )
        self.page.update()

    def _on_confirm(self, e: ft.ControlEvent) -> None:
        """Handle confirm button click."""
        self.on_confirm(self.state.confirm())

    def build_content(self) -> ft.Container:
        """Build the icon picker content."""
        self._preview_text = ft.Text(self.state.current_icon, size=FONT_SIZE_5XL)

        grid_controls = []
        for icon in PROJECT_ICONS:
            container = ft.Container(
                content=ft.Text(icon, size=FONT_SIZE_3XL),
                alignment=ft.Alignment(0, 0),
                border_radius=BORDER_RADIUS_MD,
                bgcolor=(
                    COLORS["accent"]
                    if icon == self.state.current_icon
                    else COLORS["card"]
                ),
                data=icon,
                on_click=lambda e, ic=icon: self._on_icon_tap(ic),
                ink=True,
            )
            grid_controls.append(container)

        self._grid = ft.GridView(
            runs_count=ICON_GRID_RUNS_COUNT,
            max_extent=ICON_GRID_MAX_EXTENT,
            spacing=ICON_GRID_SPACING,
            run_spacing=ICON_GRID_SPACING,
            height=ICON_PICKER_HEIGHT,
            controls=grid_controls,
        )

        preview_container = ft.Container(
            content=self._preview_text,
            alignment=ft.Alignment(0, 0),
            bgcolor=COLORS["card"],
            border_radius=SPACING_LG,
            padding=PADDING_XL,
            margin=ft.Margin.only(bottom=SPACING_LG),
        )

        return ft.Container(
            width=DIALOG_WIDTH_MD,
            height=375,
            content=ft.Column(
                [preview_container, self._grid],
                tight=True,
                scroll=ft.ScrollMode.AUTO,
            ),
        )

    def build_actions(self) -> list:
        """Build the dialog actions."""
        return [
            ft.TextButton(t("back"), on_click=lambda e: self.on_back()),
            accent_btn(t("select"), self._on_confirm),
        ]


class ColorPickerController:
    """Controller for the color picker sub-dialog."""

    def __init__(
        self,
        page: ft.Page,
        state: ColorPickerState,
        on_confirm: Callable[[str], None],
        on_back: Callable[[], None],
        used_colors=(),
    ) -> None:
        self.page = page
        self.state = state
        self.on_confirm = on_confirm
        self.on_back = on_back
        self._color_list: Optional[ft.ListView] = None
        self._used = {color_key(color) for color in used_colors}

    def _on_color_tap(self, color_value: str) -> None:
        """Handle color selection - immediately confirms."""
        self.state.select(color_value)
        self.on_confirm(self.state.confirm())

    def build_content(self) -> ft.Container:
        """Build the color picker content."""
        opts = []
        options = [c for c in PROJECT_COLORS if color_key(c["value"]) not in self._used]
        if all(color_key(c["value"]) != color_key(self.state.current_color) for c in options):
            options.append({"name": "", "value": self.state.current_color})
        for c in options:
            color_circle = ft.Container(
                width=ICON_SIZE_XL,
                height=ICON_SIZE_XL,
                border_radius=SPACING_XL,
                bgcolor=c["value"],
            )
            row = ft.Row(
                [
                    color_circle,
                    ft.Text(t("color_" + c["name"].lower().replace(" ", "_")) if c["name"] else c["value"],
                            size=FONT_SIZE_LG, expand=True),
                ],
                spacing=SPACING_XL,
            )
            container = ft.Container(
                content=row,
                padding=ft.Padding.symmetric(vertical=PADDING_MD, horizontal=PADDING_XL),
                border_radius=BORDER_RADIUS_MD,
                ink=True,
                data=c["value"],
                on_click=lambda e, cv=c["value"]: self._on_color_tap(cv),
            )
            opts.append(container)

        self._color_list = ft.ListView(
            controls=opts,
            spacing=SPACING_SM,
            height=COLOR_PICKER_HEIGHT,
        )

        return ft.Container(width=DIALOG_WIDTH_SM, content=self._color_list)

    def build_actions(self) -> list:
        """Build the dialog actions."""
        return [
            ft.TextButton(t("back"), on_click=lambda e: self.on_back()),
        ]


class ProjectDialogs:
    def __init__(
        self,
        page: ft.Page,
        state: AppState,
        project_service: ProjectService,
        snack: SnackService,
        state_manager: Optional[StateManager] = None,
    ) -> None:
        self.page = page
        self.state = state
        self.project_service = project_service
        self.snack = snack
        self._sm = state_manager or StateManager(state)
        self._icon = PROJECT_ICONS[0]
        self._color = PROJECT_COLORS[0]["value"]
        self._dialog: Optional[ft.AlertDialog] = None
        self._name_field = ft.TextField(
            border_color=COLORS["border"],
            bgcolor=COLORS["input_bg"],
            border_radius=BORDER_RADIUS_MD,
            prefix_icon=ft.Icons.EDIT_OUTLINED,
            on_submit=self._save,
            autofocus=True,
        )
        self._error = ft.Text("", color=COLORS["danger"], size=FONT_SIZE_MD, visible=False)
        self._icon_display = ft.Text(self._icon, size=FONT_SIZE_3XL)
        self._color_display = ft.Container(
            width=FONT_SIZE_3XL,
            height=FONT_SIZE_3XL,
            border_radius=SPACING_LG,
            bgcolor=self._color,
        )

    def open(self, project: Optional[Project] = None) -> None:
        if self._dialog:
            self.page.pop_dialog()
            self._dialog = None

        self._name_field.autofocus = project is None
        if project:
            self.state.editing_project_id = project.id
            self._name_field.value = project.name
            self._icon = project.icon
            self._color = project.color
        else:
            self.state.editing_project_id = None
            self._name_field.value = ""
            self._icon = PROJECT_ICONS[0]
            self._color = available_color(p.color for p in self.state.projects)

        self._icon_display.value = self._icon
        self._color_display.bgcolor = self._color
        self._error.visible = False
        self._show_main()
        self.page.show_dialog(self._dialog)

    def _build_main_content(self) -> ft.Column:
        """Build the main dialog content."""
        self._name_field.label = t("project_name")

        def picker(label, preview, on_click):
            return ft.Container(
                content=ft.Row(
                    [
                        ft.Text(t(label), size=FONT_SIZE_LG, no_wrap=True),
                        ft.Row([preview, ft.Icon(ft.Icons.CHEVRON_RIGHT, size=ICON_SIZE_MD)],
                               spacing=SPACING_MD, tight=True),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    spacing=SPACING_MD, wrap=True,
                ),
                padding=ft.Padding.symmetric(horizontal=PADDING_XL, vertical=PADDING_XL),
                border_radius=BORDER_RADIUS_MD, bgcolor=COLORS["input_bg"],
                border=ft.Border.all(1, COLORS["border"]), on_click=on_click, ink=True,
            )

        return ft.Column(
            [
                self._name_field,
                picker("icon_label", self._icon_display, self._show_icon_picker),
                picker("color_label", self._color_display, self._show_color_picker),
                self._error,
            ],
            spacing=SPACING_2XL,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            tight=True,
        )

    def _build_main_actions(self) -> list:
        """Build the main dialog actions."""
        actions = [ft.TextButton(t("cancel"), on_click=self._close)]

        if self.state.editing_project_id:
            actions.append(ft.TextButton(
                t("delete"),
                on_click=self._confirm_delete,
                style=ft.ButtonStyle(color=COLORS["danger"]),
            ))

        actions.append(accent_btn(
            t("save") if self.state.editing_project_id else t("create"),
            self._save,
        ))

        return actions

    def _show_main(self) -> None:
        """Show or update the main project dialog."""
        content = self._build_main_content()
        title = t("edit_project") if self.state.editing_project_id else t("create_new_project")
        heading = ft.Container(content=ft.Text(title), border=project_edge(self._color),
                               padding=ft.Padding.only(left=10))
        actions = self._build_main_actions()

        if self._dialog is not None:
            self._dialog.title = heading
            self._dialog.content = ft.Container(width=DIALOG_WIDTH_MD, content=content)
            self._dialog.actions = actions
            self._dialog.update()
        else:
            self._dialog = ft.AlertDialog(
                modal=True,
                scrollable=True,
                title=heading,
                inset_padding=ft.Padding.symmetric(horizontal=16, vertical=20),
                actions_padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                content=ft.Container(width=DIALOG_WIDTH_MD, content=content),
                actions=actions,
                actions_alignment=ft.MainAxisAlignment.END,
            )

    def _show_icon_picker(self, e: ft.ControlEvent) -> None:
        """Show the icon picker sub-dialog."""
        state = IconPickerState.create(self._icon)

        def on_confirm(icon: str) -> None:
            self._icon = icon
            self._icon_display.value = icon
            self._show_main()
            self.page.update()

        def on_back() -> None:
            self._show_main()
            self.page.update()

        controller = IconPickerController(
            page=self.page,
            state=state,
            on_confirm=on_confirm,
            on_back=on_back,
        )

        if self._dialog:
            self._dialog.title = ft.Text(t("select_icon"))
            self._dialog.content = controller.build_content()
            self._dialog.actions = controller.build_actions()
            self._dialog.update()
            self.page.update()

    def _show_color_picker(self, e: ft.ControlEvent) -> None:
        """Show the color picker sub-dialog."""
        state = ColorPickerState.create(self._color)

        def on_confirm(color: str) -> None:
            self._color = color
            self._color_display.bgcolor = color
            self._show_main()
            self.page.update()

        def on_back() -> None:
            self._show_main()
            self.page.update()

        controller = ColorPickerController(
            page=self.page,
            state=state,
            on_confirm=on_confirm,
            on_back=on_back,
            used_colors=(p.color for p in self.state.projects if p.id != self.state.editing_project_id),
        )

        if self._dialog:
            self._dialog.title = ft.Text(t("select_color"))
            self._dialog.content = controller.build_content()
            self._dialog.actions = controller.build_actions()
            self._dialog.update()
            self.page.update()

    async def _save(self, e: ft.ControlEvent) -> None:
        dialog = self._dialog
        if dialog is None or dialog.content.disabled:
            return
        name = self._name_field.value.strip()
        editing_id = self.state.editing_project_id
        error = self.project_service.validate_project_name(name, editing_id)
        if error:
            self._error.value, self._error.visible = error, True
            self.page.update()
            return

        existing = self.state.get_project_by_id(editing_id)
        project = Project(id=editing_id or self.project_service.generate_project_id(name),
                          name=name, icon=self._icon, color=self._color)
        dialog.content.disabled = True
        for action in dialog.actions:
            action.disabled = True
        self.page.update()
        try:
            await self.project_service.save_project(project)
        except DatabaseError:
            dialog.content.disabled = False
            for action in dialog.actions:
                action.disabled = False
            self._error.value, self._error.visible = t("details_save_failed"), True
            self.page.update()
            return

        if existing:
            existing.name, existing.icon, existing.color = project.name, project.icon, project.color
        else:
            self._sm.add_project(project)
        self._close(e)
        self.snack.show(t("project_updated" if existing else "project_created").format(name=name))
        event_bus.emit(AppEvent.SIDEBAR_REBUILD)
        event_bus.emit(AppEvent.REFRESH_UI)
        self.page.update()

    def _task_preview(self, tasks: list[dict]) -> ft.Container:
        rows = []
        for task in tasks:
            if task["is_failed"]:
                icon, status = ft.Icons.CANCEL_OUTLINED, "score_failed"
            elif task["is_done"]:
                icon, status = ft.Icons.CHECK_CIRCLE_OUTLINE, "task_completed_chat"
            elif task["is_draft"]:
                icon, status = ft.Icons.INBOX_OUTLINED, "inbox"
            else:
                icon, status = ft.Icons.RADIO_BUTTON_UNCHECKED, "pending"
            title = t("encrypted") if task["title"] == LOCKED_PLACEHOLDER else task["title"]
            rows.append(ft.Container(content=ft.Row([
                ft.Icon(icon, size=ICON_SIZE_MD, color=COLORS["done_text"], semantics_label=t(status)),
                ft.Text(title, size=FONT_SIZE_LG, expand=True),
            ], spacing=SPACING_MD), padding=ft.Padding.symmetric(horizontal=PADDING_XL, vertical=PADDING_MD)))
        return ft.Container(
            height=min(148, 38 * len(rows)), bgcolor=COLORS["input_bg"],
            border_radius=BORDER_RADIUS_MD, clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.ListView(controls=rows, spacing=0, scroll=ft.ScrollMode.ALWAYS),
        )

    async def _confirm_delete(self, e: ft.ControlEvent) -> None:
        project = self.state.get_project_by_id(self.state.editing_project_id)
        dialog = self._dialog
        if not project or dialog is None:
            return
        editor = dialog.content
        try:
            tasks = await self.project_service.list_project_tasks(project.id)
        except DatabaseError:
            if self._dialog is dialog and dialog.content is editor:
                self._error.value, self._error.visible = t("project_tasks_load_failed"), True
                self.page.update()
            return
        if self._dialog is not dialog or dialog.content is not editor or editor.disabled:
            return

        choices = ft.RadioGroup(value="keep", content=ft.Column([
            ft.ListTile(leading=ft.Radio(value=value), title=ft.Text(t(key), size=FONT_SIZE_LG),
                        toggle_inputs=True, dense=True, min_height=44, horizontal_spacing=6,
                        content_padding=ft.Padding.all(0))
            for value, key in (("keep", "project_keep_tasks"), ("delete", "project_delete_tasks"))
        ], spacing=0, tight=True))
        error = ft.Text("", color=COLORS["danger"], visible=False)

        async def do_delete(e: ft.ControlEvent) -> None:
            if confirm.disabled:
                return
            keep = choices.value == "keep"
            choices.disabled = confirm.disabled = cancel.disabled = True
            self.page.update()
            try:
                count = await self.project_service.delete_project(project.id, keep_tasks=keep)
            except DatabaseError:
                choices.disabled = confirm.disabled = cancel.disabled = False
                error.value, error.visible = t("project_delete_failed"), True
                self.page.update()
                return
            self._close(e)
            message = t("project_tasks_kept" if keep else "project_deleted")
            self.snack.show(message.format(name=project_label(project), count=count))
            event_bus.emit(AppEvent.SIDEBAR_REBUILD)
            event_bus.emit(AppEvent.REFRESH_UI)

        cancel = ft.TextButton(t("cancel"), on_click=lambda _: self._show_main())
        confirm = danger_btn(t("delete"), do_delete)
        content = [ft.Text(t("project_no_tasks"))]
        if tasks:
            content = [ft.Text(t("project_attached_tasks").format(count=len(tasks))),
                       self._task_preview(tasks), choices]
        dialog.title = ft.Text(t("delete_named_project").format(name=project_label(project)))
        dialog.content = ft.Container(width=DIALOG_WIDTH_MD, content=ft.Column(
            [*content, error], tight=True, spacing=SPACING_MD,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        ))
        dialog.actions = [cancel, confirm]
        dialog.update()

    def _close(self, e: ft.ControlEvent) -> None:
        self.state.editing_project_id = None
        self._error.visible = False
        self.page.pop_dialog()
        self._dialog = None
