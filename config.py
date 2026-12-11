"""Настройки приложения: читаются из переменных окружения и файла .env."""
from functools import cached_property
from pathlib import Path
from typing import Annotated

import pytz
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: SecretStr
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    timezone: str = "Asia/Yekaterinburg"
    database_url: str = f"sqlite+aiosqlite:///{(BASE_DIR / 'bookings.db').as_posix()}"
    plan_path: Path = BASE_DIR / "media" / "plan.png"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, value):
        if isinstance(value, str):
            return [int(x) for x in value.replace(";", ",").split(",") if x.strip()]
        if isinstance(value, int):
            return [value]
        return value

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str) -> str:
        if value not in pytz.all_timezones_set:
            raise ValueError(f"Неизвестный часовой пояс: {value}")
        return value

    @cached_property
    def tz(self):
        return pytz.timezone(self.timezone)
