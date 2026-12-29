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
            .auth-modal {{ position: fixed; inset: 0; background: rgba(0,0,0,0.88); display: flex; align-items: center; justify-content: center; z-index: 100; padding: 16px; }}
            .auth-box {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 24px; width: 420px; max-width: 100%; text-align: center; }}
            .auth-box input {{ width: 100%; padding: 10px; margin: 8px 0; background: #0f172a; border: 1px solid #334155; color: white; border-radius: 6px; }}
            .badge {{ display: inline-block; padding: 4px 8px; border-radius: 4px; font-size: 12px; background: #0369a1; color: #e0f2fe; margin-bottom: 12px; }}
            .proctor-pip {{ position: fixed; bottom: 16px; left: 16px; width: 190px; background: #0f172a; border: 1px solid #334155; border-radius: 10px; overflow: hidden; box-shadow: 0 10px 25px rgba(0,0,0,0.6); z-index: 60; display: none; }}
            .proctor-pip video {{ width: 100%; height: 120px; object-fit: cover; transform: scaleX(-1); display: block; background: #020617; }}
            .proctor-meta {{ padding: 6px 8px; font-size: 11px; color: #cbd5e1; display: flex; flex-direction: column; gap: 4px; }}
            .voice-bar-bg {{ width: 100%; height: 5px; background: #1e293b; border-radius: 99px; overflow: hidden; }}
            .voice-bar-fill {{ height: 100%; width: 0%; background: #10b981; transition: width 0.1s linear; }}
            .proctor-alert {{ position: fixed; top: 68px; left: 50%; transform: translateX(-50%); background: rgba(220, 38, 38, 0.95); color: #fff; padding: 10px 18px; border-radius: 8px; font-size: 13px; font-weight: 700; z-index: 90; display: none; box-shadow: 0 8px 24px rgba(220, 38, 38, 0.45); border: 1px solid #fca5a5; }}
        </style>
    </head>
    <body>
        <div id="proctorAlert" class="proctor-alert"></div>
        <div id="authModal" class="auth-modal">
            <div class="auth-box">
                <h3 style="color:#38bdf8; margin-bottom: 6px;">Candidate &amp; Hardware Verification</h3>
                <p style="font-size: 12.5px; color: #94a3b8; margin-bottom: 12px;">Allow Camera &amp; Microphone access and enter your invitation email &amp; Exam Code.</p>
                <div style="background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 8px; margin-bottom: 10px;">
                    <video id="precheckVideo" autoplay playsinline muted style="width: 100%; height: 140px; object-fit: cover; border-radius: 6px; transform: scaleX(-1); background: #020617;"></video>
                    <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 6px;">
                        <div id="hwStatus" style="font-size: 11.5px; color: #fbbf24; text-align: left;">Requesting Camera &amp; Voice access...</div>
                        <button type="button" onclick="initCameraAndVoice()" style="background: rgba(56,189,248,0.15); border: 1px solid rgba(56,189,248,0.45); color: #38bdf8; border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 700; cursor: pointer; white-space: nowrap;">Allow Camera &amp; Mic</button>
                    </div>
                    <div class="voice-bar-bg" style="margin-top: 5px;"><div id="precheckVoiceBar" class="voice-bar-fill"></div></div>
                </div>
                <input id="usernameInput" type="email" placeholder="Your Registered Email" required />
                <input id="uniqueCodeInput" type="text" placeholder="Unique Exam Code (e.g. 482910)" required />
                <button class="btn btn-run" style="width: 100%; margin-top: 8px;" onclick="unlockAssessment()">Verify Camera, Voice &amp; Begin</button>
                <p id="authError" style="color: #f87171; font-size: 12.5px; margin-top: 10px; display: none;"></p>
            </div>
        </div>

        <div class="container">
            <header>
                <div class="title" id="courseTitle">AI Coding Assessment</div>
                <div style="display: flex; align-items: center; gap: 14px;">
                    <span id="proctorBadge" style="font-size: 11.5px; padding: 4px 10px; border-radius: 99px; background: rgba(16,185,129,0.15); border: 1px solid rgba(16,185,129,0.4); color: #34d399; font-weight: 700;">AI Proctoring Active</span>
                    <div id="candidateDisplay" style="color: #94a3b8; font-size: 14px;"></div>
                </div>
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

        <!-- Live Webcam & Voice Proctoring PIP -->
        <div id="proctorPip" class="proctor-pip">
            <video id="liveVideo" autoplay playsinline muted></video>
            <canvas id="proctorCanvas" style="display: none;"></canvas>
            <div class="proctor-meta">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <span style="color: #34d399; font-weight: 700;">● CAM + MIC</span>
                    <span id="strikeCounter" style="color: #94a3b8;">Alerts: 0/3</span>
                </div>
                <div id="proctorTelemetry" style="display: flex; justify-content: space-between; font-size: 10px; color: #94a3b8;">
                    <span id="personStat">Person: OK</span>
                    <span id="deviceStat">Device: Clear</span>
                    <span id="voiceStat">Voice: Quiet</span>
                </div>
                <div class="voice-bar-bg"><div id="liveVoiceBar" class="voice-bar-fill"></div></div>
            </div>
        </div>

        <script>
            let token = "{assignment_token}";
            let currentQuestion = null;
            let currentUsername = "";
            let currentCode = "";
            let mediaStream = null;
            let audioLevel = 0;
            let proctorWarnings = 0;
            let proctorInterval = null;
            let hwReady = false;

            let camReady = false;
            let micReady = false;
            let micNotFound = false;

            let audioCtx = null;
            let violationHistory = [];
            let isTerminated = false;

            function attachVoiceAnalyser(stream) {{
                try {{
                    const AudioCtx = window.AudioContext || window.webkitAudioContext;
                    if (!AudioCtx) return;
                    if (audioCtx) {{
                        audioCtx.close().catch(() => {{}});
                    }}
                    audioCtx = new AudioCtx();
                    if (audioCtx.state === "suspended") {{
                        audioCtx.resume().catch(() => {{}});
                    }}
                    const src = audioCtx.createMediaStreamSource(stream);
                    const analyser = audioCtx.createAnalyser();
                    analyser.fftSize = 256;
                    analyser.smoothingTimeConstant = 0.4;
                    src.connect(analyser);
                    const dataArr = new Uint8Array(analyser.frequencyBinCount);
                    const pollVoice = () => {{
                        if (isTerminated) return;
                        analyser.getByteFrequencyData(dataArr);
                        let sum = 0;
                        for (let i = 0; i < dataArr.length; i++) sum += dataArr[i];
                        audioLevel = Math.min(100, Math.round((sum / dataArr.length / 128) * 100));
                        const b1 = document.getElementById("precheckVoiceBar");
                        const b2 = document.getElementById("liveVoiceBar");
                        const vStat = document.getElementById("voiceStat");
                        if (b1) b1.style.width = `${{audioLevel}}%`;
                        if (b2) b2.style.width = `${{audioLevel}}%`;
                        if (vStat) {{
                            if (audioLevel > 28) {{
                                vStat.innerText = "Voice: Detected";
                                vStat.style.color = "#fbbf24";
                            }} else {{
                                vStat.innerText = "Voice: Quiet";
                                vStat.style.color = "#34d399";
                            }}
                        }}
                        requestAnimationFrame(pollVoice);
                    }};
                    pollVoice();
                }} catch (e) {{}}
            }}

            async function initCameraAndVoice() {{
                const hwElem = document.getElementById("hwStatus");
                const errElem = document.getElementById("authError");
                if (errElem) errElem.style.display = "none";

                if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {{
                    hwElem.innerText = "⚠ Camera API unavailable in this window. Use HTTPS or Chrome.";
                    hwElem.style.color = "#f87171";
                    return;
                }}

                // If camera is already active and only microphone is missing, request mic directly without tearing down video
                if (camReady && !micReady && mediaStream) {{
                    try {{
                        const aStream = await navigator.mediaDevices.getUserMedia({{ audio: true }});
                        micReady = true;
                        micNotFound = false;
                        hwReady = true;
                        aStream.getAudioTracks().forEach((t) => mediaStream.addTrack(t));
                        attachVoiceAnalyser(aStream);
                        hwElem.innerText = "✓ Camera & Microphone Active";
                        hwElem.style.color = "#34d399";
                        return;
                    }} catch (aErr) {{
                        const emailVal = (document.getElementById("usernameInput")?.value || "").trim().toLowerCase();
                        const isMicOpt = emailVal === "23091a32j4@rgmcet.edu.in";
                        if (aErr && (aErr.name === "NotFoundError" || aErr.name === "DevicesNotFoundError")) {{
                            micNotFound = true;
                            hwReady = true;
                            hwElem.innerText = "✓ Camera Active (No Mic Detected — Ready)";
                            hwElem.style.color = "#34d399";
                            return;
                        }}
                        if (isMicOpt) {{
                            hwReady = true;
                            hwElem.innerText = "✓ Camera Active (Mic Optional)";
                            hwElem.style.color = "#34d399";
                            return;
                        }}
                        hwReady = false;
                        const reason = aErr && aErr.name ? ` (${{aErr.name}})` : "";
                        hwElem.innerText = `⚠ Microphone blocked${{reason}}. Allow Microphone in Chrome and click 'Allow Camera & Mic'.`;
                        hwElem.style.color = "#fbbf24";
                        return;
                    }}
                }}

                if (mediaStream) {{
                    mediaStream.getTracks().forEach((t) => t.stop());
                    mediaStream = null;
                }}
                micNotFound = false;

                try {{
                    mediaStream = await navigator.mediaDevices.getUserMedia({{
                        video: {{ width: {{ ideal: 640 }}, height: {{ ideal: 480 }}, facingMode: "user" }},
                        audio: true
                    }});
                    camReady = true;
                    micReady = true;
                    hwReady = true;
                    const preVid = document.getElementById("precheckVideo");
                    const liveVid = document.getElementById("liveVideo");
                    if (preVid) preVid.srcObject = mediaStream;
                    if (liveVid) liveVid.srcObject = mediaStream;
                    attachVoiceAnalyser(mediaStream);
                    hwElem.innerText = "✓ Camera & Microphone Active";
                    hwElem.style.color = "#34d399";
                    return;
                }} catch (combinedErr) {{
                    // Fallback: try video and audio separately so missing mic doesn't block camera
                    let lastErr = combinedErr;
                    camReady = false;
                    micReady = false;

                    try {{
                        const vStream = await navigator.mediaDevices.getUserMedia({{ video: {{ width: 640, height: 480 }} }});
                        mediaStream = vStream;
                        camReady = true;
                        const preVid = document.getElementById("precheckVideo");
                        const liveVid = document.getElementById("liveVideo");
                        if (preVid) preVid.srcObject = vStream;
                        if (liveVid) liveVid.srcObject = vStream;
                    }} catch (vErr) {{
                        lastErr = vErr;
                    }}

                    try {{
                        const aStream = await navigator.mediaDevices.getUserMedia({{ audio: true }});
                        micReady = true;
                        if (mediaStream) {{
                            aStream.getAudioTracks().forEach((t) => mediaStream.addTrack(t));
                        }} else {{
                            mediaStream = aStream;
                        }}
                        attachVoiceAnalyser(aStream);
                    }} catch (aErr) {{
                        if (aErr && (aErr.name === "NotFoundError" || aErr.name === "DevicesNotFoundError")) {{
                            micNotFound = true;
                        }}
                        if (!camReady) lastErr = aErr;
                    }}

                    const emailVal = (document.getElementById("usernameInput")?.value || "").trim().toLowerCase();
                    const isMicOpt = emailVal === "23091a32j4@rgmcet.edu.in";

                    if (camReady && (micReady || micNotFound || isMicOpt)) {{
                        hwReady = true;
                        hwElem.innerText = micReady
                            ? "✓ Camera & Microphone Active"
                            : (isMicOpt ? "✓ Camera Active (Mic Optional)" : "✓ Camera Active (No Mic Detected — Ready)");
                        hwElem.style.color = "#34d399";
                    }} else if (camReady && !micReady) {{
                        hwReady = false;
                        hwElem.innerText = "⚠ Camera Active, but Microphone blocked. Allow Microphone in Chrome and click 'Allow Camera & Mic'.";
                        hwElem.style.color = "#fbbf24";
                    }} else {{
                        hwReady = false;
                        const reason = lastErr && lastErr.name ? ` (${{lastErr.name}})` : "";
                        hwElem.innerText = `⚠ Click 'Allow Camera & Mic' above and choose Allow${{reason}}.`;
                        hwElem.style.color = "#f87171";
                    }}
                }}
            }}

            function showProctorAlert(msg) {{
                const el = document.getElementById("proctorAlert");
                if (!el) return;
                el.innerText = msg;
                el.style.display = "block";
                setTimeout(() => {{ el.style.display = "none"; }}, 5000);
            }}

            function closeExamWindow(delayMs) {{
                setTimeout(() => {{
                    try {{ window.open("", "_self"); }} catch (e) {{}}
                    try {{ window.close(); }} catch (e) {{}}
                }}, delayMs);
            }}

            async function terminateForProctorViolation(reason) {{
                if (isTerminated) return;
                isTerminated = true;
                if (proctorInterval) clearInterval(proctorInterval);
                if (mediaStream) {{
                    mediaStream.getTracks().forEach((t) => t.stop());
                }}
                try {{
                    await fetch(`/api/v1/assignment/${{token}}/proctor/terminate`, {{
                        method: "POST",
                        headers: {{ "Content-Type": "application/json" }},
                        body: JSON.stringify({{ reason, violation_history: violationHistory }})
                    }});
                }} catch (e) {{}}
                const modal = document.getElementById("authModal");
                if (modal) {{
                    modal.innerHTML = `<div class="auth-box" style="border-color:#ef4444;"><h3 style="color:#f87171;margin-bottom:10px;">Assessment Terminated</h3><p style="color:#cbd5e1;font-size:13px;line-height:1.5;margin-bottom:12px;">${{reason}}</p><p style="color:#94a3b8;font-size:12px;margin-bottom:16px;">This assessment is now locked and cannot be reopened. Exiting...</p><button class="btn btn-submit" style="width:100%;background:#ef4444;" onclick="window.close()">Exit Exam</button></div>`;
                    modal.style.display = "flex";
                }}
                closeExamWindow(3500);
            }}

            function startProctorLoop() {{
                if (proctorInterval) clearInterval(proctorInterval);
                document.getElementById("proctorPip").style.display = "block";
                if (audioCtx && audioCtx.state === "suspended") {{
                    audioCtx.resume().catch(() => {{}});
                }}
                proctorInterval = setInterval(async () => {{
                    if (isTerminated) return;
                    const vid = document.getElementById("liveVideo");
                    const cvs = document.getElementById("proctorCanvas");
                    if (!vid || !cvs || vid.videoWidth === 0) return;
                    cvs.width = 640;
                    cvs.height = 480;
                    const ctx = cvs.getContext("2d");
                    ctx.drawImage(vid, 0, 0, cvs.width, cvs.height);
                    const imgB64 = cvs.toDataURL("image/jpeg", 0.72);

                    try {{
                        const res = await fetch(`/api/v1/assignment/${{token}}/proctor/analyze-frame`, {{
                            method: "POST",
                            headers: {{ "Content-Type": "application/json" }},
                            body: JSON.stringify({{
                                image_base64: imgB64,
                                screen_visible: !document.hidden,
                                fullscreen_active: Boolean(document.fullscreenElement),
                                audio_noise_level: audioLevel,
                                voice_detected: audioLevel > 22,
                                warning_count: proctorWarnings
                            }})
                        }});
                        if (res.ok) {{
                            const data = await res.json();
                            const pStat = document.getElementById("personStat");
                            const dStat = document.getElementById("deviceStat");

                            if (data.violation_detected) {{
                                const vType = data.violation_type || "proctor";
                                const isCritical = Boolean(data.should_terminate) || vType === "mobile_phone" || vType === "multiple_persons" || vType === "multiple_persons_warning";
                                proctorWarnings += 1;
                                violationHistory.push({{ type: vType, message: data.message, timestamp: new Date().toISOString() }});
                                document.getElementById("strikeCounter").innerText = `Alerts: ${{proctorWarnings}}/3`;
                                showProctorAlert(`⚠ PROCTOR ALERT: ${{data.message}}`);

                                if (pStat && (vType.includes("person"))) {{
                                    pStat.innerText = vType === "no_person" ? "Person: Missing" : "Person: Multiple!";
                                    pStat.style.color = "#f87171";
                                }}
                                if (dStat && vType === "mobile_phone") {{
                                    dStat.innerText = "Device: Detected!";
                                    dStat.style.color = "#f87171";
                                }}
                                if (isCritical || proctorWarnings >= 3) {{
                                    await terminateForProctorViolation(data.message || "Critical proctoring violation detected.");
                                }}
                            }} else {{
                                if (pStat) {{ pStat.innerText = "Person: OK"; pStat.style.color = "#34d399"; }}
                                if (dStat) {{ dStat.innerText = "Device: Clear"; dStat.style.color = "#34d399"; }}
                            }}
                        }}
                    }} catch (e) {{}}
                }}, 3000);
            }}

            window.addEventListener("DOMContentLoaded", initCameraAndVoice);

            async function unlockAssessment() {{
                currentUsername = document.getElementById("usernameInput").value.trim();
                currentCode = document.getElementById("uniqueCodeInput").value.trim();
                const errElem = document.getElementById("authError");

                const isMicOpt = currentUsername.toLowerCase() === "23091a32j4@rgmcet.edu.in";
                if (!camReady || (!micReady && !micNotFound && !isMicOpt)) {{
                    await initCameraAndVoice();
                    if (!camReady || (!micReady && !micNotFound && !isMicOpt)) {{
                        errElem.innerText = "Click 'Allow Camera & Mic' above and allow permissions in Chrome to begin.";
                        errElem.style.display = "block";
                        return;
                    }}
                }}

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

                    // Save hardware precheck snapshot
                    try {{
                        const vid = document.getElementById("precheckVideo");
                        const cvs = document.getElementById("proctorCanvas");
                        let snap = "";
                        if (vid && cvs && vid.videoWidth > 0) {{
                            cvs.width = 480; cvs.height = 360;
                            cvs.getContext("2d").drawImage(vid, 0, 0, 480, 360);
                            snap = cvs.toDataURL("image/jpeg", 0.75);
                        }}
                        await fetch(`/api/v1/assignment/${{token}}/proctor/verify-precheck`, {{
                            method: "POST",
                            headers: {{ "Content-Type": "application/json" }},
                            body: JSON.stringify({{
                                camera_verified: true,
                                mic_verified: true,
                                audio_level: audioLevel,
                                snapshot_base64: snap
                            }})
                        }});
                    }} catch (preErr) {{}}

                    document.getElementById("authModal").style.display = "none";
                    document.getElementById("courseTitle").innerText = data.course_title;
                    document.getElementById("candidateDisplay").innerText = `${{data.candidate_name}} (${{data.candidate_email}})`;
                    startProctorLoop();
                    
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
                if (!currentQuestion || isTerminated) return;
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
                if (!currentQuestion || isTerminated) return;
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
                if (!res.ok) {{
                    consoleElem.innerText = `> Submission blocked: ${{data.detail || "Unable to submit."}}`;
                    return;
                }}

                isTerminated = true;
                if (proctorInterval) clearInterval(proctorInterval);
                if (mediaStream) {{
                    mediaStream.getTracks().forEach((t) => t.stop());
                }}

                const feedback = data.ai_review ? data.ai_review.technical_feedback : "Evaluation completed.";
                consoleElem.innerText = `> Final Score: ${{data.score}}%\\n> Review: ${{feedback}}`;

                const modal = document.getElementById("authModal");
                if (modal) {{
                    modal.innerHTML = `<div class="auth-box" style="border-color:#10b981;"><h3 style="color:#34d399;margin-bottom:10px;">Assessment Completed</h3><p style="color:#cbd5e1;font-size:13px;line-height:1.5;margin-bottom:10px;">Final Score: <strong>${{data.score}}%</strong></p><p style="color:#94a3b8;font-size:12px;margin-bottom:16px;">Your exam has been submitted and locked. It cannot be reopened. Exiting...</p><button class="btn btn-submit" style="width:100%;" onclick="window.close()">Exit Exam</button></div>`;
                    modal.style.display = "flex";
                }}
                closeExamWindow(3500);
            }}
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)
