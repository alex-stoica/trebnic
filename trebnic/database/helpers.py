import json
import logging
from datetime import date, datetime
from typing import Any, Dict, Optional

from registry import registry, Services

logger = logging.getLogger(__name__)

LOCKED_PLACEHOLDER = "[Locked]"
CHAT_API_KEY_SETTING = "claude_api_key"
FEEDBACK_KEY_SETTING = "resend_api_key"
LOCAL_CREDENTIALS = (CHAT_API_KEY_SETTING, FEEDBACK_KEY_SETTING)
DATA_GENERATION_SETTING = "local_data_generation"
ALARM_ID_SETTINGS = ("custom_reminder_alarm_ids", "inactivity_alarm_ids")
ALARM_GENERATION_SETTING = "local_alarm_generation"


class DatabaseError(Exception):
    """Custom exception for database operations."""
    pass


class TaskEditConflict(DatabaseError):
    pass


class BackupPasswordRequired(DatabaseError):
    pass


class LockedDataWriteError(DatabaseError):
    """Raised when attempting to save placeholder data while app is locked.

    This prevents data corruption where encrypted fields would be overwritten
    with the "[Locked]" placeholder string.
    """
    pass


async def claim_notification(conn, token: str) -> bool:
    cursor = await conn.execute("INSERT OR IGNORE INTO notification_actions(token) VALUES (?)", (token,))
    return cursor.rowcount == 1


async def require_write_key(conn) -> None:
    rows = await conn.execute_fetchall(
        "SELECT key,value FROM settings WHERE key IN ('encryption_enabled','encryption_key_hash')"
    )
    config = {key: json.loads(value) for key, value in rows}
    verifier = config.get("encryption_key_hash")
    if config.get("encryption_enabled", False) is False and verifier is None:
        return
    crypto = registry.get(Services.CRYPTO)
    if (config.get("encryption_enabled") is not True or crypto is None or not crypto.is_available
            or not crypto.is_unlocked or not isinstance(verifier, str) or not verifier.isascii()
            or not crypto.verify_key(verifier)):
        raise LockedDataWriteError("Unlock before writing protected data")


def _encrypt_field(value: Optional[str], context: str) -> Optional[str]:
    if value == LOCKED_PLACEHOLDER:
        raise LockedDataWriteError("Cannot store locked data")
    crypto = registry.get(Services.CRYPTO)
    if crypto is None:
        return value
    if crypto.protection_enabled and (not crypto.is_unlocked or not crypto.is_available):
        raise LockedDataWriteError("Unlock before writing protected data")
    return crypto.encrypt_if_unlocked(value, context) if value else value


def _decrypt_field(value: Optional[str], context: str) -> Optional[str]:
    if not value:
        return value
    crypto = registry.get(Services.CRYPTO)
    if crypto is None:
        return LOCKED_PLACEHOLDER if value.startswith(("ENC:1:", "ENC:2:")) else value
    if crypto.protection_enabled and not crypto.is_encrypted(value):
        return LOCKED_PLACEHOLDER
    return crypto.decrypt_if_encrypted(value, context)


def _is_encrypted(value: Optional[str]) -> bool:
    """Check if a value is in encrypted format."""
    if not value:
        return False
    crypto = registry.get(Services.CRYPTO)
    if crypto is None:
        return False
    return crypto.is_encrypted(value)


def _deserialize_task_row(row) -> Dict[str, Any]:
    """Convert a raw database row into a task dict with decrypted fields.

    Handles decrypting title and notes, parsing JSON weekdays,
    setting defaults for optional fields, and converting date strings.
    """
    task_dict = dict(row)
    task_dict["title"] = _decrypt_field(task_dict.get("title", ""), f"tasks.title:{row['id']}")
    task_dict["notes"] = _decrypt_field(task_dict.get("notes", ""), f"tasks.notes:{row['id']}")
    task_dict["recurrence_weekdays"] = json.loads(task_dict.get("recurrence_weekdays", "[]"))
    task_dict["reminder_weekdays"] = json.loads(task_dict.get("reminder_weekdays") or "[]")
    task_dict["recurrence_end_type"] = task_dict.get("recurrence_end_type", "never")
    task_dict["recurrence_from_completion"] = task_dict.get("recurrence_from_completion", 0)
    if task_dict.get("due_date"):
        task_dict["due_date"] = date.fromisoformat(task_dict["due_date"])
    if task_dict.get("recurrence_end_date"):
        task_dict["recurrence_end_date"] = date.fromisoformat(task_dict["recurrence_end_date"])
    for key in ("completed_at", "created_at"):
        if task_dict.get(key):
            task_dict[key] = datetime.fromisoformat(task_dict[key])
    return task_dict
