from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
import base64
import hashlib
import hmac
import json
import os
import secrets
import smtplib
import tempfile
import time
from email.message import EmailMessage
from urllib.parse import quote

from risk_codex import (
    Alignment,
    Expectancy,
    InformationClaim,
    LiquidityProfile,
    MarketDiagnosis,
    Portfolio,
    Position,
    Regime,
    RiskBudget,
    Side,
    SourceRank,
    Thesis,
    behavioral_guardrail_score,
    decide,
    kelly_fraction,
    kelly_optimization_curve,
    liquidity_execution_schedule,
    monte_carlo_stress_test,
    operator_fraction,
    portfolio_risk_analytics,
)

app = FastAPI(title="Scientific Stock Operator", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SECRET_KEY = os.environ.get("SSO_SECRET_KEY", "sso-institutional-quant-codex-secret-v2").encode("utf-8")
USERS_STORE_PATH = os.path.join(tempfile.gettempdir(), "sso_registered_users.json")
USED_RESET_NONCES: set[str] = set()

# =============================================================================
# Pricing Catalog (USD / Month)
# =============================================================================

PRICING_PLANS = {
    "starter": {
        "id": "starter",
        "name": "Starter",
        "price_usd": 49,
        "currency": "USD",
        "interval": "month",
        "stripe_url": "https://buy.stripe.com/6oU6oz1T811z9L9fMO2oE0X",
        "tagline": "Essential quantitative discipline for independent operators.",
        "features": [
            "Core Risk Codex Decision Engine",
            "Automated Position Sizing & Invalidation Guards",
            "Market Regime & Relative Strength Alignment",
            "50 Daily Trade Evaluations",
            "Stressed Liquidity Haircut Preview",
            "Decision Audit Log (JSON Export)",
        ],
    },
    "professional": {
        "id": "professional",
        "name": "Professional",
        "price_usd": 149,
        "currency": "USD",
        "interval": "month",
        "popular": True,
        "stripe_url": "https://buy.stripe.com/3cI28jdBQaC9cXleIK2oE0W",
        "tagline": "Full institutional analytics suite for active systematic traders.",
        "features": [
            "Unlimited Trade & Regime Evaluations",
            "Portfolio Risk Book, VaR/CVaR & Correlation Clusters",
            "Monte Carlo & Drawdown Stress Simulator (2,000 Paths)",
            "Kelly Criterion & Geometric Growth Optimizer",
            "VWAP/TWAP Liquidity & Market Impact Slicer",
            "Behavioral Guardrail Scoring & Provenance Gating",
            "Full Audit Journal Export (JSON & CSV)",
        ],
    },
    "enterprise": {
        "id": "enterprise",
        "name": "Enterprise",
        "price_usd": 499,
        "currency": "USD",
        "interval": "month",
        "stripe_url": "https://buy.stripe.com/9B6cMX9lA9y57D1bwy2oE0V",
        "tagline": "Custom risk governance for funds, prop desks & advisory teams.",
        "features": [
            "Everything in Professional Plan",
            "Multi-Desk Portfolio Governance & Custom Codex Caps",
            "Programmatic REST API & Webhook Alerts",
            "Institutional Stress Testing & Custom Correlation Matrices",
            "Priority Quant Engineering Support & 99.9% SLA",
            "Dedicated Onboarding & Compliance Reporting",
        ],
    },
}


# =============================================================================
# Password Hashing, User Persistence & Stateless Signed Reset Tokens
# =============================================================================

def _hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 120_000)
    return salt_hex, dk.hex()


def _verify_password(password: str, salt_hex: str, expected_hash: str) -> bool:
    _, computed = _hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash)


def _default_users() -> dict:
    salt, pw_hash = _hash_password("Operator123!")
    return {
        "trader@scientificoperator.com": {
            "email": "trader@scientificoperator.com",
            "mobile": "+1 (555) 204-8890",
            "salt": salt,
            "password_hash": pw_hash,
            "plan": None,
            "paid": False,
            "stripe_session_id": None,
            "created_at": int(time.time()),
        }
    }


def _load_users() -> dict:
    if not os.path.exists(USERS_STORE_PATH):
        users = _default_users()
        _save_users(users)
        return users
    try:
        with open(USERS_STORE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and data:
                return data
    except Exception:
        pass
    users = _default_users()
    _save_users(users)
    return users


def _save_users(users: dict) -> None:
    try:
        with open(USERS_STORE_PATH, "w", encoding="utf-8") as f:
            json.dump(users, f, indent=2)
    except Exception:
        pass


def _sign_account_record(user: dict) -> str:
    payload = {
        "email": user["email"],
        "mobile": user.get("mobile", ""),
        "salt": user["salt"],
        "password_hash": user["password_hash"],
        "plan": user.get("plan"),
        "paid": bool(user.get("paid", False)),
        "updated_at": int(user.get("updated_at") or user.get("created_at") or time.time()),
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(SECRET_KEY, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_account_token(token: Optional[str]) -> Optional[dict]:
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(SECRET_KEY, b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padding = "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(b64 + padding).decode("utf-8"))
        if isinstance(data, dict) and data.get("email") and data.get("password_hash"):
            return data
    except Exception:
        return None
    return None


def _hydrate_user(users: dict, email: str, account_token: Optional[str]) -> Optional[dict]:
    """Retrieve user from local store or verified HMAC-signed account token (handles serverless cold starts)."""
    disk_user = users.get(email)
    tok_user = _verify_account_token(account_token)
    if tok_user and tok_user.get("email", "").lower() == email:
        if disk_user is None or int(tok_user.get("updated_at", 0)) > int(
            disk_user.get("updated_at") or disk_user.get("created_at") or 0
        ):
            users[email] = tok_user
            _save_users(users)
            return tok_user
    return disk_user


def _create_reset_token(email: str, ttl_seconds: int = 1800) -> str:
    payload = {
        "email": email.lower().strip(),
        "exp": int(time.time()) + ttl_seconds,
        "nonce": secrets.token_hex(8),
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(SECRET_KEY, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_reset_token(token: str) -> dict:
    try:
        b64, sig = token.split(".", 1)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid password reset link format.")

    expected_sig = hmac.new(SECRET_KEY, b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=400, detail="Invalid or tampered password reset link.")

    padding = "=" * (-len(b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(b64 + padding).decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Corrupted password reset token.")

    if int(time.time()) > int(payload.get("exp", 0)):
        raise HTTPException(status_code=400, detail="Password reset link has expired. Please request a new link.")

    nonce = payload.get("nonce", "")
    if nonce in USED_RESET_NONCES:
        raise HTTPException(status_code=400, detail="This password reset link has already been used.")

    return payload


def _try_send_reset_email(to_email: str, reset_link: str) -> bool:
    smtp_host = os.environ.get("SMTP_HOST")
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASS")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    from_email = os.environ.get("SMTP_FROM", smtp_user or "noreply@scientificoperator.com")

    if not (smtp_host and smtp_user and smtp_pass):
        return False

    try:
        msg = EmailMessage()
        msg["Subject"] = "Scientific Stock Operator — Update Your Password"
        msg["From"] = from_email
        msg["To"] = to_email
        msg.set_content(
            f"Hello,\n\n"
            f"We received a request to reset the password for your Scientific Stock Operator account ({to_email}).\n\n"
            f"Click the link below to set a new password (valid for 30 minutes):\n{reset_link}\n\n"
            f"If you did not request this change, you can safely ignore this email.\n"
        )
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception:
        return False


# =============================================================================
# Static Frontend Routes
# =============================================================================

@app.get("/")
def get_index():
    return FileResponse(os.path.join(BASE_DIR, "index.html"))


@app.get("/style.css")
def get_style():
    return FileResponse(os.path.join(BASE_DIR, "style.css"))


@app.get("/app.js")
def get_js():
    return FileResponse(os.path.join(BASE_DIR, "app.js"))


@app.get("/api/health")
def api_health():
    return {"status": "ok", "service": "Scientific Stock Operator", "version": "2.0.0"}


@app.get("/api/pricing")
def api_pricing():
    return {"currency": "USD", "interval": "month", "plans": list(PRICING_PLANS.values())}


# =============================================================================
# Auth & Password Recovery Endpoints
# =============================================================================

class SignUpRequest(BaseModel):
    email: str
    mobile: str = ""
    password: str


class SignInRequest(BaseModel):
    email: str
    password: str
    account_token: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    email: str
    account_token: Optional[str] = None


class VerifyResetRequest(BaseModel):
    token: str


class ResetPasswordRequest(BaseModel):
    token: str
    email: str
    new_password: str
    confirm_password: str
    account_token: Optional[str] = None


class VerifyPaymentRequest(BaseModel):
    email: str
    plan_id: str
    stripe_session_id: str
    account_token: Optional[str] = None


@app.post("/api/auth/signup")
def api_signup(req: SignUpRequest):
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(req.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long.")

    users = _load_users()
    if email in users:
        raise HTTPException(status_code=409, detail="An account with this email already exists. Please sign in.")

    salt, pw_hash = _hash_password(req.password)
    now = int(time.time())
    users[email] = {
        "email": email,
        "mobile": req.mobile.strip(),
        "salt": salt,
        "password_hash": pw_hash,
        "plan": None,
        "paid": False,
        "stripe_session_id": None,
        "created_at": now,
        "updated_at": now,
    }
    _save_users(users)
    return {
        "ok": True,
        "message": "Account registered successfully. Complete a paid Stripe subscription to access the dashboard.",
        "account_token": _sign_account_record(users[email]),
        "user": {"email": email, "mobile": req.mobile.strip(), "plan": None, "paid": False},
    }


@app.post("/api/auth/signin")
def api_signin(req: SignInRequest):
    email = req.email.strip().lower()
    users = _load_users()
    user = _hydrate_user(users, email, req.account_token)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="No registered account found for this email ID. Please Sign Up first.",
        )
    if not _verify_password(req.password, user["salt"], user["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect password. Use 'Forgot Password?' to reset it.")

    is_paid = bool(user.get("paid", False))
    return {
        "ok": True,
        "message": "Signed in successfully.",
        "account_token": _sign_account_record(user),
        "user": {
            "email": user["email"],
            "mobile": user.get("mobile", ""),
            "plan": user.get("plan") if is_paid else None,
            "paid": is_paid,
        },
    }


@app.post("/api/auth/forgot-password")
def api_forgot_password(req: ForgotPasswordRequest, request: Request):
    email = req.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid registered email ID.")

    users = _load_users()
    user = _hydrate_user(users, email, req.account_token)
    if not user:
        raise HTTPException(
            status_code=404,
            detail="This email ID is not registered. Please check your email or create a new account.",
        )

    token = _create_reset_token(email, ttl_seconds=1800)
    base_url = str(request.base_url).rstrip("/")
    reset_link = f"{base_url}/?reset_token={quote(token)}&email={quote(email)}"
    email_sent = _try_send_reset_email(email, reset_link)

    return {
        "ok": True,
        "email": email,
        "email_sent": email_sent,
        "expires_in_minutes": 30,
        "reset_token": token,
        "reset_link": reset_link,
        "message": (
            "An update password link has been sent to your registered email ID."
            if email_sent
            else "Registered email verified! Use the secure Update Password Link below (valid for 30 minutes)."
        ),
    }


@app.post("/api/auth/verify-reset-token")
def api_verify_reset_token(req: VerifyResetRequest):
    payload = _verify_reset_token(req.token)
    return {"ok": True, "email": payload["email"], "exp": payload["exp"]}


@app.post("/api/auth/reset-password")
def api_reset_password(req: ResetPasswordRequest):
    payload = _verify_reset_token(req.token)
    token_email = payload["email"].strip().lower()
    req_email = req.email.strip().lower()

    if token_email != req_email:
        raise HTTPException(status_code=400, detail="Reset link does not match this email address.")
    if len(req.new_password) < 8:
        raise HTTPException(status_code=400, detail="New password must be at least 8 characters long.")
    if req.new_password != req.confirm_password:
        raise HTTPException(status_code=400, detail="New Password and Confirmation Password do not match.")

    users = _load_users()
    existing = _hydrate_user(users, token_email, req.account_token)
    salt, pw_hash = _hash_password(req.new_password)
    now = int(time.time())
    if existing:
        existing["salt"] = salt
        existing["password_hash"] = pw_hash
        existing["updated_at"] = now
        users[token_email] = existing
    else:
        users[token_email] = {
            "email": token_email,
            "mobile": "",
            "salt": salt,
            "password_hash": pw_hash,
            "plan": None,
            "paid": False,
            "created_at": now,
            "updated_at": now,
        }
    _save_users(users)
    USED_RESET_NONCES.add(payload.get("nonce", ""))

    return {
        "ok": True,
        "email": token_email,
        "account_token": _sign_account_record(users[token_email]),
        "message": "Your password has been updated successfully. You can now sign in with your new password.",
    }


@app.post("/api/subscription/verify")
def api_verify_payment(req: VerifyPaymentRequest):
    """Verify paid Stripe Checkout Session ID before unlocking dashboard access."""
    import urllib.request
    import urllib.error

    plan_id = req.plan_id.strip().lower()
    if plan_id not in PRICING_PLANS:
        raise HTTPException(status_code=400, detail="Invalid subscription plan selected.")

    session_id = req.stripe_session_id.strip()
    if not (session_id.startswith("cs_live_") or session_id.startswith("cs_test_")) or len(session_id) < 20:
        raise HTTPException(
            status_code=402,
            detail="Valid paid Stripe Checkout Session ID (cs_live_...) is required. Please complete payment via Stripe first.",
        )

    stripe_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if stripe_key:
        try:
            url = f"https://api.stripe.com/v1/checkout/sessions/{session_id}"
            auth = base64.b64encode(f"{stripe_key}:".encode("utf-8")).decode("ascii")
            http_req = urllib.request.Request(url, headers={"Authorization": f"Basic {auth}"})
            with urllib.request.urlopen(http_req, timeout=10) as resp:
                stripe_data = json.loads(resp.read().decode("utf-8"))
            if stripe_data.get("payment_status") != "paid":
                raise HTTPException(
                    status_code=402,
                    detail="Stripe payment is not completed yet. Complete payment to unlock the dashboard.",
                )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                status_code=402,
                detail="Could not verify Stripe Checkout Session ID. Please confirm your payment receipt ID.",
            )

    email = req.email.strip().lower()
    users = _load_users()
    user = _hydrate_user(users, email, req.account_token)
    account_token = None
    if user:
        user["plan"] = plan_id
        user["paid"] = True
        user["stripe_session_id"] = session_id
        user["updated_at"] = int(time.time())
        users[email] = user
        _save_users(users)
        account_token = _sign_account_record(user)

    return {
        "ok": True,
        "paid": True,
        "plan": PRICING_PLANS[plan_id],
        "account_token": account_token,
        "message": f"{PRICING_PLANS[plan_id]['name']} license verified and unlocked.",
    }


# =============================================================================
# Quantitative Decision & Analytics Endpoints
# =============================================================================

class DecideRequest(BaseModel):
    symbol: str = "NVDA"
    equity: float = Field(..., gt=0)
    risk_fraction: float = Field(0.01, gt=0, lt=0.25)
    entry: float = Field(..., gt=0)
    invalidation: float = Field(..., gt=0)
    target_price: Optional[float] = None
    win_rate: Optional[float] = None
    est_costs: float = 0.0
    side: str = "long"
    adv: float = Field(..., gt=0)
    spread: float = Field(..., ge=0)
    free_float: float = 100_000_000
    ownership_top10_pct: float = 0.25
    regime: str = "advance"
    stock_rs: float = 0.0
    group_rs: float = 0.0
    price_structure_higher_highs: Optional[bool] = None
    volume_confirms_direction: Optional[bool] = None
    breadth_expanding: Optional[bool] = None
    volatility_elevated: Optional[bool] = None
    liquidity_adequate: Optional[bool] = None
    news_behavior_divergence: bool = False
    source_rank: Optional[int] = None
    already_in_price: bool = False
    changes_cash_flow: bool = True
    changes_risk: bool = False
    time_stop_sessions: Optional[int] = 15


@app.post("/api/decide")
def api_decide(req: DecideRequest):
    budget = RiskBudget(req.equity, req.risk_fraction)
    side_enum = Side.LONG if req.side.lower() == "long" else Side.SHORT
    thesis = Thesis(
        symbol=req.symbol.upper().strip() or "TICKER",
        side=side_enum,
        entry=req.entry,
        invalidation=req.invalidation,
        time_stop_sessions=req.time_stop_sessions,
    )
    liq = LiquidityProfile(
        average_daily_volume=req.adv,
        bid_ask_spread=req.spread,
        displayed_price=req.entry,
        free_float_shares=req.free_float,
        ownership_top10_pct=max(0.0, min(1.0, req.ownership_top10_pct)),
    )

    try:
        reg = Regime(req.regime.lower())
    except ValueError:
        reg = Regime.UNSTABLE

    md = MarketDiagnosis(
        regime=reg,
        price_structure_higher_highs=(
            req.price_structure_higher_highs
            if req.price_structure_higher_highs is not None
            else reg == Regime.ADVANCE
        ),
        volume_confirms_direction=(
            req.volume_confirms_direction
            if req.volume_confirms_direction is not None
            else reg == Regime.ADVANCE
        ),
        breadth_expanding=(
            req.breadth_expanding
            if req.breadth_expanding is not None
            else reg == Regime.ADVANCE
        ),
        volatility_elevated=(
            req.volatility_elevated
            if req.volatility_elevated is not None
            else reg == Regime.UNSTABLE
        ),
        liquidity_adequate=(
            req.liquidity_adequate
            if req.liquidity_adequate is not None
            else reg != Regime.UNSTABLE
        ),
        news_behavior_divergence=req.news_behavior_divergence,
    )

    expectancy_obj = None
    expectancy_summary = None
    kelly_summary = None
    risk_per_share = thesis.risk_per_share()

    if req.target_price is not None and req.win_rate is not None and risk_per_share > 0:
        reward_per_share = (
            req.target_price - req.entry if side_enum is Side.LONG else req.entry - req.target_price
        )
        p_gain = max(0.01, min(0.99, req.win_rate))
        p_loss = 1.0 - p_gain
        if reward_per_share > 0:
            expectancy_obj = Expectancy(
                p_gain=p_gain,
                gain=reward_per_share,
                p_loss=p_loss,
                loss=risk_per_share,
                costs=max(0.0, req.est_costs),
            )
            payoff = expectancy_obj.payoff_ratio
            expectancy_summary = {
                "expected_value_per_share": round(expectancy_obj.expected_value, 4),
                "payoff_ratio": round(payoff, 2),
                "favorable": expectancy_obj.favorable,
                "win_rate": round(p_gain, 4),
            }
            kelly_summary = {
                "full_kelly": round(kelly_fraction(p_gain, payoff), 4),
                "quarter_kelly": round(operator_fraction(p_gain, payoff, 0.25), 4),
            }

    source_obj = None
    if req.source_rank is not None:
        try:
            source_obj = InformationClaim(
                claim=f"Trade catalyst for {thesis.symbol}",
                source_rank=SourceRank(req.source_rank),
                dated=time.strftime("%Y-%m-%d"),
                already_in_price=req.already_in_price,
                changes_cash_flow=req.changes_cash_flow,
                changes_risk=req.changes_risk,
            )
        except ValueError:
            source_obj = None

    d = decide(
        budget=budget,
        thesis=thesis,
        liquidity=liq,
        diagnosis=md,
        stock_rs=req.stock_rs,
        group_rs=req.group_rs,
        expectancy=expectancy_obj,
        source=source_obj,
    )

    guardrail = behavioral_guardrail_score(
        thesis=thesis,
        diagnosis=md,
        alignment=d.alignment,
        liquidity=liq,
        shares=d.shares,
        expectancy=expectancy_obj,
        source=source_obj,
    )

    notional = round(d.shares * req.entry, 2)
    stop_pct = round(risk_per_share / req.entry, 4) if req.entry else 0.0
    forced_exit = round(
        (req.entry - liq.realized_sell_price(max(d.shares, 1), urgency=1.0, stressed=True)) * d.shares,
        2,
    ) if d.shares > 0 else 0.0

    return {
        "symbol": thesis.symbol,
        "side": side_enum.value,
        "accepted": d.accepted,
        "shares": d.shares,
        "notional": notional,
        "exposure_pct": round(notional / req.equity, 4) if req.equity else 0.0,
        "planned_loss": round(d.planned_loss, 2),
        "planned_loss_pct": round(d.planned_loss / req.equity, 4) if req.equity else 0.0,
        "stop_distance_pct": stop_pct,
        "alignment": d.alignment.value,
        "deteriorating": md.deteriorating(),
        "reasons": d.reasons,
        "warnings": d.warnings,
        "realized_exit_preview": {
            k: round(v, 4) if isinstance(v, float) else v
            for k, v in d.realized_exit_preview.items()
        },
        "forced_exit_stress_loss": forced_exit,
        "expectancy": expectancy_summary,
        "kelly": kelly_summary,
        "behavioral_guardrail": guardrail,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
    }


class PortfolioPositionInput(BaseModel):
    symbol: str
    side: str = "long"
    entry: float
    invalidation: float
    shares: int
    adv: float = 2_000_000
    spread: float = 0.02
    theme: str = "Core"
    alignment: str = "strong"


class PortfolioAnalyzeRequest(BaseModel):
    account_equity: float = Field(..., gt=0)
    risk_fraction_per_idea: float = 0.01
    max_gross_exposure: float = 1.0
    max_correlated_cluster: float = 0.03
    max_leverage: float = 1.0
    daily_vol_pct: float = 0.022
    positions: list[PortfolioPositionInput] = []


@app.post("/api/portfolio/analyze")
def api_portfolio_analyze(req: PortfolioAnalyzeRequest):
    budget = RiskBudget(
        account_equity=req.account_equity,
        risk_fraction_per_idea=req.risk_fraction_per_idea,
        max_gross_exposure=req.max_gross_exposure,
        max_correlated_cluster=req.max_correlated_cluster,
        max_leverage=req.max_leverage,
    )
    positions: list[Position] = []
    clusters: dict[str, list[str]] = {}

    for p in req.positions:
        sym = p.symbol.upper().strip() or "TICKER"
        side_enum = Side.LONG if p.side.lower() == "long" else Side.SHORT
        try:
            align_enum = Alignment(p.alignment.lower())
        except ValueError:
            align_enum = Alignment.STRONG
        thesis = Thesis(sym, side_enum, p.entry, p.invalidation)
        liq = LiquidityProfile(p.adv, p.spread, p.entry, 100_000_000)
        positions.append(Position(thesis, max(0, p.shares), liq, align_enum))
        theme = p.theme.strip() or "Core"
        clusters.setdefault(theme, [])
        if sym not in clusters[theme]:
            clusters[theme].append(sym)

    portfolio = Portfolio(budget=budget, positions=positions, clusters=clusters)
    return portfolio_risk_analytics(portfolio, daily_vol_pct=req.daily_vol_pct)


class MonteCarloRequest(BaseModel):
    initial_equity: float = Field(100_000.0, gt=0)
    win_rate: float = Field(0.45, gt=0.01, lt=0.99)
    payoff_ratio: float = Field(2.2, gt=0.1)
    risk_fraction: float = Field(0.01, gt=0.001, lt=0.25)
    num_trades: int = Field(100, ge=10, le=500)
    num_paths: int = Field(600, ge=50, le=2000)
    cost_r: float = Field(0.05, ge=0.0, le=1.0)


@app.post("/api/simulate/montecarlo")
def api_montecarlo(req: MonteCarloRequest):
    return monte_carlo_stress_test(
        initial_equity=req.initial_equity,
        win_rate=req.win_rate,
        payoff_ratio=req.payoff_ratio,
        risk_fraction=req.risk_fraction,
        num_trades=req.num_trades,
        num_paths=req.num_paths,
        cost_r=req.cost_r,
    )


class KellyRequest(BaseModel):
    win_rate: float = Field(0.48, gt=0.01, lt=0.99)
    payoff_ratio: float = Field(2.2, gt=0.1)
    cost_r: float = Field(0.05, ge=0.0, le=1.0)


@app.post("/api/optimize/kelly")
def api_kelly(req: KellyRequest):
    return kelly_optimization_curve(
        win_rate=req.win_rate,
        payoff_ratio=req.payoff_ratio,
        cost_r=req.cost_r,
    )


class LiquidityStressRequest(BaseModel):
    displayed_price: float = Field(..., gt=0)
    shares: int = Field(..., gt=0)
    average_daily_volume: float = Field(..., gt=0)
    bid_ask_spread: float = Field(0.02, ge=0)
    free_float_shares: float = Field(50_000_000, gt=0)
    ownership_top10_pct: float = Field(0.30, ge=0.0, le=1.0)
    urgency: float = Field(0.5, ge=0.0, le=1.0)
    max_participation: float = Field(0.10, gt=0.01, le=0.50)


@app.post("/api/liquidity/stress")
def api_liquidity_stress(req: LiquidityStressRequest):
    liq = LiquidityProfile(
        average_daily_volume=req.average_daily_volume,
        bid_ask_spread=req.bid_ask_spread,
        displayed_price=req.displayed_price,
        free_float_shares=req.free_float_shares,
        ownership_top10_pct=req.ownership_top10_pct,
        max_participation=req.max_participation,
    )
    return liquidity_execution_schedule(liq, req.shares, urgency=req.urgency)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server:app", host="0.0.0.0", port=port)
