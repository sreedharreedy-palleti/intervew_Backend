"""
AI Technical Interview - Standalone Dedicated Desktop Client & Installer.
Single unified self-contained executable for Windows.
"""

import os
import sys
import json
import subprocess
import webbrowser
from typing import Optional, List, Dict, Any

try:
    import tkinter as tk
    from tkinter import messagebox
    HAS_TKINTER = True
except Exception:
    HAS_TKINTER = False

# ============================================================================
# CONFIGURATION
# ============================================================================
FRONTEND_URL = (os.getenv("FRONTEND_URL") or "https://aiintervew.netlify.app").rstrip("/")
BACKEND_URL = os.getenv("BACKEND_URL", "https://intervew-backend.onrender.com").rstrip("/")
USER_DATA_DIR = os.path.join(os.path.expandvars(r"%TEMP%"), "HirePulseInterviewProfile")
APP_TITLE = "AI Technical Interview Client"

CHROME_PATHS = [
    os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
]

EDGE_PATHS = [
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
    os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
]

SECURE_FLAGS = [
    "--disable-pinch",
    "--overscroll-history-navigation=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-features=Translate,OptimizationHints,MediaRouter",
    "--autoplay-policy=no-user-gesture-required",
    "--enable-features=WebRTCPeerConnectionWithLocalId",
]

# ============================================================================
# BROWSER DISCOVERY & LAUNCHER
# ============================================================================
def find_browser() -> Optional[str]:
    for path in CHROME_PATHS:
        if os.path.exists(path):
            return path
    for path in EDGE_PATHS:
        if os.path.exists(path):
            return path
    return None


def launch_interview_window(target_url: str):
    browser = find_browser()
    if browser:
        cmd = [
            browser,
            f"--app={target_url}",
            f'--user-data-dir={USER_DATA_DIR}',
            "--start-maximized",
            *SECURE_FLAGS,
        ]
        flags = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        subprocess.Popen(cmd, creationflags=flags)
    else:
        webbrowser.open(target_url)


# ============================================================================
# DESKTOP SHORTCUT CREATOR
# ============================================================================
def create_desktop_shortcut(target_exe: str, target_args: str, shortcut_name: str = "AI Technical Interview") -> bool:
    try:
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.exists(desktop):
            return False

        shortcut_vbs = os.path.join(desktop, "_temp_interview_shortcut.vbs")
        shortcut_path = os.path.join(desktop, f"{shortcut_name}.lnk")

        script = f"""
Set oWS = WScript.CreateObject("WScript.Shell")
sLinkFile = "{shortcut_path}"
Set oLink = oWS.CreateShortcut(sLinkFile)
oLink.TargetPath = "{target_exe}"
oLink.Arguments = "{target_args}"
oLink.Description = "{shortcut_name}"
oLink.Save
"""
        with open(shortcut_vbs, "w") as f:
            f.write(script)

        flags = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        subprocess.run(["cscript", "//nologo", shortcut_vbs], check=True, creationflags=flags)

        if os.path.exists(shortcut_vbs):
            os.remove(shortcut_vbs)
        return True
    except Exception:
        return False


# ============================================================================
# SYSTEM PERMISSIONS & PROCTOR PROFILE PRECONFIGURATION
# ============================================================================
def preconfigure_browser_profile(user_data_dir: str, frontend_url: str) -> bool:
    try:
        default_dir = os.path.join(user_data_dir, "Default")
        os.makedirs(default_dir, exist_ok=True)
        prefs_file = os.path.join(default_dir, "Preferences")

        prefs: Dict[str, Any] = {}
        if os.path.exists(prefs_file):
            try:
                with open(prefs_file, "r", encoding="utf-8") as f:
                    prefs = json.load(f)
            except Exception:
                prefs = {}

        profile = prefs.setdefault("profile", {})
        content_settings = profile.setdefault("content_settings", {})
        exceptions = content_settings.setdefault("exceptions", {})

        clean_url = frontend_url.rstrip("/")
        origins = [
            f"{clean_url},*",
            "https://intervew-backend.onrender.com,*",
            "http://localhost:5173,*",
            "http://localhost:8000,*",
            "http://127.0.0.1:5173,*",
            "http://127.0.0.1:8000,*",
        ]

        permissions_to_grant = [
            "media_stream_camera",
            "media_stream_mic",
            "notifications",
            "popups",
            "automatic_downloads",
            "clipboard",
        ]

        for perm in permissions_to_grant:
            perm_dict = exceptions.setdefault(perm, {})
            for origin in origins:
                perm_dict[origin] = {"setting": 1}

        with open(prefs_file, "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=2)

        return True
    except Exception as exc:
        print(f"[!] Warning: Could not preconfigure profile permissions: {exc}")
        return False


# ============================================================================
# SETUP WIZARD GUI (TKINTER)
# ============================================================================
def prompt_permissions_wizard(app_title: str = "AI Technical Interview Client", exam_type: str = "Technical Simulation & Voice Interview") -> Dict[str, Any]:
    result = {
        "granted": False,
        "camera_mic": True,
        "screen_focus": True,
        "anti_tamper": True,
        "create_shortcut": True,
    }

    if not HAS_TKINTER:
        result["granted"] = True
        return result

    try:
        root = tk.Tk()
        root.title(f"Setup & Permissions - {app_title}")
        root.geometry("540x660")
        root.resizable(False, False)
        root.configure(bg="#0b0f19")

        root.update_idletasks()
        width = 540
        height = 660
        x = (root.winfo_screenwidth() // 2) - (width // 2)
        y = (root.winfo_screenheight() // 2) - (height // 2)
        root.geometry(f"{width}x{height}+{x}+{y}")

        header = tk.Frame(root, bg="#111827", padx=24, pady=18)
        header.pack(fill="x")

        badge = tk.Label(
            header,
            text="AI INTERVIEW PROCTORED SETUP",
            font=("Segoe UI", 9, "bold"),
            fg="#818cf8",
            bg="#1f2937",
            padx=8,
            pady=3,
        )
        badge.pack(anchor="w", pady=(0, 6))

        title_lbl = tk.Label(
            header,
            text=f"{app_title}",
            font=("Segoe UI", 16, "bold"),
            fg="#ffffff",
            bg="#111827",
        )
        title_lbl.pack(anchor="w")

        sub_lbl = tk.Label(
            header,
            text=f"Hardware & System Access Permissions Required for {exam_type}",
            font=("Segoe UI", 10),
            fg="#94a3b8",
            bg="#111827",
        )
        sub_lbl.pack(anchor="w", pady=(2, 0))

        body = tk.Frame(root, bg="#0b0f19", padx=24, pady=16)
        body.pack(fill="both", expand=True)

        intro = tk.Label(
            body,
            text="To ensure an authentic interview simulation, this desktop client requires access to system components:",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#0b0f19",
            wraplength=490,
            justify="left",
        )
        intro.pack(anchor="w", pady=(0, 12))

        cards_frame = tk.Frame(body, bg="#161e2e", padx=14, pady=10, relief="solid", bd=1)
        cards_frame.pack(fill="x", pady=(0, 12))

        permissions_info = [
            ("Voice & Microphone Access", "Real-time speech recognition, response transcription & tone analysis."),
            ("Video & Camera Proctoring", "Face presence detection and single-candidate verification."),
            ("Display & Focus Integrity", "Monitors window focus and prevents secondary screen tampering."),
            ("AI Interview Environment", "Automated prompt playback and multi-stage question evaluation."),
        ]

        for p_title, p_desc in permissions_info:
            p_box = tk.Frame(cards_frame, bg="#161e2e", pady=4)
            p_box.pack(fill="x", anchor="w")
            p_t = tk.Label(p_box, text=p_title, font=("Segoe UI", 9, "bold"), fg="#818cf8", bg="#161e2e")
            p_t.pack(anchor="w")
            p_d = tk.Label(p_box, text=p_desc, font=("Segoe UI", 8), fg="#94a3b8", bg="#161e2e", wraplength=460, justify="left")
            p_d.pack(anchor="w")

        var_cam = tk.BooleanVar(value=True)
        var_focus = tk.BooleanVar(value=True)
        var_shield = tk.BooleanVar(value=True)
        var_shortcut = tk.BooleanVar(value=True)

        chk_frame = tk.Frame(body, bg="#0b0f19")
        chk_frame.pack(fill="x", pady=(4, 8))

        c1 = tk.Checkbutton(
            chk_frame,
            text="Grant Microphone & Camera Permissions",
            variable=var_cam,
            font=("Segoe UI", 9, "bold"),
            fg="#f1f5f9",
            bg="#0b0f19",
            selectcolor="#1e293b",
            activebackground="#0b0f19",
            activeforeground="#818cf8",
        )
        c1.pack(anchor="w", pady=2)

        c2 = tk.Checkbutton(
            chk_frame,
            text="Allow Window Focus & Proctor Monitoring",
            variable=var_focus,
            font=("Segoe UI", 9, "bold"),
            fg="#f1f5f9",
            bg="#0b0f19",
            selectcolor="#1e293b",
            activebackground="#0b0f19",
            activeforeground="#818cf8",
        )
        c2.pack(anchor="w", pady=2)

        c3 = tk.Checkbutton(
            chk_frame,
            text="Enable Real-Time AI Audio Evaluation",
            variable=var_shield,
            font=("Segoe UI", 9, "bold"),
            fg="#f1f5f9",
            bg="#0b0f19",
            selectcolor="#1e293b",
            activebackground="#0b0f19",
            activeforeground="#818cf8",
        )
        c3.pack(anchor="w", pady=2)

        c4 = tk.Checkbutton(
            chk_frame,
            text="Create Desktop Launch Shortcut (.lnk)",
            variable=var_shortcut,
            font=("Segoe UI", 9),
            fg="#94a3b8",
            bg="#0b0f19",
            selectcolor="#1e293b",
            activebackground="#0b0f19",
            activeforeground="#818cf8",
        )
        c4.pack(anchor="w", pady=2)

        footer = tk.Frame(root, bg="#111827", padx=24, pady=16)
        footer.pack(fill="x", side="bottom")

        def on_cancel():
            root.destroy()
            sys.exit(0)

        def on_grant():
            if not var_cam.get() or not var_focus.get() or not var_shield.get():
                msg = "Core system permissions (Camera, Microphone, Integrity Shield) are required to take this AI interview.\n\nDo you want to grant them now?"
                if not messagebox.askyesno("Permissions Required", msg):
                    return
                var_cam.set(True)
                var_focus.set(True)
                var_shield.set(True)

            result["granted"] = True
            result["camera_mic"] = var_cam.get()
            result["screen_focus"] = var_focus.get()
            result["anti_tamper"] = var_shield.get()
            result["create_shortcut"] = var_shortcut.get()
            root.destroy()

        btn_cancel = tk.Button(
            footer,
            text="Cancel",
            command=on_cancel,
            font=("Segoe UI", 9),
            fg="#94a3b8",
            bg="#1e293b",
            activebackground="#334155",
            activeforeground="#ffffff",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
        )
        btn_cancel.pack(side="left")

        btn_confirm = tk.Button(
            footer,
            text="Grant Permissions & Launch Interview",
            command=on_grant,
            font=("Segoe UI", 10, "bold"),
            fg="#ffffff",
            bg="#6366f1",
            activebackground="#4f46e5",
            activeforeground="#ffffff",
            bd=0,
            padx=20,
            pady=8,
            cursor="hand2",
        )
        btn_confirm.pack(side="right")

        root.mainloop()
    except Exception as exc:
        print(f"[!] Headless or non-GUI execution fallback: {exc}")
        result["granted"] = True

    return result


# ============================================================================
# TARGET URL RESOLVER & MAIN ENTRYPOINT
# ============================================================================
def is_port_open(host: str = "127.0.0.1", port: int = 5173, timeout: float = 0.5) -> bool:
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def resolve_target_url(args: List[str]) -> str:
    token = ""
    if len(args) > 1:
        for i, arg in enumerate(args):
            if arg in ("--token", "-t") and i + 1 < len(args):
                token = args[i + 1]
            elif not arg.startswith("-") and len(arg) > 6:
                token = arg

    # 1. If local Vite frontend dev server is active
    if is_port_open("127.0.0.1", 5173):
        if token and token not in ("app", "portal", "direct"):
            return f"http://localhost:5173/interview/{token}?from_app=true"
        return "http://localhost:5173/interview/app?from_app=true"

    # 2. If non-localhost FRONTEND_URL is explicitly configured
    if FRONTEND_URL and "localhost" not in FRONTEND_URL:
        if token and token not in ("app", "portal", "direct"):
            return f"{FRONTEND_URL}/interview/{token}?from_app=true"
        return f"{FRONTEND_URL}/interview/app?from_app=true"

    # 3. Dedicated cloud interview portal (fallback when local server is inactive)
    if token and token not in ("app", "portal", "direct"):
        return f"{BACKEND_URL}/api/v1/interview/session/{token}"
    return f"{BACKEND_URL}/api/v1/interview/download/app"


def main():
    target_url = resolve_target_url(sys.argv)
    silent_mode = any(arg in ("--silent", "-s", "-y", "--yes") for arg in sys.argv)

    if not silent_mode:
        perm_result = prompt_permissions_wizard(app_title=APP_TITLE, exam_type="AI Voice & Simulation Interview")
        if not perm_result.get("granted", False):
            sys.exit(0)
        should_create_shortcut = perm_result.get("create_shortcut", True)
    else:
        should_create_shortcut = True

    preconfigure_browser_profile(USER_DATA_DIR, FRONTEND_URL)

    browser = find_browser()
    if browser and should_create_shortcut:
        shortcut_args = f'--app={target_url} --user-data-dir="{USER_DATA_DIR}" --start-maximized'
        create_desktop_shortcut(browser, shortcut_args, shortcut_name="AI Technical Interview")

    launch_interview_window(target_url)
    sys.exit(0)


if __name__ == "__main__":
    main()
