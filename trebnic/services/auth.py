"""Verify master passwords and keep derived keys in memory only while unlocked."""
import asyncio
import base64
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Optional, Awaitable

from database import DatabaseError, db
from services.crypto import (
    crypto,
    compute_key_verification_hash,
    derive_key,
    derive_key_argon2,
    derive_key_pbkdf2,
    make_field_encryptor,
    verify_key,
    generate_salt,
    CRYPTO_AVAILABLE,
)

SETTING_ENCRYPTION_ENABLED = "encryption_enabled"
SETTING_FIELDS_MIGRATED = "encryption_fields_migrated"
STORAGE_MIGRATED = 3
STORAGE_COMPACTED = 4
SETTING_ENCRYPTION_SALT = "encryption_salt"           # Base64 encoded salt
SETTING_KEY_VERIFICATION = "encryption_key_hash"      # Verification hash
SETTING_PASSKEY_ENABLED = "passkey_enabled"           # Whether passkey is set up
SETTING_KDF_METHOD = "encryption_kdf_method"          # "argon2" or "pbkdf2"
SETTING_BIOMETRIC_WRAPPED_KEY = "biometric_wrapped_key"  # Wrapped encryption key (not raw)
SETTING_BIOMETRIC_SALT = "biometric_salt"             # Salt for key wrapping


# ============================================================================
# Enums and Data Classes
# ============================================================================

class AuthState(Enum):
    """Current authentication state of the app."""
    NOT_CONFIGURED = "not_configured"  # First launch, no master password set
    LOCKED = "locked"                   # Master password set, app locked
    UNLOCKED = "unlocked"               # App unlocked, encryption key available


class AuthError(Exception):
    """Authentication-related error."""
    pass


@dataclass
class AuthConfig:
    """Authentication configuration stored in settings."""
    encryption_enabled: bool
    salt: Optional[bytes]
    key_verification_hash: Optional[str]
    kdf_method: Optional[str]

    @classmethod
    def not_configured(cls) -> "AuthConfig":
        """Return a default config for first-time setup."""
        return cls(
            encryption_enabled=False,
            salt=None,
            key_verification_hash=None,
            kdf_method="argon2" if crypto.uses_argon2 else "pbkdf2"
        )


class AuthService:
    """Manage encrypted storage and session keys."""

    _instance: Optional["AuthService"] = None
    _instance_lock = threading.Lock()

    def __new__(cls, *args, **kwargs) -> "AuthService":
        """Singleton pattern with double-check locking."""
        if cls._instance is None:
            with cls._instance_lock:
                # Double-check locking pattern
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(
        self,
        get_setting: Callable[[str, Any], Awaitable[Any]],
        set_setting: Callable[[str, Any], Awaitable[None]]
    ) -> None:
        """Initialize the auth service.

        Args:
            get_setting: Async function to read settings from database
            set_setting: Async function to write settings to database
        """
        if self._initialized:
            return

        self._get_setting = get_setting
        self._set_setting = set_setting
        self._config: AuthConfig = AuthConfig.not_configured()
        self._state: AuthState = AuthState.NOT_CONFIGURED
        self._lock_epoch = 0
        self._storage_cleanup_task = None
        self._initialized = True

    @property
    def state(self) -> AuthState:
        """Current authentication state."""
        return self._state

    @property
    def is_unlocked(self) -> bool:
        """Check if the app is unlocked and encryption key is available."""
        return self._state == AuthState.UNLOCKED and crypto.is_unlocked

    @property
    def is_encryption_enabled(self) -> bool:
        """Check if encryption has been configured."""
        return self._config.encryption_enabled

    @property
    def is_crypto_available(self) -> bool:
        """Check if the cryptography library is installed."""
        return CRYPTO_AVAILABLE

    async def load_config(self) -> None:
        """Load authentication configuration from database settings.

        Call this on app startup to determine initial auth state.
        """
        prior_config = self._config
        encryption_enabled = await self._get_setting(SETTING_ENCRYPTION_ENABLED, False)
        salt_b64 = await self._get_setting(SETTING_ENCRYPTION_SALT, None)
        key_hash = await self._get_setting(SETTING_KEY_VERIFICATION, None)
        kdf_method = await self._get_setting(SETTING_KDF_METHOD, None)

        if self._config is not prior_config:
            return
        salt = base64.b64decode(salt_b64) if salt_b64 else None

        self._config = AuthConfig(
            encryption_enabled=encryption_enabled,
            salt=salt,
            key_verification_hash=key_hash,
            kdf_method=kdf_method
        )

        crypto.protection_enabled = encryption_enabled or salt is not None or key_hash is not None
        self._config.encryption_enabled = crypto.protection_enabled
        crypto.lock()
        if not encryption_enabled and salt is None and key_hash is None:
            self._state = AuthState.NOT_CONFIGURED
        else:
            self._state = AuthState.LOCKED
            await self._finish_storage_cleanup()

    async def _finish_storage_cleanup(self):
        if not await db.compact_encrypted_storage() and self._storage_cleanup_task is None:
            self._storage_cleanup_task = asyncio.create_task(self._retry_storage_cleanup())

    async def _retry_storage_cleanup(self):
        delay = 1
        try:
            while True:
                await asyncio.sleep(delay)
                if await db.compact_encrypted_storage():
                    return
                delay = min(delay * 2, 60)
        finally:
            self._storage_cleanup_task = None

    async def _change_protection(self, password, old_key, migrate):
        old_config = self._config
        new_config = AuthConfig.not_configured()
        key = None
        epoch = self._lock_epoch
        if password is not None:
            salt = generate_salt()
            key = await asyncio.to_thread(derive_key, password, salt)
            new_config = AuthConfig(True, salt, compute_key_verification_hash(key), new_config.kdf_method)
        if self._config is not old_config or self._lock_epoch != epoch:
            raise DatabaseError("Session changed")

        settings = {
            SETTING_ENCRYPTION_ENABLED: new_config.encryption_enabled,
            SETTING_ENCRYPTION_SALT: base64.b64encode(new_config.salt).decode("ascii") if new_config.salt else None,
            SETTING_KEY_VERIFICATION: new_config.key_verification_hash,
            SETTING_KDF_METHOD: new_config.kdf_method,
            SETTING_FIELDS_MIGRATED: STORAGE_MIGRATED if key is not None else False,
            SETTING_PASSKEY_ENABLED: False,
            SETTING_BIOMETRIC_WRAPPED_KEY: None,
            SETTING_BIOMETRIC_SALT: None,
        }
        decrypt = crypto.make_field_decryptor(old_key) if old_key is not None else None
        encrypt = make_field_encryptor(key) if key is not None else None

        async def apply():
            await migrate(decrypt, encrypt, settings=settings, expected_verifier=old_config.key_verification_hash)
            if self._lock_epoch != epoch and key is not None:
                crypto.lock()
                self._state = AuthState.LOCKED
            elif key is None:
                crypto.lock()
                self._state = AuthState.NOT_CONFIGURED
            else:
                crypto.set_key(key)
                self._state = AuthState.UNLOCKED
            crypto.protection_enabled = new_config.encryption_enabled
            self._config = new_config
            if key is not None:
                await self._finish_storage_cleanup()

        # Finish the key switch even if the dialog closes during SQLite commit.
        operation = asyncio.create_task(apply())
        try:
            await asyncio.shield(operation)
        except asyncio.CancelledError:
            await operation
            raise

    async def setup_master_password(self, password: str) -> None:
        """Protect existing records and future writes."""
        if not CRYPTO_AVAILABLE:
            raise AuthError("Encryption is unavailable")
        if self.is_encryption_enabled:
            raise DatabaseError("Encryption is already enabled")
        await self._change_protection(password, None, db.reencrypt_all_data)

    def _password_key(self, password: str) -> Optional[bytes]:
        config = self._config
        if config.salt is None or config.key_verification_hash is None:
            return None
        if config.kdf_method not in ("argon2", "pbkdf2", None):
            return None
        if config.kdf_method != "pbkdf2" and crypto.uses_argon2:
            key = derive_key_argon2(password, config.salt)
            if verify_key(key, config.key_verification_hash):
                return key
        if config.kdf_method != "argon2":
            key = derive_key_pbkdf2(password, config.salt)
            if verify_key(key, config.key_verification_hash):
                return key
        return None

    async def _unlock_key(self, key: bytes) -> bool:
        config, epoch = self._config, self._lock_epoch
        migration = await self._get_setting(SETTING_FIELDS_MIGRATED, False)
        if migration not in (STORAGE_MIGRATED, STORAGE_COMPACTED):
            await db.reencrypt_all_data(
                crypto.make_field_decryptor(key), make_field_encryptor(key), settings={SETTING_FIELDS_MIGRATED: STORAGE_MIGRATED},
                expected_verifier=config.key_verification_hash, keep_encrypted=True,
            )
        if self._config is not config or self._lock_epoch != epoch:
            return False
        db.remove_migration_backups()
        crypto.set_key(key)
        self._state = AuthState.UNLOCKED
        if migration != STORAGE_COMPACTED:
            await self._finish_storage_cleanup()
        return True

    async def unlock_with_password(self, password: str) -> bool:
        """Unlock protected records with the stored derivation method."""
        key = await self._derive_existing(password)
        return key is not None and await self._unlock_key(key)

    async def _derive_existing(self, password):
        config, epoch = self._config, self._lock_epoch
        key = await asyncio.to_thread(self._password_key, password)
        if self._config is config and self._lock_epoch == epoch:
            return key
        return None

    def lock(self) -> None:
        self._lock_epoch += 1
        from services.chat_session import invalidate
        invalidate()
        crypto.lock()
        if self._config.encryption_enabled:
            self._state = AuthState.LOCKED
        else:
            self._state = AuthState.NOT_CONFIGURED

    async def change_master_password(self, old_password: str, new_password: str,
                                     reencrypt_data_fn=None) -> bool:
        """Rotate the master password and protected fields together."""
        old_key = await self._derive_existing(old_password)
        if old_key is None:
            return False
        await self._change_protection(new_password, old_key, reencrypt_data_fn or db.reencrypt_all_data)
        return True

    async def disable_encryption(self, password: str, decrypt_data_fn=None) -> bool:
        """Decrypt protected fields and remove their credentials atomically."""
        key = await self._derive_existing(password)
        if key is None:
            return False
        await self._change_protection(None, key, decrypt_data_fn or db.reencrypt_all_data)
        return True

    @classmethod
    def forget_configuration(cls) -> None:
        crypto.lock()
        crypto.protection_enabled = False
        instance = cls._instance
        if instance is not None:
            instance._config = AuthConfig.not_configured()
            instance._state = AuthState.NOT_CONFIGURED

    @classmethod
    def reset_instance(cls) -> None:
        """Reset the singleton instance.

        Note: This method is primarily used for testing to ensure
        a fresh AuthService instance between test cases. Not typically
        called in production code.
        """
        with cls._instance_lock:
            if cls._instance is not None:
                if cls._instance._storage_cleanup_task is not None:
                    cls._instance._storage_cleanup_task.cancel()
                cls._instance.lock()
                crypto.protection_enabled = False
                cls._instance._initialized = False
                cls._instance = None


# ============================================================================
# Module-level factory (lazy initialization)
# ============================================================================


def get_auth_service(
    get_setting: Callable[[str, Any], Awaitable[Any]],
    set_setting: Callable[[str, Any], Awaitable[None]]
) -> AuthService:
    """Get or create the AuthService singleton.

    Args:
        get_setting: Database get_setting function
        set_setting: Database set_setting function

    Returns:
        The AuthService singleton instance
    """
    return AuthService(get_setting, set_setting)
