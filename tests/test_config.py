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


def test_the_example_jwt_secret_is_refused():
    import pytest
    from pydantic import ValidationError

    from mekuteriya_backend.config import Settings

    with pytest.raises(ValidationError, match="example"):
        Settings(jwt_secret="change-me-to-a-long-random-string")
