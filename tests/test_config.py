import pytest

from mekuteriya_backend.config import Settings

SECRET = "x" * 32


@pytest.mark.parametrize(
    ("given", "used"),
    [
        ("postgresql://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ],
)
def test_database_addresses_from_hosts_use_psycopg(given, used):
    settings = Settings(
        database_url=given,
        smtp_username="a",
        smtp_password="b",
        jwt_secret=SECRET,
        _env_file=None,
    )
    assert settings.database_url == used
