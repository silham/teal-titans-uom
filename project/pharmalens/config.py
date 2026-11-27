"""Runtime configuration, read from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Secrets are left out of repr, so a settings object in a traceback or log does not show them."""

    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str = "postgresql://pharmalens:pharmalens@localhost:55432/pharmalens"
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

    @property
    def data_dir(self) -> Path:
        return Path(self.pharmalens_data_dir)

    @property
    def upload_dir(self) -> Path:
        return Path(self.pharmalens_upload_dir)


@lru_cache
def get_settings() -> Settings:
    return Settings()
