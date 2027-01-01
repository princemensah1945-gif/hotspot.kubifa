"""Typed, environment-driven configuration.

Every value comes from the process environment (see ../.env.example). Nothing
in this file is secret; the actual secrets are injected by the container runtime.

Swapping the framework: this module has no framework dependency, so it is
reused verbatim if FastAPI is replaced by Flask.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------ app --
    app_name: str = "hotspot.kubifa-backend"
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")
    debug: bool = Field(default=False)
    # All dashboard day boundaries / date buckets are computed in this zone.
    app_timezone: str = Field(default="Africa/Accra")

    api_v1_prefix: str = Field(default="/api/v1")

    # ------------------------------------------------------- shared MySQL ----
    # NOTE: the app must never use the MySQL root account.
    db_host: str = Field(default="mysql")
    db_port: int = Field(default=3306)
    db_name: str = Field(default="hotspot.kubifa")
    db_user: str = Field(default="hotspot.kubifa_app")
    db_password: str = Field(default="")
    db_pool_size: int = Field(default=5)
    db_max_overflow: int = Field(default=10)
    db_pool_recycle_seconds: int = Field(default=1800)
    db_connect_timeout_seconds: int = Field(default=5)
    sql_echo: bool = Field(default=False)

    # --------------------------------------------------------------- redis ---
    redis_url: str = Field(default="redis://redis:6379/0")
    redis_socket_timeout_seconds: float = Field(default=2.0)

    # -------------------------------------------------------------- celery ---
    celery_broker_url: str = Field(default="redis://redis:6379/0")
    celery_result_backend: str = Field(default="redis://redis:6379/1")
    celery_concurrency: int = Field(default=2)

    # ------------------------------------------------------------- secrets ---
    backend_secret_key: str = Field(default="")

    # --------------------------------------------------- admin auth (JWT) ----
    # Dedicated secret: admin tokens are never signed with the customer key.
    jwt_admin_secret: str = Field(default="")
    jwt_admin_algorithm: str = Field(default="HS256")
    jwt_admin_access_ttl_seconds: int = Field(default=900)  # 15 minutes
    jwt_admin_refresh_ttl_seconds: int = Field(default=604800)  # 7 days
    # Sliding idle timeout enforced by the Redis refresh-token key TTL.
    # The refresh JWT may live for days; the session dies after this many
    # seconds without a successful refresh.
    jwt_admin_session_idle_ttl_seconds: int = Field(default=900)  # 15 minutes
    jwt_admin_leeway_seconds: int = Field(default=5)
    # None => secure cookies are enabled automatically in production.
    admin_cookie_secure: bool | None = Field(default=None)
    admin_cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax"
    )

    # --------------------------------------------- customer portal cookie ---
    # The customer cookie is a public-portal credential, not an admin token.
    # Keep its flags independent from ADMIN_COOKIE_*: the router redirects the
    # browser back to the portal from a different origin (the hotspot gateway),
    # so SameSite=Lax is required for the top-level GET navigation to send it.
    # Host-only by default (hotspot.kubifa.com); set CUSTOMER_COOKIE_DOMAIN
    # (e.g. .kubifa.com) only when the portal runs on a sibling subdomain.
    customer_cookie_ttl_seconds: int = Field(default=30 * 24 * 3600)
    # Backwards-compatible env name; used only when the newer fallback is left
    # at its default.
    customer_session_ttl_seconds: int | None = Field(default=None)
    customer_cookie_secure: bool | None = Field(default=None)
    customer_cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax"
    )
    customer_cookie_domain: str = Field(default="")

    # ------------------------------------------------ admin seed (dev only) ---
    # Bootstrap account consumed by `python -m app.admin.seed`. Empty by
    # default so a production image can never ship a default login.
    admin_seed_email: str = Field(default="")
    admin_seed_phone: str = Field(default="")
    admin_seed_password: str = Field(default="")

    # ---------------------------------------------------------------- cors ---
    cors_allowed_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173"
    )

    # ------------------------------------------------------- rate limiting ---
    login_rate_limit_enabled: bool = Field(default=True)
    login_rate_limit_attempts: int = Field(default=5)
    login_rate_limit_window_seconds: int = Field(default=300)

    # ----------------------------------------------------------- retention ---
    # Incident Log only: `app/alerts/.../alert_retention_task.py` reads this.
    # (There are no session-log or business-data purge jobs yet.)
    # Expired-voucher retention: the nightly `vouchers.purge_expired` task
    # deletes EXPIRED vouchers whose `expired_at` is older than this many days.
    # 0 disables the purge; `VOUCHER_PURGE_*` bound one run's lock window.
    voucher_expired_retention_days: int = Field(default=30)
    voucher_purge_batch_size: int = Field(default=1000)
    voucher_purge_max_batches: int = Field(default=50)
    # 0 = VOID vouchers are kept forever (default).
    voucher_void_retention_days: int = Field(default=0)
    # Schedules / task run logs: nightly `schedules.purge_task_run_logs`
    # deletes rows older than this many days (0 disables). A STARTED run with
    # no completion after `task_run_stale_seconds` is treated as stale.
    task_run_log_retention_days: int = Field(default=90)
    task_run_stale_seconds: int = Field(default=600)

    # -------------------------------------------------- devices / portal ----
    # Walled-garden target the router redirects hotspot clients to.
    portal_base_url: str = Field(default="http://localhost:8000")
    # Temporary rollout compatibility: redirect old /b/<branch-id> bookmarks
    # to the new /<branch-slug>/<portal-key> URL. Set false after routers and
    # bookmarks have migrated.
    portal_legacy_branch_redirect: bool = Field(default=True)
    # Configurable brand shown in hotspot templates/admin UI.
    hotspot_brand_name: str = Field(default="Kubifa Hotspot")
    # Comma-separated admin emails allowed to create/edit/push templates.
    # Empty => any authenticated admin (compatibility); set in production.
    template_editor_emails: str = Field(default="")
    # 7-step health gate budgets. The TCP check must stay short: a probe is
    # executed synchronously inside an admin request.
    device_tcp_timeout_seconds: float = Field(default=4.0)
    device_api_timeout_seconds: float = Field(default=8.0)
    # Step 7 (WAN check) is a ping issued *by the router*, not by this server.
    device_ping_target: str = Field(default="8.8.8.8")
    device_ping_count: int = Field(default=3)

    # -------------------------------------------------- live sessions -------
    # The Live Sessions page (router-derived, nothing persisted): a DHCP lease
    # keeps status=bound long after the device leaves, and an ip-binding is
    # permanent configuration. A device therefore counts as "on the network"
    # only while its router `last-seen` age is below this budget; bindings only
    # decorate a device that is already present.
    live_session_max_idle_seconds: int = Field(default=300)

    # ------------------------------------- hotspot templates (FTP / SFTP) ----
    # Transport used to read/write `flash/hotspot/*.html` on the router.
    # FTP (21) is the supported path on RouterOS 7 / L009.
    file_transfer_protocol: Literal["ftp", "sftp"] = Field(default="ftp")
    mikrotik_ftp_port: int = Field(default=21)
    mikrotik_sftp_port: int = Field(default=22)
    # Optional dedicated transfer account. Empty => the device's own
    # credentials are used (that MikroTik user then needs the `ftp` policy).
    mikrotik_ftp_username: str = Field(default="")
    mikrotik_ftp_password: str = Field(default="")
    file_transfer_timeout_seconds: float = Field(default=10.0)
    # Local template directory; empty => app/templates/hotspot/public.
    hotspot_template_root: str = Field(default="")

    payment_webhook_secret: str = Field(default="")

    # ------------------------------------------------ plans + vouchers ------
    voucher_code_length: int = Field(default=13)
    voucher_batch_max_quantity: int = Field(default=5000)
    voucher_lock_ttl_seconds: int = Field(default=120)
    # Fair Usage Policy check cadence for unlimited plans.
    fup_check_interval_seconds: int = Field(default=60)
    # Live `/ip/hotspot/active` re-check cadence (faster than DB totals).
    fup_live_check_interval_seconds: int = Field(default=10)
    # Router-to-voucher entitlement sweep: flips USED <-> IN_USE and expires
    # exhausted vouchers. Runs after the live session read, so keep it >= 15s.
    entitlement_sweep_interval_seconds: int = Field(default=30)
    # Dedicated hard-data-cap watcher cadence. Reads live `/ip/hotspot/active`
    # byte counters and tears down sessions the moment a plan cap is reached.
    data_cap_watch_interval_seconds: float = Field(default=5.0)
    # Trigger slightly before the advertised GB threshold to absorb polling
    # lag and prevent a heavy download from overshooting the FUP cap.
    fup_safety_margin_ratio: float = Field(default=0.95)
    # Interim accounting interval advertised to RouterOS (Acct-Interim-Interval)
    # and enforced on the hotspot server profile (`radius-interim-update`).
    radius_interim_interval_seconds: int = Field(default=15)

    # ------------------------------------------------ RADIUS / CoA ---------
    # Shared secret used both for RADIUS auth and RFC 5176 Disconnect-Request.
    radius_shared_secret: str = Field(default="")
    radius_coa_port: int = Field(default=3799)
    radius_coa_timeout_seconds: float = Field(default=2.0)

    # ------------------------------------------- RADIUS configuration ------
    # Default server seeded into `radius_configs` on first boot (is_default).
    # In compose the FreeRADIUS container is reachable as `freeradius`.
    radius_server_ip: str = Field(default="freeradius")
    # Dedicated secret for the management UI. Empty => fall back to the
    # shared FreeRADIUS secret so a single .env value keeps working.
    radius_secret: str = Field(default="")
    radius_auth_port: int = Field(default=1812)
    radius_acct_port: int = Field(default=1813)
    # Celery Status-Server probe (RFC 5997). The beat schedule runs every
    # `radius_status_interval_seconds`; the UDP socket waits this long.
    radius_status_interval_seconds: int = Field(default=300)
    radius_status_timeout_seconds: float = Field(default=3.0)

    # ------------------------------------- public portal rate limiting ------
    public_rate_limit_enabled: bool = Field(default=True)
    public_purchase_rate_limit_attempts: int = Field(default=10)
    public_redeem_rate_limit_attempts: int = Field(default=10)
    # Per customer cookie (voucher + MAC) polling bucket: 15s polling is
    # 4 requests/minute.
    public_session_rate_limit_attempts: int = Field(default=60)
    # Per public IP bucket. Behind a hotspot router every customer shares the
    # router's WAN IP at Cloudflare, so this is deliberately much larger than
    # the per-customer bucket.
    public_session_ip_rate_limit_attempts: int = Field(default=600)
    public_rate_limit_window_seconds: int = Field(default=60)
    # RouterOS sends interim accounting every 5 minutes. When the router API is
    # unreachable, open radacct rows younger than this still confirm a session.
    public_session_accounting_fresh_seconds: int = Field(default=600)
    # Only these reverse-proxy peers may supply CF-Connecting-IP / X-Forwarded-For.
    trusted_proxies: str = Field(
        default="127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8"
    )
    # Once a client IP is throttled on `POST /public/redeem` the portal disables
    # its Activate button for this long. Returned to the browser as
    # `cooldown_seconds` on the 429 payload.
    public_redeem_cooldown_seconds: int = Field(default=300)
    # Minimum delay between explicit device switches for the same voucher.
    voucher_switch_cooldown_seconds: int = Field(default=300)
    # Per-voucher switch-secret brute-force protection.
    switch_secret_max_attempts: int = Field(default=5)
    switch_secret_lock_seconds: int = Field(default=900)

    # ------------------------------------------------------- ExpressPay -----
    expresspay_base_url: str = Field(default="https://expresspaygh.com/api")
    expresspay_merchant_id: str = Field(default="")
    expresspay_api_key: str = Field(default="")
    expresspay_currency: str = Field(default="GHS")
    expresspay_return_url: str = Field(default="")
    expresspay_callback_url: str = Field(default="")
    expresspay_timeout_seconds: float = Field(default=10.0)

    # -------------------------------------------------------------- SMS -----
    sms_base_url: str = Field(
        default="https://api.smsonlinegh.com/v5/message/sms/send"
    )
    sms_api_key: str = Field(default="")
    sms_sender_id: str = Field(default="hotspot.kubifa")
    sms_timeout_seconds: float = Field(default=10.0)

    # ---------------------------------------------------- alerts / incidents --
    # A device must fail this many consecutive checks before a CRITICAL
    # `Device Offline` alert is raised. The counter lives in Redis with a TTL.
    alert_ping_threshold: int = Field(default=3)
    alert_ping_failure_ttl_seconds: int = Field(default=900)
    alert_ping_interval_seconds: int = Field(default=30)
    alert_html_interval_seconds: int = Field(default=900)
    # Incident Log retention: the nightly `alerts.purge_incident_log` task
    # deletes CLOSED incidents older than this many days. 0 disables the purge.
    alert_log_retention_days: int = Field(default=30)

    # ------------------------------------------------- VPN (WireGuard) -----
    # The wg-easy container on the internal Docker network owns the server
    # keys and the address pool; this backend only calls its REST API.
    wg_hub_url: str = Field(default="http://wg-easy:51821")
    #: wg-easy v15 authenticates the API with HTTP Basic auth (admin login).
    wg_hub_username: str = Field(default="")
    wg_hub_password: str = Field(default="")
    #: Hub server public key - copied into every router's peer entry.
    wg_hub_public_key: str = Field(default="")
    #: Public address/port the routers dial (the VPS host, not `wg-easy`).
    wg_hub_endpoint_host: str = Field(default="")
    wg_hub_endpoint_port: int = Field(default=51820)
    wg_hub_timeout_seconds: float = Field(default=10.0)
    #: Tunnel subnet; the hub takes .1, routers get .2 and up.
    wg_vpn_subnet: str = Field(default="10.200.0.0/24")
    #: UDP port configured on the router's wg-cloud interface.
    wg_router_listen_port: int = Field(default=13231)
    #: A handshake older than this marks the peer DISCONNECTED.
    wg_handshake_timeout_seconds: int = Field(default=180)
    vpn_health_interval_seconds: int = Field(default=60)

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def admin_auth_prefix(self) -> str:
        """Path that the admin auth router lives under.

        Doubles as the refresh-cookie scope, so a non-default
        `API_V1_PREFIX` keeps the cookie and the routes consistent.
        """
        return f"{self.api_v1_prefix}/auth"

    @property
    def resolved_cookie_secure(self) -> bool:
        """Explicit setting wins; otherwise cookies are secure only on HTTPS."""
        if self.admin_cookie_secure is None:
            return self.is_production
        return self.admin_cookie_secure

    @property
    def resolved_customer_cookie_secure(self) -> bool:
        """Customer cookies are Secure in production unless explicitly disabled."""
        if self.customer_cookie_secure is None:
            return self.is_production
        return self.customer_cookie_secure

    @property
    def resolved_customer_cookie_domain(self) -> str | None:
        domain = (self.customer_cookie_domain or "").strip()
        return domain or None

    @property
    def resolved_customer_cookie_ttl_seconds(self) -> int:
        default = 30 * 24 * 3600
        if self.customer_cookie_ttl_seconds != default:
            return int(self.customer_cookie_ttl_seconds)
        if self.customer_session_ttl_seconds is not None:
            return int(self.customer_session_ttl_seconds)
        return int(self.customer_cookie_ttl_seconds)

    @property
    def resolved_radius_secret(self) -> str:
        """RADIUS_SECRET when set, otherwise the shared FreeRADIUS secret."""
        return (self.radius_secret or self.radius_shared_secret or "").strip()

    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_allowed_origins.split(",")
            if origin.strip()
        ]

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [
            proxy.strip()
            for proxy in self.trusted_proxies.split(",")
            if proxy.strip()
        ]

    @property
    def template_editor_email_list(self) -> list[str]:
        return [
            email.strip().lower()
            for email in self.template_editor_emails.split(",")
            if email.strip()
        ]

    @property
    def sqlalchemy_dsn(self) -> str:
        """DSN for SQLAlchemy 2.x using the pure-python PyMySQL driver."""
        from urllib.parse import quote_plus

        user = quote_plus(self.db_user)
        password = quote_plus(self.db_password)
        return (
            f"mysql+pymysql://{user}:{password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
            "?charset=utf8mb4"
        )

    @field_validator("api_v1_prefix")
    @classmethod
    def _normalise_api_v1_prefix(cls, value: str) -> str:
        """Accept `api/v1`, `/api/v1/`, ... and normalise to `/api/v1`."""
        trimmed = value.strip().strip("/")
        if not trimmed:
            raise ValueError("API_V1_PREFIX must be a non-root path, e.g. /api/v1.")
        return f"/{trimmed}"

    @model_validator(mode="after")
    def _guard_production_secrets(self) -> "Settings":
        """Refuse to boot in production with empty or placeholder secrets."""
        if not self.is_production:
            return self

        missing = [
            name
            for name in (
                "db_password",
                "backend_secret_key",
                "jwt_admin_secret",
            )
            if not getattr(self, name) or getattr(self, name).startswith("CHANGE_ME")
        ]
        if missing:
            raise ValueError(
                "Refusing to start in production with missing/placeholder "
                f"secrets: {', '.join(missing)}"
            )
        return self

    @model_validator(mode="after")
    def _validate_admin_auth(self) -> "Settings":
        """Fail fast on unsafe admin-auth combinations."""
        if (
            self.jwt_admin_access_ttl_seconds <= 0
            or self.jwt_admin_refresh_ttl_seconds
            <= self.jwt_admin_access_ttl_seconds
        ):
            raise ValueError(
                "JWT_ADMIN_REFRESH_TTL_SECONDS must exceed "
                "JWT_ADMIN_ACCESS_TTL_SECONDS (both positive)."
            )
        if (
            self.jwt_admin_session_idle_ttl_seconds <= 0
            or self.jwt_admin_session_idle_ttl_seconds
            > self.jwt_admin_refresh_ttl_seconds
        ):
            raise ValueError(
                "JWT_ADMIN_SESSION_IDLE_TTL_SECONDS must be positive and no "
                "longer than JWT_ADMIN_REFRESH_TTL_SECONDS."
            )
        if self.admin_cookie_samesite == "none" and not self.resolved_cookie_secure:
            raise ValueError(
                "SameSite=None requires a secure cookie; set ADMIN_COOKIE_SECURE=true."
            )
        if (
            self.customer_cookie_samesite == "none"
            and not self.resolved_customer_cookie_secure
        ):
            raise ValueError(
                "Customer SameSite=None requires a secure cookie; set "
                "CUSTOMER_COOKIE_SECURE=true."
            )
        if self.customer_cookie_ttl_seconds <= 0 or (
            self.customer_session_ttl_seconds is not None
            and self.customer_session_ttl_seconds <= 0
        ):
            raise ValueError(
                "CUSTOMER_COOKIE_TTL_SECONDS must be positive."
            )
        if (
            self.login_rate_limit_attempts <= 0
            or self.login_rate_limit_window_seconds <= 0
        ):
            raise ValueError("Login rate-limit values must be positive.")
        return self

    @model_validator(mode="after")
    def _validate_catalogue_limits(self) -> "Settings":
        """Guard the voucher/rate-limit knobs against nonsense values."""
        if self.voucher_lock_ttl_seconds <= 0:
            raise ValueError("VOUCHER_LOCK_TTL_SECONDS must be positive.")
        if self.fup_live_check_interval_seconds <= 0:
            raise ValueError("FUP_LIVE_CHECK_INTERVAL_SECONDS must be positive.")
        if not 0 < self.fup_safety_margin_ratio <= 1:
            raise ValueError("FUP_SAFETY_MARGIN_RATIO must be between 0 and 1.")
        if not 13 <= self.voucher_code_length <= 32:
            raise ValueError("VOUCHER_CODE_LENGTH must be between 13 and 32.")
        if self.voucher_batch_max_quantity <= 0:
            raise ValueError("VOUCHER_BATCH_MAX_QUANTITY must be positive.")
        if (
            self.public_purchase_rate_limit_attempts <= 0
            or self.public_redeem_rate_limit_attempts <= 0
            or self.public_session_rate_limit_attempts <= 0
            or self.public_session_ip_rate_limit_attempts <= 0
            or self.public_rate_limit_window_seconds <= 0
            or self.public_redeem_cooldown_seconds <= 0
            or self.public_session_accounting_fresh_seconds <= 0
            or self.voucher_switch_cooldown_seconds <= 0
        ):
            raise ValueError("Public rate-limit values must be positive.")
        return self

    @model_validator(mode="after")
    def _validate_alert_retention(self) -> "Settings":
        """0 disables the Incident Log purge; negative is a typo."""
        if self.alert_log_retention_days < 0:
            raise ValueError("ALERT_LOG_RETENTION_DAYS cannot be negative.")
        return self

    @model_validator(mode="after")
    def _validate_voucher_retention(self) -> "Settings":
        """Retention windows may be 0 (disabled) but never negative."""
        if self.voucher_expired_retention_days < 0:
            raise ValueError(
                "VOUCHER_EXPIRED_RETENTION_DAYS cannot be negative."
            )
        if self.voucher_void_retention_days < 0:
            raise ValueError("VOUCHER_VOID_RETENTION_DAYS cannot be negative.")
        if self.voucher_purge_batch_size < 1:
            raise ValueError("VOUCHER_PURGE_BATCH_SIZE must be positive.")
        if self.voucher_purge_max_batches < 1:
            raise ValueError("VOUCHER_PURGE_MAX_BATCHES must be positive.")
        return self

    @model_validator(mode="after")
    def _validate_portal_base_url(self) -> "Settings":
        """Require a strict portal origin; production must use HTTPS."""
        from app.shared.template_security import (
            TemplateSecurityError,
            validate_portal_base_url,
        )

        try:
            self.portal_base_url = validate_portal_base_url(
                self.portal_base_url,
                allow_local_http=not self.is_production,
            )
        except TemplateSecurityError as exc:
            raise ValueError(str(exc)) from exc
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance (one read of the environment)."""
    return Settings()
