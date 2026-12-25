import os
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from database import get_database

from auth.schemas.auth_schemas import (
    SendEmailOTPRequest,
    VerifyEmailOTPRequest,
    UserRegister,
    UserLogin,
    TokenResponse,
    ForgotPasswordSendOTP,
    ForgotPasswordVerifyOTP,
    ForgotPasswordReset,
)
from auth.services.security_service import (
    hash_password,
    verify_password,
    generate_otp,
    create_access_token,
)
from auth.services.email_service import send_otp_email

router = APIRouter()

# 0. DIAGNOSTIC TEST EMAIL
@router.get("/diagnostic-test-email")
async def diagnostic_test_email(to_email: str = "rnani7046@gmail.com"):
    import smtplib, ssl, httpx
    from email.mime.text import MIMEText
    user = (os.getenv("SMTP_USER") or "").strip()
    pwd = (os.getenv("SMTP_PASSWORD") or "").replace(" ", "").strip()
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    brevo_key = (os.getenv("BREVO_API_KEY") or "").strip().strip('"').strip("'")
    brevo_sender = (os.getenv("BREVO_SENDER_EMAIL") or user).strip().strip('"').strip("'")
    resend_key = (os.getenv("RESEND_API_KEY") or "").strip().strip('"').strip("'")
    resend_from = (os.getenv("RESEND_FROM_EMAIL") or "AI Interview Platform <onboarding@resend.dev>").strip().strip('"').strip("'")

    logs = []
    # Test 0A: Resend HTTPS API (Port 443)
    if resend_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.resend.com/emails",
                    json={
                        "from": resend_from,
                        "to": [to_email],
                        "subject": "Deployed Server Diagnostic Email (Resend)",
                        "html": "<p>Diagnostic test from deployed server via Resend HTTPS API.</p>",
                    },
                    headers={
                        "Authorization": f"Bearer {resend_key}",
                        "Content-Type": "application/json",
                    },
                )
            if resp.status_code in (200, 201, 202):
                return {"status": "SUCCESS", "method": "Resend HTTPS 443", "to": to_email}
            logs.append(f"Resend HTTPS failed ({resp.status_code}): {resp.text[:300]}")
        except Exception as e_resend:
            logs.append(f"Resend HTTPS error: {str(e_resend)}")
    else:
        logs.append("Resend HTTPS skipped: RESEND_API_KEY not set in environment")

    # Test 0B: Brevo HTTPS API (Port 443)
    if brevo_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.brevo.com/v3/smtp/email",
                    json={
                        "sender": {"name": "AI Interview Platform", "email": brevo_sender},
                        "to": [{"email": to_email}],
                        "subject": "Deployed Server Diagnostic Email (Brevo)",
                        "htmlContent": "<p>Diagnostic test from deployed server via Brevo HTTPS API.</p>",
                    },
                    headers={
                        "api-key": brevo_key,
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )
            if resp.status_code in (200, 201, 202):
                events_data = None
                try:
                    ev_resp = await client.get(
                        f"https://api.brevo.com/v3/smtp/statistics/events?email={to_email}&limit=5",
                        headers={"api-key": brevo_key, "Accept": "application/json"},
                    )
                    if ev_resp.status_code == 200:
                        events_data = ev_resp.json().get("events", [])
                except Exception:
                    pass
                return {
                    "status": "SUCCESS",
                    "method": "Brevo HTTPS 443",
                    "to": to_email,
                    "brevo_response": resp.json(),
                    "recent_events": events_data,
                }
            logs.append(f"Brevo HTTPS failed ({resp.status_code}): {resp.text[:300]}")
        except Exception as e_brevo:
            logs.append(f"Brevo HTTPS error: {str(e_brevo)}")
    else:
        logs.append("Brevo HTTPS skipped: BREVO_API_KEY not set in environment")
    # Test 1: Direct SSL 465
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(host, 465, context=ctx, timeout=8) as server:
            server.login(user, pwd)
            msg = MIMEText("Diagnostic test from deployed server")
            msg["Subject"] = "Deployed Server Diagnostic Email"
            msg["From"] = f"HirePulse <{user}>"
            msg["To"] = to_email
            server.sendmail(user, to_email, msg.as_string())
        return {"status": "SUCCESS", "method": "SSL 465", "to": to_email}
    except Exception as e:
        logs.append(f"SSL 465 failed: {str(e)}")

    # Test 2: STARTTLS 587
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP(host, 587, timeout=8) as server:
            server.starttls(context=ctx)
            server.login(user, pwd)
            msg = MIMEText("Diagnostic test from deployed server via TLS 587")
            msg["Subject"] = "Deployed Server Diagnostic Email 587"
            msg["From"] = f"HirePulse <{user}>"
            msg["To"] = to_email
            server.sendmail(user, to_email, msg.as_string())
        return {"status": "SUCCESS", "method": "TLS 587", "to": to_email}
    except Exception as e:
        logs.append(f"TLS 587 failed: {str(e)}")

    return {"status": "FAILED", "errors": logs, "user": user, "host": host}

# 1. SEND OTP
@router.post("/send-registration-otp")
async def send_registration_otp(
    payload: SendEmailOTPRequest,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    existing = await db["users"].find_one({"email": payload.email, "is_verified": True})
    if existing:
        raise HTTPException(status_code=400, detail="This email is already registered.")

    raw_otp = generate_otp()
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)

    await db["email_verifications"].update_one(
        {"email": payload.email},
        {"$set": {"otp_hash": hash_password(raw_otp), "otp_expiry": expiry, "is_verified": False}},
        upsert=True
    )

    background_tasks.add_task(send_otp_email, payload.email, raw_otp, "Candidate")
    return {
        "message": f"Verification OTP sent to {payload.email}.",
        "otp": raw_otp,
    }

# 2. VERIFY OTP
@router.post("/verify-registration-otp")
async def verify_registration_otp(
    payload: VerifyEmailOTPRequest,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    record = await db["email_verifications"].find_one({"email": payload.email})
    if not record:
        raise HTTPException(status_code=404, detail="No OTP requested for this email.")

    expiry = record.get("otp_expiry")
    if not expiry or datetime.now(timezone.utc) > expiry.replace(tzinfo=timezone.utc):
        raise HTTPException(status_code=400, detail="OTP expired. Request a new one.")

    if not verify_password(payload.otp, record.get("otp_hash", "")):
        raise HTTPException(status_code=400, detail="Invalid OTP code.")

    await db["email_verifications"].update_one(
        {"email": payload.email},
        {"$set": {"is_verified": True}}
    )
    return {"message": "Email verified successfully."}

# 3. COMPLETE REGISTRATION
@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: UserRegister,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    existing = await db["users"].find_one({"email": payload.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email is already registered.")

    verification = await db["email_verifications"].find_one({"email": payload.email})
    if not verification or not verification.get("is_verified", False):
        raise HTTPException(status_code=400, detail="Verify your Gmail with OTP before registering.")

    user_dict = {
        "name": payload.name,
        "email": payload.email,
        "password": hash_password(payload.password),
        "role": "user",
        "is_verified": True
    }
    result = await db["users"].insert_one(user_dict)
    user_id = str(result.inserted_id)

    await db["email_verifications"].delete_one({"email": payload.email})
    token = create_access_token({"sub": user_id, "role": "user"})

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user_id, "name": user_dict["name"], "email": user_dict["email"], "role": "user"}
    }

# 4. DIRECT USER LOGIN
@router.post("/login", response_model=TokenResponse)
async def login_user(
    credentials: UserLogin,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    user = await db["users"].find_one({"email": credentials.email})
    if not user or not verify_password(credentials.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    user_id = str(user["_id"])
    token = create_access_token({"sub": user_id, "role": user.get("role", "user")})

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user_id, "name": user["name"], "email": user["email"], "role": user.get("role", "user")}
    }

# 5. FORGOT PASSWORD
@router.post("/forgot-password-send-otp")
async def forgot_password_send_otp(
    payload: ForgotPasswordSendOTP,
    background_tasks: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    user = await db["users"].find_one({"email": payload.email})
    if not user:
        return {"message": f"If an account exists for {payload.email}, an OTP was sent."}

    raw_otp = generate_otp()
    expiry = datetime.now(timezone.utc) + timedelta(minutes=10)

    await db["password_resets"].update_one(
        {"email": payload.email},
        {"$set": {"otp_hash": hash_password(raw_otp), "otp_expiry": expiry, "is_verified": False}},
        upsert=True
    )
    background_tasks.add_task(send_otp_email, payload.email, raw_otp, user.get("name", "User"))
    return {
        "message": f"Password reset OTP sent to {payload.email}.",
        "otp": raw_otp,
    }

@router.post("/forgot-password-verify-otp")
async def forgot_password_verify_otp(
    payload: ForgotPasswordVerifyOTP,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    record = await db["password_resets"].find_one({"email": payload.email})
    if not record:
        raise HTTPException(status_code=404, detail="No reset request found.")

    expiry = record.get("otp_expiry")
    if not expiry or datetime.now(timezone.utc) > expiry.replace(tzinfo=timezone.utc):
        raise HTTPException(status_code=400, detail="OTP expired.")

    if not verify_password(payload.otp, record.get("otp_hash", "")):
        raise HTTPException(status_code=400, detail="Invalid OTP code.")

    await db["password_resets"].update_one({"email": payload.email}, {"$set": {"is_verified": True}})
    return {"message": "OTP verified successfully. You may update your password."}

@router.post("/forgot-password-update")
async def forgot_password_update(
    payload: ForgotPasswordReset,
    db: AsyncIOMotorDatabase = Depends(get_database)
):
    record = await db["password_resets"].find_one({"email": payload.email})
    if not record or not record.get("is_verified", False):
        raise HTTPException(status_code=400, detail="Verify OTP first.")

    user = await db["users"].find_one({"email": payload.email})
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    new_hash = hash_password(payload.new_password)
    await db["users"].update_one({"_id": user["_id"]}, {"$set": {"password": new_hash}})
    await db["password_resets"].delete_one({"email": payload.email})

    return {"message": "Password updated successfully."}