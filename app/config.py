"""Configurações lidas do .env."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class ModelPrice:
    """US$ por milhão de tokens."""

    input: float
    output: float
    cache_read: float
    cache_write: float  # cache de 5 minutos (1,25 × input)


# Preços da API do Claude (out/2026). Conferir em https://www.anthropic.com/pricing ao trocar de modelo.
MODEL_PRICES = {
    "claude-opus-5-5": ModelPrice(input=4.00, output=20.00, cache_read=0.20, cache_write=5.00),
    "claude-sonnet-5-5": ModelPrice(input=2.00, output=10.00, cache_read=0.20, cache_write=2.50),
    "claude-haiku-5-5": ModelPrice(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125),
}


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
    price = MODEL_PRICES.get(model)
    if price is None:
        return 0.0
    total = (
        input_tokens * price.input
        + output_tokens * price.output
        + cache_read * price.cache_read
        + cache_write * price.cache_write
    )
    return round(total / 1_000_000, 6)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    media_dir: Path | None = None  # obrigatório no admin; o app público não tem mídia
    channel_url: str = "https://www.youtube.com/agbadolato"
    channel_tabs: str = "videos,streams"
    video_max_height: int = 720
    ytdlp_cookies_browser: str = ""
    whisper_model: str = "large-v3-turbo"
    whisper_device: str = "cuda"
    whisper_compute_type: str = "int8_float16"
    whisper_initial_prompt: str = ""
    db_path: Path = Path("data/app.db")  # SQLite, usado só quando DATABASE_URL está vazio
    database_url: str = ""  # ex.: postgresql+psycopg://usuario:senha@127.0.0.1:5432/agbadolato
    public_mode: bool = False  # só as telas de consulta da coleção, sem edição nem jobs
    catalog_reader_password: str = ""  # senha do usuário só de leitura do app público (create-readonly-user)
    # fase 2
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "medium"  # 40% mais barato que high com a mesma qualidade nos testes (out/2026)
    analyze_after_transcribe: bool = True

    @field_validator("media_dir")
    @classmethod
    def _validate_media_dir(cls, value: Path | None) -> Path | None:
        if value is None or str(value) in ("", "."):
            return None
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
    def media(self) -> Path:
        """MEDIA_DIR, obrigatório para tudo o que lê ou grava vídeos, transcrições e frames."""
        if self.media_dir is None:
            raise RuntimeError("MEDIA_DIR não está definido no .env.")
        return self.media_dir

    @property
    def db_file(self) -> Path:
        return self.db_path if self.db_path.is_absolute() else PROJECT_DIR / self.db_path

    @property
    def data_dir(self) -> Path:
        return self.db_file.parent


@lru_cache
def get_settings() -> Settings:
    return Settings()
