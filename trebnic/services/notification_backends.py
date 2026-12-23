import logging
from enum import Enum

logger = logging.getLogger(__name__)


class NotificationBackend(Enum):
    """Available notification backends."""
    FLET_EXTENSION = "flet_extension"
    PLYER = "plyer"
    NONE = "none"


PLYER_AVAILABLE = False
FLET_EXTENSION_AVAILABLE = False

try:
    from flet_android_notifications import FletAndroidNotifications, NotificationError, BigTextStyle, InboxStyle
    FLET_EXTENSION_AVAILABLE = True
    logger.info("Flet Android notifications extension available")
except ImportError:
    logger.info("flet_android_notifications not available")

try:
    from plyer import notification as plyer_notification
    PLYER_AVAILABLE = True
except ImportError:
    logger.info("plyer not available")
