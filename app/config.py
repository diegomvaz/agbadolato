"""Configurações lidas do .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    media_dir: Path
    channel_url: str = "https://www.youtube.com/agbadolato"
    channel_tabs: str = "videos,streams"
    video_max_height: int = 720
    ytdlp_cookies_browser: str = ""
    whisper_model: str = "large-v3-turbo"
    whisper_device: str = "cuda"
    whisper_compute_type: str = "int8_float16"
    whisper_initial_prompt: str = ""
    db_path: Path = Path("data/app.db")

    @field_validator("media_dir")
    @classmethod
    def _validate_media_dir(cls, value: Path) -> Path:
        value = value.expanduser().resolve()
        if "onedrive" in str(value).lower():
            raise ValueError(
                f"MEDIA_DIR ({value}) está dentro do OneDrive. Use uma pasta que não seja sincronizada."
            )
        value.mkdir(parents=True, exist_ok=True)
        return value

    @property
    def tabs(self) -> list[str]:
        return [t.strip() for t in self.channel_tabs.split(",") if t.strip()]

    @property
    def db_file(self) -> Path:
        return self.db_path if self.db_path.is_absolute() else PROJECT_DIR / self.db_path

    @property
    def data_dir(self) -> Path:
        return self.db_file.parent


@lru_cache
def get_settings() -> Settings:
    return Settings()
