import flet as ft
import logging
import asyncio

from typing import Optional, Any, List

logger = logging.getLogger(__name__)
_pending_cleanup = None

from config import (
    COLORS, MOBILE_BREAKPOINT, MOBILE_VERTICAL_TRIM, HEADER_CONTENT_GAP, NavItem, PageType, FONT_SIZE_LG,
    SPACING_XS, PADDING_2XL, PADDING_3XL,
)
from database import db
from events import event_bus, AppEvent, Subscription
from i18n import t
from services.notification_service import notification_service
from ui.components import ProjectSidebarItem
from ui.components.project_controls import project_label
from ui.helpers import guard_task_action
from ui.session_lock import SessionLock
from ui.app_initializer import AppInitializer, apply_page_locale, apply_page_palette


class TrebnicApp:
    """Main application class orchestrating the Trebnic task manager."""

    def __init__(self, page: ft.Page, components) -> None:
        self.page = page
        self.event_bus = event_bus
        self._subscriptions: List[Subscription] = []

        self._components = components
        self._session_lock = SessionLock(self._lock_now)
        self._locking = False
        page.on_keyboard_event = self._activity
        page.on_connect = self._on_connect

        self._pending_error = self._components.pending_error

        # Wire page to service for proper async scheduling
        self.service.set_page(page)

        # Wire calendar update callback
        self.calendar_view.on_update = self._on_calendar_update

        self._subscribe_to_events()
        self._create_controller()
        self._build_layout()

        # Recover any running timer from before app restart
        self.timer_ctrl.recover_timer(self.state)

        self.page.on_close = self._on_page_close
        self.page.on_disconnect = self._on_disconnect
        if not page.web and page.platform and page.platform.is_desktop():
            page.window.prevent_close = True
            page.window.on_event = self._on_window_event

        # Sync timer on app resume (Android screen-off suspends event loop, losing ticks)
        self.page.on_app_lifecycle_state_change = self._on_app_lifecycle_state_change

        self.page.run_task(self.chatgpt_bridge.resume)

    def __getattr__(self, name: str) -> Any:
        """Delegate attribute lookups to _components to avoid duplicating all fields."""
        components = self.__dict__.get("_components")
        if components is not None:
            try:
                return getattr(components, name)
            except AttributeError:
                pass
        raise AttributeError(f"'{type(self).__name__}' has no attribute '{name}'")

    def _subscribe_to_events(self) -> None:
        """Subscribe to application events and track subscriptions for cleanup."""
        # UI refresh and lifecycle events
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.REFRESH_UI, self._on_refresh_ui)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.SIDEBAR_REBUILD, self._on_sidebar_rebuild)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.DATA_RESET, self._on_data_reset)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.PROJECT_UPDATED, self._on_project_or_task_changed)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.TASK_POSTPONED, self._on_project_or_task_changed)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.LANGUAGE_CHANGED, self._on_language_changed)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.COLOR_SCHEME_CHANGED, self._on_color_scheme_changed)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.NOTIFICATION_TAPPED, self._on_notification_tapped)
        )
        self._subscriptions.append(
            self.event_bus.subscribe(AppEvent.LOG_TIME_REQUESTED, self._on_log_time_requested)
        )
        # Note: Task action events (TASK_*_REQUESTED) are handled by TaskActionHandler

    def _unsubscribe_all(self) -> None:
        """Unsubscribe all event subscriptions."""
        for subscription in self._subscriptions:
            subscription.unsubscribe()
        self._subscriptions.clear()

    async def _on_page_close(self, e: ft.ControlEvent) -> None:
        """Finish cleanup after disconnection."""
        global _pending_cleanup
        _pending_cleanup = asyncio.run_coroutine_threadsafe(self._cleanup(), asyncio.get_running_loop())
        await asyncio.wrap_future(_pending_cleanup)

    async def _on_window_event(self, e: ft.WindowEvent) -> None:
        if e.type == ft.WindowEventType.CLOSE and await self.note_editor_view.flush_draft():
            await self.page.window.destroy()

    async def _activity(self, e):
        ft.context.disable_auto_update()
        self._session_lock.activity()

    async def _on_connect(self, e):
        await self._session_lock.resume()

    async def _on_disconnect(self, e: ft.ControlEvent) -> None:
        if session := getattr(self, "_session_lock", None):
            session.suspend()
        await self.note_editor_view.flush_draft()

    async def _on_app_lifecycle_state_change(self, e: ft.AppLifecycleStateChangeEvent) -> None:
        """Flush notes on suspend, sync timers on resume."""
        ft.context.disable_auto_update()
        if e.state in (ft.AppLifecycleState.RESUME, ft.AppLifecycleState.SHOW):
            if session := getattr(self, "_session_lock", None):
                await session.resume()
            if self.timer_svc.running:
                event_bus.emit(AppEvent.TIMER_SYNC)
            if e.state == ft.AppLifecycleState.RESUME and self.state.notifications_enabled:
                allowed = await notification_service.check_exact_access(reschedule=True)
                if self.state.current_page == PageType.PROFILE:
                    self.profile_page.show_alarm_access(allowed)
            notification_service.request_reschedule_if_stale("app_resume")
            await self.chatgpt_bridge.resume()
        elif e.state in (ft.AppLifecycleState.INACTIVE, ft.AppLifecycleState.HIDE,
                         ft.AppLifecycleState.PAUSE, ft.AppLifecycleState.DETACH):
            if session := getattr(self, "_session_lock", None):
                session.suspend()
            if e.state != ft.AppLifecycleState.INACTIVE and (voice := getattr(self, 'voice_input', None)):
                await asyncio.gather(voice.cancel(), self.note_editor_view.flush_draft())
            else:
                await self.note_editor_view.flush_draft()

    async def _cleanup(self) -> None:
        """Clean up all resources."""
        if session := getattr(self, "_session_lock", None):
            session.cancel()
        self._unsubscribe_all()

        # Clean up task handler subscriptions
        if self.task_handler:
            self.task_handler.cleanup()

        # Stop timer if running
        if self.timer_ctrl:
            self.timer_ctrl.cleanup()

        # Clean up stats page subscriptions
        if self.stats_page:
            self.stats_page.cleanup()

        await self.note_editor_view.finish_editing()
        from services.chat_session import invalidate
        invalidate()
        await self.chatgpt_bridge.close()
        await self.timer_svc.wait_closed()
        try:
            await notification_service.cleanup()
        except Exception as e:
            logger.warning(f"Error cleaning up notification service: {e}")
        try:
            await db.close()
        except Exception as e:
            logger.warning(f"Error closing database on cleanup: {e}")

    async def _lock_now(self, e=None):
        auth = self.auth_ctrl
        if not auth or not auth.is_encryption_enabled or not auth.is_unlocked or self._locking:
            return
        self._locking = True
        try:
            self._root.visible = False
            self.drawer.open = False
            for control in self.page.overlay:
                if isinstance(control, (ft.DatePicker, ft.TimePicker)):
                    control.open = False
            self.snack.snack.open = False
            self.snack.snack.on_action = None
            self.snack.snack.content = ft.Text("")
            while self.page.pop_dialog() is not None:
                pass
            self.page.update()
            try:
                await asyncio.wait_for(self.note_editor_view.flush_draft(), timeout=3)
            except TimeoutError:
                logger.warning("Note flush timed out on lock")
        finally:
            auth.lock()
            self._locking = False
            auth.show_unlock_dialog(allow_cancel=False)

    async def _init_auth(self) -> None:
        """Initialize authentication and show unlock dialog if needed."""
        if self.auth_ctrl is None:
            return

        if not self.auth_ctrl.is_initialized:
            await self.auth_ctrl.initialize()
        notification_service.set_lock_state_provider(
            lambda: self.auth_ctrl.is_encryption_enabled and not self.auth_ctrl.is_unlocked
        )

        # Set up callback for when app is unlocked
        async def on_unlocked() -> None:
            # Reload data with decryption enabled - use async version
            # This emits REFRESH_UI which triggers UI rebuild with fresh Task objects
            await self.service.reload_state_async()
            self._root.visible = True
            self._session_lock.activity()
            await notification_service.replay_pending_actions()
            await notification_service.reschedule_digests()
            # Also rebuild sidebar in case project names were encrypted
            self.rebuild_sidebar()
            self.page.update()

        self.auth_ctrl.set_unlock_callback(on_unlocked)
        self.auth_ctrl.set_lock_callback(
            lambda: notification_service.request_reschedule("lock_state_changed", urgent=True)
        )

        # Show unlock dialog if app is locked
        if self.auth_ctrl.needs_unlock:
            self.auth_ctrl.show_unlock_dialog(allow_cancel=False)

    def _on_refresh_ui(self, data: Any) -> None:
        """Handle UI refresh events."""
        async def _refresh() -> None:
            if self.state.history_loaded and (
                self.state.selected_nav != NavItem.CALENDAR or self.state.current_page != PageType.TASKS
            ):
                await self.service.refresh_state_tasks()
            if self.state.selected_nav == NavItem.CALENDAR:
                await self.update_content()
            elif self.state.current_page == PageType.TASKS:
                await self.tasks_view._refresh_async()

        self.page.run_task(_refresh)

    def _on_calendar_update(self) -> None:
        """Handle calendar week navigation."""
        self.page.run_task(self.update_content)

    def _on_sidebar_rebuild(self, data: Any) -> None:
        """Handle sidebar rebuild events."""
        self.rebuild_sidebar()

    def _on_data_reset(self, data: Any) -> None:
        """Handle data reset events."""
        self.note_editor_view.discard_draft()
        apply_page_palette(self.page, self.state.color_scheme)
        self._translate_controls()
        self.rebuild_sidebar()
        self.nav_manager.navigate_to(PageType.TASKS)

    def _on_project_or_task_changed(self, data: Any) -> None:
        """Handle project color changes or task postponements - refresh calendar/stats if visible."""
        if self.state.selected_nav == NavItem.CALENDAR or self.state.current_page == PageType.STATS:
            self.page.run_task(self.update_content)

    def _translate_controls(self) -> None:
        apply_page_locale(self.page)
        self.nav_inbox.title.value = t("inbox")
        self.nav_tasks.title.value = t("tasks_nav")
        self.nav_calendar.title.value = t("calendar")
        self.nav_notes.title.value = t("notes")
        self.nav_projects.title.value = t("projects")
        self.nav_projects.trailing.tooltip = t("create_new_project")
        self._sync_projects_sidebar_labels()
        self.log_time_btn.tooltip = t("log_time")
        self.timer_widget.stop_button.tooltip = t("stop_timer")

        # Update task view translatable text
        self.tasks_view.update_translations()

        # Update settings menu items
        self.settings_menu.items = self._get_settings_items()

    def _on_language_changed(self, data: Any) -> None:
        self._translate_controls()
        self.page.update()
        self.page.run_task(self.update_content)

    def _on_color_scheme_changed(self, scheme: str) -> None:
        apply_page_palette(self.page, scheme)
        self.page.update()

    async def _on_notification_tapped(self, data: Any) -> None:
        """Route notification taps."""
        if data is None or not isinstance(data, dict):
            return

        action_id = data.get("action_id")
        payload = data.get("payload") or {}
        task_id = data.get("task_id")
        if not isinstance(payload, dict):
            return
        generation = payload.get("data_generation")
        if task_id is not None and (type(generation) is not int or generation != db.data_generation):
            return

        token = payload.get("action_token") or data.get("event_id")
        if token is not None and (not isinstance(token, str) or not 1 <= len(token) <= 256):
            return

        async def start_timer(task):
            if token:
                await self.timer_ctrl.start_from_notification(task, token)
            else:
                event_bus.emit(AppEvent.TASK_START_TIMER_REQUESTED, task)

        if payload.get("kind") == "reading":
            async def open_reading():
                if action_id in {"reading_later", "reading_stop"}:
                    await notification_service.change_reading_suggestions(self.state, action_id, token)
                    return
                self.nav_manager.navigate_to(PageType.TASKS)
                if notification_service._is_app_locked():
                    self.snack.show(t("notif_unlock_first"), COLORS["danger"])
                    raise RuntimeError("Notification requires unlock")
                book = await self.service.load_task(task_id, pending_only=True)
                if book and book.reading_since:
                    if action_id == "reading_start":
                        await start_timer(book)
                    else:
                        event_bus.emit(AppEvent.TASK_STATS_REQUESTED, book)
            await guard_task_action(open_reading, generation=generation)()
            return

        if action_id == "open_unassigned" or payload.get("kind") == "unassigned_review":
            self.nav_manager.select_nav(NavItem.UNASSIGNED)
            await notification_service.reschedule_digests()
            return

        if action_id in {"task_complete_with_time", "task_cancel"}:
            async def open_task_action():
                self.nav_manager.navigate_to(PageType.TASKS)
                if notification_service._is_app_locked():
                    self.snack.show(t("notif_unlock_first"), COLORS["danger"])
                    raise RuntimeError("Notification requires unlock")
                task = await self.service.load_task(task_id, pending_only=True)
                if task is not None:
                    event_bus.emit(
                        AppEvent.TASK_COMPLETE_WITH_TIME_REQUESTED
                        if action_id == "task_complete_with_time" else AppEvent.TASK_FAIL_REQUESTED,
                        task,
                    )
            await guard_task_action(open_task_action, generation=generation)()
            return

        if action_id in {"task_done", "task_postpone_1d"}:
            result = await notification_service.handle_task_notification_action(action_id, task_id, generation, payload)
            if result == "done":
                self.snack.show(t("notif_task_done"))
            elif result == "postponed":
                self.snack.show(t("notif_task_postponed"))
            elif result == "locked":
                self.nav_manager.navigate_to(PageType.TASKS)
                self.snack.show(t("notif_unlock_first"), COLORS["danger"])
                raise RuntimeError("Notification requires unlock")
            elif result in {"missing", "noop"}:
                self.page.update()

            return

        if action_id == "open_tasks":
            self.nav_manager.navigate_to(PageType.TASKS)
            return

        if action_id == "view_stats":
            self.nav_manager.navigate_to(PageType.STATS)
            return

        if action_id == "task_start":
            if task_id is None:
                self.nav_manager.navigate_to(PageType.TASKS)
                return

            async def _start_task() -> None:
                self.nav_manager.navigate_to(PageType.TASKS)
                if notification_service._is_app_locked():
                    self.snack.show(t("notif_unlock_first"), COLORS["danger"])
                    raise RuntimeError("Notification requires unlock")
                task = await self.service.load_task(task_id, pending_only=True)
                if task is not None:
                    await start_timer(task)

            await guard_task_action(_start_task, generation=generation)()
            return

        if action_id == "open_task" or payload.get("kind") == "task_nudge":
            if task_id is None:
                self.nav_manager.navigate_to(PageType.TASKS)
                return
            self.nav_manager.navigate_to(PageType.TASKS)
            task = await self.service.load_task(task_id)
            if task is not None:
                event_bus.emit(AppEvent.TASK_STATS_REQUESTED, task)
            return

        # Default body tap — navigate to task stats if task_id present
        if task_id is None:
            return

        self.nav_manager.navigate_to(PageType.TASKS)
        task = await self.service.load_task(task_id)
        if task is not None:
            event_bus.emit(AppEvent.TASK_STATS_REQUESTED, task)

    def _create_controller(self) -> None:
        """Set up nav_manager with project buttons."""
        self.nav_manager.set_project_btns(self.project_btns)

    def rebuild_sidebar(self) -> None:
        """Refresh project rows after changes."""
        self._sync_project_rows()
        if self.settings_menu is not None:
            self.settings_menu.items = self._get_settings_items()
        self.event_bus.emit(AppEvent.PROJECT_UPDATED)
        self.page.update()

    async def update_content(self) -> None:
        """Update the main content area based on current state."""
        editor = getattr(self, "note_editor_view", None)
        destination = self.state.current_page
        if (editor is not None and editor.note_date is not None and destination == PageType.NOTE_EDITOR
                and self.state.editing_note_date == editor.note_date):
            return
        if voice := getattr(self, 'voice_input', None):
            await voice.cancel()
        if destination in (PageType.PROFILE, PageType.TIME_ENTRIES, PageType.CHAT):
            await self.service.ensure_history()
        if destination == PageType.PROFILE:
            await notification_service.check_exact_access(reschedule=True)
        calendar = destination == PageType.TASKS and self.state.selected_nav == NavItem.CALENDAR
        if calendar:
            content = await self._refresh_state_and_build_calendar()
            if content is None:
                return
        if self.state.current_page != destination:
            return

        leaving_editor = editor is not None and editor.note_date is not None
        if leaving_editor:
            if not await editor.finish_editing():
                self.state.current_page = PageType.NOTE_EDITOR
                self.state.editing_note_date = editor.note_date
                self.state.selected_nav = NavItem.NOTES
                self.nav_manager.update_nav()
                return
        if self.state.current_page != PageType.CHAT and getattr(getattr(self, "chat_view", None), "_messages", None):
            self.chat_view._reset_conversation()
        if self.state.current_page != PageType.NOTE_EDITOR:
            self.state.editing_note_date = None

        if self.state.current_page != PageType.TASKS or self.state.selected_nav == NavItem.CALENDAR:
            self.tasks_view.release()

        if self.state.current_page == PageType.CHAT:
            self.page_content.content = self.chat_view.build()
        elif self.state.current_page == PageType.PROFILE:
            self.page_content.content = self.profile_page.build()
        elif self.state.current_page == PageType.HELP:
            self.page_content.content = self.help_page.build()
        elif self.state.current_page == PageType.FEEDBACK:
            self.page_content.content = self.feedback_page.build()
        elif self.state.current_page == PageType.STATS:
            self.page_content.content = self.stats_page.build()
        elif self.state.current_page == PageType.TIME_ENTRIES:
            self.page_content.content = self.time_entries_view.build()
        elif self.state.current_page == PageType.NOTE_EDITOR:
            if editor.note_date is None:
                self.page_content.content = editor.build()
                editor.refresh()
        elif calendar:
            self.page_content.content = content
        elif self.state.current_page == PageType.NOTES:
            self.page_content.content = self.notes_view.build()
            self.notes_view.refresh()
        else:
            self.page_content.content = self.tasks_view.build()
            if leaving_editor:
                self.page.update()
            await self.tasks_view._refresh_async()
            return

        # Keep one bounded scroll viewport per page. The former scrolling outer
        # Column gave its children infinite height and swallowed long histories.
        if self.state.current_page in (PageType.PROFILE, PageType.STATS):
            self.page_content.content.scroll = ft.ScrollMode.AUTO
            self.page_content.content.expand = True
        self.page.update()

    async def _refresh_state_and_build_calendar(self) -> ft.Control | None:
        """Load the visible window."""
        request = self._calendar_request = object()
        start, end = self.calendar_view.get_visible_range()
        window = await self.service.get_calendar_tasks(start, end)
        if self._calendar_request is not request:
            return
        await self.calendar_view._load_note_dates(start, end)
        if (self._calendar_request is request and self.state.current_page == PageType.TASKS
                and self.state.selected_nav == NavItem.CALENDAR
                and self.calendar_view.get_visible_range() == (start, end)):
            return self.calendar_view.build(window)

    def _on_profile_click(self, e: ft.ControlEvent) -> None:
        """Handle profile menu item click."""
        self.nav_manager.navigate_to(PageType.PROFILE)

    def _on_encryption_click(self, e: ft.ControlEvent) -> None:
        """Handle encryption settings menu item click."""
        if self.auth_ctrl:
            self.auth_ctrl.show_encryption_settings()

    def _on_help_click(self, e: ft.ControlEvent) -> None:
        """Handle help menu item click."""
        self.nav_manager.navigate_to(PageType.HELP)

    def _on_chat_click(self, e: ft.ControlEvent) -> None:
        """Handle Claude chat menu item click."""
        self.nav_manager.navigate_to(PageType.CHAT)

    def _on_stats_click(self, e: ft.ControlEvent) -> None:
        """Handle stats menu item click."""
        self.nav_manager.navigate_to(PageType.STATS)

    def _get_settings_items(self) -> list:
        """Get the settings menu items."""
        items = [
            ft.PopupMenuItem(content=t("bridge_title"), icon=ft.Icons.LINK,
                             on_click=self.chatgpt_bridge.show),
            ft.PopupMenuItem(
                content=t("profile"),
                icon=ft.Icons.PERSON,
                on_click=self._on_profile_click,
            ),
            ft.PopupMenuItem(
                content=t("menu_stats"),
                icon=ft.Icons.BAR_CHART,
                on_click=self._on_stats_click,
            ),
            ft.PopupMenuItem(
                content=t("relu_chat"),
                icon=ft.Icons.CHAT,
                on_click=self._on_chat_click,
            ),
            ft.PopupMenuItem(
                content=t("menu_encryption"),
                icon=ft.Icons.LOCK,
                on_click=self._on_encryption_click,
            ),
            ft.PopupMenuItem(
                content=t("menu_help"),
                icon=ft.Icons.HELP_OUTLINE,
                on_click=self._on_help_click,
            )
        ]

        if len(self.state.selected_projects) == 1:
            project = self.state.get_project_by_id(
                list(self.state.selected_projects)[0]
            )
            if project:
                items.extend([
                    ft.PopupMenuItem(),
                    ft.PopupMenuItem(
                        content=f"{t('edit')} '{project_label(project)}'",
                        icon=ft.Icons.EDIT,
                        on_click=lambda e, p=project: self.project_dialogs.open(p),
                    ),
                ])

        if getattr(self, "auth_ctrl", None) and self.auth_ctrl.is_encryption_enabled:
            items.append(ft.PopupMenuItem(content=t("lock_now"), icon=ft.Icons.LOCK, on_click=self._lock_now))

        return items

    def _on_add_project_click(self, e: ft.ControlEvent) -> None:
        """Handle add project button click."""
        self.project_dialogs.open()

    async def _on_log_time_click(self, e: ft.ControlEvent) -> None:
        """Global 'Log time': pick a task, then open the manual entry editor for it."""
        await self.service.ensure_history()
        self.task_dialogs.log_time(
            lambda task: self.time_entries_view.open_entry_editor(task_id=task.id)
        )

    def _on_log_time_requested(self, task: Any) -> None:
        """'Add time' action (e.g. from the post-completion snackbar): open the editor."""
        self.time_entries_view.open_entry_editor(task_id=task.id)

    def _build_layout(self) -> None:
        """Build the main application layout."""
        self._build_nav_items()
        self._build_projects_section()
        self._build_nav_content()
        self._build_drawer_and_sidebar()
        self._build_header()
        self._build_main_area()
        self._finalize_navigation_wiring()
        self._assemble_layout()
        self._show_pending_errors()

    def _build_nav_items(self) -> None:
        """Build navigation list tiles."""
        self.nav_inbox = ft.ListTile(
            leading=ft.Icon(ft.Icons.DRAFTS),
            title=ft.Text(t("inbox"), size=FONT_SIZE_LG),
            dense=True,
            selected_color=COLORS["accent"],
            on_click=self.nav_handler.on_inbox_click,
        )

        self.nav_tasks = ft.ListTile(
            leading=ft.Icon(ft.Icons.TASK_ALT),
            title=ft.Text(t("tasks_nav"), size=FONT_SIZE_LG),
            dense=True,
            selected=True,
            selected_color=COLORS["accent"],
            on_click=self.nav_handler.on_today_click,
        )

        self.nav_calendar = ft.ListTile(
            leading=ft.Icon(ft.Icons.CALENDAR_VIEW_WEEK),
            title=ft.Text(t("calendar"), size=FONT_SIZE_LG),
            dense=True,
            selected_color=COLORS["accent"],
            on_click=self.nav_handler.on_calendar_click,
        )

        self.nav_notes = ft.ListTile(
            leading=ft.Icon(ft.Icons.STICKY_NOTE_2_OUTLINED),
            title=ft.Text(t("notes"), size=FONT_SIZE_LG),
            dense=True,
            selected_color=COLORS["accent"],
            on_click=self.nav_handler.on_notes_click,
        )

    def _build_projects_section(self) -> None:
        """Build expandable project navigation."""
        guide_left = 32
        guide_width = ProjectSidebarItem.RAIL_WIDTH
        arrow_size = 20
        arrow_left = guide_left + (guide_width - arrow_size) / 2
        self._project_rows = ft.Column(spacing=0)
        self.projects_items = ft.Column(controls=[ft.Container(
            content=self._project_rows, margin=ft.Margin.only(left=guide_left),
        )], spacing=0)
        self.nav_projects = ft.ListTile(
            leading=ft.Semantics(expanded=True, content=ft.Icon(ft.Icons.EXPAND_MORE, size=arrow_size)),
            title=ft.Text(t("projects"), size=FONT_SIZE_LG),
            dense=True, min_leading_width=arrow_size, horizontal_spacing=14,
            visual_density=ft.VisualDensity.STANDARD,
            content_padding=ft.Padding.only(left=arrow_left, right=16),
            selected_color=COLORS["accent"],
            on_click=self._toggle_projects,
            trailing=ft.IconButton(icon=ft.Icons.ADD, icon_size=18, width=44, height=44,
                                   tooltip=t("create_new_project"), on_click=self._on_add_project_click),
        )
        self._sync_project_rows()

    def _sync_project_rows(self) -> None:
        rows = {}
        for project in self.state.projects:
            row = self.project_btns.get(project.id)
            if row is None:
                row = ProjectSidebarItem(project, self.nav_manager.toggle_project, self.project_dialogs.open)
            else:
                row.update_content(project)
            row.set_selected(project.id in self.state.selected_projects)
            rows[project.id] = row
        self.project_btns.clear()
        self.project_btns.update(rows)
        self._project_rows.controls = [row.with_color_rail() for row in rows.values()]
        self._project_rows.scroll = ft.ScrollMode.AUTO if len(rows) > 5 else None
        self._project_rows.height = 220 if len(rows) > 5 else None
        self.nav_projects.selected = bool(self.state.selected_projects)
        self._set_projects_disclosure()

    def _sync_projects_sidebar_labels(self) -> None:
        self._set_projects_disclosure()
        for row in self.project_btns.values():
            row.update_content(row.project)

    def _set_projects_disclosure(self) -> None:
        expanded = self.projects_items.visible
        self.nav_projects.leading.expanded = expanded
        self.nav_projects.leading.content.icon = ft.Icons.EXPAND_MORE if expanded else ft.Icons.CHEVRON_RIGHT
        self.nav_projects.tooltip = t("collapse_projects" if expanded else "expand_projects")

    def _toggle_projects(self, _) -> None:
        self.projects_items.visible = not self.projects_items.visible
        self._set_projects_disclosure()
        self.page.update()

    def _build_nav_content(self) -> None:
        """Build the navigation content column."""
        self.nav_content = ft.Column(
            spacing=SPACING_XS,
            controls=[
                ft.Text("Trebnic", size=20, weight="bold"),
                ft.Divider(color=COLORS["grey"]),
                self.nav_inbox,
                self.nav_tasks,
                self.nav_calendar,
                self.nav_notes,
                ft.Divider(color=COLORS["grey"]),
                self.nav_projects,
                self.projects_items,
            ]
        )

    def _build_drawer_and_sidebar(self) -> None:
        """Build the navigation drawer and sidebar."""
        self.drawer = ft.NavigationDrawer(
            bgcolor=COLORS["sidebar"], controls=[], on_dismiss=ft.context.disable_auto_update,
        )
        self.page.drawer = self.drawer

        self.sidebar = ft.Container(
            width=250,
            bgcolor=COLORS["sidebar"],
            padding=PADDING_3XL,
            content=self.nav_content,
            visible=False,
        )

        self.menu_btn = ft.IconButton(
            icon=ft.Icons.MENU,
            icon_color=COLORS["accent"],
            on_click=self.nav_handler.on_menu_click,
            visible=True,
        )

    async def _search(self, e):
        from ui.dialogs.search import open_search
        await open_search(self)

    def _build_header(self) -> None:
        """Build header actions."""
        self.settings_menu = ft.PopupMenuButton(
            icon=ft.Icons.SETTINGS, items=self._get_settings_items()
        )

        self.log_time_btn = ft.IconButton(
            icon=ft.Icons.MORE_TIME,
            icon_color=COLORS["accent"],
            tooltip=t("log_time"),
            on_click=self._on_log_time_click,
        )

        self.header = ft.Row(
            spacing=SPACING_XS,
            controls=[
                self.menu_btn,
                ft.Container(expand=True),
                ft.IconButton(ft.Icons.SEARCH, tooltip=t("search"), on_click=self._search),
                self.log_time_btn,
                self.settings_menu,
            ]
        )

    def _build_main_area(self) -> None:
        """Build the main content area."""
        self.page_content = ft.Container(expand=True)

        self.main_area = ft.Container(
            expand=True,
            bgcolor=COLORS["bg"],
            alignment=ft.Alignment(-1, -1),
            padding=ft.Padding.all(PADDING_3XL),
            content=ft.Column(
                alignment=ft.MainAxisAlignment.START,
                controls=[self.header, self.page_content],
                expand=True,
            ),
        )

    def _finalize_navigation_wiring(self) -> None:
        """Wire navigation manager with all built components."""
        nav_items = {
            NavItem.INBOX: self.nav_inbox,
            NavItem.TODAY: self.nav_tasks,
            NavItem.CALENDAR: self.nav_calendar,
            NavItem.NOTES: self.nav_notes,
            NavItem.PROJECTS: self.nav_projects,
        }

        self.nav_manager.wire(
            nav_items=nav_items,
            project_btns=self.project_btns,
            projects_items=self.projects_items,
            drawer=self.drawer,
            sidebar=self.sidebar,
            menu_btn=self.menu_btn,
            nav_content=self.nav_content,
            settings_menu=self.settings_menu,
            on_content_update=self.update_content,
            get_settings_items=self._get_settings_items,
        )

    def _assemble_layout(self) -> None:
        """Assemble the final layout and add to page."""
        main_row = ft.Row(
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=0,
            controls=[self.sidebar, self.main_area],
        )

        self.page.on_resize = self._handle_resize
        self.page.on_media_change = ft.context.disable_auto_update
        self._apply_responsive_layout()
        self._root = ft.SafeArea(
            content=ft.GestureDetector(
                content=ft.Stack([main_row, self.timer_widget], expand=True),
                on_tap_down=self._activity, expand=True,
            ),
            visible=not (self.auth_ctrl and self.auth_ctrl.needs_unlock),
            expand=True,
        )
        self.page.add(self._root)
        self.page.run_task(self.update_content)

    def _show_pending_errors(self) -> None:
        """Show any pending errors that occurred during initialization."""
        if self._pending_error:
            self.snack.show(self._pending_error, COLORS["danger"])
            self._pending_error = None

    def _apply_responsive_layout(self) -> None:
        is_mobile = (self.page.width or 800) < MOBILE_BREAKPOINT
        trim = MOBILE_VERTICAL_TRIM if is_mobile else 0
        self.main_area.padding.top = PADDING_3XL - trim
        self.main_area.content.spacing = HEADER_CONTENT_GAP - trim
        self.nav_manager.handle_resize(is_mobile)
        self.tasks_view.set_mobile(is_mobile)

    def _handle_resize(self, e: Optional[ft.ControlEvent] = None) -> None:
        if ((self.page.width or 800) < MOBILE_BREAKPOINT) == self.state.is_mobile:
            ft.context.disable_auto_update()
            return
        self._apply_responsive_layout()
        if self.state.current_page == PageType.TASKS and self.state.selected_nav == NavItem.CALENDAR:
            self._on_calendar_update()
            ft.context.disable_auto_update()
        else:
            self.page.update()


async def create_app(page: ft.Page) -> TrebnicApp:
    """Initialize after prior cleanup finishes."""
    if _pending_cleanup is not None:
        await asyncio.wrap_future(_pending_cleanup)
    initializer = AppInitializer(page)
    components = await initializer.initialize()
    app = TrebnicApp(page, components)
    await app._init_auth()
    initializer.start_notifications()
    return app
