"""Runtime configuration, read from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Secrets are left out of repr, so a settings object in a traceback or log does not show them."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    # "development" (default) and "demo" accept development defaults except where noted; "production" refuses
    # them (see `production_problems`). Opt-in, so tests and the synthetic demo start as before.
    # The variable is PHARMALENS_ENV (like PHARMALENS_DATA_DIR). Anything but these three is an error.
    pharmalens_env: Literal["development", "demo", "production"] = "development"
    database_url: str = "postgresql://pharmalens:pharmalens@localhost:55432/pharmalens"
    db_pool_max: int = 10              # per worker
    # How many reverse proxies stand in front of the API (Caddy: 1). Only then is X-Forwarded-For read, taking
    # the address that many entries from the right; with 0 the header is ignored, so it cannot be spoofed.
    trusted_proxy_hops: int = 0
    log_format: str = "text"           # text or json
    metrics_token: str = ""            # if set, /metrics needs "Authorization: Bearer <token>"
    login_failures_per_identifier: int = 10   # per 15 minutes
    login_failures_per_address: int = 60
    pharmalens_data_dir: Path = _REPO_ROOT / "data"
    pharmalens_upload_dir: Path = _REPO_ROOT / "uploads"

    session_secret: str = Field("dev-only-secret-change-me", repr=False)
    cookie_secure: bool = False
    session_hours: int = 12
    access_token_minutes: int = 15  # mobile apps
    refresh_token_days: int = 30
    demo_staff_password: str = Field("staff", repr=False)
    demo_pharmacist_password: str = Field("pharmacist", repr=False)
    demo_admin_password: str = Field("admin", repr=False)
    demo_doctor_password: str = Field("doctor", repr=False)
    demo_patient_password: str = Field("patient", repr=False)
    # Seed the demo organisation, demo accounts and standing consent for fixture patients.
    seed_demo: bool = True

    # Keyed hash for NIC lookup and the key that encrypts stored NICs (a Fernet key).
    # The defaults are for development only; production must set both.
    nic_hash_key: str = Field("dev-only-nic-hash-key-change-me", repr=False)
    data_encryption_key: str = Field("ZGV2LW9ubHktZGF0YS1rZXktY2hhbmdlLW1lLTMyYiE=", repr=False)
    admin_mfa: bool = True
    # Seals e-prescriptions when a doctor signs them; any change to a sealed one is detected. Production must set it.
    erx_signing_key: str = Field("dev-only-erx-signing-key-change-me", repr=False)

    # Email: "console" logs messages (and keeps them in memory for tests); "smtp" sends them.
    email_provider: str = "console"
    email_from: str = "PharmaLens <no-reply@pharmalens.local>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = Field("", repr=False)
    smtp_starttls: bool = True

    # Consent
    otp_minutes: int = 5
    otp_max_attempts: int = 5
    consent_request_minutes: int = 15
    dispense_grant_hours: int = 24
    consult_grant_hours_max: int = 24 * 90
    # A dispensed medicine with no stated duration counts as current for this long (a refill renews it).
    dispensed_medicine_days: int = 30
    # App push notifications: console (log only) or none. Firebase Cloud Messaging comes with the Firebase project.
    push_provider: str = "console"
    # Scanner phones (phase 3b).
    pairing_minutes: int = 10          # a pairing code shown on the web
    capture_session_minutes: int = 10  # a web page waiting for a phone
    scan_hours: int = 24               # an unused scan in the tray
    share_code_minutes: int = 5        # a patient's one-time code
    consent_requests_per_member_hour: int = 30
    consent_requests_per_org_hour: int = 200
    # Per NIC: requests per organisation per day, and wrong codes across all organisations per day.
    consent_requests_per_nic_day: int = 5
    consent_code_failures_per_nic_day: int = 10
    licence_upload_max_bytes: int = 10 * 1024 * 1024
    # E-prescriptions (phase 4).
    erx_valid_days: int = 30           # how long a new e-prescription can be filled
    erx_valid_days_max: int = 90
    erx_code_minutes: int = 5          # a code the patient's app shows at the pharmacy
    erx_redemption_hours: int = 12     # how long a pharmacy that redeemed a code may start reviews of it
    erx_code_failures_per_member_hour: int = 10  # wrong or used codes before a member is stopped for a while
    erx_code_failures_per_org_hour: int = 50
    # Misuse monitoring (phase 5). Rules run every this many minutes; 0 turns the background run off.
    monitor_interval_minutes: int = 10
    # Ranks and summarises open alerts from counts only: mock (offline, default), anthropic, openai, or off.
    # Separate from EXTRACTOR_PROVIDER so choosing a prescription reader never sends monitoring data anywhere.
    monitor_triage_provider: str = "mock"
    # "Night" for the out-of-hours rule (no opening hours are recorded yet).
    monitor_night_start: int = 22
    monitor_night_end: int = 6
    monitor_timezone: str = "Asia/Colombo"

    # Community knowledge base (phase 7). The AI check is advisory: mock (offline, default), anthropic, openai or
    # off. It uses the ANTHROPIC_* / OPENAI_* settings below and receives entries and public sources only.
    kb_verifier_provider: str = "mock"
    kb_evidence_fetch: bool = True     # look up RxNorm and openFDA (ingredient names are sent to them)
    openfda_api_key: str = Field("", repr=False)  # optional; raises openFDA's request limits
    kb_review_quorum: int = 3          # votes that can close a peer review
    kb_reviewers_invited: int = 5      # doctors emailed about each suggestion
    kb_review_days: int = 14           # then it goes to the administrator as it is
    kb_job_interval_minutes: int = 10  # upkeep (review time-outs, missed AI checks); 0 turns it off
    kb_poll_seconds: int = 60          # how often a worker checks for knowledge-base changes it missed

    extractor_provider: str = "mock"
    anthropic_api_key: str = Field("", repr=False)
    anthropic_model: str = ""
    openai_api_key: str = Field("", repr=False)
    openai_model: str = ""
    gemini_api_key: str = Field("", repr=False)
    gemini_model: str = ""
    extraction_daily_cap: int = 50
    # Longest image edge sent to a provider; boxes are returned in these pixels.
    extraction_max_edge: int = 1568

    def _shared_problems(self) -> list[str]:
        defaults = Settings.model_construct()  # the development defaults
        problems = []
        for name in ("session_secret", "nic_hash_key", "data_encryption_key", "erx_signing_key"):
            if getattr(self, name) == getattr(defaults, name):
                problems.append(f"{name.upper()} is still the development default.")
        if len(self.session_secret) < 32:
            problems.append("SESSION_SECRET is shorter than 32 characters.")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true (HTTPS only).")
        return problems

    def startup_problems(self) -> list[str]:
        """What stops this configuration starting: nothing in development; the key and cookie checks for a hosted
        demo (which also needs its own demo passwords); everything in `production_problems` for production."""
        if self.environment == "production":
            return self.production_problems()
        if self.environment == "demo":
            defaults = Settings.model_construct()
            demo = [f"DEMO_{who}_PASSWORD must be set to something other than the development default."
                    for who in ("STAFF", "PHARMACIST", "ADMIN", "DOCTOR", "PATIENT")
                    if self.seed_demo and getattr(self, f"demo_{who.lower()}_password") in
                    (getattr(defaults, f"demo_{who.lower()}_password"), "")]
            return self._shared_problems() + demo
        return []

    def production_problems(self) -> list[str]:
        """What must change before this configuration may serve real use. Empty means acceptable."""
        problems = self._shared_problems()
        if self.email_provider.strip().lower() == "console":
            problems.append("EMAIL_PROVIDER is console, which writes sign-in and consent codes to the log. Use smtp.")
        if self.seed_demo:
            problems.append("SEED_DEMO must be false: it creates demo accounts with known passwords.")
        if not self.admin_mfa:
            problems.append("ADMIN_MFA must be true.")
        return problems

    @property
    def environment(self) -> str:
        return self.pharmalens_env

    @property
    def data_dir(self) -> Path:
        return Path(self.pharmalens_data_dir)

    @property
    def upload_dir(self) -> Path:
        return Path(self.pharmalens_upload_dir)


@lru_cache
def get_settings() -> Settings:
    return Settings()
