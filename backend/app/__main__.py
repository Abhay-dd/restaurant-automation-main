"""Start the API server with HOST / PORT / RELOAD from backend/.env:  uv run python -m app

On Render, PORT comes from Render and HOST becomes 0.0.0.0 automatically (see config.Settings).
"""
import uvicorn

from app.config import settings


def server_options() -> dict:
    return {
        "host": settings.HOST,
        "port": settings.PORT,
        "reload": settings.RELOAD,
        # Behind a proxy: take the client address and https scheme from X-Forwarded-For / -Proto.
        "proxy_headers": True,
        "forwarded_allow_ips": settings.FORWARDED_ALLOW_IPS,
    }


if __name__ == "__main__":
    uvicorn.run("app.main:app", **server_options())
