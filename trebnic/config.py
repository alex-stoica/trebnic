"""Application configuration - single source of truth for all constants.

Contains colors, dimensions, enums (NavItem, PageType, RecurrenceFrequency), and magic values.
Import from here instead of hardcoding values elsewhere to ensure consistency across the app.
"""
from enum import Enum
from pathlib import Path

# Load .env if available (desktop only - not bundled in mobile builds)
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass  # dotenv not available on mobile, skip loading .env


# ═══════════════════════════════════════════════════════════════════════════════
# BUSINESS LOGIC - Enums and constants used by services (MCP-safe, no UI deps)
# ═══════════════════════════════════════════════════════════════════════════════

class RecurrenceFrequency(Enum):
    """Enum for task recurrence frequency types."""
    DAYS = "days"
    WEEKS = "weeks"
    MONTHS = "months"


# Fixed notification IDs for digest notifications.
# Each digest schedules a 7-day rolling horizon of one-shot alarms; per-day IDs
# are derived as ``base + offset * NOTIFICATION_HORIZON_STRIDE`` so cancellation
# can sweep the full set without tracking individual IDs.
DIGEST_NOTIFICATION_ID = 9000
PREVIEW_NOTIFICATION_ID = 9001
OVERDUE_NOTIFICATION_ID = 9002
TIMER_NOTIFICATION_ID = 9003
UNASSIGNED_REVIEW_NOTIFICATION_ID = 9004
READING_NOTIFICATION_ID = 9005
INACTIVITY_NOTIFICATION_ID = 3000000
TASK_NUDGE_NOTIFICATION_ID = 20000
TASK_NUDGE_SUMMARY_NOTIFICATION_ID = 20099
NOTIFICATION_HORIZON_DAYS = 7
NOTIFICATION_HORIZON_STRIDE = 1000
TASK_NUDGE_MAX_PER_DAY = 3


class PermissionResult(Enum):
    """Result of notification permission request."""
    GRANTED = "granted"
    DENIED = "denied"
    NOT_REQUIRED = "not_required"  # Desktop platforms don't need runtime permission


class NavItem(Enum):
    """Enum for navigation items."""
    INBOX = "inbox"
    TODAY = "today"
    CALENDAR = "calendar"
    NOTES = "notes"
    PROJECTS = "projects"
    UNASSIGNED = "unassigned"


class TaskFilter(Enum):
    """Sub-filter for the Tasks nav item."""
    TODAY = "today"
    NEXT = "next"


class PageType(Enum):
    """Enum for page types."""
    TASKS = "tasks"
    NOTES = "notes"
    PROFILE = "profile"
    TIME_ENTRIES = "time_entries"
    HELP = "help"
    FEEDBACK = "feedback"
    STATS = "stats"
    CHAT = "chat"
    NOTE_EDITOR = "note_editor"

DEFAULT_ESTIMATED_SECONDS = 0  # No estimate yet; distinct from tracked time.
MIN_TIMER_SECONDS = 60
GAP_THRESHOLD_SECONDS = 60

DURATION_SLIDER_STEP = 5
DURATION_SLIDER_MIN = 1
DURATION_SLIDER_MAX = 100
DURATION_KNOB_MIN_MINUTES = 5
DURATION_KNOB_MAX_MINUTES = 500

PROJECT_ICONS = [
    "📁", "🏃", "💼", "🧹", "📚", "🎮", "🎨", "🏠", "💡", "🎯",
    "🚀", "⭐", "🔥", "💎", "🌟", "🎵", "📱", "💻", "🎬", "📷",
    "✈️", "🏋️", "🍕", "🥐", "☕", "🛒", "💰", "📊", "🔧", "📝", "🎓",
    "🔔", "👥", "💊", "🌱", "🔒", "⏳", "💬", "⚡", "📍", "📋",
    "🏆", "📅", "🤝", "📈", "🧘", "🌍", "🧪", "🔑", "🛠️", "📣",
    "🏥", "🖊️", "🎁", "🧳", "📦", "🎭", "🧠", "🛡️", "🎸", "📡",
    "🩺", "⚕️", "🦷", "💤", "💃", "🚴", "🧶", "⛺", "🧩", "❤️",
    "🎲", "🪴", "🏊", "🏛️", "📜", "🎻", "🩰", "🗺️", "🐶", "🤓",
    "🍳", "🧱", "⚖️", "✒️", "💸", "🪢", "🔨", "🕸️", "🍼", "🥂" ,
    "📖", "🔍", "🌐", "✍️", "🎤", "👪", "👶", "🐱", "💍", "☯️",
    "🥗", "🍽️", "🧮", "🧼", "🗑️", "🧾", "🛍️", "⏰", "🚗", "🚆",
    "🧲", "🌙", "💧", "🎧", "✂️", "🎫", "📌", "📎", "🚦", "🧭",
    "🏷️", "🎛️",
]
 
PROJECT_COLORS = [
    {"name": "Blue", "value": "#2196f3"},
    {"name": "Green", "value": "#4caf50"},
    {"name": "Orange", "value": "#ff9800"},
    {"name": "Purple", "value": "#9c27b0"},
    {"name": "Ruby", "value": "#a21846"},
    {"name": "Ferrari Red", "value": "#ff2800"},
    {"name": "Teal", "value": "#009688"},
    {"name": "Pink", "value": "#e91e63"},
    {"name": "Indigo", "value": "#3f51b5"},
    {"name": "Amber", "value": "#ffc107"},
    {"name": "Mustard", "value": "#ad8627"},
    {"name": "Cyan", "value": "#00bcd4"},
    {"name": "Deep Orange", "value": "#ff5722"},
    {"name": "Forest", "value": "#2e7d32"},
    {"name": "Brown", "value": "#795548"},
    {"name": "Grey", "value": "#9e9e9e"},
    {"name": "Lime", "value": "#8bc34a"},
    {"name": "Yellow", "value": "#eefa47"},
    {"name": "Maroon", "value": "#672A0E"},
    {"name": "Lavender", "value": "#b39ddb"},
    {"name": "Coral", "value": "#ff806b"},
    {"name": "Mint", "value": "#79d9b6"},
    {"name": "Periwinkle", "value": "#859bff"},
    {"name": "Sand", "value": "#e6c28a"},
    {"name": "Silver", "value": "#c0c0c0"},
    {"name": "OpenAI Jade", "value": "#0ea982"},
]

# ============================================================================
# Encryption & authentication
# ============================================================================

# Fields that should be encrypted when encryption is enabled
# Format: (table_name, column_name)
ENCRYPTED_FIELDS = [
    ("tasks", "title"),
    ("projects", "name"),
    ("daily_notes", "content"),
]

# Minimum password requirements
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128

# Auto-lock timeout (seconds) - 0 to disable
# TODO: Make this a user setting
AUTO_LOCK_TIMEOUT = 0  # Disabled by default

# Session timeout after app goes to background (mobile)
BACKGROUND_LOCK_TIMEOUT = 300  # 5 minutes


# ═══════════════════════════════════════════════════════════════════════════════
# UI CONSTANTS - Layout, colors, dimensions (Flet UI only)
# ═══════════════════════════════════════════════════════════════════════════════

# Fixed Material roles let existing controls follow each page's theme.
_PALETTE = {
    # Trebnic role: (Material role, classic, petrol and gold).
    "accent": ("primary_fixed", "#4a9eff", "#D6A541"),
    "on_accent": ("on_primary_fixed", "#FFFFFF", "#1F3236"),
    "bg": ("surface_dim", "#1e1e1e", "#1F3236"),
    "sidebar": ("surface", "#121212", "#142529"),
    "card": ("secondary_fixed", "#2d2d2d", "#293F43"),
    "card_hover": ("secondary_fixed_dim", "#383838", "#385155"),
    "input_bg": ("primary_fixed_dim", "#252525", "#1A2C30"),
    "border": ("on_primary_fixed_variant", "#333333", "#576F73"),
    "done_bg": ("on_secondary_fixed_variant", "#1a1a1a", "#1B2C30"),
    "done_text": ("on_secondary_fixed", "#888888", "#C2CDCE"),
    "done_tag": ("tertiary_fixed", "#3d3d3d", "#3D5356"),
    "calendar_header": ("tertiary_fixed_dim", "#332d2d", "#3B4440"),
    "calendar_border": ("surface_bright", "#3a3a3a", "#637773"),
    "timer_bg": ("on_tertiary_fixed", "#182334", "#183035"),
    "timer_border": ("on_tertiary_fixed_variant", "#334155", "#627B7E"),
    "gap_text": ("tertiary", "#4a7a4a", "#B6D7BC"),
}


def normalize_color_scheme(value: object) -> str:
    return "petrol_gold" if value == "petrol_gold" else "classic"


def color_scheme_roles(value: object) -> dict[str, str]:
    gold = normalize_color_scheme(value) == "petrol_gold"
    roles = {role: petrol if gold else classic for role, classic, petrol in _PALETTE.values()}
    if gold:
        roles.update(
            primary=roles["primary_fixed"], on_primary=roles["on_primary_fixed"],
            secondary=roles["primary_fixed"], on_secondary=roles["on_primary_fixed"],
            primary_container="#4D422B", on_primary_container="#F7E1AF",
            secondary_container="#374B4E", on_secondary_container="#E6EFF0",
            on_surface="#FFFFFF", on_surface_variant="#C2CDCE", outline="#90A3A6",
            outline_variant=roles["on_primary_fixed_variant"],
            surface_container_lowest=roles["surface"], surface_container_low="#1A2C30",
            surface_container=roles["surface_dim"], surface_container_high=roles["secondary_fixed"],
            surface_container_highest=roles["secondary_fixed_dim"],
        )
    return roles


COLORS = {
    **{key: role.replace("_", "") for key, (role, _, _) in _PALETTE.items()},
    "danger": "#ff6b6b",
    "unassigned": "#888888",
    "white": "white",
    "green": "#4caf50",
    "blue": "#2196f3",
    "orange": "#ff9800",
    "gap_bg": "#1a2a1a",
    "gap_border": "#4a7a4a40",
    # Stats chart colors (orange tones for estimates)
    "estimated_done": "#ef6c00",  # Medium-dark orange for completed estimates
    "estimated_pending": "#ff9800",  # Medium orange for pending estimates
    "grey": "grey",
    "tracked": "#4a9eff",
}

BORDER_RADIUS = 10
BORDER_RADIUS_SM = 5
BORDER_RADIUS_MD = 8
BORDER_RADIUS_LG = 20

MOBILE_BREAKPOINT = 768
MOBILE_VERTICAL_TRIM = 6
HEADER_CONTENT_GAP = 30
ANIMATION_DELAY = 0.35
DATE_PICKER_YEARS = 2

SNACK_DURATION_MS = 2000

DIALOG_WIDTH_SM = 280
DIALOG_WIDTH_MD = 300
DIALOG_WIDTH_LG = 320
DIALOG_WIDTH_XL = 350

CALENDAR_HEADER_HEIGHT = 48
ICON_PICKER_HEIGHT = 280
COLOR_PICKER_HEIGHT = 250

ICON_GRID_RUNS_COUNT = 6
ICON_GRID_MAX_EXTENT = 45
ICON_GRID_SPACING = 5

FONT_SIZE_XS = 9
FONT_SIZE_SM = 10
FONT_SIZE_MD = 12
FONT_SIZE_BASE = 13
FONT_SIZE_LG = 14
FONT_SIZE_XL = 16
FONT_SIZE_2XL = 18
FONT_SIZE_3XL = 20
FONT_SIZE_4XL = 24
FONT_SIZE_5XL = 32

ICON_SIZE_XS = 14
ICON_SIZE_SM = 16
ICON_SIZE_MD = 18
ICON_SIZE_LG = 20
ICON_SIZE_XL = 24
ICON_SIZE_2XL = 48
ICON_SIZE_3XL = 64

SPACING_XS = 2
SPACING_SM = 4
SPACING_MD = 8
SPACING_LG = 10
SPACING_XL = 12
SPACING_2XL = 15
SPACING_3XL = 20

PADDING_XS = 2
PADDING_SM = 4
PADDING_MD = 8
PADDING_LG = 10
PADDING_XL = 12
PADDING_2XL = 15
PADDING_3XL = 20
PADDING_4XL = 40


SIDEBAR_WIDTH = 250
PROJECT_NAME_MAX_LENGTH = 50

TIME_ENTRY_ROW_HEIGHT = 60
