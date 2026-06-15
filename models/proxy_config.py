"""Конфигурация прокси и сети, загружаемая из .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class ProxyConfig:
    """
    Неизменяемая конфигурация прокси/сети.

    Поля читаются из .env. Метод :meth:`from_env` — единственная фабрика.
    """

    proxy_type: str = "socks5h"
    host: str = "127.0.0.1"
    port: int = 9050
    user: str = ""
    password: str = ""
    direct_timeout: int = 10
    max_retries: int = 2
    dns_resolver: str = "1.1.1.1"
    dns_ttl: int = 300
    download_dir: str = "downloads"

    @classmethod
    def from_env(cls, env_path: str | os.PathLike[str] = ".env") -> "ProxyConfig":
        """
        Загрузить конфигурацию из .env-файла.

        Если файла нет — используются дефолты (Tor на 127.0.0.1:9050).
        """
        path = Path(env_path)
        if path.exists():
            load_dotenv(path, override=True)

        def _int(key: str, default: int) -> int:
            try:
                return int(os.getenv(key, default))
            except (TypeError, ValueError):
                return default

        return cls(
            proxy_type=os.getenv("PROXY_TYPE", "socks5h").strip().lower(),
            host=os.getenv("PROXY_HOST", "127.0.0.1").strip(),
            port=_int("PROXY_PORT", 9050),
            user=os.getenv("PROXY_USER", "").strip(),
            password=os.getenv("PROXY_PASS", "").strip(),
            direct_timeout=_int("DIRECT_TIMEOUT", 10),
            max_retries=_int("MAX_RETRIES", 2),
            dns_resolver=os.getenv("DNS_RESOLVER", "1.1.1.1").strip(),
            dns_ttl=_int("DNS_TTL", 300),
            download_dir=os.getenv("DOWNLOAD_DIR", "downloads").strip(),
        )

    @property
    def is_configured(self) -> bool:
        """True, если заданы хост и порт прокси."""
        return bool(self.host) and self.port > 0

    @property
    def proxy_url(self) -> str:
        """
        Собрать URL прокси в формате, который понимают requests и yt-dlp.

        Примеры:
            socks5h://127.0.0.1:9050
            socks5h://user:pass@1.2.3.4:1080
            http://user:pass@proxy.example:8080
        """
        auth = ""
        if self.user:
            auth = f"{self.user}:{self.password}@"
        return f"{self.proxy_type}://{auth}{self.host}:{self.port}"
