"""Run the VOID API: `python -m services.api`. Started by scripts/dev.ps1, which supplies VOID_API_TOKEN."""

from __future__ import annotations

import logging
import os
import sys

import uvicorn

from services.api.app import create_app
from void import aio
from void.secrets import SecretMissingError, get_secret
from void.settings import RuntimeKind, get_settings


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = get_settings()
    api_token = os.environ.pop("VOID_API_TOKEN", "")
    server: uvicorn.Server | None = None

    def request_shutdown() -> None:
        if server is not None:
            server.should_exit = True

    try:
        db_password = os.environ.pop("VOID_DB_PASSWORD", "") or get_secret("db-password")
        gateway_token = (
            get_secret("openclaw-gateway-token") if settings.runtime is RuntimeKind.OPENCLAW else None
        )
        app = create_app(
            settings,
            api_token=api_token,
            db_password=db_password,
            gateway_token=gateway_token,
            request_shutdown=request_shutdown,
            preload=True,
        )
    except (SecretMissingError, RuntimeError) as e:
        print(f"VOID API cannot start: {e}", file=sys.stderr)
        return 2
    config = uvicorn.Config(
        app,
        host=settings.bind,
        port=settings.api_port,
        loop="none",
        log_level="info",
        proxy_headers=False,
        server_header=False,
        ws_max_size=1 << 20,
    )
    server = uvicorn.Server(config)
    aio.run(server.serve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
