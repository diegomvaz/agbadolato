"""Cliente da API do Claude (SDK oficial `anthropic`)."""

import anthropic

from app.config import get_settings


class MissingApiKey(RuntimeError):
    pass


def get_client() -> anthropic.Anthropic:
    key = get_settings().anthropic_api_key
    if key is None or not key.get_secret_value().strip():
        raise MissingApiKey("ANTHROPIC_API_KEY não está preenchida no .env.")
    return anthropic.Anthropic(api_key=key.get_secret_value().strip(), max_retries=4)
