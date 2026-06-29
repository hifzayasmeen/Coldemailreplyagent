from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    api_host: str = "127.0.0.1"
    api_port: int = 8000

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    database_path: str = "data/coldemail.db"

    @property
    def api_base_url(self) -> str:
        return f"http://{self.api_host}:{self.api_port}"


settings = Settings()
