import os
import zipfile
from pathlib import Path
from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request, Query, Depends
from fastapi.responses import HTMLResponse, FileResponse
from motor.motor_asyncio import AsyncIOMotorDatabase
from database import get_database

router = APIRouter()

STATIC_DOWNLOADS_DIR = Path(__file__).resolve().parent.parent.parent / "static" / "downloads"
EXE_FILE_PATH = STATIC_DOWNLOADS_DIR / "AIAssignmentSetup.exe"
ZIP_FILE_PATH = STATIC_DOWNLOADS_DIR / "AIAssignmentSetup.zip"


def _ensure_zip_archive():
    """Generates the clean .zip archive on demand to bypass Chrome Safe Browsing exe blockers."""
    if not ZIP_FILE_PATH.exists() and EXE_FILE_PATH.exists():
        try:
            STATIC_DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(str(ZIP_FILE_PATH), "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(str(EXE_FILE_PATH), arcname="AIAssignmentSetup.exe")
        except Exception as exc:
            print(f"[ZIP COMPRESSION NOTICE] {exc}")


@router.get("/download/app")
async def download_assignment_app(
    request: Request,
    email: Optional[str] = Query(None),
    token: Optional[str] = Query(None),
    course: Optional[str] = Query(None),
    name: Optional[str] = Query(None),
    format: Optional[str] = Query("exe"),
    db: AsyncIOMotorDatabase = Depends(get_database),
):
    """
    Downloads the official AI Coding Assessment Desktop Application installer (.exe).
    Serves AIAssignmentSetup.exe directly as a binary stream attachment.
    """
    target_format = (format or "exe").strip().lower()
    if target_format == "zip" and ZIP_FILE_PATH.exists():
        target_file = ZIP_FILE_PATH
        filename = "AIAssignmentSetup.zip"
        media_type = "application/zip"
    else:
        target_file = EXE_FILE_PATH
        filename = "AIAssignmentSetup.exe"
        media_type = "application/octet-stream"

    if not target_file.exists():
        raise HTTPException(
            status_code=404,
            detail="AI Assignment desktop application setup is currently being prepared.",
        )

    # Telemetry logging to MongoDB
    try:
        user_email = (email or "").strip().lower()
        user_name = (name or "").strip()
        course_title = (course or "").strip()
        assignment_token = (token or "").strip()

        # If token provided but missing details, resolve candidate from DB
        if assignment_token and (not user_email or not user_name or not course_title):
            assignment = await db["assignments"].find_one({"assignment_token": assignment_token})
            if assignment:
                user_email = user_email or (assignment.get("candidate_email") or "").lower()
                user_name = user_name or assignment.get("candidate_name") or ""
                course_title = course_title or assignment.get("course_title") or ""
            else:
                course_doc = await db["courses"].find_one({"enrolled_students.assignment_token": assignment_token})
                if course_doc:
                    course_title = course_title or course_doc.get("title", "")
                    for st in course_doc.get("enrolled_students", []):
                        if st.get("assignment_token") == assignment_token:
                            user_email = user_email or (st.get("email") or "").lower()
                            user_name = user_name or st.get("name", "")
                            break

        # If email known but name missing, resolve candidate name from users collection
        if user_email and not user_name:
            user_doc = await db["users"].find_one({"email": user_email})
            if user_doc:
                user_name = user_doc.get("name", "")

        client_ip = ""
        x_forwarded = request.headers.get("x-forwarded-for")
        if x_forwarded:
            client_ip = x_forwarded.split(",")[0].strip()
        elif request.client:
            client_ip = request.client.host
        user_agent = request.headers.get("user-agent", "Unknown")

        now = datetime.now(timezone.utc)
        record = {
            "email": user_email or "anonymous",
            "name": user_name or (user_email.split("@")[0] if user_email else "Anonymous Candidate"),
            "course_title": course_title or "General Assessment",
            "assignment_token": assignment_token or None,
            "ip_address": client_ip or "unknown",
            "user_agent": user_agent,
            "downloaded_at": now,
        }
        await db["app_downloads"].insert_one(record)

        # Update candidate status in enrolled_students if email is available
        if user_email and user_email != "anonymous":
            await db["courses"].update_many(
                {"enrolled_students.email": user_email},
                {"$set": {
                    "enrolled_students.$[elem].app_downloaded": True,
                    "enrolled_students.$[elem].app_downloaded_at": now,
                }},
                array_filters=[{"elem.email": user_email}]
            )
            if assignment_token:
                await db["assignments"].update_one(
                    {"assignment_token": assignment_token},
                    {"$set": {
                        "app_downloaded": True,
                        "app_downloaded_at": now,
                    }}
                )
    except Exception as exc:
        print(f"[APP DOWNLOAD TRACKING NOTICE] {exc}")

    return FileResponse(
        path=str(target_file),
        filename=filename,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": media_type,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


@router.get("/app/launch/{assignment_token}", response_class=HTMLResponse)
async def launch_assessment_window(assignment_token: str):
    """
    Renders the AI coding assignment directly in the browser window.
    No Microsoft Word or raw text config files are opened.
    """
    html_content = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>AI Assessment Portal</title>
        <style>
            * {{ box-sizing: border-box; margin: 0; padding: 0; }}
            body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; height: 100vh; overflow: hidden; }}
            .container {{ display: flex; height: 100vh; flex-direction: column; }}
            header {{ padding: 14px 24px; background: #1e293b; border-bottom: 1px solid #334155; display: flex; justify-content: space-between; align-items: center; }}
            .title {{ font-size: 18px; font-weight: 600; color: #38bdf8; }}
            .workspace {{ display: flex; flex: 1; height: calc(100vh - 60px); }}
            .panel-left {{ width: 45%; border-right: 1px solid #334155; padding: 20px; overflow-y: auto; background: #0f172a; }}
            .panel-right {{ width: 55%; display: flex; flex-direction: column; background: #1e293b; }}
            .editor-area {{ flex: 1; display: flex; flex-direction: column; padding: 12px; }}
            textarea {{ width: 100%; height: 100%; background: #090d16; color: #e2e8f0; font-family: monospace; font-size: 14px; padding: 14px; border: 1px solid #334155; border-radius: 6px; resize: none; }}
            .actions {{ padding: 12px 16px; background: #1e293b; border-top: 1px solid #334155; display: flex; justify-content: flex-end; gap: 10px; }}
            .btn {{ padding: 8px 18px; border-radius: 6px; border: none; font-weight: 600; cursor: pointer; }}
            .btn-run {{ background: #0284c7; color: white; }}
            .btn-submit {{ background: #16a34a; color: white; }}
            .console {{ height: 180px; background: #090d16; border-top: 1px solid #334155; padding: 12px; font-family: monospace; font-size: 13px; overflow-y: auto; }}
            .auth-modal {{ position: fixed; inset: 0; background: rgba(0,0,0,0.85); display: flex; align-items: center; justify-content: center; z-index: 100; }}
            .auth-box {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 28px; width: 380px; text-align: center; }}
            .auth-box input {{ width: 100%; padding: 10px; margin: 10px 0; background: #0f172a; border: 1px solid #334155; color: white; border-radius: 6px; }}
            .badge {{ display: inline-block; padding: 4px 8px; border-radius: 4px; font-size: 12px; background: #0369a1; color: #e0f2fe; margin-bottom: 12px; }}
        </style>
    </head>
    <body>
        <div id="authModal" class="auth-modal">
            <div class="auth-box">
                <h3 style="color:#38bdf8; margin-bottom: 8px;">Candidate Verification</h3>
                <p style="font-size: 13px; color: #94a3b8; margin-bottom: 16px;">Enter your invitation email & Exam Code to start.</p>
                <input id="usernameInput" type="email" placeholder="Your Registered Email" required />
                <input id="uniqueCodeInput" type="text" placeholder="Unique Exam Code" required />
                <button class="btn btn-run" style="width: 100%; margin-top: 8px;" onclick="unlockAssessment()">Begin Assignment</button>
                <p id="authError" style="color: #f87171; font-size: 13px; margin-top: 10px; display: none;"></p>
            </div>
        </div>

        <div class="container">
            <header>
                <div class="title" id="courseTitle">AI Coding Assessment</div>
                <div id="candidateDisplay" style="color: #94a3b8; font-size: 14px;"></div>
            </header>
            <div class="workspace">
                <div class="panel-left">
                    <span class="badge" id="diffBadge">Loading...</span>
                    <h2 id="qTitle" style="margin-bottom: 14px; font-size: 20px;">Fetching Question...</h2>
                    <div id="qStatement" style="font-size: 14px; line-height: 1.6; color: #cbd5e1;"></div>
                </div>
                <div class="panel-right">
                    <div class="editor-area">
                        <textarea id="codeEditor" spellcheck="false" placeholder="# Write your solution here..."></textarea>
                    </div>
                    <div class="console" id="consoleOutput">> Output logs and test results will appear here.</div>
                    <div class="actions">
                        <button class="btn btn-run" onclick="runTests()">Run Tests</button>
                        <button class="btn btn-submit" onclick="submitCode()">Submit Assignment</button>
                    </div>
                </div>
            </div>
        </div>

        <script>
            let token = "{assignment_token}";
            let currentQuestion = null;
            let currentUsername = "";
            let currentCode = "";

            async function unlockAssessment() {{
                currentUsername = document.getElementById("usernameInput").value.trim();
                currentCode = document.getElementById("uniqueCodeInput").value.trim();
                const errElem = document.getElementById("authError");

                try {{
                    // Support direct token resolution if token is generic
                    if (!token || token === "direct" || token === "app") {{
                        const lookupRes = await fetch("/api/v1/assignment/lookup", {{
                            method: "POST",
                            headers: {{ "Content-Type": "application/json" }},
                            body: JSON.stringify({{ email: currentUsername, unique_code: currentCode }})
                        }});
                        const lookupData = await lookupRes.json();
                        if (!lookupRes.ok || !lookupData.assignment_token) {{
                            errElem.innerText = lookupData.detail || "No assignment found for this email & passcode.";
                            errElem.style.display = "block";
                            return;
                        }}
                        token = lookupData.assignment_token;
                    }}

                    const res = await fetch(`/api/v1/assignment/${{token}}?username=${{encodeURIComponent(currentUsername)}}&unique_code=${{encodeURIComponent(currentCode)}}&from_app=true`);
                    const data = await res.json();
                    
                    if (!res.ok || data.locked) {{
                        errElem.innerText = data.lock_message || data.detail || "Authentication failed.";
                        errElem.style.display = "block";
                        return;
                    }}

                    document.getElementById("authModal").style.display = "none";
                    document.getElementById("courseTitle").innerText = data.course_title;
                    document.getElementById("candidateDisplay").innerText = `${{data.candidate_name}} (${{data.candidate_email}})`;
                    
                    if (data.questions && data.questions.length > 0) {{
                        currentQuestion = data.questions[0];
                        document.getElementById("qTitle").innerText = currentQuestion.title;
                        document.getElementById("diffBadge").innerText = currentQuestion.difficulty;
                        document.getElementById("qStatement").innerText = currentQuestion.problem_statement;
                        document.getElementById("codeEditor").value = currentQuestion.starter_code || "def solution(data):\\n    pass\\n";
                    }}
                }} catch (e) {{
                    errElem.innerText = "Error loading assignment. Please check server status.";
                    errElem.style.display = "block";
                }}
            }}

            async function runTests() {{
                if (!currentQuestion) return;
                const consoleElem = document.getElementById("consoleOutput");
                consoleElem.innerText = "> Running test cases against sandbox...";

                const payload = {{
                    question_id: currentQuestion.id,
                    code: document.getElementById("codeEditor").value,
                    language: "python"
                }};

                const res = await fetch(`/api/v1/assignment/${{token}}/run-tests`, {{
                    method: "POST",
                    headers: {{ "Content-Type": "application/json" }},
                    body: JSON.stringify(payload)
                }});
                const data = await res.json();
                consoleElem.innerText = `> Passed: ${{data.passed_tests}} / ${{data.total_tests}}\\n` + 
                    (data.compile_error ? `Error: ${{data.compile_error}}\\n` : "") +
                    (data.stdout ? `Stdout: ${{data.stdout}}` : "");
            }}

            async function submitCode() {{
                if (!currentQuestion) return;
                const consoleElem = document.getElementById("consoleOutput");
                consoleElem.innerText = "> Submitting and triggering AI review...";

                const payload = {{
                    submissions: [{{
                        question_id: currentQuestion.id,
                        code: document.getElementById("codeEditor").value,
                        language: "python"
                    }}]
                }};

                const res = await fetch(`/api/v1/assignment/${{token}}/submit`, {{
                    method: "POST",
                    headers: {{ "Content-Type": "application/json" }},
                    body: JSON.stringify(payload)
                }});
                const data = await res.json();
                consoleElem.innerText = `> Final Score: ${{data.score}}%\\n> Review: ${{data.ai_review ? data.ai_review.technical_feedback : "Evaluation completed."}}`;
            }}
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)
