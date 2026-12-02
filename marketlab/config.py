"""Configuration, loaded from the environment (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    database_url: str
    contact: str
    nasdaq_api_key: str
    pg_bin: str | None
    pg_data: str | None
    home: Path
    http_timeout: float
    max_retries: int
    # SEC's published ceiling is 10 requests/second. We stay under it.
    requests_per_second: float

    @classmethod
    def load(cls, env_file: str | os.PathLike | None = None) -> Config:
        load_dotenv(env_file, override=False)
        home = Path(os.environ.get("MARKETLAB_HOME", Path.home() / ".market-lab")).expanduser()
        return cls(
            database_url=os.environ.get("MARKETLAB_DATABASE_URL", ""),
            contact=os.environ.get("MARKETLAB_CONTACT", ""),
            nasdaq_api_key=os.environ.get("MARKETLAB_NASDAQ_API_KEY", ""),
            pg_bin=os.environ.get("MARKETLAB_PG_BIN") or None,
            pg_data=os.environ.get("MARKETLAB_PG_DATA") or None,
            home=home,
            http_timeout=float(os.environ.get("MARKETLAB_HTTP_TIMEOUT", "30")),
            max_retries=int(os.environ.get("MARKETLAB_MAX_RETRIES", "4")),
            requests_per_second=float(os.environ.get("MARKETLAB_RPS", "6")),
        )

    def require_database(self) -> str:
        if not self.database_url:
            raise ConfigError("MARKETLAB_DATABASE_URL is not set (see .env.example).")
        return self.database_url

    def require_contact(self) -> str:
        """SEC requires a declared User-Agent identifying the requester.

        https://www.sec.gov/os/webmaster-faq#developers -- requests without a
        descriptive User-Agent carrying a contact are throttled or blocked. We
        refuse to call EDGAR while this is unset rather than send a fake one.
        """
        if not self.contact or "example.com" in self.contact:
            raise ConfigError(
                "MARKETLAB_CONTACT is not set. SEC EDGAR requires a User-Agent "
                "containing a real contact (email or project URL). Set it in .env."
            )
        return self.contact

    def sec_user_agent(self) -> str:
        """The User-Agent every SEC request carries. Raises if no contact is set.

        The one place the header is built, so no script can fall back to an
        anonymous identity; tests/test_sec_identity.py checks that every module
        that talks to sec.gov goes through here.
        """
        return f"market-lab research ({self.require_contact()})"

    def require_nasdaq_key(self) -> str:
        """Sharadar bulk exports go through api.sharadar.com.

        The key is licence-bearing: it identifies a paid subscription whose
        terms do not permit redistribution. It lives in .env, never in a
        committed file, never in a URL we log.
        """
        if not self.nasdaq_api_key:
            raise ConfigError(
                "MARKETLAB_NASDAQ_API_KEY is not set. Put your Sharadar API key "
                "(sharadar.com/account) in .env, which is gitignored.")
        return self.nasdaq_api_key
