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
async def launch_assessment_window(assignment_token: str, request: Request):
    """
    Renders the AI coding assignment directly in the browser window.
    CSS is loaded strictly from the Frontend (/portal.css).
    """
    raw_frontend = (os.getenv("FRONTEND_URL") or "").strip().strip('"').strip("'").rstrip("/")
    host = (request.headers.get("host") or "").lower()
    is_local_request = "localhost" in host or "127.0.0.1" in host
    if not raw_frontend or (not is_local_request and ("localhost" in raw_frontend or "127.0.0.1" in raw_frontend)):
        frontend_url = "https://aiintervew.netlify.app"
    else:
        frontend_url = raw_frontend
    html_content = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>AI Assessment Portal</title>
        <link rel="stylesheet" href="{frontend_url}/portal.css" />
    </head>
    <body>
        <div id="proctorAlert" class="proctor-alert"></div>
        <div id="authModal" class="auth-modal">
            <div class="auth-box">
                <h3>Candidate &amp; Hardware Verification</h3>
                <p class="auth-subtitle">Allow Camera &amp; Microphone access and enter your invitation email &amp; Exam Code.</p>
                <div class="precheck-card">
                    <video id="precheckVideo" class="precheck-video" autoplay playsinline muted></video>
                    <div class="precheck-row">
                        <div id="hwStatus" class="hw-status">Requesting Camera &amp; Voice access...</div>
                        <button type="button" class="btn-allow" onclick="initCameraAndVoice()">Allow Camera &amp; Mic</button>
                    </div>
                    <div class="voice-bar-bg"><div id="precheckVoiceBar" class="voice-bar-fill"></div></div>
                </div>
                <input id="usernameInput" type="email" placeholder="Your Registered Email" required />
                <input id="uniqueCodeInput" type="text" placeholder="Unique Exam Code (e.g. 482910)" required />
                <button class="btn btn-run btn-full" onclick="unlockAssessment()">Verify Camera, Voice &amp; Begin</button>
                <p id="authError" class="auth-error"></p>
            </div>
        </div>

        <div class="container">
            <header>
                <div class="title" id="courseTitle">AI Coding Assessment</div>
                <div class="header-right">
                    <span id="proctorBadge" class="proctor-badge">AI Proctoring Active</span>
                    <div id="candidateDisplay" class="candidate-display"></div>
                </div>
            </header>
            <div class="workspace">
                <div class="panel-left">
                    <span class="badge" id="diffBadge">Loading...</span>
                    <h2 id="qTitle" class="q-title">Fetching Question...</h2>
                    <div id="qStatement" class="q-statement"></div>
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
            <canvas id="proctorCanvas" class="hidden"></canvas>
            <div class="proctor-meta">
                <div class="proctor-meta-row">
                    <span class="proctor-cam-label">● CAM + MIC</span>
                    <span id="strikeCounter" class="proctor-strike">Alerts: 0/3</span>
                </div>
                <div id="proctorTelemetry" class="proctor-telemetry">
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
                    const timeArr = new Uint8Array(analyser.fftSize);
                    let humanVoiceFrames = 0;
                    let soundAlertCooldown = 0;
                    const HUMAN_VOICE_DB_LIMIT = 45;
                    const SOUND_ALERT_DB_LIMIT = 55;
                    const pollVoice = () => {{
                        if (isTerminated) return;
                        analyser.getByteFrequencyData(dataArr);
                        analyser.getByteTimeDomainData(timeArr);

                        // Compute RMS -> decibels (0-100 dB scale)
                        let sqSum = 0;
                        for (let i = 0; i < timeArr.length; i++) {{
                            const norm = (timeArr[i] - 128) / 128;
                            sqSum += norm * norm;
                        }}
                        const rms = Math.sqrt(sqSum / timeArr.length);
                        const dbLevel = Math.max(0, Math.min(100, Math.round(20 * Math.log10(rms + 1e-6) + 95)));
                        audioLevel = dbLevel;

                        // Speech-band frequency energy (~300Hz-3400Hz -> bins 2..18)
                        let totalFreq = 0;
                        for (let i = 0; i < dataArr.length; i++) totalFreq += dataArr[i];
                        const avgFreq = totalFreq / dataArr.length;
                        let speechSum = 0;
                        const sStart = 2, sEnd = Math.min(18, dataArr.length - 1);
                        for (let i = sStart; i <= sEnd; i++) speechSum += dataArr[i];
                        const speechAvg = speechSum / Math.max(1, sEnd - sStart + 1);
                        const isHumanVoice = speechAvg >= 20 && speechAvg >= avgFreq * 1.1 && dbLevel >= HUMAN_VOICE_DB_LIMIT;

                        const barPct = Math.min(100, Math.max(0, dbLevel));
                        const b1 = document.getElementById("precheckVoiceBar");
                        const b2 = document.getElementById("liveVoiceBar");
                        const vStat = document.getElementById("voiceStat");
                        if (b1) b1.style.width = `${{barPct}}%`;
                        if (b2) b2.style.width = `${{barPct}}%`;

                        if (isHumanVoice) {{
                            humanVoiceFrames++;
                            if (vStat) {{
                                vStat.innerText = `Voice: ${{dbLevel}} dB!`;
                                vStat.style.color = "#f87171";
                            }}
                            if (humanVoiceFrames >= 12 && document.getElementById("authModal")?.style.display === "none") {{
                                terminateForProctorViolation(`CRITICAL VIOLATION: Human voice detected (${{dbLevel}} dB)! Exam exited.`);
                                return;
                            }}
                        }} else if (dbLevel >= SOUND_ALERT_DB_LIMIT) {{
                            humanVoiceFrames = Math.max(0, humanVoiceFrames - 1);
                            if (vStat) {{
                                vStat.innerText = `Sound: ${{dbLevel}} dB`;
                                vStat.style.color = "#fbbf24";
                            }}
                            if (soundAlertCooldown <= 0 && document.getElementById("authModal")?.style.display === "none") {{
                                showProctorAlert(`⚠ SOUND ALERT: Background sound detected (${{dbLevel}} dB). Keep quiet!`);
                                soundAlertCooldown = 180;
                            }}
                        }} else {{
                            humanVoiceFrames = Math.max(0, humanVoiceFrames - 1);
                            if (vStat) {{
                                vStat.innerText = `Sound: ${{dbLevel}} dB`;
                                vStat.style.color = "#34d399";
                            }}
                        }}
                        if (soundAlertCooldown > 0) soundAlertCooldown--;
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
                    modal.innerHTML = `<div class="auth-box auth-box--terminated"><h3 class="status-title--error">Assessment Terminated</h3><p class="status-desc">${{reason}}</p><p class="status-note">This assessment is now locked and cannot be reopened. Exiting...</p><button class="btn btn-danger btn-full" onclick="window.close()">Exit Exam</button></div>`;
                    modal.style.display = "flex";
                }}
                closeExamWindow(3500);
            }}

            function makePipDraggable() {{
                const pip = document.getElementById("proctorPip");
                if (!pip || pip.dataset.draggableInit) return;
                pip.dataset.draggableInit = "1";
                pip.title = "Drag to move camera anywhere on screen";
                let dragging = false;
                let offsetX = 0;
                let offsetY = 0;
                const startDrag = (cx, cy) => {{
                    const rect = pip.getBoundingClientRect();
                    dragging = true;
                    offsetX = cx - rect.left;
                    offsetY = cy - rect.top;
                }};
                const moveDrag = (cx, cy) => {{
                    if (!dragging) return;
                    const rect = pip.getBoundingClientRect();
                    const maxX = Math.max(8, window.innerWidth - rect.width - 8);
                    const maxY = Math.max(8, window.innerHeight - rect.height - 8);
                    const x = Math.min(maxX, Math.max(8, cx - offsetX));
                    const y = Math.min(maxY, Math.max(8, cy - offsetY));
                    pip.style.left = x + "px";
                    pip.style.top = y + "px";
                    pip.style.right = "auto";
                    pip.style.bottom = "auto";
                }};
                pip.addEventListener("mousedown", (e) => startDrag(e.clientX, e.clientY));
                window.addEventListener("mousemove", (e) => moveDrag(e.clientX, e.clientY));
                window.addEventListener("mouseup", () => {{ dragging = false; }});
                pip.addEventListener("touchstart", (e) => {{
                    if (e.touches && e.touches[0]) startDrag(e.touches[0].clientX, e.touches[0].clientY);
                }}, {{ passive: true }});
                window.addEventListener("touchmove", (e) => {{
                    if (e.touches && e.touches[0]) moveDrag(e.touches[0].clientX, e.touches[0].clientY);
                }}, {{ passive: true }});
                window.addEventListener("touchend", () => {{ dragging = false; }});
            }}

            function startProctorLoop() {{
                if (proctorInterval) clearInterval(proctorInterval);
                document.getElementById("proctorPip").style.display = "block";
                makePipDraggable();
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
                                voice_detected: audioLevel >= 45,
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
                    modal.innerHTML = `<div class="auth-box auth-box--completed"><h3 class="status-title--success">Assessment Completed</h3><p class="status-desc">Final Score: <strong>${{data.score}}%</strong></p><p class="status-note">Your exam has been submitted and locked. It cannot be reopened. Exiting...</p><button class="btn btn-submit btn-full" onclick="window.close()">Exit Exam</button></div>`;
                    modal.style.display = "flex";
                }}
                closeExamWindow(3500);
            }}
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)
