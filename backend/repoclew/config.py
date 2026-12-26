"""Configuration. Every setting is an environment variable prefixed with ``REPOCLEW_``.

``REPOWEAVE_`` and ``CODESCOPE_``, the prefixes from before the product was renamed, still work. When several are set, the newest one counts.

Provider keys are deliberately not read from generic variables such as
``ANTHROPIC_API_KEY``: a key that happens to be on the machine must never cause
source code to be sent out or money to be spent.
"""

from __future__ import annotations

import os
import secrets
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from .intel import texts

ROOT = Path(__file__).resolve().parents[2]
IN_SOURCE = (ROOT / "backend" / "pyproject.toml").is_file()  # false when installed as a package
BUNDLE = Path(__file__).resolve().parent / "_bundle"  # the interface and the sample inside an installed package


def user_folder() -> Path:
    """Where programs of this person keep their data on this system."""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "RepoClew"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "RepoClew"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "repoclew"


# An installed program never reads .env from the folder it is started in: that can be a stranger's project.
ENV_FILES = (ROOT / ".env", ".env") if IN_SOURCE else (user_folder() / ".env",)
OLD_PREFIXES = ("REPOWEAVE_", "CODESCOPE_")  # names of the product before


def kept_secret(file: Path) -> str:
    """The secret in a file. The first process that asks creates it; it is complete before others can see it."""
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        partial = file.with_name(f"{file.name}.{secrets.token_hex(6)}")
        with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(48))
        try:
            os.link(partial, file)  # unlike a rename, this never replaces a key that another process has just made
        except FileExistsError:
            pass
        except OSError:  # a file system without hard links
            if not file.exists():
                os.replace(partial, file)
        finally:
            partial.unlink(missing_ok=True)
    return file.read_text().strip()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REPOCLEW_", env_file=ENV_FILES, extra="ignore")

    @classmethod
    def settings_customise_sources(cls, settings_cls: type[BaseSettings], init_settings: PydanticBaseSettingsSource, env_settings: PydanticBaseSettingsSource,
                                   dotenv_settings: PydanticBaseSettingsSource, file_secret_settings: PydanticBaseSettingsSource) -> tuple[PydanticBaseSettingsSource, ...]:
        files = settings_cls.model_config["env_file"]
        old_env = [EnvSettingsSource(settings_cls, env_prefix=p) for p in OLD_PREFIXES]
        old_files = [DotEnvSettingsSource(settings_cls, env_file=files, env_prefix=p) for p in OLD_PREFIXES]
        return init_settings, env_settings, *old_env, dotenv_settings, *old_files, file_secret_settings

    env: Literal["development", "production", "test"] = "development"
    data_dir: Path = ROOT / ".data" if IN_SOURCE else user_folder()
    database_url: str = ""
    database_password_file: Path | None = None  # its content becomes the password in database_url
    secret_key: str = ""
    secret_key_file: Path | None = None  # used when secret_key is empty; created with a new key when it does not exist
    public_url: str = "http://localhost:8000"
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    static_dir: Path = ROOT / "frontend" / "out" if IN_SOURCE else BUNDLE / "interface"
    samples_dir: Path = ROOT / "samples" if IN_SOURCE else BUNDLE / "samples"
    log_level: str = "INFO"
    log_format: Literal["auto", "text", "json"] = "auto"  # auto: json in production, text elsewhere
    support_email: str = ""
    language: str = Field(default="en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")  # of lessons and stories; the interface is built in a language
    registration_open: bool = True
    session_days: int = 30
    trust_proxy: bool = False

    storage: Literal["local", "s3"] = "local"
    s3_bucket: str = ""
    s3_endpoint: str = ""
    s3_region: str = "us-east-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""

    max_upload_mb: int = 200
    max_unpacked_mb: int = 800
    max_files: int = 40_000
    max_archive_entries: int = 200_000
    max_file_mb: int = 3
    max_compression_ratio: int = 150
    parse_workers: int = 0  # most parsing processes for one import; 0 = choose from CPU count
    parse_seconds: float = Field(default=10, gt=0)  # a file that takes longer is stored but not analysed
    job_minutes: float = Field(default=60, gt=0)
    max_running_jobs_per_user: int = Field(default=2, ge=1)
    keep_versions: int = Field(default=3, ge=1)
    audit_days: int = 365

    smtp_host: str = ""  # e-mail for confirming addresses and for new passwords; empty turns both off
    smtp_port: int = 587
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    require_verified_email: bool = False  # nobody signs in before the address is confirmed

    max_projects: int = 50
    max_repositories: int = 100

    ai_provider: Literal["none", "groq", "openai", "anthropic", "gemini", "openrouter", "ollama"] = "none"  # for everyone on this server
    ai_input_tokens: int = Field(default=0, ge=0)  # most text for one request; 0 = what suits the provider
    ai_user_providers: Literal["auto", "off", "known", "any"] = "auto"  # may people add their own? auto: any address in development, only known companies in production
    ai_api_key: str = ""
    ai_base_url: str = ""
    ai_model: str = ""
    ai_effort: Literal["low", "medium", "high"] = "medium"
    ai_timeout_seconds: float = 120
    ai_daily_tokens_per_user: int = 400_000
    ai_provider_label: str = ""

    embeddings: Literal["off", "model2vec"] = "off"
    embedding_model: str = "minishlab/potion-base-8M"

    github_api: str = "https://api.github.com"
    github_client_id: str = ""
    github_client_secret: str = ""

    sentry_dsn: str = ""

    @model_validator(mode="after")
    def _fill(self) -> Settings:
        if not self.database_url:
            old, name = self.data_dir / "codescope.db", self.data_dir / "repoclew.db"  # an installation from before the new name keeps its file
            self.database_url = f"sqlite:///{(old if old.exists() and not name.exists() else name).as_posix()}"
        if self.database_url.startswith(("postgres://", "postgresql://")):
            self.database_url = "postgresql+psycopg://" + self.database_url.split("://", 1)[1]
        if self.database_password_file:
            from sqlalchemy import make_url

            self.database_url = make_url(self.database_url).set(password=self.database_password_file.read_text("utf-8").strip()).render_as_string(hide_password=False)
        if not self.secret_key:
            if self.env == "production" and not self.secret_key_file:
                raise ValueError("REPOCLEW_SECRET_KEY or REPOCLEW_SECRET_KEY_FILE must be set in production")
            self.secret_key = kept_secret(self.secret_key_file or self.data_dir / "dev-secret.key")
        if self.env == "production" and len(self.secret_key) < 32:
            raise ValueError("REPOCLEW_SECRET_KEY must be at least 32 characters")
        if self.ai_provider != "none" and not self.ai_model:
            if self.ai_provider != "anthropic":
                raise ValueError(f"REPOCLEW_AI_MODEL must be set when the provider is '{self.ai_provider}'")
            self.ai_model = "anthropic-model"
        if self.require_verified_email and not (self.smtp_host and self.smtp_from):
            raise ValueError("REPOCLEW_REQUIRE_VERIFIED_EMAIL needs REPOCLEW_SMTP_HOST and REPOCLEW_SMTP_FROM")
        texts.use(self.language)
        return self

    @property
    def ai_configured(self) -> bool:
        return self.ai_provider == "ollama" or self.ai_provider != "none" and bool(self.ai_api_key) or self.ai_provider == "openai" and bool(self.ai_base_url)

    @property
    def own_providers(self) -> str:
        """off | known | any. An address that a stranger chooses would let them reach the operator's own network, so production allows only known companies."""
        return self.ai_user_providers if self.ai_user_providers != "auto" else "known" if self.env == "production" else "any"

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
