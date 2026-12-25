import os
import smtplib
import ssl
import threading
from pathlib import Path
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import quote
from dotenv import load_dotenv

_env_path = Path(__file__).resolve().parent.parent / ".env"
if _env_path.exists():
    load_dotenv(dotenv_path=_env_path)
else:
    load_dotenv()

SMTP_SERVER = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_ACCOUNT = (os.getenv("SMTP_USER") or "").strip()
SMTP_CREDENTIAL = (os.getenv("SMTP_PASSWORD") or "").replace(" ", "").strip()
SENDER_DISPLAY = os.getenv("EMAILS_FROM_NAME", "AI Interview Platform")


def _has_email_provider() -> bool:
    return bool(
        (os.getenv("BREVO_API_KEY") or "").strip()
        or (os.getenv("RESEND_API_KEY") or "").strip()
        or (os.getenv("GMAIL_RELAY_URL") or "").strip()
        or (SMTP_ACCOUNT and SMTP_CREDENTIAL)
    )
_raw_frontend = (os.getenv("FRONTEND_URL") or "").strip().rstrip("/")
CLIENT_ORIGIN = (
    _raw_frontend
    if _raw_frontend and "localhost" not in _raw_frontend and "127.0.0.1" not in _raw_frontend
    else "https://aiintervew.netlify.app"
)

_raw_backend = (os.getenv("RENDER_EXTERNAL_URL") or os.getenv("BACKEND_URL") or "").strip().rstrip("/")
BACKEND_ORIGIN = (
    _raw_backend
    if _raw_backend and "localhost" not in _raw_backend and "127.0.0.1" not in _raw_backend
    else "https://intervew-backend.onrender.com"
)


def notify_shortlisted_candidate(
    email: str,
    name: str,
    course: str,
    ats_score: int,
    test_token: str,
    unique_code: str = "",
    username: str = "",
    assignment_datetime: str = "",
    duration_minutes: int = 60,
    **kwargs,
):
    """
    Sends congratulations, scheduled routine date/time, candidate username,
    unique exam number, and exam security instructions.
    """
    if not _has_email_provider():
        print("[EMAIL NOTICE] No email provider credentials configured in environment. Email bypassed.")
        return

    c_username = username or email
    c_unique_code = unique_code or "EXAM-REQUIRED"
    c_routine = assignment_datetime or "Active & Open for 48 Hours"
    assignment_web_link = f"{CLIENT_ORIGIN}/assignment/{test_token}"
    client_test_url = assignment_web_link
    app_download_link = (
        f"{BACKEND_ORIGIN}/api/v1/assignment/download/app"
        f"?email={quote(str(c_username))}&token={quote(str(test_token))}&name={quote(str(name))}&course={quote(str(course))}&format=exe"
    )

    message = MIMEMultipart("alternative")
    message["Subject"] = f"Application Completed & Shortlisted ({ats_score}% Score): {course}"
    message["From"] = f"{SENDER_DISPLAY} <{SMTP_ACCOUNT}>"
    message["To"] = email

    body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0b0f19; padding: 32px 12px; color: #f3f4f6;">
      <div style="max-width: 600px; margin: auto; background: #111827; padding: 36px 28px; border-radius: 14px; border: 1px solid rgba(255, 255, 255, 0.12); box-shadow: 0 16px 40px rgba(0,0,0,0.65);">
        
        <!-- Header -->
        <div style="border-bottom: 1px solid rgba(255, 255, 255, 0.1); padding-bottom: 20px; margin-bottom: 24px;">
          <div style="display: inline-block; background: rgba(99, 102, 241, 0.15); color: #818cf8; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; padding: 4px 10px; border-radius: 4px; margin-bottom: 10px; border: 1px solid rgba(99, 102, 241, 0.3);">
            Application Completed • Shortlisted
          </div>
          <h2 style="color: #ffffff; margin: 0 0 8px 0; font-size: 24px; font-weight: 700;">Application Completed &amp; Shortlisted</h2>
          <p style="color: #9ca3af; font-size: 14px; margin: 0;">Target Course: <strong style="color: #60a5fa;">{course}</strong></p>
        </div>

        <!-- Greeting -->
        <p style="font-size: 15px; color: #f3f4f6; margin-top: 0;">Dear <strong>{name}</strong>,</p>
        <p style="color: #9ca3af; font-size: 14px; line-height: 1.6; margin-bottom: 20px;">
          Your application for <strong style="color: #ffffff;">{course}</strong> is completed with an ATS Match Score of <strong style="color: #34d399;">{ats_score}%</strong> (Benchmark: 70%+).
          Congratulations — you have been officially shortlisted for the practical AI coding simulation assessment.
        </p>

        <!-- Credentials & Routine Box -->
        <div style="background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(99, 102, 241, 0.35); border-radius: 10px; padding: 20px; margin: 24px 0;">
          <h3 style="color: #c7d2fe; margin: 0 0 14px 0; font-size: 15px; text-transform: uppercase; letter-spacing: 0.05em; display: flex; align-items: center;">
            Exam Schedule & Access Credentials
          </h3>
          <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
            <tr>
              <td style="color: #9ca3af; padding: 8px 0; width: 42%;"><strong>Date & Time Routine:</strong></td>
              <td style="color: #34d399; font-weight: 700; padding: 8px 0;">{c_routine}</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Username / Email:</strong></td>
              <td style="color: #ffffff; font-weight: 600; padding: 8px 0; font-family: monospace;">{c_username}</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Unique Exam Code:</strong></td>
              <td style="padding: 8px 0;">
                <span style="background: #1e1b4b; color: #a5b4fc; padding: 4px 10px; border-radius: 6px; font-weight: 800; font-family: monospace; font-size: 15px; border: 1px solid #4338ca; letter-spacing: 0.08em;">
                  {c_unique_code}
                </span>
              </td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Duration:</strong></td>
              <td style="color: #ffffff; font-weight: 600; padding: 8px 0;">{duration_minutes} Minutes</td>
            </tr>
          </table>
        </div>

        <!-- AI Assignment Notification Banner -->
        <div style="background: rgba(16, 185, 129, 0.08); border-left: 4px solid #10b981; border-radius: 0 8px 8px 0; padding: 14px 16px; margin: 22px 0;">
          <h4 style="color: #34d399; margin: 0 0 6px 0; font-size: 13px; text-transform: uppercase; letter-spacing: 0.05em;">
            ✨ Official AI Coding Simulation Client
          </h4>
          <p style="color: #cbd5e1; font-size: 13px; line-height: 1.5; margin: 0;">
            Your personalized technical assignment has been generated. Please download and install the dedicated <strong>AI Assignment Desktop Application (.exe)</strong> to complete your assessment.
          </p>
        </div>

        <!-- Download Dedicated Application (.exe) Box -->
        <div style="background: rgba(99, 102, 241, 0.08); border: 2px solid rgba(99, 102, 241, 0.45); border-radius: 12px; padding: 24px 20px; text-align: center; margin: 24px 0;">
          <div style="display: inline-block; background: #4f46e5; color: #ffffff; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; padding: 4px 10px; border-radius: 4px; margin-bottom: 12px;">
            Recommended Desktop Client
          </div>
          <h3 style="color: #ffffff; font-size: 18px; margin: 0 0 8px 0; font-weight: 700;">
            Download AI Assignment App (.exe)
          </h3>
          <p style="color: #94a3b8; font-size: 13px; line-height: 1.5; margin: 0 0 16px 0;">
            Install our dedicated desktop client for a secure, distraction-free environment with integrated proctoring and code execution.
          </p>

          <div style="margin-bottom: 14px; background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.45); border-radius: 10px; padding: 16px; text-align: left;">
            <div style="color: #34d399; font-weight: 800; font-size: 14px; margin-bottom: 8px;">
              📥 Click below to Download AIAssignmentSetup.exe (Windows App):
            </div>
            <div style="background: #0f172a; padding: 10px 12px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.12); font-family: monospace; font-size: 12px; color: #6ee7b7; word-break: break-all; line-height: 1.5;">
              {app_download_link}
            </div>
          </div>

          <!-- Installation Steps -->
          <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(255, 255, 255, 0.1); border-radius: 8px; padding: 14px; text-align: left; font-size: 12px; color: #cbd5e1; margin-top: 14px;">
            <strong style="color: #60a5fa; font-size: 13px;">Simple Installation & Launch Steps:</strong>
            <ol style="margin: 8px 0 0 18px; padding: 0; line-height: 1.7;">
              <li>Click the green download link above to download <strong>AIAssignmentSetup.exe</strong>.</li>
              <li><em>In Chrome:</em> If prompted <em>"This file isn't commonly downloaded"</em>, click <strong>"Download suspicious file"</strong>.</li>
              <li><em>In Windows:</em> If Windows SmartScreen shows <em>"Windows protected your PC"</em>, click <strong>More info</strong> ➔ <strong>Run anyway</strong>.</li>
              <li>Enter your Registered Username (<strong>{c_username}</strong>) and Unique Exam Code (<strong>{c_unique_code}</strong>).</li>
              <li>Click <strong>Launch Secure Assessment Window</strong> to begin your assessment!</li>
            </ol>
            <div style="margin-top: 12px; padding: 10px; background: rgba(56, 189, 248, 0.08); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 6px; text-align: left; font-size: 12px; color: #94a3b8; word-break: break-all;">
              <strong style="color: #38bdf8;">🌐 Prefer not to install? Start directly in your Web Browser:</strong><br>
              <span style="color: #7dd3fc; font-family: monospace;">{client_test_url}</span>
            </div>
          </div>
        </div>

        <p style="color: #6b7280; font-size: 12px; text-align: center; margin-top: 10px;">
          Passcode: <strong style="color: #93c5fd;">{c_unique_code}</strong> | Assessment Token: {test_token}
        </p>

        <!-- Footer -->
        <div style="border-top: 1px solid rgba(255, 255, 255, 0.08); padding-top: 18px; margin-top: 26px; color: #64748b; font-size: 12px; line-height: 1.5;">
          Please ensure your webcam and microphone are connected. For technical assistance, reach out to admissions support.
        </div>
      </div>
    </div>
    """
    message.attach(MIMEText(body, "html"))
    _dispatch_smtp(email, message, html_body=body, target_name=name)


def notify_rejected_candidate(email: str, name: str, course: str, ats_score: int):
    """Sends notification if ATS score is below 70%."""
    if not _has_email_provider():
        return

    message = MIMEMultipart("alternative")
    message["Subject"] = f"Application Completed ({ats_score}% Score): {course}"
    message["From"] = f"{SENDER_DISPLAY} <{SMTP_ACCOUNT}>"
    message["To"] = email

    body = f"""
    <div style="font-family: Arial, sans-serif; background-color: #f8fafc; padding: 24px;">
      <div style="max-width: 520px; margin: auto; background: #ffffff; padding: 28px; border-radius: 8px; border: 1px solid #e2e8f0;">
        <h2 style="color: #0f172a; margin-top: 0;">Application Completed</h2>
        <p>Dear <strong>{name}</strong>,</p>
        <p>Your application for <strong>{course}</strong> is completed.</p>
        
        <div style="background-color: #fef2f2; border-left: 4px solid #ef4444; padding: 12px; margin: 16px 0;">
          <strong style="color: #991b1b;">ATS Resume Match Score: {ats_score}% (Minimum required: 70%)</strong>
        </div>

        <p>At this stage, your technical profile does not meet the minimum 70% threshold for shortlisting. We recommend updating your core project skills and reapplying for upcoming cohorts.</p>
      </div>
    </div>
    """
    message.attach(MIMEText(body, "html"))
    _dispatch_smtp(email, message, html_body=body, target_name=name)


def notify_assignment_scheduled(
    email: str,
    name: str,
    course: str,
    assignment_datetime: str,
    assignment_policy: str,
    test_token: str,
    unique_code: str = "",
    username: str = "",
    duration_minutes: int = 60,
    **kwargs,
) -> bool:
    """
    Sends scheduled assignment date, time routine, candidate username,
    unique exam number, and policy rules.
    """
    if not _has_email_provider():
        print("[EMAIL NOTICE] No email provider credentials configured in environment. Email bypassed.")
        return False

    c_username = username or email
    c_unique_code = unique_code or "EXAM-REQUIRED"
    assignment_link = f"{CLIENT_ORIGIN}/assignment/{test_token}"
    client_test_url = assignment_link
    app_download_link = (
        f"{BACKEND_ORIGIN}/api/v1/assignment/download/app"
        f"?email={quote(str(c_username))}&token={quote(str(test_token))}&name={quote(str(name))}&course={quote(str(course))}&format=exe"
    )

    message = MIMEMultipart("alternative")
    message["Subject"] = f"Scheduled AI Coding Assignment & Access Code: {course}"
    message["From"] = f"{SENDER_DISPLAY} <{SMTP_ACCOUNT}>"
    message["To"] = email

    policy_lines = [p.strip() for p in (assignment_policy or "").split("\n") if p.strip()]
    if not policy_lines:
        policy_lines = [
            "Application Requirement: Complete this examination exclusively in the dedicated AI Assignment Desktop Application (.exe).",
            "Complete the technical assignment within the allotted duration.",
            "Webcam, microphone, and screen proctoring will be active throughout the interactive session.",
            "Unauthorized tab switching or background applications will disqualify your attempt.",
        ]
    policy_html = "".join([f"<li style='margin-bottom: 8px;'>{line}</li>" for line in policy_lines])

    body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0b0f19; padding: 32px 12px; color: #f3f4f6;">
      <div style="max-width: 600px; margin: auto; background: #111827; padding: 36px 28px; border-radius: 14px; border: 1px solid rgba(255, 255, 255, 0.12); box-shadow: 0 16px 40px rgba(0,0,0,0.65);">
        
        <!-- Header -->
        <div style="border-bottom: 1px solid rgba(255, 255, 255, 0.1); padding-bottom: 20px; margin-bottom: 24px;">
          <div style="display: inline-block; background: rgba(16, 185, 129, 0.15); color: #34d399; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; padding: 4px 10px; border-radius: 4px; margin-bottom: 10px; border: 1px solid rgba(16, 185, 129, 0.3);">
            Official Examination Schedule
          </div>
          <h2 style="color: #818cf8; margin: 0 0 6px 0; font-size: 24px; font-weight: 700;">AI Technical Assessment Routine</h2>
          <p style="color: #9ca3af; font-size: 14px; margin: 0;">Course Track: <strong style="color: #ffffff;">{course}</strong></p>
        </div>

        <p style="font-size: 15px; color: #f3f4f6;">Dear <strong>{name}</strong>,</p>
        <p style="color: #9ca3af; font-size: 14px; line-height: 1.6;">
          Your technical AI coding exam has been scheduled by the admissions board. Review your routine date/time and access credentials below:
        </p>

        <!-- Scheduled Routine & Credentials Card -->
        <div style="background: rgba(99, 102, 241, 0.08); border: 1px solid rgba(99, 102, 241, 0.35); border-radius: 10px; padding: 20px; margin: 22px 0;">
          <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
            <tr>
              <td style="color: #9ca3af; padding: 8px 0; width: 44%;"><strong>Scheduled Date & Time:</strong></td>
              <td style="color: #34d399; font-weight: 700; padding: 8px 0; font-size: 15px;">{assignment_datetime}</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Username / Email:</strong></td>
              <td style="color: #ffffff; font-weight: 600; padding: 8px 0; font-family: monospace;">{c_username}</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Unique Exam Code:</strong></td>
              <td style="padding: 8px 0;">
                <span style="background: #1e1b4b; color: #a5b4fc; padding: 5px 12px; border-radius: 6px; font-weight: 800; font-family: monospace; font-size: 16px; border: 1px solid #4338ca; letter-spacing: 0.08em;">
                  {c_unique_code}
                </span>
              </td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Assessment Duration:</strong></td>
              <td style="color: #ffffff; font-weight: 600; padding: 8px 0;">{duration_minutes} Minutes</td>
            </tr>
          </table>
        </div>

        <!-- Download Dedicated Application (.exe) Box -->
        <div style="background: rgba(99, 102, 241, 0.08); border: 2px solid rgba(99, 102, 241, 0.45); border-radius: 12px; padding: 24px 20px; text-align: center; margin: 24px 0;">
          <div style="display: inline-block; background: #4f46e5; color: #ffffff; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; padding: 4px 10px; border-radius: 4px; margin-bottom: 12px;">
            Recommended Desktop Client
          </div>
          <h3 style="color: #ffffff; font-size: 18px; margin: 0 0 8px 0; font-weight: 700;">
            Download AI Assignment App (.exe)
          </h3>
          <p style="color: #94a3b8; font-size: 13px; line-height: 1.5; margin: 0 0 16px 0;">
            Install our dedicated desktop client for a secure, distraction-free environment with integrated proctoring and code execution.
          </p>

          <div style="margin-bottom: 14px; background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.45); border-radius: 10px; padding: 16px; text-align: left;">
            <div style="color: #34d399; font-weight: 800; font-size: 14px; margin-bottom: 8px;">
              📥 Click below to Download AIAssignmentSetup.exe (Windows App):
            </div>
            <div style="background: #0f172a; padding: 10px 12px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.12); font-family: monospace; font-size: 12px; color: #6ee7b7; word-break: break-all; line-height: 1.5;">
              {app_download_link}
            </div>
          </div>

          <!-- Installation Steps -->
          <div style="background: rgba(15, 23, 42, 0.7); border: 1px solid rgba(255, 255, 255, 0.1); border-radius: 8px; padding: 14px; text-align: left; font-size: 12px; color: #cbd5e1; margin-top: 14px;">
            <strong style="color: #60a5fa; font-size: 13px;">Simple Installation & Launch Steps:</strong>
            <ol style="margin: 8px 0 0 18px; padding: 0; line-height: 1.7;">
              <li>Click the green download link above to download <strong>AIAssignmentSetup.exe</strong>.</li>
              <li><em>In Chrome:</em> If prompted <em>"This file isn't commonly downloaded"</em>, click <strong>"Download suspicious file"</strong>.</li>
              <li><em>In Windows:</em> If Windows SmartScreen shows <em>"Windows protected your PC"</em>, click <strong>More info</strong> ➔ <strong>Run anyway</strong>.</li>
              <li>Enter your Registered Username (<strong>{c_username}</strong>) and Unique Exam Code (<strong>{c_unique_code}</strong>).</li>
              <li>Click <strong>Launch Secure Assessment Window</strong> to begin your assessment!</li>
            </ol>
            <div style="margin-top: 12px; padding: 10px; background: rgba(56, 189, 248, 0.08); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 6px; text-align: left; font-size: 12px; color: #94a3b8; word-break: break-all;">
              <strong style="color: #38bdf8;">🌐 Prefer not to install? Start directly in your Web Browser:</strong><br>
              <span style="color: #7dd3fc; font-family: monospace;">{client_test_url}</span>
            </div>
          </div>
        </div>

        <!-- Policy Guidelines -->
        <div style="background: rgba(30, 41, 59, 0.5); padding: 16px 20px; border-radius: 8px; margin: 20px 0;">
          <h4 style="color: #94a3b8; margin: 0 0 10px 0; font-size: 13px; text-transform: uppercase; letter-spacing: 0.05em;">Proctoring Rules & Policy:</h4>
          <ul style="color: #cbd5e1; font-size: 13px; line-height: 1.6; margin: 0; padding-left: 18px;">
            {policy_html}
          </ul>
        </div>

        <p style="color: #6b7280; font-size: 12px; text-align: center; margin-top: 14px;">
          Passcode: <strong style="color: #93c5fd;">{c_unique_code}</strong> | Assessment Token: {test_token}
        </p>

        <div style="border-top: 1px solid rgba(255, 255, 255, 0.08); padding-top: 16px; margin-top: 24px; color: #6b7280; font-size: 12px; line-height: 1.5;">
          Ensure your camera and network are verified before starting. Good luck with your assessment!
        </div>
      </div>
    </div>
    """
    message.attach(MIMEText(body, "html"))
    return _dispatch_smtp(email, message, html_body=body, target_name=name, sync=bool(kwargs.get("sync", False)))


def notify_interview_scheduled(
    email: str,
    name: str,
    course: str,
    interview_datetime: str,
    interview_token: str,
    duration_minutes: int = 45,
    **kwargs,
) -> bool:
    """
    Sends scheduled live AI technical interview routine date, time, duration,
    proctoring guidelines, and direct access links.
    """
    if not _has_email_provider():
        print("[EMAIL NOTICE] No email provider credentials configured in environment. Email bypassed.")
        return False

    c_username = email
    interview_web_link = f"{CLIENT_ORIGIN}/interview/{interview_token}"
    app_download_link = (
        f"{BACKEND_ORIGIN}/api/v1/interview/download/app"
        f"?email={quote(str(c_username))}&token={quote(str(interview_token))}&name={quote(str(name))}&course={quote(str(course))}"
    )

    message = MIMEMultipart("alternative")
    message["Subject"] = f"Scheduled Live AI Technical Interview: {course}"
    message["From"] = f"{SENDER_DISPLAY} <{SMTP_ACCOUNT}>"
    message["To"] = email

    body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0b0f19; padding: 32px 12px; color: #f3f4f6;">
      <div style="max-width: 600px; margin: auto; background: #111827; padding: 36px 28px; border-radius: 14px; border: 1px solid rgba(255, 255, 255, 0.12); box-shadow: 0 16px 40px rgba(0,0,0,0.65);">
        
        <!-- Header -->
        <div style="border-bottom: 1px solid rgba(255, 255, 255, 0.1); padding-bottom: 20px; margin-bottom: 24px;">
          <div style="display: inline-block; background: rgba(99, 102, 241, 0.15); color: #818cf8; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; padding: 4px 10px; border-radius: 4px; margin-bottom: 10px; border: 1px solid rgba(99, 102, 241, 0.3);">
            Official Interview Schedule
          </div>
          <h2 style="color: #c084fc; margin: 0 0 6px 0; font-size: 24px; font-weight: 700;">Live AI Technical Interview Routine</h2>
          <p style="color: #9ca3af; font-size: 14px; margin: 0;">Course Track: <strong style="color: #ffffff;">{course}</strong></p>
        </div>

        <p style="font-size: 15px; color: #f3f4f6;">Dear <strong>{name}</strong>,</p>
        <p style="color: #9ca3af; font-size: 14px; line-height: 1.6;">
          Your live AI technical interview has been officially scheduled by the evaluation committee. Please review your session details and instructions below:
        </p>

        <!-- Scheduled Routine Card -->
        <div style="background: rgba(139, 92, 246, 0.08); border: 1px solid rgba(139, 92, 246, 0.35); border-radius: 10px; padding: 20px; margin: 22px 0;">
          <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
            <tr>
              <td style="color: #9ca3af; padding: 8px 0; width: 44%;"><strong>Scheduled Date & Time:</strong></td>
              <td style="color: #34d399; font-weight: 700; padding: 8px 0; font-size: 15px;">{interview_datetime}</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Estimated Duration:</strong></td>
              <td style="color: #ffffff; font-weight: 600; padding: 8px 0;">{duration_minutes} Minutes</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Candidate Email:</strong></td>
              <td style="color: #ffffff; font-weight: 600; padding: 8px 0; font-family: monospace;">{c_username}</td>
            </tr>
            <tr>
              <td style="color: #9ca3af; padding: 8px 0;"><strong>Session Token:</strong></td>
              <td style="color: #c084fc; font-weight: 700; padding: 8px 0; font-family: monospace; letter-spacing: 1px;">{interview_token}</td>
            </tr>
          </table>
        </div>

        <!-- Launch Links (Direct URLs - Never wrapped by Brevo tracking) -->
        <div style="margin: 24px 0; text-align: left;">
          <div style="background: rgba(99, 102, 241, 0.14); border: 1px solid rgba(99, 102, 241, 0.45); border-radius: 10px; padding: 14px; margin-bottom: 12px; word-break: break-all;">
            <div style="color: #a5b4fc; font-weight: 800; font-size: 14px; margin-bottom: 6px;">
              🚀 Join Live AI Interview Room (Web Browser):
            </div>
            <div style="background: #0f172a; padding: 10px; border-radius: 6px; font-family: monospace; font-size: 12px; color: #c7d2fe;">
              {interview_web_link}
            </div>
          </div>
          <div style="background: rgba(16, 185, 129, 0.12); border: 1px solid rgba(16, 185, 129, 0.4); border-radius: 10px; padding: 14px; word-break: break-all;">
            <div style="color: #34d399; font-weight: 800; font-size: 14px; margin-bottom: 6px;">
              📥 Download Desktop AI Interview Application (.exe):
            </div>
            <div style="background: #0f172a; padding: 10px; border-radius: 6px; font-family: monospace; font-size: 12px; color: #6ee7b7;">
              {app_download_link}
            </div>
          </div>
          <div style="font-size: 11px; color: #94a3b8; margin-top: 8px;">
            ℹ️ If Windows SmartScreen shows <em>"Windows protected your PC"</em>: Click <strong>More info</strong> ➔ <strong>Run anyway</strong>.
          </div>
        </div>

        <!-- Guidelines -->
        <div style="background: rgba(0, 0, 0, 0.35); border-left: 4px solid #8b5cf6; padding: 16px; border-radius: 6px; margin: 24px 0;">
          <h4 style="margin: 0 0 10px 0; color: #c084fc; font-size: 14px; text-transform: uppercase; letter-spacing: 0.05em;">AI Proctoring & Session Guidelines</h4>
          <ul style="margin: 0; padding-left: 20px; font-size: 13px; color: #9ca3af; line-height: 1.6;">
            <li style="margin-bottom: 6px;">Ensure an active webcam, microphone, and stable internet connection.</li>
            <li style="margin-bottom: 6px;">The session is actively monitored by real-time AI face tracking and multi-speaker voice detection.</li>
            <li style="margin-bottom: 6px;">Maintain full-screen focus throughout the interview. Tab switching is strictly logged.</li>
            <li>Join 5 minutes prior to the scheduled start time to complete system pre-checks.</li>
          </ul>
        </div>

        <p style="font-size: 13px; color: #6b7280; margin-top: 24px; border-top: 1px solid rgba(255, 255, 255, 0.08); padding-top: 16px; text-align: center;">
          This is an automated administrative notification. Please do not reply directly to this email.
        </p>

      </div>
    </div>
    """
    message.attach(MIMEText(body, "html"))
    return _dispatch_smtp(email, message, html_body=body, target_name=name, sync=bool(kwargs.get("sync", False)))


def _dispatch_smtp(target_email: str, email_msg: MIMEMultipart, html_body: str = "", target_name: str = "", sync: bool = False) -> bool:
    """
    Dispatches email via Brevo HTTPS (Port 443), Resend HTTPS (Port 443),
    Google Relay, or Gmail SMTP (465/587).
    """
    clean_target = target_email.strip()

    def _worker() -> bool:
        # 1. Primary: Brevo HTTPS REST API (Port 443 - sends to ALL candidate emails)
        brevo_key = (os.getenv("BREVO_API_KEY") or "").strip().strip('"').strip("'")
        if brevo_key:
            try:
                import httpx
                brevo_sender = (os.getenv("BREVO_SENDER_EMAIL") or SMTP_ACCOUNT or "rnani7046@gmail.com").strip().strip('"').strip("'")
                payload = {
                    "sender": {"name": SENDER_DISPLAY, "email": brevo_sender},
                    "to": [{"email": clean_target, "name": target_name or clean_target}],
                    "subject": str(email_msg["Subject"]),
                    "htmlContent": html_body or email_msg.as_string(),
                }
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(
                        "https://api.brevo.com/v3/smtp/email",
                        json=payload,
                        headers={
                            "api-key": brevo_key,
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                        },
                    )
                    if resp.status_code in (200, 201, 202):
                        print(f"[HTTPS BREVO SUCCESS] Delivered email via Brevo to {clean_target} ({resp.status_code})")
                        return True
                    else:
                        print(f"[HTTPS BREVO ERROR] Brevo returned HTTP {resp.status_code}: {resp.text[:300]}")
            except Exception as e_brevo:
                print(f"[HTTPS BREVO ERROR] Brevo attempt failed: {e_brevo}")

        # 2. Secondary: Resend HTTPS REST API (Port 443 - requires verified domain or onboarding@resend.dev)
        resend_key = (os.getenv("RESEND_API_KEY") or "").strip().strip('"').strip("'")
        if resend_key:
            try:
                import httpx
                raw_from = (os.getenv("RESEND_FROM_EMAIL") or "").strip().strip('"').strip("'")
                from_sender = (
                    raw_from
                    if raw_from and "@gmail.com" not in raw_from.lower() and "@yahoo.com" not in raw_from.lower()
                    else f"{SENDER_DISPLAY} <onboarding@resend.dev>"
                )
                payload = {
                    "from": from_sender,
                    "to": [clean_target],
                    "subject": str(email_msg["Subject"]),
                    "html": html_body or email_msg.as_string(),
                }
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(
                        "https://api.resend.com/emails",
                        json=payload,
                        headers={
                            "Authorization": f"Bearer {resend_key}",
                            "Content-Type": "application/json",
                        },
                    )
                    if resp.status_code in (200, 201, 202):
                        print(f"[HTTPS RESEND SUCCESS] Delivered email via Resend to {clean_target} ({resp.status_code})")
                        return True
                    else:
                        print(f"[HTTPS RESEND NOTICE] Resend returned HTTP {resp.status_code}: {resp.text[:300]}")
            except Exception as e_resend:
                print(f"[HTTPS RESEND ERROR] Resend attempt failed: {e_resend}")

        # 2. Secondary: Cloud HTTPS Webhook / Google Relay (Port 443)
        relay_url = (os.getenv("GMAIL_RELAY_URL") or os.getenv("GMAIL_WEBHOOK_URL") or "").strip().strip('"').strip("'")
        if relay_url:
            try:
                import httpx
                payload = {
                    "to": clean_target,
                    "subject": str(email_msg["Subject"]),
                    "html": html_body or email_msg.as_string(),
                    "from_name": SENDER_DISPLAY,
                }
                with httpx.Client(timeout=15.0, follow_redirects=True) as client:
                    resp = client.post(relay_url, json=payload)
                    if resp.status_code in (200, 201, 302):
                        print(f"[HTTPS RELAY SUCCESS] Delivered email via Google Relay to {clean_target} ({resp.status_code})")
                        return
                    else:
                        print(f"[HTTPS RELAY NOTICE] Google Relay returned HTTP {resp.status_code}: {resp.text[:150]}")
            except Exception as e_relay:
                print(f"[HTTPS RELAY NOTICE] Google Relay failed: {e_relay}")

        # 3. Direct Gmail SMTP on Port 465 (Direct SSL - works on local/VPS)
        try:
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(SMTP_SERVER, 465, context=ctx, timeout=5) as server:
                server.login(SMTP_ACCOUNT, SMTP_CREDENTIAL)
                server.sendmail(SMTP_ACCOUNT, [clean_target], email_msg.as_string())
            print(f"[SMTP DISPATCH SUCCESS] Delivered email via Gmail SSL 465 to {clean_target}")
            return
        except Exception as exc_ssl:
            print(f"[SMTP 465 NOTICE] Port 465 failed to {clean_target} ({exc_ssl}), trying Port 587 (TLS)...")

        # 4. Direct Gmail SMTP on Port 587 (STARTTLS)
        try:
            ctx = ssl.create_default_context()
            with smtplib.SMTP(SMTP_SERVER, 587, timeout=5) as server:
                server.starttls(context=ctx)
                server.login(SMTP_ACCOUNT, SMTP_CREDENTIAL)
                server.sendmail(SMTP_ACCOUNT, [clean_target], email_msg.as_string())
            print(f"[SMTP DISPATCH SUCCESS] Delivered email via Gmail TLS 587 to {clean_target}")
            return
        except Exception as exc_tls:
            print(f"[SMTP 587 NOTICE] Port 587 failed to {clean_target} ({exc_tls}).")

        print(f"[SMTP DISPATCH ERROR] All email delivery methods failed for recipient {clean_target}.")
        print("[SMTP CLOUD NOTE] Free-tier cloud platforms like Render block raw outbound SMTP ports 587 & 465 ([Errno 101] Network is unreachable). Deploying on Railway.app, Fly.io, or VPS allows direct Gmail SMTP to send natively without blocks.")
        return False

    if sync:
        return bool(_worker())

    t = threading.Thread(target=_worker, daemon=False)
    t.start()
    return True