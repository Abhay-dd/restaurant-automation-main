import os
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

SSL_MODES = {"", "disable", "require", "verify-ca", "verify-full"}
DEV_JWT_SECRET = "dev-secret-change-me-dev-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "Restaurant Platform API"
    API_PREFIX: str = "/api/v1"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    RELOAD: bool = False  # auto-restart on code changes (dev)
    # Behind a reverse proxy (Render, nginx): trust X-Forwarded-For/-Proto from these addresses ("*" = any; use it
    # only where the proxy is the sole way in, as on Render). Local default: only this machine.
    FORWARDED_ALLOW_IPS: str = "127.0.0.1"

    # Database connection parts (from .env). The URL is built below, never stored.
    DB_HOST: str = "localhost"
    DB_PORT: int = 5433
    DB_USER: str = "postgres"
    DB_PASSWORD: str = ""
    DB_NAME: str = "restaurant"
    DB_STARTUP_TIMEOUT: float = 5.0  # seconds to reach the database at startup before giving up
    # SSL to the database: empty/"disable" = off (local Docker), "require" for hosted Postgres such as Supabase,
    # "verify-ca" / "verify-full" to also check the server certificate. Applied to the app and to Alembic.
    DB_SSL: str = ""

    JWT_SECRET: str = DEV_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 12 * 60
    # Sliding session: an active user's cookie is renewed when it is older than SESSION_RENEW_AFTER_MINUTES, so a
    # shift never drops mid-service. JWT_EXPIRE_MINUTES is then the idle timeout; SESSION_MAX_DAYS caps the total.
    SESSION_RENEW_AFTER_MINUTES: int = 30
    SESSION_MAX_DAYS: int = 7
    BCRYPT_ROUNDS: int = 12  # tests lower this for speed

    COOKIE_NAME: str = "rt_session"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    COOKIE_DOMAIN: str | None = None

    CORS_ORIGINS: list[str] = ["http://localhost:5173"]
    # Where guests open the menu: table QR codes point to {PUBLIC_APP_URL}/r/<slug>/t/<token>.
    # Empty = the address the manager's browser used (open the app via your Mac's Wi-Fi address, e.g.
    # http://192.168.1.5:5173, and the QR codes work on phones on that Wi-Fi). Set the real domain in production.
    PUBLIC_APP_URL: str = ""
    # Public address of THIS API: WhatsApp fetches bill PDFs from {PUBLIC_API_URL}/api/v1/public/bills/<token>/pdf,
    # so in production it must be reachable from the internet (https).
    PUBLIC_API_URL: str = "http://localhost:8000"

    # Guest QR ordering: at most GUEST_ORDER_LIMIT orders per table token per window (hard rule 11).
    GUEST_ORDER_LIMIT: int = 10
    GUEST_ORDER_WINDOW_SECONDS: int = 600

    # WhatsApp Cloud API (Meta). The API KEY is not configured here: the manager/owner enters it on the
    # "WhatsApp API Configuration" page (one key per chain, stored encrypted). No key -> messages are "skipped".
    WHATSAPP_API_VERSION: str = "v21.0"
    WHATSAPP_RECHECK_HOURS: int = 6  # saved keys are re-checked with Meta this often (background job)
    # Optional approved templates (one text body parameter) for messages to customers outside a 24 h chat window
    WHATSAPP_REVIEW_TEMPLATE: str = ""
    WHATSAPP_LOYALTY_TEMPLATE: str = ""
    # In-process jobs (data hygiene sweeps every 15 min). Tests turn this off.
    JOBS_ENABLED: bool = True
    # Encrypts stored secrets (base64 of 32 random bytes). Empty -> derived from JWT_SECRET.
    DATA_ENCRYPTION_KEY: str = ""
    # Meta only delivers business-initiated messages through APPROVED templates. Set these to your template
    # names (bill: document header + body {{1}} bill no, {{2}} total; campaign: optional media header + body {{1}}).
    # Empty -> free-form messages, which Meta delivers only inside a 24-hour customer-service window.
    WHATSAPP_BILL_TEMPLATE: str = ""
    WHATSAPP_CAMPAIGN_TEMPLATE: str = ""
    WHATSAPP_TEMPLATE_LANG: str = "en"
    # Staff directives (manager -> staff): approved template with body {{1}} restaurant, {{2}} message.
    WHATSAPP_DIRECTIVE_TEMPLATE: str = ""
    # Webhooks (Meta -> us, delivery/read receipts): the verify token you type in the Meta dashboard, and the
    # app secret Meta signs every callback with (X-Hub-Signature-256). Empty secret -> webhooks are refused.
    WHATSAPP_VERIFY_TOKEN: str = ""
    WHATSAPP_APP_SECRET: str = ""

    @model_validator(mode="after")
    def _production_checks(self) -> "Settings":
        # Secure cookies mean a real (https) deployment: refuse to start with the public dev secret, since anyone
        # could then sign session tokens.
        if self.COOKIE_SECURE and self.JWT_SECRET == DEV_JWT_SECRET:
            raise ValueError("JWT_SECRET is still the development default while COOKIE_SECURE=true. "
                             "Set a long random JWT_SECRET (e.g. `openssl rand -hex 32`). Server not started.")
        # Render routes traffic to the PORT it sets and needs the server on all interfaces, not just localhost.
        if os.environ.get("RENDER") and self.HOST in ("127.0.0.1", "localhost"):
            self.HOST = "0.0.0.0"
        return self

    @field_validator("DB_SSL")
    @classmethod
    def _check_ssl(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in SSL_MODES:
            raise ValueError(f"DB_SSL must be empty or one of: {', '.join(sorted(SSL_MODES - {''}))}")
        return "" if v == "disable" else v

    def _db_url(self, driver: str) -> str:
        # URL.create escapes special characters in the password (@, :, / ...) correctly.
        # SSL goes in the query string: asyncpg reads `ssl`, psycopg (libpq) reads `sslmode`.
        query = {("ssl" if "asyncpg" in driver else "sslmode"): self.DB_SSL} if self.DB_SSL else {}
        url = URL.create(
            drivername=driver,
            username=self.DB_USER,
            password=self.DB_PASSWORD or None,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query=query,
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
