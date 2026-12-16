from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from functools import lru_cache


class Settings(BaseSettings):
    anthropic_api_key: SecretStr
    openai_api_key: SecretStr
    supabase_url: str
    supabase_key: SecretStr
    cohere_api_key: SecretStr | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="forbid",
        hide_input_in_errors=True,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()