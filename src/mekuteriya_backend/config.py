from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_username: str
    smtp_password: str
    jwt_secret: str
    # Like other modern apps, a phone stays signed in while it is used: each
    # use moves the end forward. Only a session unused this long ends.
    session_idle_days: int = 180
    google_client_ids: list[str] = []


settings = Settings()
