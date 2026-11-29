"""Sign-in, sessions, mobile tokens, patient registration, email verification and invitations."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, model_validator

from ... import security
from ...contracts.patient import PatientContext
from ...store import identity, repo
from ...store import scanner as scanner_store
from ..auth import (
    COOKIE_NAME,
    Principal,
    current_principal,
    hash_password,
    issue_token,
    load_principal,
    password_problem,
    scanner_member,
    verify_password,
)
from .. import schemas
from ...store.limits import LoginLimiter
from ..common import Email, app_state, audit, check_code, client_ip, code_error, issue_code, set_session_cookie

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Failed sign-ins are counted per account identifier, and per caller address when TRUSTED_PROXY_HOPS says the
# real address is known (otherwise every request would share the proxy's address and one person's failures
# would lock everyone out). Counts are in the database, so they hold across workers.


class LoginRequest(BaseModel):
    identifier: str = Field(default="", max_length=254)
    username: str = Field(default="", max_length=254)  # accepted for older clients
    email: str = Field(default="", max_length=254)
    password: str = Field(max_length=200)
    organisation_id: str | None = None

    @model_validator(mode="after")
    def _one_identifier(self) -> "LoginRequest":
        self.identifier = (self.identifier or self.email or self.username).strip()
        if not self.identifier:
            raise ValueError("Enter your email address.")
        return self


async def _authenticate(request: Request, body: LoginRequest) -> dict:
    state = app_state(request)
    limiter = LoginLimiter(state.db, state.settings.session_secret)
    id_key = f"id:{body.identifier.lower()}"
    ip_key = f"ip:{client_ip(request)}" if state.settings.trusted_proxy_hops > 0 else None
    if await limiter.blocked(id_key, state.settings.login_failures_per_identifier) or (
            ip_key and await limiter.blocked(ip_key, state.settings.login_failures_per_address)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Wait 15 minutes and try again.")
    account = await identity.find_account_for_login(state.db, body.identifier)
    if account is None or not verify_password(body.password, account["password_hash"]):
        await limiter.fail(*(k for k in (id_key, ip_key) if k))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    await limiter.clear(id_key)
    if account["status"] == "suspended":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is suspended. Contact PharmaLens support.")
    if account["status"] == "pending_email":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Verify your email address first. Check your inbox for the code.",
                            headers={"X-Error-Code": "email_unverified"})
    if account["status"] == "invited":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Finish setting up your account from the invitation email.")
    return account


async def _choose_organisation(request: Request, account: dict, wanted: str | None) -> str | None:
    if account["kind"] != "professional":
        return None
    memberships = await identity.memberships_of(app_state(request).db, account["account_id"])
    if wanted:
        if not any(m["organisation_id"] == wanted for m in memberships):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of that organisation.")
        return wanted
    verified = [m for m in memberships if m["organisation_status"] == "verified"]
    return (verified or memberships or [{"organisation_id": None}])[0]["organisation_id"]


async def _session_reply(request: Request, response: Response, account: dict, organisation_id: str | None) -> dict:
    db = app_state(request).db
    set_session_cookie(request, response, account["account_id"], organisation_id)
    await identity.touch_login(db, account["account_id"])
    principal = await load_principal(request, account["account_id"], organisation_id)
    await audit(request, principal, "auth.login", note=f"ip {client_ip(request)}")
    return principal.public()


@router.get("/config")
async def sign_in_config(request: Request) -> dict[str, bool]:
    """What the sign-in page needs before anyone is signed in."""
    return {"demo_accounts": app_state(request).settings.seed_demo}


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    state = app_state(request)
    account = await _authenticate(request, body)
    if account["kind"] == "admin" and state.settings.admin_mfa:
        challenge_id, code = await issue_code(request, "admin_login", account["account_id"])
        state.notifier.email(account["email"], "Your PharmaLens administrator sign-in code",
                             f"Your sign-in code is {code}. It expires in {state.settings.otp_minutes} minutes.\n"
                             "If you did not try to sign in, change your password and tell the security team.")
        return {"mfa_required": True, "challenge_id": challenge_id}
    organisation_id = await _choose_organisation(request, account, body.organisation_id)
    return await _session_reply(request, response, account, organisation_id)


class MfaRequest(BaseModel):
    challenge_id: str = Field(max_length=64)
    code: str = Field(max_length=12)


@router.post("/mfa")
async def mfa(body: MfaRequest, request: Request, response: Response) -> dict[str, Any]:
    db = app_state(request).db
    challenge = await identity.get_challenge(db, body.challenge_id)
    if challenge is None or challenge["purpose"] != "admin_login":
        raise code_error("unknown")
    outcome = await check_code(request, challenge, body.code)
    if outcome != "ok":
        raise code_error(outcome)
    account = await identity.get_account(db, challenge["subject_id"])
    if account is None or account["status"] != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account cannot sign in.")
    return await _session_reply(request, response, account, None)


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=schemas.Account)
async def me(request: Request, principal: Principal = Depends(current_principal)) -> dict[str, Any]:
    out = principal.public()
    if principal.kind == "professional":
        out["organisations"] = await identity.memberships_of(app_state(request).db, principal.account_id)
    return out


class SwitchOrganisation(BaseModel):
    organisation_id: str


@router.post("/organisation")
async def switch_organisation(body: SwitchOrganisation, request: Request, response: Response,
                              principal: Principal = Depends(current_principal)) -> dict[str, Any]:
    account = await identity.get_account(app_state(request).db, principal.account_id)
    assert account is not None
    organisation_id = await _choose_organisation(request, account, body.organisation_id)
    set_session_cookie(request, response, principal.account_id, organisation_id)
    return (await load_principal(request, principal.account_id, organisation_id)).public()


# --- mobile tokens --------------------------------------------------------------------

async def _token_pair(request: Request, account_id: str, organisation_id: str | None,
                      family_id: str | None = None, *, scanner_device: str | None = None) -> dict[str, Any]:
    """An access token and a single-use refresh token. A scanner phone's pair stays a scanner pair on refresh."""
    settings = app_state(request).settings
    typ = "scanner" if scanner_device else "access"
    access_token = issue_token(account_id, organisation_id, settings.session_secret, typ=typ,
                               lifetime=timedelta(minutes=settings.access_token_minutes), device_id=scanner_device)
    refresh = security.new_token()
    await identity.store_refresh_token(app_state(request).db, security.token_hash(refresh),
                                       family_id or security.new_id("fam"), account_id, organisation_id,
                                       settings.refresh_token_days, token_type=typ, device_id=scanner_device)
    return {"access_token": access_token, "token_type": "bearer", "expires_in": settings.access_token_minutes * 60,
            "refresh_token": refresh}


@router.post("/token", response_model=schemas.TokenPair)
async def token(body: LoginRequest, request: Request) -> dict[str, Any]:
    """Sign-in for the mobile apps: a short-lived access token and a rotating refresh token."""
    account = await _authenticate(request, body)
    if account["kind"] == "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrators sign in on the web.")
    organisation_id = await _choose_organisation(request, account, body.organisation_id)
    await identity.touch_login(app_state(request).db, account["account_id"])
    principal = await load_principal(request, account["account_id"], organisation_id)
    await audit(request, principal, "auth.token_issued", note=f"ip {client_ip(request)}")
    return {**await _token_pair(request, account["account_id"], organisation_id), "account": principal.public()}


class RefreshRequest(BaseModel):
    refresh_token: str = Field(max_length=200)


@router.post("/refresh", response_model=schemas.TokenPair)
async def refresh(body: RefreshRequest, request: Request) -> dict[str, Any]:
    db = app_state(request).db
    outcome, row = await identity.use_refresh_token(db, security.token_hash(body.refresh_token))
    if outcome != "ok" or row is None:
        if outcome == "reused" and row is not None:
            await audit(request, {"id": row["account_id"], "role": "unknown"}, "auth.refresh_reuse_detected",
                        note="A refresh token was used twice; every session in its family was signed out.")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again.")
    account = await identity.get_account(db, row["account_id"])
    if account is None or account["status"] != "active":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again.")
    if row["token_type"] == "scanner":
        # Still paired, and the member can still scan for this pharmacy.
        await scanner_member(request, row["account_id"], row["organisation_id"], row["device_id"])
        return await _token_pair(request, row["account_id"], row["organisation_id"], row["family_id"],
                                 scanner_device=row["device_id"])
    return await _token_pair(request, row["account_id"], row["organisation_id"], row["family_id"])


class PairRequest(BaseModel):
    code: str = Field(min_length=16, max_length=64)
    platform: Literal["ios", "android"]
    label: str | None = Field(default=None, max_length=80)


@router.post("/pair", response_model=schemas.ScannerPairing)
async def pair_scanner(body: PairRequest, request: Request) -> dict[str, Any]:
    """A scanner phone exchanges the one-time code shown on the web for scanner-only tokens."""
    state = app_state(request)
    code = body.code.strip().removeprefix("pharmalens-pair:")
    device_id = security.new_id("dev")
    claimed = await scanner_store.claim_pairing(state.db, security.token_hash(code), device_id=device_id,
                                                platform=body.platform, label=body.label)
    if claimed is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "This pairing code is not valid. It may have expired or been used; make a new one on the web.")
    scanner = await scanner_member(request, claimed["account_id"], claimed["organisation_id"], device_id)
    await audit(request, scanner.actor, "device.paired", organisation_id=claimed["organisation_id"],
                entity=f"device:{device_id}", after={"platform": body.platform, "label": body.label})
    return {**await _token_pair(request, claimed["account_id"], claimed["organisation_id"], scanner_device=device_id),
            "device_id": device_id, "member_name": scanner.member.display_name,
            "organisation_name": scanner.member.organisation_name}


@router.post("/revoke", response_model=schemas.Ok)
async def revoke(body: RefreshRequest, request: Request) -> dict[str, bool]:
    """Mobile sign-out: ends this device's refresh-token family."""
    outcome, row = await identity.use_refresh_token(app_state(request).db, security.token_hash(body.refresh_token))
    if row is not None:
        await identity.revoke_refresh_family(app_state(request).db, row["family_id"])
    return {"ok": True}


# --- patient registration and email verification ------------------------------------------

class PatientRegistration(BaseModel):
    email: Email
    password: str = Field(max_length=200)
    display_name: str = Field(min_length=2, max_length=120)
    nic: str = Field(max_length=20)
    date_of_birth: date
    sex: Literal["M", "F", "X"] | None = None
    phone: str | None = Field(default=None, max_length=20)


REGISTRATION_REPLY = {"status": "check_email",
                      "message": "Check your email for a code to finish creating your account."}


@router.post("/register", status_code=status.HTTP_202_ACCEPTED, response_model=schemas.StatusReply)
async def register_patient(body: PatientRegistration, request: Request) -> dict[str, str]:
    """Create a patient account. The reply is the same whether or not the NIC or email is already
    registered, so this cannot be used to find out who uses PharmaLens; the email explains."""
    state = app_state(request)
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(422, problem)
    try:
        nic = security.normalise_nic(body.nic)
    except security.InvalidNic as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.date_of_birth > date.today() or body.date_of_birth.year < 1900:
        raise HTTPException(422, "Enter a valid date of birth.")
    nic_hash = security.keyed_hash(state.settings.nic_hash_key, "nic:" + nic)

    existing_email = await identity.find_account_by_email(state.db, body.email)
    existing_nic = await repo.find_patient_by_nic_hash(state.db, nic_hash)
    if existing_email is not None or existing_nic is not None:
        # An NIC that already has a record is never attached by self-registration: anyone could type it.
        # Linking an existing record to a person needs an identity check (support process, later phase).
        state.notifier.email(
            body.email, "About your PharmaLens registration",
            "Someone tried to create a PharmaLens account with this email address or with an NIC number that "
            "is already registered. No new account was created. If this was you, sign in instead, or contact "
            "PharmaLens support to have your existing record linked after an identity check. If it was not "
            "you, you can ignore this message.")
        return REGISTRATION_REPLY

    account_id = security.new_id("acc")
    await identity.create_account(state.db, account_id=account_id, email=body.email, display_name=body.display_name,
                                  kind="patient", status="pending_email", password_hash=hash_password(body.password),
                                  phone=body.phone)
    cipher = security.FieldCipher(state.settings.data_encryption_key)
    patient_id = security.new_id("pt")
    await repo.insert_patient_if_absent(
        state.db, PatientContext(patient_id=patient_id, name=body.display_name, sex=body.sex), is_fixture=False,
        nic_hash=nic_hash, nic_encrypted=cipher.encrypt(nic), account_id=account_id)
    # A new record has no entries, so allergies and medicines start as "not known", which is not "none".
    await repo.update_patient_details(state.db, patient_id, date_of_birth=body.date_of_birth)
    await _send_verification(request, account_id, body.email)
    await audit(request, {"id": account_id, "role": "patient"}, "account.registered", patient_id=patient_id)
    return REGISTRATION_REPLY


async def _send_verification(request: Request, account_id: str, email: str) -> None:
    state = app_state(request)
    _, code = await issue_code(request, "email_verify", account_id, minutes=30)
    state.notifier.email(email, "Your PharmaLens verification code",
                         f"Your code is {code}. It expires in 30 minutes.")


class VerifyEmail(BaseModel):
    email: Email
    code: str = Field(max_length=12)


@router.post("/verify-email", response_model=schemas.StatusReply)
async def verify_email(body: VerifyEmail, request: Request) -> dict[str, str]:
    db = app_state(request).db
    account = await identity.find_account_by_email(db, body.email)
    challenge = await identity.latest_challenge(db, "email_verify", account["account_id"]) if account else None
    outcome = await check_code(request, challenge, body.code)
    if outcome != "ok" or account is None:
        raise code_error(outcome if account else "unknown")
    await identity.mark_email_verified(db, account["account_id"])
    await audit(request, {"id": account["account_id"], "role": account["kind"]}, "account.email_verified")
    return {"status": "verified"}


class EmailOnly(BaseModel):
    email: Email


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED, response_model=schemas.StatusReply)
async def resend_verification(body: EmailOnly, request: Request) -> dict[str, str]:
    account = await identity.find_account_by_email(app_state(request).db, body.email)
    if account is not None and account["status"] == "pending_email":
        await _send_verification(request, account["account_id"], account["email"])
    return {"status": "check_email", "message": "If that address is waiting for verification, a new code is on its way."}


class AcceptInvite(BaseModel):
    email: Email
    code: str = Field(max_length=12)
    password: str = Field(max_length=200)


@router.post("/accept-invite")
async def accept_invite(body: AcceptInvite, request: Request) -> dict[str, str]:
    db = app_state(request).db
    problem = password_problem(body.password)
    if problem:
        raise HTTPException(422, problem)
    account = await identity.find_account_by_email(db, body.email)
    challenge = await identity.latest_challenge(db, "invite", account["account_id"]) if account else None
    outcome = await check_code(request, challenge, body.code)
    if outcome != "ok" or account is None or account["status"] != "invited":
        raise code_error(outcome if outcome != "ok" else "used")
    await identity.set_password(db, account["account_id"], hash_password(body.password), activate=True)
    await audit(request, {"id": account["account_id"], "role": account["kind"]}, "account.invite_accepted")
    return {"status": "active"}
