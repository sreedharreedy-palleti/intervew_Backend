"""
Browser discovery and secure window launcher for AI Interview.
"""

import os
import subprocess
import webbrowser
from typing import Optional, List

try:
    from config import CHROME_PATHS, EDGE_PATHS, SECURE_FLAGS, USER_DATA_DIR
except Exception:
    try:
        from .config import CHROME_PATHS, EDGE_PATHS, SECURE_FLAGS, USER_DATA_DIR
    except Exception:
        import os
        USER_DATA_DIR = os.path.join(os.path.expandvars(r"%TEMP%"), "HirePulseInterviewProfile")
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


def find_browser() -> Optional[str]:
    """
    Finds Google Chrome or Microsoft Edge executable on Windows.
    Prefers Google Chrome; falls back to Microsoft Edge if Chrome is not present.
    """
    for path in CHROME_PATHS:
        if os.path.exists(path):
            return path

    for path in EDGE_PATHS:
        if os.path.exists(path):
            return path

    return None


def launch_interview_window(target_url: str) -> None:
    """
    Launches target interview URL inside a dedicated single application window.
    Uses an isolated profile to prevent interference from other browser windows.
    """
    browser_exe = find_browser()

    if browser_exe:
        cmd: List[str] = [
            browser_exe,
            f"--app={target_url}",
            f"--user-data-dir={USER_DATA_DIR}",
            "--start-maximized",
            *SECURE_FLAGS,
        ]
        subprocess.Popen(cmd)
    else:
        # Fallback to standard system browser
        webbrowser.open(target_url)

