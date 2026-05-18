import os
import keyring

from core.exceptions import SecretNotFoundError


class SecretsManager:
    SERVICE_NAME = "crypto-engine"

    @classmethod
    def get(cls, key: str) -> str:
        value = keyring.get_password(cls.SERVICE_NAME, key)
        if value:
            return value

        from dotenv import load_dotenv
        load_dotenv()

        value = os.environ.get(key.upper())
        if value:
            return value

        raise SecretNotFoundError(
            f"Secret '{key}' not found in keyring, .env, or environment variables. "
            f"Set it with: keyring set {cls.SERVICE_NAME} {key}"
        )

    @classmethod
    def set(cls, key: str, value: str, use_keyring: bool = True) -> None:
        if use_keyring:
            keyring.set_password(cls.SERVICE_NAME, key, value)
        else:
            env_path = os.path.join(os.getcwd(), ".env")
            with open(env_path, "a") as f:
                f.write(f"{key.upper()}={value}\n")

    @classmethod
    def has(cls, key: str) -> bool:
        try:
            cls.get(key)
            return True
        except SecretNotFoundError:
            return False
