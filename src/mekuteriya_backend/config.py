from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_username: str
    smtp_password: str
    jwt_secret: str
    access_token_lifetime_days: int = 30
    google_client_ids: list[str] = []


settings = Settings()
