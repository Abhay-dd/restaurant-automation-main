from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "Restaurant Platform API"
    API_PREFIX: str = "/api/v1"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    RELOAD: bool = False  # auto-restart on code changes (dev)

    # Database connection parts (from .env). The URL is built below, never stored.
    DB_HOST: str = "localhost"
    DB_PORT: int = 5433
    DB_USER: str = "postgres"
    DB_PASSWORD: str = ""
    DB_NAME: str = "restaurant"
    DB_STARTUP_TIMEOUT: float = 5.0  # seconds to reach the database at startup before giving up

    JWT_SECRET: str = "dev-secret-change-me-dev-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 12 * 60
    BCRYPT_ROUNDS: int = 12  # tests lower this for speed

    COOKIE_NAME: str = "rt_session"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    COOKIE_DOMAIN: str | None = None

    CORS_ORIGINS: list[str] = ["http://localhost:5173"]

    def _db_url(self, driver: str) -> str:
        # URL.create escapes special characters in the password (@, :, / ...) correctly.
        url = URL.create(
            drivername=driver,
            username=self.DB_USER,
            password=self.DB_PASSWORD or None,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
        )
        return url.render_as_string(hide_password=False)

    @property
    def database_url(self) -> str:
        """Async URL used by the app (asyncpg)."""
        return self._db_url("postgresql+asyncpg")

    @property
    def sync_database_url(self) -> str:
        """Sync URL used by Alembic migrations (psycopg)."""
        return self._db_url("postgresql+psycopg")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
