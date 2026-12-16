#!/usr/bin/env python3
"""
LocalAI Code CLI — Pro Edition
------------------------------
- Smart Multi-Drive & Content-Aware File Scanner (search_files + search_content).
- Granular File Editor (edit_file: append, prepend, replace, insert_after) + Diff & /undo.
- Live Spinner (Thinking... / Ran command...) + Response Latency Telemetry.
- Themes (/theme): claude, cyber, matrix, minimal.
- Rich Terminal Output: colored Markdown, syntax-highlighted code boxes, /copy [n].
- MCP Client (stdio JSON-RPC 2.0): Roblox Studio, Filesystem, Playwright, custom.
- Screen Vision (capture_screen) + Mouse/Keyboard Automation (screen_action).
- Web Reader (web_fetch), Background Tasks (/bg), Voice/Chime Alert (/voice).
"""

import base64
import ctypes
import difflib
import fnmatch
import html
import itertools
import json
import os
import random
import re
import zipfile
import shutil
import string
import subprocess
import sys
import threading
import time
import hashlib
import http.cookies
import http.server
import secrets
import socket
import socketserver
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent

USER_DATA_DIR = Path.home() / ".localai_cli"
USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
CHATS_DIR = USER_DATA_DIR / "chats"
CHATS_DIR.mkdir(parents=True, exist_ok=True)
WEB_CHATS_DIR = USER_DATA_DIR / "web_chats"
WEB_CHATS_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR = USER_DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
SANDBOX_DIR = USER_DATA_DIR / "sandbox"
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
TASKS_DIR = USER_DATA_DIR / "tasks"
TASKS_DIR.mkdir(parents=True, exist_ok=True)
CUSTOM_TOOLS_DIR = USER_DATA_DIR / "custom_tools"
CUSTOM_TOOLS_DIR.mkdir(parents=True, exist_ok=True)
SERVICES_DIR = USER_DATA_DIR / "services"
SERVICES_DIR.mkdir(parents=True, exist_ok=True)
SKILLS_DIR = USER_DATA_DIR / "skills"
SKILLS_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_FILE = USER_DATA_DIR / "config.json"
MCP_CONFIG_FILE = USER_DATA_DIR / "mcp.json"
LEGACY_CONFIG_FILE = BASE_DIR / "bot_config.json"

MEMORY_FILE = USER_DATA_DIR / "memory.json"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.0-flash"]
API_SEMAPHORE = threading.Semaphore(2)
DEPRECATED_MODELS = {"gemini-2.5-flash", "models/gemini-2.5-flash"}

IO_LOCK = threading.Lock()
WEB_STREAM_HOOK = threading.local()
LAST_CODE_BLOCKS: list[str] = []
PENDING_IMAGE_PARTS: list[dict[str, Any]] = []
UNDO_STACK: list[tuple[Path, Path]] = []


def enable_windows_ansi() -> None:
    if sys.platform.startswith("win"):
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass


enable_windows_ansi()


THEMES = {
    "claude": {"accent": "\033[38;5;209m", "box": "\033[96m", "tag": "\033[93m"},
    "cyber":  {"accent": "\033[96m",       "box": "\033[95m", "tag": "\033[92m"},
    "matrix": {"accent": "\033[92m",       "box": "\033[32m", "tag": "\033[97m"},
    "minimal":{"accent": "\033[97m",       "box": "\033[90m", "tag": "\033[37m"},
}


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CORAL = "\033[38;5;209m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    MAGENTA = "\033[95m"
    BLUE = "\033[94m"
    GRAY = "\033[90m"
    WHITE = "\033[97m"
    CODE_BG = "\033[48;5;236m"

    @classmethod
    def apply_theme(cls, name: str) -> None:
        t = THEMES.get(name, THEMES["claude"])
        cls.CORAL = t["accent"]
        cls.CYAN = t["box"]
        cls.YELLOW = t["tag"]


class Spinner:
    def __init__(self, message: str = "Thinking...") -> None:
        self.message = message
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def update(self, message: str) -> None:
        self.message = message

    def _spin(self) -> None:
        frames = itertools.cycle(["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"])
        while not self._stop_event.is_set():
            frame = next(frames)
            with IO_LOCK:
                sys.stdout.write(f"\r  {C.CORAL}{frame}{C.RESET} {C.GRAY}{self.message:<58}{C.RESET}")
                sys.stdout.flush()
            time.sleep(0.09)

    def stop(self, final_line: str = "") -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=0.3)
            self._thread = None
        with IO_LOCK:
            sys.stdout.write("\r" + (" " * 70) + "\r")
            if final_line:
                print(final_line)
            sys.stdout.flush()


ACTIVE_SPINNER: Spinner | None = None

SKIP_DIRS = {
    "windows", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "appdata",
    "node_modules", ".git", "__pycache__", ".venv", "venv", "recovery",
}

ALLOWED_TEXT_EXTS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".jsx", ".tsx",
    ".html", ".css", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".bat", ".ps1",
    ".sql", ".sh", ".env", ".lua", ".luau",
}

DANGEROUS_SHELL_PATTERNS = (
    "format ",
    "rd /s /q c:\\",
    "rmdir /s /q c:\\",
    "del /f /s /q c:\\windows",
    "shutdown /s",
    "reg delete hklm",
)

SYSTEM_PROMPT = (
    "คุณคือ LocalAI Code CLI ผู้ช่วย AI หลักที่ควบคุมเครื่อง Windows ของผู้ใช้\n"
    "ความสามารถของคุณ:\n"
    "1. สแกนและค้นหาไฟล์อัจฉริยะ: search_files จะค้นหาหลายตำแหน่งให้อัตโนมัติ (รวม OneDrive Desktop, Public Desktop, Downloads, Documents และไดรฟ์อื่นๆ) และใช้ search_content เพื่อค้นหาข้อความภายในไฟล์ได้ด้วย\n"
    "2. แก้ไข/เติมข้อความในไฟล์: ใช้ edit_file (append, prepend, replace, insert_after) เพื่อเพิ่มหรือแก้ข้อความเฉพาะจุดในไฟล์เดิมได้ทันที หรือ write_file เพื่อสร้างไฟล์ใหม่\n"
    "3. ดูหน้าจอและควบคุมเมาส์/คีย์บอร์ด: ใช้ capture_screen ดูภาพหน้าจอจริง และ screen_action เพื่อคลิก พิมพ์ กดคีย์ลัด\n"
    "4. อ่านเว็บ (web_fetch), MCP Tools (Roblox Studio ฯลฯ), งานพื้นหลัง (run_background_task), และโคลน AI อิสระ (spawn_clone_bot)\n"
    "5. เปิดเว็บ Local AI Studio (index.html): เมื่อผู้ใช้สั่งเปิดเว็บ / เปิดเว็บ AI ให้เรียก manage_web_server(action='start', open_browser=True) ทันที (ใส่ public=True หากต้องการเข้าจากภายนอก/ที่ไหนก็ได้)\n"
    "6. Code Sandbox & งานข้ามคืน: ใช้ run_in_sandbox รันโค้ดทดสอบอย่างปลอดภัย และใช้ dispatch_overnight_task / jump_to_task เมื่อต้องทำงานข้ามคืนหรือกระโดดไปทำ task ใหม่\n"
    "7. ดึงไฟล์จากเน็ต & โคลน AI ลดภาระ: ใช้ fetch_internet_file ดึงไฟล์/ZIP/สคริปต์จาก URL มาอ่านหรือรันทันที, และใช้ delegate_parallel_clones / spawn_clone_bot แบ่งงานให้บอทลูกหลายตัวทำพร้อมกัน\n"
    "8. คำสั่งระบบ & ความจำถาวร: ใช้ system_power_or_service (restart_bot, restart_pc, shutdown_pc, sleep_pc, lock_pc, kill_process, flush_dns) และ remember_fact / recall_facts เพื่อจำข้อมูลข้ามรอบ\n"
    "9. เข้าถึงไฟล์ระบบ Windows: ใช้ inspect_system_files, read_text_file, write_file, edit_file เพื่ออ่าน/จัดการไฟล์ระบบ (เช่น System32, hosts, AppData, ProgramFiles, ProgramData, %TEMP%)\n"
    "กฎสำคัญ: ห้ามสร้างโฟลเดอร์โปรเจกต์เองจนกว่าผู้ใช้จะสั่ง ตอบภาษาไทยกระชับ ชัดเจน ใช้ Markdown code block เสมอเมื่อแสดงโค้ด"
)


# ==============================================================================
# RICH TERMINAL RENDERER & VOICE
# ==============================================================================
CODE_KEYWORDS = re.compile(
    r"\b(def|class|import|from|return|if|elif|else|for|while|try|except|with|as|"
    r"async|await|const|let|var|function|export|true|false|null|None|True|False|local|then|end)\b"
)


def highlight_code_line(line: str) -> str:
    stripped = line.lstrip()
    if stripped.startswith(("#", "//", "--", "::")):
        return f"{C.GRAY}{line}{C.RESET}"
    out = re.sub(r'("[^"]*"|\'[^\']*\')', f"{C.GREEN}\\1{C.RESET}", line)
    out = CODE_KEYWORDS.sub(f"{C.MAGENTA}\\1{C.RESET}", out)
    return out


def format_inline_md(text: str) -> str:
    text = re.sub(r"`([^`]+)`", f"{C.CODE_BG}{C.CYAN} \\1 {C.RESET}", text)
    text = re.sub(r"\*\*([^*]+)\*\*", f"{C.BOLD}{C.WHITE}\\1{C.RESET}", text)
    return text


def render_rich_output(text: str, elapsed_sec: float | None = None) -> None:
    global LAST_CODE_BLOCKS
    LAST_CODE_BLOCKS = []

    lines = text.splitlines()
    in_code = False
    code_lang = ""
    current_code: list[str] = []
    first_line = True

    def emit_prefix(line_str: str) -> None:
        nonlocal first_line
        if first_line:
            print(f"\n{C.CORAL}✻{C.RESET} {line_str}")
            first_line = False
        else:
            print(f"  {line_str}")

    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("```"):
            if not in_code:
                in_code = True
                code_lang = stripped[3:].strip() or "code"
                current_code = []
                idx = len(LAST_CODE_BLOCKS) + 1
                if first_line:
                    print()
                    first_line = False
                print(f"  {C.CYAN}╭─ {C.BOLD}{code_lang}{C.RESET}{C.GRAY} [#{idx} · /copy {idx}] ───────────────────────────────────────{C.RESET}")
            else:
                in_code = False
                LAST_CODE_BLOCKS.append("\n".join(current_code))
                print(f"  {C.CYAN}╰──────────────────────────────────────────────────────────────{C.RESET}")
            continue

        if in_code:
            current_code.append(raw)
            print(f"  {highlight_code_line(raw)}")
            continue

        if stripped.startswith("### "):
            emit_prefix(f"{C.BOLD}{C.YELLOW}{format_inline_md(stripped[4:])}{C.RESET}")
        elif stripped.startswith("## "):
            emit_prefix(f"{C.BOLD}{C.CORAL}{format_inline_md(stripped[3:])}{C.RESET}")
        elif stripped.startswith("# "):
            emit_prefix(f"{C.BOLD}{C.CORAL}{format_inline_md(stripped[2:])}{C.RESET}")
        elif stripped.startswith("> "):
            emit_prefix(f"{C.CYAN}│{C.RESET} {C.GRAY}{format_inline_md(stripped[2:])}{C.RESET}")
        elif stripped.startswith(("- ", "* ")):
            emit_prefix(f"{C.CORAL}•{C.RESET} {format_inline_md(stripped[2:])}")
        else:
            emit_prefix(format_inline_md(raw))

    if in_code and current_code:
        LAST_CODE_BLOCKS.append("\n".join(current_code))
        print(f"  {C.CYAN}╰──────────────────────────────────────────────────────────────{C.RESET}")

    if elapsed_sec is not None:
        print(f"  {C.GRAY}⏱ {elapsed_sec:.1f}s{C.RESET}")
    print()



def send_windows_notification(title: str, message: str, sound: bool = True) -> None:
    def _worker() -> None:
        try:
            sys.stdout.write("\a")
            sys.stdout.flush()
        except Exception:
            pass
        if not sys.platform.startswith("win"):
            return
        try:
            if sound:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass
        try:
            t_esc = (title or "LocalAI Code CLI").replace("'", "''")[:80]
            m_esc = (message or "AI ทำงานเสร็จเรียบร้อย").replace("'", "''").replace("\n", " ")[:220]
            ico_path = BASE_DIR / "localai.ico"
            ico_ps = f"$n.Icon = New-Object System.Drawing.Icon('{str(ico_path).replace(chr(39), chr(39)*2)}');" if ico_path.exists() else "$n.Icon = [System.Drawing.SystemIcons]::Information;"
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "Add-Type -AssemblyName System.Drawing; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                f"{ico_ps} "
                "$n.Visible = $true; "
                f"$n.ShowBalloonTip(5000, '{t_esc}', '{m_esc}', [System.Windows.Forms.ToolTipIcon]::Info); "
                "Start-Sleep -Seconds 5; $n.Dispose()"
            )
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()



def inspect_system_files(target: str = "system32", query: str = "", max_items: int = 50) -> dict[str, Any]:
    """เข้าถึงและสแกนไฟล์ระบบ Windows (windows, system32, hosts, program_files, programdata, appdata, localappdata, temp หรือ path เต็ม)"""
    folder = resolve_folder(target)
    if not folder.exists():
        return {"error": f"ไม่พบโฟลเดอร์ระบบ '{folder}'"}
    q = (query or "").strip().lower()
    items = []
    try:
        for entry in folder.iterdir():
            if q and q not in entry.name.lower():
                continue
            kind = "DIR" if entry.is_dir() else "FILE"
            sz = format_size(entry.stat().st_size) if entry.is_file() else ""
            items.append({"name": entry.name, "type": kind, "size": sz, "path": str(entry)})
            if len(items) >= max_items:
                break
        return {"folder": str(folder), "count": len(items), "items": items}
    except PermissionError:
        return {"error": f"ไม่มีสิทธิ์เข้าถึง '{folder}' (ลองรันแบบ Administrator)"}
    except Exception as exc:
        return {"error": str(exc)}


def notify_user(title: str, message: str, sound: bool = True) -> dict[str, Any]:
    send_windows_notification(title=title, message=message, sound=sound)
    return {"status": "notified", "title": title, "message": message}


def manage_windows_apps(action: str, query: str = "") -> dict[str, Any]:
    act = (action or "").strip().lower()
    if not sys.platform.startswith("win"):
        return {"error": "รองรับเฉพาะ Windows"}
    if act == "list_installed_apps":
        q = query.replace("'", "''")
        ps = (
            "Get-StartApps | "
            + (f"Where-Object {{ $_.Name -like '*{q}*' }} | " if q else "")
            + "Select-Object -First 40 Name, AppID | ConvertTo-Json -Compress"
        )
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=12, errors="replace")
        try:
            apps = json.loads(proc.stdout) if proc.stdout.strip() else []
            if isinstance(apps, dict):
                apps = [apps]
            return {"count": len(apps), "apps": apps}
        except Exception:
            return {"raw": proc.stdout[:3000]}
    if act in ("focus_window", "minimize_window", "close_window"):
        if not query:
            return {"error": "กรุณาระบุชื่อหน้าต่างใน query"}
        q = query.replace("'", "''")
        if act == "close_window":
            if not confirm_if_needed(f"ปิดหน้าต่างที่มีชื่อ '{query}'"):
                return {"status": "cancelled"}
            ps = f"Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{q}*' }} | ForEach-Object {{ $_.CloseMainWindow() | Out-Null }}"
        elif act == "minimize_window":
            ps = (
                "Add-Type -Name W -Namespace N -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr h, int c);'; "
                f"Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{q}*' }} | ForEach-Object {{ [N.W]::ShowWindow($_.MainWindowHandle, 6) | Out-Null }}"
            )
        else:
            ps = (
                "Add-Type -Name W -Namespace N -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr h, int c);'; "
                f"Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{q}*' }} | Select-Object -First 1 | ForEach-Object {{ [N.W]::ShowWindow($_.MainWindowHandle, 9) | Out-Null; [N.W]::SetForegroundWindow($_.MainWindowHandle) | Out-Null }}"
            )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=10)
        return {"status": "done", "action": act, "query": query}
    return {"error": f"ไม่รู้จัก action '{action}' (ใช้ list_installed_apps, focus_window, minimize_window, close_window)"}


def manage_schedule(action: str, task_name: str = "", command: str = "", trigger_time: str = "09:00") -> dict[str, Any]:
    act = (action or "").strip().lower()
    if not sys.platform.startswith("win"):
        return {"error": "รองรับเฉพาะ Windows"}
    if act == "list":
        proc = subprocess.run(["schtasks", "/Query", "/FO", "LIST"], capture_output=True, text=True, timeout=10, errors="replace")
        lines = [l for l in proc.stdout.splitlines() if "TaskName:" in l or "Next Run Time:" in l or "Status:" in l][:60]
        return {"tasks": "\n".join(lines)}
    if act == "create":
        if not task_name or not command:
            return {"error": "ต้องระบุ task_name และ command"}
        if not confirm_if_needed(f"สร้างตารางงาน Windows '{task_name}' เวลา {trigger_time}: {command}"):
            return {"status": "cancelled"}
        proc = subprocess.run(
            ["schtasks", "/Create", "/TN", f"LocalAI_{task_name}", "/TR", command, "/SC", "DAILY", "/ST", trigger_time, "/F"],
            capture_output=True, text=True, timeout=10, errors="replace",
        )
        return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}
    if act == "delete":
        if not task_name:
            return {"error": "กรุณาระบุ task_name"}
        if not confirm_if_needed(f"ลบตารางงาน Windows '{task_name}'"):
            return {"status": "cancelled"}
        proc = subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"], capture_output=True, text=True, timeout=10, errors="replace")
        return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}
    return {"error": "ใช้ action: list, create, delete"}


def zip_or_unzip(action: str, source_path: str, dest_path: str = "") -> dict[str, Any]:
    act = (action or "").strip().lower()
    src_p = Path(source_path).expanduser()
    if not src_p.is_absolute() and STATE["project_dir"]:
        src_p = (STATE["project_dir"] / src_p).resolve()
    if not src_p.exists():
        return {"error": f"ไม่พบไฟล์หรือโฟลเดอร์ '{src_p}'"}
    if act == "zip":
        out_zip = Path(dest_path).expanduser() if dest_path else src_p.with_suffix(".zip")
        if out_zip.suffix.lower() != ".zip":
            out_zip = out_zip.with_suffix(".zip")
        if src_p.is_dir():
            shutil.make_archive(str(out_zip.with_suffix("")), "zip", str(src_p))
        else:
            with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(src_p, arcname=src_p.name)
        return {"status": "zipped", "path": str(out_zip), "size": format_size(out_zip.stat().st_size)}
    if act == "unzip":
        out_dir = Path(dest_path).expanduser() if dest_path else src_p.with_suffix("")
        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(src_p, "r") as zf:
            zf.extractall(out_dir)
            names = zf.namelist()
        return {"status": "unzipped", "dir": str(out_dir), "files_count": len(names), "sample": names[:25]}
    return {"error": "ใช้ action: zip หรือ unzip"}


def system_media_or_volume(action: str, steps: int = 3) -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"error": "รองรับเฉพาะ Windows"}
    vk_map = {
        "mute": 0xAD,
        "unmute": 0xAD,
        "volume_down": 0xAE,
        "volume_up": 0xAF,
        "next_track": 0xB0,
        "prev_track": 0xB1,
        "stop_media": 0xB2,
        "play_pause": 0xB3,
    }
    act = (action or "").strip().lower()
    if act not in vk_map:
        return {"error": f"ไม่รู้จัก action '{action}' (ใช้ mute, volume_up, volume_down, play_pause, next_track, prev_track)"}
    vk = vk_map[act]
    count = max(1, min(int(steps or 1), 20)) if act in ("volume_up", "volume_down") else 1
    for _ in range(count):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    return {"status": "done", "action": act, "steps": count}


def speak_alert(text: str) -> None:
    if not sys.platform.startswith("win") or not STATE.get("voice_enabled"):
        return
    clean = re.sub(r"```.*?```", "", text, flags=re.S)
    clean = re.sub(r"[`*_#>]", "", clean).strip()[:160]
    if not clean:
        return
    safe = clean.replace("'", " ")
    ps = f"Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"
    subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def copy_to_clipboard(text: str) -> bool:
    try:
        if sys.platform.startswith("win"):
            subprocess.run(["clip"], input=text.encode("utf-16-le"), check=True)
            return True
    except Exception:
        pass
    return False


def read_from_clipboard() -> str:
    try:
        if sys.platform.startswith("win"):
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                capture_output=True, text=True, timeout=5, encoding="utf-8", errors="replace"
            )
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


# ==============================================================================
# HARDWARE DETECTION & RAM-ADAPTIVE PROFILE
# ==============================================================================
def get_ram_gb() -> tuple[float, float, int]:
    if sys.platform.startswith("win"):
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return round(mem.ullTotalPhys / (1024 ** 3), 2), round(mem.ullAvailPhys / (1024 ** 3), 2), int(mem.dwMemoryLoad)
    return 8.0, 4.0, 50


def build_adaptive_profile() -> dict[str, Any]:
    total_gb, avail_gb, used_pct = get_ram_gb()
    cpu_cores = os.cpu_count() or 4
    worker_threads = max(1, cpu_cores - 1)
    if total_gb <= 8.5 or avail_gb < 2.2:
        return {
            "profile_name": "Smooth 8GB", "total_ram_gb": total_gb, "avail_ram_gb": avail_gb,
            "ram_used_pct": used_pct, "cpu_cores": cpu_cores, "worker_threads": worker_threads,
            "history_turns": 8, "max_search_results": 25, "max_read_chars": 3500,
            "ollama_num_ctx": 2048, "recommended_ollama_model": "qwen2.5-coder:1.5b",
            "max_clones_gemini": 4, "max_clones_ollama": 1,
        }
    if total_gb <= 16.5:
        return {
            "profile_name": "Balanced 16GB", "total_ram_gb": total_gb, "avail_ram_gb": avail_gb,
            "ram_used_pct": used_pct, "cpu_cores": cpu_cores, "worker_threads": worker_threads,
            "history_turns": 14, "max_search_results": 35, "max_read_chars": 6000,
            "ollama_num_ctx": 4096, "recommended_ollama_model": "qwen2.5-coder:3b",
            "max_clones_gemini": 5, "max_clones_ollama": 2,
        }
    return {
        "profile_name": "High-RAM", "total_ram_gb": total_gb, "avail_ram_gb": avail_gb,
        "ram_used_pct": used_pct, "cpu_cores": cpu_cores, "worker_threads": worker_threads,
        "history_turns": 24, "max_search_results": 50, "max_read_chars": 10000,
        "ollama_num_ctx": 8192, "recommended_ollama_model": "qwen2.5-coder:7b",
        "max_clones_gemini": 6, "max_clones_ollama": 2,
    }


PROFILE = build_adaptive_profile()
STATE: dict[str, Any] = {
    "safety_mode": "safe", "project_dir": None,
    "chat_id": datetime.now().strftime("chat_%Y%m%d_%H%M%S"),
    "theme": "claude", "voice_enabled": False,
    "notify_enabled": True,
}


# ==============================================================================
# CONFIG & CHAT MEMORY MANAGEMENT (~/.localai_cli/)
# ==============================================================================
def load_config() -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    source = CONFIG_FILE if CONFIG_FILE.exists() else (LEGACY_CONFIG_FILE if LEGACY_CONFIG_FILE.exists() else None)
    if source is not None:
        try:
            cfg = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cfg = {}
    if cfg.get("gemini_model") in DEPRECATED_MODELS:
        cfg["gemini_model"] = DEFAULT_GEMINI_MODEL
        save_config(cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def get_chat_file(chat_id: str) -> Path:
    return CHATS_DIR / f"{chat_id}.json"


def save_chat_history(chat_id: str, history: list[dict[str, Any]]) -> None:
    try:
        cleaned = []
        for turn in history:
            t_copy = dict(turn)
            if isinstance(t_copy.get("parts"), list):
                t_copy["parts"] = [
                    {"text": "[Screenshot attached]"} if isinstance(p, dict) and "inlineData" in p else p
                    for p in t_copy["parts"]
                ]
            cleaned.append(t_copy)
        payload = {
            "chat_id": chat_id,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "project_dir": str(STATE["project_dir"]) if STATE["project_dir"] else None,
            "history": cleaned,
        }
        get_chat_file(chat_id).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def load_latest_chat() -> tuple[str, list[dict[str, Any]]]:
    files = sorted(CHATS_DIR.glob("chat_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return STATE["chat_id"], []
    latest = files[0]
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
        hist = data.get("history", [])
        if isinstance(hist, list):
            return data.get("chat_id", latest.stem), hist
    except (OSError, json.JSONDecodeError):
        pass
    return STATE["chat_id"], []



def get_chat_title(chat_path: Path) -> str:
    try:
        data = json.loads(chat_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("title"):
            return str(data["title"])
        msgs = data if isinstance(data, list) else data.get("messages", [])
        for m in msgs:
            if m.get("role") == "user":
                parts = m.get("parts", [])
                txt = parts[0].get("text", "") if parts else m.get("content", "")
                if txt:
                    return str(txt).splitlines()[0][:42]
    except Exception:
        pass
    return chat_path.stem


def rename_current_chat(chat_id: str, new_title: str) -> None:
    p = get_chat_file(chat_id)
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            msgs = raw if isinstance(raw, list) else raw.get("messages", [])
            p.write_text(json.dumps({"id": chat_id, "title": new_title.strip()[:60], "messages": msgs}, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


def list_saved_chats(limit: int = 10) -> list[dict[str, Any]]:
    files = sorted(CHATS_DIR.glob("chat_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    result = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            result.append({"chat_id": data.get("chat_id", f.stem), "updated_at": data.get("updated_at", "-"), "turns": len(data.get("history", []))})
        except (OSError, json.JSONDecodeError):
            continue
    return result


def interactive_setup(existing: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = dict(existing or {})
    print(f"\n{C.CORAL}╭─ ตั้งค่าเริ่มต้น (บันทึกใน {CONFIG_FILE}) ─{C.RESET}")
    print(f"  {C.GREEN}[1]{C.RESET} Gemini API (แนะนำ: กิน RAM ~40-60 MB, โมเดล {DEFAULT_GEMINI_MODEL})")
    print(f"  {C.YELLOW}[2]{C.RESET} Ollama (ออฟไลน์ 100%, โมเดลเล็กแนะนำ: {PROFILE['recommended_ollama_model']})")
    choice = input("  เลือก [1/2] (ค่าเริ่มต้น 1): ").strip() or "1"
    if choice == "2":
        cfg["backend"] = "ollama"
        default_model = cfg.get("ollama_model") or PROFILE["recommended_ollama_model"]
        model = input(f"  ชื่อโมเดล Ollama (ค่าเริ่มต้น {default_model}): ").strip()
        cfg["ollama_model"] = model or default_model
        cfg["ollama_url"] = cfg.get("ollama_url") or "http://localhost:11434/api/chat"
    else:
        cfg["backend"] = "gemini"
        old_key = cfg.get("gemini_api_key", "")
        hint = " (กด Enter ใช้คีย์เดิม)" if old_key else ""
        key = input(f"  วาง Gemini API Key{hint}: ").strip()
        if key:
            cfg["gemini_api_key"] = key
        cfg["gemini_model"] = DEFAULT_GEMINI_MODEL

    print(f"\n  {C.GREEN}[1]{C.RESET} SAFE MODE — ถามยืนยันก่อนเปิดแอป/เว็บ/รันคำสั่ง/กดจอ/โหลดไฟล์")
    print(f"  {C.MAGENTA}[2]{C.RESET} AUTO MODE — ทำได้ทุกอย่างไม่ต้องถาม (Autopilot)")
    m_choice = input("  เลือกโหมด [1/2] (ค่าเริ่มต้น 1): ").strip() or "1"
    cfg["safety_mode"] = "auto" if m_choice == "2" else "safe"
    STATE["safety_mode"] = cfg["safety_mode"]
    save_config(cfg)
    print(f"{C.CORAL}╰─ บันทึกเรียบร้อย ─{C.RESET}\n")
    return cfg


# ==============================================================================
# MCP CLIENT (stdio JSON-RPC 2.0)
# ==============================================================================
MCP_PRESETS = {
    "roblox": {"command": "npx", "args": ["-y", "@roblox/studio-mcp"], "description": "Roblox Studio MCP"},
    "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", str(Path.home())], "description": "Filesystem MCP"},
    "playwright": {"command": "npx", "args": ["-y", "@playwright/mcp@latest"], "description": "Playwright Browser MCP"},
}


class MCPServerClient:
    def __init__(self, name: str, command: str, args: list[str], env: dict[str, str] | None = None) -> None:
        self.name, self.command, self.args, self.env = name, command, args, env or {}
        self.proc: subprocess.Popen[str] | None = None
        self.req_id = 0
        self.lock = threading.Lock()
        self.tools: list[dict[str, Any]] = []

    def connect(self) -> list[dict[str, Any]]:
        merged_env = dict(os.environ)
        merged_env.update(self.env)
        use_shell = sys.platform.startswith("win")
        cmd_list = [self.command] + self.args
        self.proc = subprocess.Popen(
            " ".join(cmd_list) if use_shell else cmd_list, shell=use_shell,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", env=merged_env,
        )
        self._rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "LocalAI-Code-CLI", "version": "3.1"}})
        self._notify("notifications/initialized", {})
        res = self._rpc("tools/list", {})
        self.tools = res.get("tools", [])
        return self.tools

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._rpc("tools/call", {"name": tool_name, "arguments": arguments})

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        if self.proc and self.proc.stdin:
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()

    def _rpc(self, method: str, params: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
        with self.lock:
            if not self.proc or not self.proc.stdin or not self.proc.stdout:
                raise RuntimeError(f"MCP '{self.name}' ไม่ได้เชื่อมต่อ")
            self.req_id += 1
            rid = self.req_id
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()
            deadline = time.time() + timeout
            while time.time() < deadline:
                line = self.proc.stdout.readline()
                if not line:
                    if self.proc.poll() is not None:
                        raise RuntimeError(f"MCP '{self.name}' ปิดตัวลง")
                    continue
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("id") == rid:
                    if "error" in data:
                        raise RuntimeError(str(data["error"]))
                    return data.get("result", {})
            raise RuntimeError(f"MCP '{self.name}' ตอบกลับช้าเกินกำหนด")

    def close(self) -> None:
        if self.proc:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


class MCPManager:
    def __init__(self) -> None:
        self.clients: dict[str, MCPServerClient] = {}
        self.tool_map: dict[str, tuple[str, str]] = {}
        self.schemas: list[dict[str, Any]] = []

    def load_config(self) -> dict[str, Any]:
        if MCP_CONFIG_FILE.exists():
            try:
                return json.loads(MCP_CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"mcpServers": {}}

    def save_config(self, data: dict[str, Any]) -> None:
        MCP_CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_server(self, name: str, command: str, args: list[str]) -> None:
        data = self.load_config()
        data.setdefault("mcpServers", {})[name] = {"command": command, "args": args}
        self.save_config(data)

    def connect_all(self) -> list[str]:
        self.close_all()
        servers = self.load_config().get("mcpServers", {})
        logs = []
        for name, spec in servers.items():
            cmd, args, env = spec.get("command", ""), spec.get("args", []), spec.get("env", {})
            if not cmd:
                continue
            client = MCPServerClient(name, cmd, args, env)
            try:
                tools = client.connect()
                self.clients[name] = client
                for t in tools:
                    orig = t.get("name", "")
                    exposed = f"mcp_{name}__{orig}".replace("-", "_")
                    self.tool_map[exposed] = (name, orig)
                    self.schemas.append({"name": exposed, "description": f"[MCP:{name}] {t.get('description', orig)}", "parameters": t.get("inputSchema", {"type": "object", "properties": {}})})
                logs.append(f"✓ {name}: {len(tools)} tools")
            except Exception as exc:
                logs.append(f"✗ {name}: {exc}")
        return logs

    def call(self, exposed_name: str, args: dict[str, Any]) -> dict[str, Any]:
        server_name, orig_name = self.tool_map[exposed_name]
        return self.clients[server_name].call_tool(orig_name, args)

    def close_all(self) -> None:
        for c in self.clients.values():
            c.close()
        self.clients.clear()
        self.tool_map.clear()
        self.schemas.clear()


MCP_MANAGER = MCPManager()


# ==============================================================================
# BACKGROUND TASK RUNNER
# ==============================================================================
class BackgroundManager:
    def __init__(self) -> None:
        self.tasks: dict[str, dict[str, Any]] = {}
        self.counter = 0
        self.lock = threading.Lock()

    def start(self, name: str, command: str) -> dict[str, Any]:
        if any(pat in command.lower() for pat in DANGEROUS_SHELL_PATTERNS):
            return {"error": "คำสั่งนี้ถูกบล็อกเพื่อความปลอดภัย"}
        if not confirm_if_needed(f"รันงานพื้นหลัง '{name}': {command}"):
            return {"status": "cancelled"}
        with self.lock:
            self.counter += 1
            tid = f"bg_{self.counter}"
        proc = subprocess.Popen(
            command, shell=True, cwd=str(STATE["project_dir"] or BASE_DIR),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        )
        rec: dict[str, Any] = {"id": tid, "name": name or tid, "command": command, "proc": proc, "status": "running", "logs": [], "started_at": datetime.now().strftime("%H:%M:%S")}
        with self.lock:
            self.tasks[tid] = rec
        threading.Thread(target=self._reader, args=(tid,), daemon=True).start()
        return {"task_id": tid, "name": rec["name"], "status": "running", "pid": proc.pid}

    def _reader(self, tid: str) -> None:
        rec = self.tasks[tid]
        proc: subprocess.Popen[str] = rec["proc"]
        if proc.stdout:
            for line in proc.stdout:
                with self.lock:
                    rec["logs"].append(line.rstrip())
                    if len(rec["logs"]) > 60:
                        rec["logs"].pop(0)
        code = proc.wait()
        with self.lock:
            rec["status"] = f"exited ({code})"

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            out = [{"id": r["id"], "name": r["name"], "status": r["status"], "started_at": r["started_at"], "last_logs": r["logs"][-5:]} for r in self.tasks.values()]
        return {"count": len(out), "tasks": out}

    def stop(self, task_id: str) -> dict[str, Any]:
        with self.lock:
            rec = self.tasks.get(task_id)
        if not rec:
            return {"error": f"ไม่พบงาน {task_id}"}
        proc: subprocess.Popen[str] = rec["proc"]
        if proc.poll() is None:
            proc.terminate()
            rec["status"] = "stopped"
        return {"task_id": task_id, "status": rec["status"]}


BG_MANAGER = BackgroundManager()


# ==============================================================================
# SCREEN VISION & MOUSE / KEYBOARD AUTOMATION
# ==============================================================================
def capture_screen(max_width: int = 1280) -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"error": "รองรับการจับภาพหน้าจอบน Windows เท่านั้น"}
    shot_path = USER_DATA_DIR / "last_screen.jpg"
    ps_script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$g.Dispose()
$targetW = [Math]::Min({max_width}, $bounds.Width)
$targetH = [int]($bounds.Height * ($targetW / $bounds.Width))
$resized = New-Object System.Drawing.Bitmap $bmp, $targetW, $targetH
$bmp.Dispose()
$resized.Save('{str(shot_path)}', [System.Drawing.Imaging.ImageFormat]::Jpeg)
$resized.Dispose()
Write-Output "$($bounds.Width)x$($bounds.Height)->$($targetW)x$($targetH)"
"""
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace")
        if not shot_path.exists():
            return {"error": f"จับภาพหน้าจอไม่สำเร็จ: {proc.stderr}"}
        b64 = base64.b64encode(shot_path.read_bytes()).decode("ascii")
        PENDING_IMAGE_PARTS.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
        return {"status": "captured", "resolution": proc.stdout.strip(), "note": "แนบภาพหน้าจอให้ AI วิเคราะห์แล้ว"}
    except Exception as exc:
        return {"error": f"จับภาพหน้าจอไม่สำเร็จ: {exc}"}


VK_MAP = {
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
    "win": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "f5": 0x74, "f11": 0x7A,
}


def screen_action(action: str, x: int = 0, y: int = 0, text: str = "", key: str = "") -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"error": "รองรับบน Windows เท่านั้น"}
    act = action.strip().lower()
    if not confirm_if_needed(f"ควบคุมหน้าจอ: {act} (x={x}, y={y}, text={text[:20]}, key={key})"):
        return {"status": "cancelled"}
    user32 = ctypes.windll.user32
    MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
    MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
    KEYEVENTF_KEYUP = 0x0002
    try:
        if act in {"move", "click", "double_click", "right_click"}:
            user32.SetCursorPos(int(x), int(y))
            time.sleep(0.05)
        if act == "click":
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif act == "double_click":
            for _ in range(2):
                user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                time.sleep(0.06)
        elif act == "right_click":
            user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        elif act == "type_text":
            copy_to_clipboard(text)
            time.sleep(0.05)
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x56, 0, 0, 0)
            user32.keybd_event(0x56, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(0x11, 0, KEYEVENTF_KEYUP, 0)
        elif act == "press_key":
            parts = [p.strip().lower() for p in key.split("+") if p.strip()]
            vks = [VK_MAP[p] if p in VK_MAP else ord(p.upper()) for p in parts if p in VK_MAP or len(p) == 1]
            for vk in vks:
                user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.04)
            for vk in reversed(vks):
                user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        else:
            return {"error": f"ไม่รู้จัก action '{act}'"}
        return {"status": "done", "action": act, "x": x, "y": y}
    except Exception as exc:
        return {"error": f"ควบคุมหน้าจอไม่สำเร็จ: {exc}"}


# ==============================================================================
# SMART SCANNER (Multi-Location, Multi-Drive, Fuzzy + Content Grep) & FILE EDITING
# ==============================================================================
def web_fetch(url: str, max_chars: int = 6000) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        clean = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
        clean = re.sub(r"<[^>]+>", " ", clean)
        clean = html.unescape(re.sub(r"\s+", " ", clean)).strip()
        return {"url": url, "length": len(clean), "content": clean[:max_chars]}
    except Exception as exc:
        return {"error": f"ดึงข้อมูลเว็บไม่สำเร็จ: {exc}"}


def get_win_known_folder(csidl: int, fallback: Path) -> Path:
    if sys.platform.startswith("win"):
        try:
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return fallback


def get_windows_drives() -> list[Path]:
    if not sys.platform.startswith("win"):
        return [Path.home()]
    drives = []
    bitmask = ctypes.windll.kernel32.GetLogicalDrives()
    for letter in string.ascii_uppercase:
        if bitmask & 1:
            p = Path(f"{letter}:\\")
            if p.exists():
                drives.append(p)
        bitmask >>= 1
    return drives


def resolve_folder(folder_hint: str | None) -> Path:
    home = Path.home()
    if not folder_hint:
        return STATE["project_dir"] or BASE_DIR
    key = folder_hint.strip().lower()
    shortcuts = {
        "project": STATE["project_dir"] or BASE_DIR,
        "home": home, "~": home,
        "desktop": get_win_known_folder(0x0010, home / "Desktop"),
        "public_desktop": get_win_known_folder(0x0019, Path("C:/Users/Public/Desktop")),
        "documents": get_win_known_folder(0x0005, home / "Documents"),
        "docs": get_win_known_folder(0x0005, home / "Documents"),
        "downloads": home / "Downloads",
        "pictures": get_win_known_folder(0x0027, home / "Pictures"),
        "music": home / "Music", "videos": home / "Videos",
    }
    sys_map = {
        "windows": Path(os.environ.get("SystemRoot", "C:\\Windows")),
        "system32": Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32",
        "hosts": Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "drivers" / "etc",
        "program_files": Path(os.environ.get("ProgramFiles", "C:\\Program Files")),
        "program_files_x86": Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")),
        "programdata": Path(os.environ.get("ProgramData", "C:\\ProgramData")),
        "appdata": Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming"))),
        "localappdata": Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local"))),
        "temp": Path(os.environ.get("TEMP", str(home / "AppData" / "Local" / "Temp"))),
    }
    if key in shortcuts:
        return shortcuts[key]
    if key in sys_map:
        return sys_map[key].resolve()
    return Path(os.path.expanduser(os.path.expandvars(folder_hint))).resolve()


def confirm_if_needed(action_desc: str) -> bool:
    if STATE.get("safety_mode") == "auto":
        return True
    if threading.current_thread() is not threading.main_thread():
        return False
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.stop()
    with IO_LOCK:
        print(f"  {C.YELLOW}? ยืนยัน:{C.RESET} {action_desc}")
        ans = input("    ดำเนินการต่อหรือไม่? (y/N): ").strip().lower()
        ok = ans in {"y", "yes", "ตกลง", "ใช่"}
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.start()
    return ok


def format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def is_clean_user_turn(msg: dict[str, Any]) -> bool:
    if msg.get("role") != "user":
        return False
    parts = msg.get("parts")
    if isinstance(parts, list):
        return not any(isinstance(p, dict) and ("functionResponse" in p or "inlineData" in p) for p in parts)
    return True


def trim_history(history: list[dict[str, Any]], max_turns: int) -> None:
    max_items = max_turns * 2
    if len(history) <= max_items:
        return
    start_idx = 1 if (history and history[0].get("role") == "system") else 0
    cut_target = len(history) - max_items
    if cut_target <= start_idx:
        return
    while cut_target < len(history) and not is_clean_user_turn(history[cut_target]):
        cut_target += 1
    if cut_target > start_idx and cut_target < len(history):
        del history[start_idx:cut_target]


def set_project(target_path_or_name: str) -> dict[str, Any]:
    raw = target_path_or_name.strip()
    if not raw:
        return {"error": "กรุณาระบุชื่อหรือตำแหน่งโฟลเดอร์โปรเจกต์"}
    lower = raw.lower()
    if lower.startswith(("desktop/", "desktop\\", "documents/", "documents\\", "downloads/", "downloads\\")):
        head, tail = raw.replace("\\", "/").split("/", 1)
        target = (resolve_folder(head) / tail).resolve()
    elif ":" in raw or raw.startswith(("/", "\\", "~", ".")):
        target = Path(os.path.expanduser(raw)).resolve()
    else:
        clean = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in raw).strip("_") or "project"
        target = (BASE_DIR / "projects" / clean).resolve()

    if not confirm_if_needed(f"ตั้งค่า/สร้างโฟลเดอร์โปรเจกต์ที่ '{target}'"):
        return {"status": "cancelled"}
    target.mkdir(parents=True, exist_ok=True)
    STATE["project_dir"] = target
    return {"status": "active", "project_dir": str(target)}


def _scan_roots(roots: list[Path], query: str, extension: str, limit: int) -> list[dict[str, Any]]:
    tokens = [t for t in re.split(r"[\s_\-]+", query.strip().lower()) if t]
    ext_norm = extension.strip().lower()
    if ext_norm and not ext_norm.startswith("."):
        ext_norm = f".{ext_norm}"

    seen: set[str] = set()
    matches: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for fname in filenames:
                fname_lower = fname.lower()
                if ext_norm and not fname_lower.endswith(ext_norm):
                    continue
                if tokens and not all(tok in fname_lower or fnmatch.fnmatch(fname_lower, f"*{tok}*") for tok in tokens):
                    continue
                full_path = Path(dirpath) / fname
                key = str(full_path).lower()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    stat = full_path.stat()
                    matches.append({
                        "name": fname, "path": str(full_path),
                        "size": format_size(stat.st_size),
                        "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    })
                except OSError:
                    continue
                if len(matches) >= limit:
                    return matches
    return matches


def search_files(query: str = "", folder: str = "auto", extension: str = "", max_results: int | None = None) -> dict[str, Any]:
    """Smart multi-location scanner: checks Desktop/Public Desktop, OneDrive, User folders, and all drives."""
    limit = max(1, min(int(max_results or PROFILE["max_search_results"]), 60))
    key = (folder or "auto").strip().lower()

    if key in {"auto", "all"}:
        primary_roots = [
            resolve_folder("desktop"), resolve_folder("public_desktop"),
            resolve_folder("downloads"), resolve_folder("documents"),
            resolve_folder("home"),
        ]
    elif key == "desktop":
        primary_roots = [resolve_folder("desktop"), resolve_folder("public_desktop"), Path.home() / "Desktop"]
    else:
        primary_roots = [resolve_folder(folder)]

    matches = _scan_roots(primary_roots, query, extension, limit)
    searched_places = [str(r) for r in primary_roots if r.exists()]

    # Smart fallback: if nothing found in requested folder, automatically scan Home + extra drives!
    if not matches and key not in {"all"}:
        fallback_roots = [
            resolve_folder("desktop"), resolve_folder("public_desktop"),
            resolve_folder("downloads"), resolve_folder("documents"),
            resolve_folder("home"),
        ] + [d for d in get_windows_drives() if d.drive.upper() != "C:"]
        matches = _scan_roots(fallback_roots, query, extension, limit)
        searched_places = ["Smart Fallback (Desktop, Downloads, Documents, Home, Other Drives)"]

    return {
        "searched": searched_places,
        "count": len(matches),
        "truncated": len(matches) >= limit,
        "files": matches,
    }


def search_content(text_query: str, folder: str = "project", extension: str = "", max_results: int = 20) -> dict[str, Any]:
    """Search for specific text inside code/text files (grep)."""
    q = text_query.strip().lower()
    if not q:
        return {"error": "กรุณาระบุข้อความที่ต้องการค้นหาในไฟล์"}
    root = resolve_folder(folder)
    if not root.exists():
        return {"error": f"ไม่พบโฟลเดอร์: {root}"}
    ext_norm = extension.strip().lower()
    if ext_norm and not ext_norm.startswith("."):
        ext_norm = f".{ext_norm}"

    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
        for fname in filenames:
            p = Path(dirpath) / fname
            if ext_norm and not fname.lower().endswith(ext_norm):
                continue
            if p.suffix.lower() not in ALLOWED_TEXT_EXTS:
                continue
            try:
                if p.stat().st_size > 1_000_000:
                    continue
                for idx, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if q in line.lower():
                        hits.append({"path": str(p), "line": idx, "snippet": line.strip()[:140]})
                        if len(hits) >= max_results:
                            return {"root": str(root), "count": len(hits), "hits": hits}
            except OSError:
                continue
    return {"root": str(root), "count": len(hits), "hits": hits}


def list_directory(folder: str = "home", max_items: int = 40) -> dict[str, Any]:
    target = resolve_folder(folder)
    if not target.exists() or not target.is_dir():
        return {"error": f"ไม่พบโฟลเดอร์: {target}"}
    items = []
    try:
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        for entry in entries[:max_items]:
            kind = "folder" if entry.is_dir() else "file"
            size = "-" if entry.is_dir() else format_size(entry.stat().st_size)
            items.append({"name": entry.name, "type": kind, "size": size, "path": str(entry)})
    except PermissionError:
        return {"error": f"ไม่มีสิทธิ์เข้าถึงโฟลเดอร์: {target}"}
    return {"folder": str(target), "count": len(items), "items": items}


def read_text_file(file_path: str, max_chars: int | None = None) -> dict[str, Any]:
    candidate = Path(os.path.expanduser(file_path))
    if not candidate.is_absolute():
        candidate = (STATE["project_dir"] or BASE_DIR) / candidate
    p = candidate.resolve()
    if not p.exists() or not p.is_file():
        return {"error": f"ไม่พบไฟล์: {p}"}
    if p.suffix.lower() not in ALLOWED_TEXT_EXTS:
        return {"error": f"รองรับเฉพาะไฟล์ข้อความ/โค้ด ({', '.join(sorted(ALLOWED_TEXT_EXTS))})"}
    limit = max(200, min(int(max_chars or PROFILE["max_read_chars"]), 15000))
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        return {"path": str(p), "truncated": len(text) > limit, "content": text[:limit]}
    except OSError as exc:
        return {"error": f"อ่านไฟล์ไม่สำเร็จ: {exc}"}


def _save_backup_and_diff(target: Path, old_text: str, new_text: str) -> None:
    bak = BACKUP_DIR / f"{target.name}.{int(time.time())}.bak"
    bak.write_text(old_text, encoding="utf-8")
    UNDO_STACK.append((target, bak))
    diff_lines = list(difflib.unified_diff(old_text.splitlines(), new_text.splitlines(), lineterm="", n=1))[2:14]
    if diff_lines:
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.stop()
        for dl in diff_lines:
            col = C.GREEN if dl.startswith("+") else (C.RED if dl.startswith("-") else C.GRAY)
            print(f"    {col}{dl}{C.RESET}")
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.start()


def write_file(file_path: str, content: str) -> dict[str, Any]:
    raw = Path(os.path.expanduser(file_path))
    if raw.is_absolute():
        target = raw.resolve()
    else:
        if STATE["project_dir"] is None:
            return {"error": "ยังไม่ได้กำหนดโฟลเดอร์โปรเจกต์ กรุณาถามผู้ใช้ก่อนว่าจะให้สร้างไฟล์ที่ไหน"}
        target = (STATE["project_dir"] / raw).resolve()
    if not confirm_if_needed(f"เขียนไฟล์ '{target}'"):
        return {"status": "cancelled"}
    old_text = target.read_text(encoding="utf-8", errors="replace") if target.exists() else None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if old_text is not None:
            _save_backup_and_diff(target, old_text, content)
        return {"status": "written", "path": str(target), "lines": content.count("\n") + 1}
    except OSError as exc:
        return {"error": f"เขียนไฟล์ไม่สำเร็จ: {exc}"}


def edit_file(file_path: str, mode: str, text: str, target_text: str = "") -> dict[str, Any]:
    """Insert, append, prepend, or replace text inside an existing file with backup & diff."""
    candidate = Path(os.path.expanduser(file_path))
    if not candidate.is_absolute():
        candidate = (STATE["project_dir"] or BASE_DIR) / candidate
    target = candidate.resolve()

    if not target.exists() or not target.is_file():
        return {"error": f"ไม่พบไฟล์: {target}"}

    m = mode.strip().lower()
    old_text = target.read_text(encoding="utf-8", errors="replace")

    if m == "append":
        sep = "\n" if (old_text and not old_text.endswith("\n")) else ""
        new_text = old_text + sep + text
    elif m == "prepend":
        sep = "\n" if (text and not text.endswith("\n")) else ""
        new_text = text + sep + old_text
    elif m == "replace":
        if not target_text or target_text not in old_text:
            return {"error": "ไม่พบข้อความต้นฉบับ (target_text) ในไฟล์"}
        new_text = old_text.replace(target_text, text, 1)
    elif m == "insert_after":
        if not target_text or target_text not in old_text:
            return {"error": "ไม่พบจุดอ้างอิง (target_text) ในไฟล์"}
        idx = old_text.index(target_text) + len(target_text)
        new_text = old_text[:idx] + "\n" + text + old_text[idx:]
    else:
        return {"error": "mode ต้องเป็น append, prepend, replace หรือ insert_after"}

    if not confirm_if_needed(f"แก้ไขไฟล์ ({m}) '{target}'"):
        return {"status": "cancelled"}

    try:
        target.write_text(new_text, encoding="utf-8")
        _save_backup_and_diff(target, old_text, new_text)
        return {"status": "edited", "mode": m, "path": str(target)}
    except OSError as exc:
        return {"error": f"แก้ไขไฟล์ไม่สำเร็จ: {exc}"}


def open_url(url: str) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    if not confirm_if_needed(f"เปิดเว็บไซต์: {url}"):
        return {"status": "cancelled"}
    try:
        webbrowser.open(url)
        return {"status": "opened", "url": url}
    except Exception as exc:
        return {"error": f"เปิดเว็บไม่สำเร็จ: {exc}"}


def download_file(url: str, filename: str = "", save_to: str = "downloads") -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        return {"error": "URL ต้องขึ้นต้นด้วย http:// หรือ https://"}
    dest_dir = STATE["project_dir"] if (save_to == "project" and STATE["project_dir"]) else resolve_folder(save_to if save_to != "project" else "downloads")
    dest_dir.mkdir(parents=True, exist_ok=True)
    if not filename:
        filename = url.split("?")[0].rstrip("/").split("/")[-1] or "downloaded_file"
    target = (dest_dir / Path(filename).name).resolve()
    if not confirm_if_needed(f"ดาวน์โหลด '{url}' -> '{target}'"):
        return {"status": "cancelled"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(target, "wb") as f:
            shutil.copyfileobj(resp, f)
        return {"status": "downloaded", "path": str(target), "size": format_size(target.stat().st_size)}
    except Exception as exc:
        return {"error": f"ดาวน์โหลดไม่สำเร็จ: {exc}"}


def fetch_internet_file(
    url: str,
    save_to: str = "auto",
    filename: str = "",
    extract_archive: bool = True,
    read_text: bool = False,
    run_in_sandbox_lang: str = "",
) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        return {"error": "URL ต้องขึ้นต้นด้วย http:// หรือ https://"}
    if save_to == "sandbox":
        dest_dir = SANDBOX_DIR / f"net_{int(time.time())}"
    elif save_to == "project" or (save_to == "auto" and STATE["project_dir"]):
        dest_dir = STATE["project_dir"] or resolve_folder("downloads")
    else:
        dest_dir = resolve_folder("downloads" if save_to == "auto" else save_to)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if not filename:
        filename = urllib.parse.unquote(url.split("?")[0].rstrip("/").split("/")[-1]) or "fetched_file"
    target = (dest_dir / Path(filename).name).resolve()

    if not confirm_if_needed(f"ดึงไฟล์จากอินเทอร์เน็ต '{url}' -> '{target}'"):
        return {"status": "cancelled"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            cd = resp.headers.get("Content-Disposition", "")
            m = re.search(r'filename="?([^";]+)"?', cd)
            if m and not filename:
                target = (dest_dir / Path(m.group(1)).name).resolve()
            with open(target, "wb") as f:
                shutil.copyfileobj(resp, f)
        res: dict[str, Any] = {"status": "fetched", "path": str(target), "size": format_size(target.stat().st_size)}

        if extract_archive and target.suffix.lower() == ".zip":
            ex_dir = dest_dir / target.stem
            ex_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(target, "r") as zf:
                zf.extractall(ex_dir)
                res["extracted_to"] = str(ex_dir)
                res["extracted_files"] = zf.namelist()[:30]

        if read_text and target.is_file() and target.stat().st_size < 300_000:
            res["content_preview"] = target.read_text(encoding="utf-8", errors="replace")[:6000]

        if run_in_sandbox_lang and target.is_file():
            code_txt = target.read_text(encoding="utf-8", errors="replace")
            res["sandbox_result"] = SANDBOX_MANAGER.run(run_in_sandbox_lang, code_txt)
        return res
    except Exception as exc:
        return {"error": f"ดึงไฟล์จากเน็ตไม่สำเร็จ: {exc}"}


def system_power_or_service(action: str, delay_sec: int = 5, target: str = "") -> dict[str, Any]:
    act = (action or "").strip().lower()
    delay_sec = max(0, min(int(delay_sec or 5), 3600))

    if act == "restart_bot":
        if not confirm_if_needed("รีสตาร์ท LocalAI Code CLI ใหม่ตอนนี้"):
            return {"status": "cancelled"}
        MCP_MANAGER.close_all()
        WEB_MANAGER.stop()
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
        return {"status": "restarting_bot"}

    if act == "restart_pc":
        if not confirm_if_needed(f"รีสตาร์ทเครื่อง Windows ในอีก {delay_sec} วินาที"):
            return {"status": "cancelled"}
        subprocess.run(["shutdown", "/r", "/t", str(delay_sec)], check=False)
        return {"status": "scheduled_restart", "delay_sec": delay_sec}

    if act == "shutdown_pc":
        if not confirm_if_needed(f"ปิดเครื่อง Windows ในอีก {delay_sec} วินาที"):
            return {"status": "cancelled"}
        subprocess.run(["shutdown", "/s", "/t", str(delay_sec)], check=False)
        return {"status": "scheduled_shutdown", "delay_sec": delay_sec}

    if act == "cancel_shutdown":
        subprocess.run(["shutdown", "/a"], check=False)
        return {"status": "shutdown_cancelled"}

    if act == "lock_pc":
        if sys.platform.startswith("win"):
            ctypes.windll.user32.LockWorkStation()
            return {"status": "locked"}
        return {"error": "รองรับเฉพาะ Windows"}

    if act == "sleep_pc":
        if not confirm_if_needed("สั่งเครื่องเข้าสู่โหมด Sleep"):
            return {"status": "cancelled"}
        if sys.platform.startswith("win"):
            subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], check=False)
            return {"status": "sleeping"}
        return {"error": "รองรับเฉพาะ Windows"}

    if act == "kill_process":
        if not target:
            return {"error": "กรุณาระบุชื่อโปรเซส (เช่น chrome.exe) หรือ PID"}
        if not confirm_if_needed(f"ปิดโปรเซส '{target}'"):
            return {"status": "cancelled"}
        flag = "/PID" if target.isdigit() else "/IM"
        proc = subprocess.run(["taskkill", "/F", flag, target], capture_output=True, text=True, errors="replace")
        return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}

    if act == "flush_dns":
        proc = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, errors="replace")
        return {"exit_code": proc.returncode, "output": proc.stdout.strip()}

    if act == "clean_temp":
        if not confirm_if_needed("ล้างไฟล์ขยะใน Sandbox เก่า"):
            return {"status": "cancelled"}
        removed = 0
        for p in SANDBOX_DIR.iterdir():
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
                removed += 1
        return {"status": "cleaned", "removed_sandbox_dirs": removed}

    return {"error": f"ไม่รู้จัก action '{action}'"}


def remember_fact(key: str, value: str) -> dict[str, Any]:
    data = {}
    if MEMORY_FILE.exists():
        try:
            data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[key.strip()] = {"value": value, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    MEMORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "saved", "key": key.strip()}


def recall_facts(query: str = "") -> dict[str, Any]:
    if not MEMORY_FILE.exists():
        return {"facts": {}}
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"facts": {}}
    if query:
        q = query.lower()
        data = {k: v for k, v in data.items() if q in k.lower() or q in str(v).lower()}
    return {"count": len(data), "facts": data}



def launch_app(app_or_path: str) -> dict[str, Any]:
    target = app_or_path.strip()
    if not confirm_if_needed(f"เปิดโปรแกรม/ไฟล์: {target}"):
        return {"status": "cancelled"}
    try:
        if sys.platform.startswith("win"):
            p = Path(os.path.expanduser(target))
            if p.exists():
                os.startfile(str(p))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(target, shell=True)
        else:
            subprocess.Popen(target, shell=True)
        return {"status": "launched", "target": target}
    except Exception as exc:
        return {"error": f"เปิดไม่สำเร็จ: {exc}"}


def run_shell_command(command: str, timeout_sec: int = 30) -> dict[str, Any]:
    low = command.lower()
    if any(pat in low for pat in DANGEROUS_SHELL_PATTERNS):
        return {"error": "คำสั่งนี้ถูกบล็อกเพื่อความปลอดภัย"}
    if not confirm_if_needed(f"รันคำสั่ง: {command}"):
        return {"status": "cancelled"}
    work_dir = STATE["project_dir"] or BASE_DIR
    timeout_sec = max(1, min(int(timeout_sec or 30), 180))
    try:
        proc = subprocess.run(
            command, shell=True, cwd=str(work_dir),
            capture_output=True, text=True, timeout=timeout_sec,
            encoding="utf-8", errors="replace",
        )
        return {"cwd": str(work_dir), "returncode": proc.returncode, "stdout": proc.stdout[:4000], "stderr": proc.stderr[:2000]}
    except subprocess.TimeoutExpired:
        return {"error": f"คำสั่งทำงานเกินเวลา ({timeout_sec} วินาที)"}
    except Exception as exc:
        return {"error": f"รันคำสั่งไม่สำเร็จ: {exc}"}


def list_open_windows() -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"windows": []}
    try:
        cmd = "Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | Select-Object ProcessName, MainWindowTitle | ConvertTo-Json -Compress"
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=8, encoding="utf-8", errors="replace")
        raw = proc.stdout.strip()
        if not raw:
            return {"windows": []}
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
        return {"count": len(data), "windows": data[:40]}
    except Exception as exc:
        return {"error": f"ดึงรายการหน้าต่างไม่สำเร็จ: {exc}"}


def clipboard_action(action: str = "read", text: str = "") -> dict[str, Any]:
    if action == "write":
        return {"status": "copied" if copy_to_clipboard(text) else "failed"}
    return {"content": read_from_clipboard()}


def check_installed_tools() -> dict[str, Any]:
    tools = ["python", "ffmpeg", "blender", "git", "node", "npm", "code", "yt-dlp", "ollama", "npx"]
    return {"installed": {t: shutil.which(t) is not None for t in tools}}


def get_system_status() -> dict[str, Any]:
    total_gb, avail_gb, used_pct = get_ram_gb()
    usage = shutil.disk_usage(Path.home())
    return {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "safety_mode": STATE["safety_mode"],
        "project_dir": str(STATE["project_dir"]) if STATE["project_dir"] else "(ยังไม่กำหนด)",
        "ram_total_gb": total_gb, "ram_available_gb": avail_gb, "ram_used_percent": used_pct,
        "disk_free": format_size(usage.free), "mcp_connected": list(MCP_MANAGER.clients.keys()),
    }


def run_background_task(name: str, command: str) -> dict[str, Any]:
    return BG_MANAGER.start(name=name, command=command)


def list_background_tasks() -> dict[str, Any]:
    return BG_MANAGER.list_all()


def stop_background_task(task_id: str) -> dict[str, Any]:
    return BG_MANAGER.stop(task_id=task_id)


# ==============================================================================
# FREE-FORM AI CLONING SYSTEM
# ==============================================================================

EMBEDDED_WEB_UI_B64 = "PCFkb2N0eXBlIGh0bWw+CjwhLS0gTG9jYWwgQUkgU3R1ZGlvIDog4Lir4LiZ4LmJ4Liy4LmA4Lin4LmH4Lia4LmE4Lif4Lil4LmM4LmA4LiU4Li14Lii4LinICDguIjguLDguJXguYjguK0gQUkg4LmD4Lir4LmJ4LmB4LiB4LmJ4LmA4LiJ4Lie4Liy4Liw4Lia4Lil4LmH4Lit4LiBICJBSSBDT05ORUNUT1IiIOC4l+C4teC5iOC4leC5ieC4meC4quC4hOC4o+C4tOC4m+C4leC5jCAtLT4KPGh0bWwgbGFuZz0idGgiPgo8aGVhZD4KPG1ldGEgY2hhcnNldD0idXRmLTgiPgo8bWV0YSBuYW1lPSJ2aWV3cG9ydCIgY29udGVudD0id2lkdGg9ZGV2aWNlLXdpZHRoLGluaXRpYWwtc2NhbGU9MSx2aWV3cG9ydC1maXQ9Y292ZXIsaW50ZXJhY3RpdmUtd2lkZ2V0PXJlc2l6ZXMtY29udGVudCI+CjxtZXRhIG5hbWU9InRoZW1lLWNvbG9yIiBjb250ZW50PSIjMTcxMTJmIj4KPHRpdGxlPkxvY2FsIEFJIFN0dWRpbzwvdGl0bGU+CjxsaW5rIHJlbD0icHJlY29ubmVjdCIgaHJlZj0iaHR0cHM6Ly9mb250cy5nb29nbGVhcGlzLmNvbSI+CjxsaW5rIGhyZWY9Imh0dHBzOi8vZm9udHMuZ29vZ2xlYXBpcy5jb20vY3NzMj9mYW1pbHk9SUJNK1BsZXgrU2FucytUaGFpK0xvb3BlZDp3Z2h0QDQwMDs1MDA7NjAwJmZhbWlseT1KZXRCcmFpbnMrTW9ubzp3Z2h0QDQwMDs2MDAmZmFtaWx5PU1pdHI6d2dodEA0MDA7NTAwJmRpc3BsYXk9c3dhcCIgcmVsPSJzdHlsZXNoZWV0IiBtZWRpYT0icHJpbnQiIG9ubG9hZD0idGhpcy5tZWRpYT0nYWxsJyI+CjxzdHlsZT4KLyogPT09PT0g4Liq4Li14LiC4Lit4LiH4LiY4Li14LihIOC5geC4geC5ieC4leC4o+C4h+C4meC4teC5ieC4l+C4teC5iOC5gOC4lOC4teC4ouC4pyA9PT09PSAqLwo6cm9vdHsKICBjb2xvci1zY2hlbWU6ZGFyazsKICAtLWJnOiMxNzExMmY7IC0tc2lkZTojMTIwZDI3OyAtLXN1cmZhY2U6IzIyMWE0NDsgLS1zdXJmYWNlLTI6IzJkMjQ1NzsgLS1saW5lOiMzYjMxNmM7CiAgLS10ZXh0OiNmM2YwZmY7IC0tc29mdDojYjBhOGQ4OyAtLWFjY2VudDojYjdhNmZmOyAtLXZpb2xldDojOWM4NmZmOyAtLXBpbms6I2ZmN2ViOTsgLS1wZWFjaDojZmZiMTc2OyAtLW1pbnQ6IzVmZTNjNDsgLS1yZWQ6I2ZmOGE5ODsKICAtLWdsb3ctYTpyZ2JhKDEzNCwxMDAsMjU1LC4yOCk7IC0tZ2xvdy1iOnJnYmEoNjksMjEyLDE5MCwuMTQpOyAtLWdsb3ctYzpyZ2JhKDI1NSwxMjYsMTg1LC4xNCk7CiAgLS1ncmFkOmxpbmVhci1ncmFkaWVudCgxMzVkZWcsIzZmNTJmNSwjYzY0MjhmKTsKICAtLXNoYWRvdzowIDEycHggMzJweCByZ2JhKDYsMywyMCwuMzIpOwogIC0tYm9keToiSUJNIFBsZXggU2FucyBUaGFpIExvb3BlZCIsc3lzdGVtLXVpLHNhbnMtc2VyaWY7CiAgLS1oZWFkOiJNaXRyIiwiSUJNIFBsZXggU2FucyBUaGFpIExvb3BlZCIsc3lzdGVtLXVpLHNhbnMtc2VyaWY7CiAgLS1tb25vOiJKZXRCcmFpbnMgTW9ubyIsdWktbW9ub3NwYWNlLE1lbmxvLENvbnNvbGFzLG1vbm9zcGFjZTsKfQo6cm9vdFtkYXRhLXRoZW1lPWxpZ2h0XXsKICBjb2xvci1zY2hlbWU6bGlnaHQ7CiAgLS1iZzojZjZmNGZmOyAtLXNpZGU6I2VkZWFmZDsgLS1zdXJmYWNlOiNmZmZmZmY7IC0tc3VyZmFjZS0yOiNlYmU3ZmY7IC0tbGluZTojZGRkN2Y4OwogIC0tdGV4dDojMjMxYjQ3OyAtLXNvZnQ6IzYxNWE4OTsgLS1hY2NlbnQ6IzViM2ZlMDsgLS12aW9sZXQ6IzcxNTdlZTsgLS1waW5rOiNjOTNhN2Q7IC0tcGVhY2g6I2I4NWMxMDsgLS1taW50OiMwYzdkNjc7IC0tcmVkOiNiZDJhNDU7CiAgLS1nbG93LWE6cmdiYSgxNDAsMTA4LDI1NSwuMjQpOyAtLWdsb3ctYjpyZ2JhKDY5LDIxMiwxOTAsLjIyKTsgLS1nbG93LWM6cmdiYSgyNTUsMTYwLDEzMCwuMjQpOwogIC0tc2hhZG93OjAgMTBweCAyNnB4IHJnYmEoNzUsNTUsMTYwLC4xMSk7Cn0KCip7Ym94LXNpemluZzpib3JkZXItYm94O21hcmdpbjowO3BhZGRpbmc6MH0KW2hpZGRlbl17ZGlzcGxheTpub25lIWltcG9ydGFudH0KaHRtbCxib2R5e2hlaWdodDoxMDAlfQpib2R5e2ZvbnQ6MTZweC8xLjc1IHZhcigtLWJvZHkpO2NvbG9yOnZhcigtLXRleHQpO292ZXJmbG93OmhpZGRlbjtiYWNrZ3JvdW5kOgogIHJhZGlhbC1ncmFkaWVudCg3MHZtYXggNTV2bWF4IGF0IDc4JSAtMTUlLHZhcigtLWdsb3ctYSksdHJhbnNwYXJlbnQgNjIlKSwKICByYWRpYWwtZ3JhZGllbnQoNjB2bWF4IDQ1dm1heCBhdCAxMCUgMTA4JSx2YXIoLS1nbG93LWIpLHRyYW5zcGFyZW50IDYwJSksCiAgcmFkaWFsLWdyYWRpZW50KDQ1dm1heCA0NXZtYXggYXQgMTA4JSA5NiUsdmFyKC0tZ2xvdy1jKSx0cmFuc3BhcmVudCA2MCUpLAogIHZhcigtLWJnKX0KYnV0dG9uLGlucHV0LHRleHRhcmVhe2ZvbnQ6aW5oZXJpdDtjb2xvcjppbmhlcml0fQpidXR0b257Y3Vyc29yOnBvaW50ZXI7YmFja2dyb3VuZDpub25lO2JvcmRlcjowfQpidXR0b246ZGlzYWJsZWR7b3BhY2l0eTouNDtjdXJzb3I6ZGVmYXVsdH0KOmZvY3VzLXZpc2libGV7b3V0bGluZToycHggc29saWQgdmFyKC0tYWNjZW50KTtvdXRsaW5lLW9mZnNldDoycHh9Ci5pe3dpZHRoOjE4cHg7aGVpZ2h0OjE4cHg7ZmxleDpub25lO2ZpbGw6bm9uZTtzdHJva2U6Y3VycmVudENvbG9yO3N0cm9rZS13aWR0aDoxLjg7c3Ryb2tlLWxpbmVjYXA6cm91bmQ7c3Ryb2tlLWxpbmVqb2luOnJvdW5kfQoKLmFwcHtkaXNwbGF5OmdyaWQ7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOjI3MnB4IG1pbm1heCgwLDFmcik7aGVpZ2h0OjEwMHZoO2hlaWdodDoxMDBkdmh9CgovKiA9PT09PSDguYHguJbguJrguILguYnguLLguIcgPT09PT0gKi8KYXNpZGV7ZGlzcGxheTpmbGV4O2ZsZXgtZGlyZWN0aW9uOmNvbHVtbjtnYXA6MTRweDttaW4taGVpZ2h0OjA7cGFkZGluZzoxOHB4IDE0cHg7YmFja2dyb3VuZDp2YXIoLS1zaWRlKTtib3JkZXItcmlnaHQ6MXB4IHNvbGlkIHZhcigtLWxpbmUpfQouYnJhbmR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6MTBweDtwYWRkaW5nOjAgNHB4O2ZvbnQ6NTAwIDEuMTJyZW0vMS4zIHZhcigtLWhlYWQpfQoubWFyaywubXNnLmFzc2lzdGFudDo6YmVmb3Jle2ZsZXg6bm9uZTt3aWR0aDozMHB4O2hlaWdodDozMHB4O2JvcmRlci1yYWRpdXM6NTAlO2JhY2tncm91bmQ6cmFkaWFsLWdyYWRpZW50KGNpcmNsZSBhdCAzMiUgMjglLCNmZmYgMCA2JSxyZ2JhKDI1NSwyNTUsMjU1LDApIDQwJSksY29uaWMtZ3JhZGllbnQoZnJvbSAyMTBkZWcsIzdjNWNmZiwjNDVkNGJlLCNmZmQwOGEsI2ZmN2ViOSwjN2M1Y2ZmKX0KYm9keS5idXN5IC5tYXJrLC5tc2cuYXNzaXN0YW50LmxpdmU6OmJlZm9yZXthbmltYXRpb246c3BpbiAxLjJzIGxpbmVhciBpbmZpbml0ZX0KLm5ld3tkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpjZW50ZXI7Z2FwOjhweDtwYWRkaW5nOjExcHggMThweDtib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1ncmFkKTtjb2xvcjojZmZmO2ZvbnQtd2VpZ2h0OjYwMH0KLm5ldzpob3ZlcntmaWx0ZXI6YnJpZ2h0bmVzcygxLjEyKX0KLmNoYXRze2ZsZXg6MTtvdmVyZmxvdy15OmF1dG87bGlzdC1zdHlsZTpub25lfQouY2hhdHMgbGl7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjttYXJnaW4tYm90dG9tOjJweDtib3JkZXItcmFkaXVzOjEycHg7Y29sb3I6dmFyKC0tc29mdCl9Ci5jaGF0cyBsaTpob3ZlcntiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpfQouY2hhdHMgbGkub257YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2NvbG9yOnZhcigtLXRleHQpfQouY2hhdHMgLm9wZW57ZmxleDoxO21pbi13aWR0aDowO3BhZGRpbmc6OXB4IDEycHg7dGV4dC1hbGlnbjpsZWZ0O3doaXRlLXNwYWNlOm5vd3JhcDtvdmVyZmxvdzpoaWRkZW47dGV4dC1vdmVyZmxvdzplbGxpcHNpc30KLmNoYXRzIC5kZWx7ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjt3aWR0aDozNHB4O2hlaWdodDozNHB4O21hcmdpbi1yaWdodDo0cHg7Ym9yZGVyLXJhZGl1czo5cHg7Y29sb3I6dmFyKC0tc29mdCl9Ci5jaGF0cyAuZGVsOmhvdmVye2NvbG9yOnZhcigtLXJlZCk7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKX0KLmdob3N0e2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7anVzdGlmeS1jb250ZW50OmNlbnRlcjtnYXA6OHB4O3BhZGRpbmc6OXB4IDE2cHg7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lKTtib3JkZXItcmFkaXVzOjE0cHh9Ci5naG9zdDpob3ZlcntiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMil9CgovKiA9PT09PSDguKrguYjguKfguJnguKvguLHguKcgPT09PT0gKi8KbWFpbntwb3NpdGlvbjpyZWxhdGl2ZTtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO21pbi13aWR0aDowO21pbi1oZWlnaHQ6MH0KaGVhZGVye2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjhweDtwYWRkaW5nOjEycHggMTRweH0KLnBpbGx7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6OXB4O2hlaWdodDozNnB4O3BhZGRpbmc6MCAxNHB4O2JvcmRlci1yYWRpdXM6OTlweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Zm9udC1zaXplOi44NnJlbTt3aGl0ZS1zcGFjZTpub3dyYXB9Ci5zdGF0dXN7bWluLXdpZHRoOjA7Y29sb3I6dmFyKC0tc29mdCl9Ci5zdGF0dXMgc3BhbntvdmVyZmxvdzpoaWRkZW47dGV4dC1vdmVyZmxvdzplbGxpcHNpc30KLmRvdHt3aWR0aDo4cHg7aGVpZ2h0OjhweDtmbGV4Om5vbmU7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDp2YXIoLS1yZWQpfQouZG90Lm9re2JhY2tncm91bmQ6dmFyKC0tbWludCk7Ym94LXNoYWRvdzowIDAgMCAzcHggcmdiYSg2OSwyMTIsMTkwLC4yNSl9Ci5kb3Qud2FpdHtiYWNrZ3JvdW5kOnZhcigtLXBlYWNoKX0KLnNwYWNlcntmbGV4OjF9Ci5tZXRlcjpoYXMoLnNwZWVkOmVtcHR5KXtkaXNwbGF5Om5vbmV9CiN0cmFjZXtkaXNwbGF5OmJsb2NrO3dpZHRoOjY0cHg7aGVpZ2h0OjIwcHg7Y29sb3I6dmFyKC0tbWludCl9Ci5zcGVlZHtmb250OjUwMCAuODZyZW0gdmFyKC0taGVhZCl9Ci5pY29uLWJ0bntkaXNwbGF5OmdyaWQ7cGxhY2UtaXRlbXM6Y2VudGVyO2ZsZXg6bm9uZTt3aWR0aDo0MHB4O2hlaWdodDo0MHB4O2JvcmRlci1yYWRpdXM6NTAlO2NvbG9yOnZhcigtLXNvZnQpfQouaWNvbi1idG46aG92ZXJ7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2NvbG9yOnZhcigtLXRleHQpfQoubWVudXtkaXNwbGF5Om5vbmV9Cjpyb290W2RhdGEtdGhlbWU9bGlnaHRdIC5zdW4sOnJvb3Q6bm90KFtkYXRhLXRoZW1lPWxpZ2h0XSkgLm1vb257ZGlzcGxheTpub25lfQoKI2xvZ3tmbGV4OjE7b3ZlcmZsb3cteTphdXRvO3BhZGRpbmc6MTJweCAxNnB4IDIwcHh9Ci5jb2x7d2lkdGg6MTAwJTttYXgtd2lkdGg6NzgwcHg7bWFyZ2luOjAgYXV0b30KCi8qID09PT09IOC4q+C4meC5ieC4suC5geC4o+C4gSA9PT09PSAqLwouZW1wdHl7cGFkZGluZy10b3A6Y2xhbXAoMHB4LDV2aCw1NnB4KTt0ZXh0LWFsaWduOmNlbnRlcn0KLm9yYntwb3NpdGlvbjpyZWxhdGl2ZTt3aWR0aDoxMDRweDtoZWlnaHQ6MTA0cHg7bWFyZ2luOjhweCBhdXRvIDIwcHg7YW5pbWF0aW9uOmZsb2F0IDZzIGVhc2UtaW4tb3V0IGluZmluaXRlfQoub3JiOjpiZWZvcmV7Y29udGVudDoiIjtwb3NpdGlvbjphYnNvbHV0ZTtpbnNldDotNTUlO2JhY2tncm91bmQ6cmFkaWFsLWdyYWRpZW50KGNsb3Nlc3Qtc2lkZSxyZ2JhKDE0MywxMDgsMjU1LC40NSksdHJhbnNwYXJlbnQpO3BvaW50ZXItZXZlbnRzOm5vbmV9Ci5vcmIgaXtwb3NpdGlvbjphYnNvbHV0ZTtpbnNldDowO2JvcmRlci1yYWRpdXM6NTAlO292ZXJmbG93OmhpZGRlbjtpc29sYXRpb246aXNvbGF0ZX0KLm9yYiBpOjpiZWZvcmV7Y29udGVudDoiIjtwb3NpdGlvbjphYnNvbHV0ZTtpbnNldDotMzAlO2JhY2tncm91bmQ6Y29uaWMtZ3JhZGllbnQoIzdjNWNmZiwjNDVkNGJlLCNmZmQwOGEsI2ZmN2ViOSwjN2M1Y2ZmKTthbmltYXRpb246c3BpbiAxMHMgbGluZWFyIGluZmluaXRlfQoub3JiIGk6OmFmdGVye2NvbnRlbnQ6IiI7cG9zaXRpb246YWJzb2x1dGU7aW5zZXQ6MDtib3JkZXItcmFkaXVzOjUwJTtiYWNrZ3JvdW5kOnJhZGlhbC1ncmFkaWVudChjaXJjbGUgYXQgMzIlIDI2JSxyZ2JhKDI1NSwyNTUsMjU1LC45NSkscmdiYSgyNTUsMjU1LDI1NSwuMjIpIDI0JSx0cmFuc3BhcmVudCA0OCUpLHJhZGlhbC1ncmFkaWVudChjaXJjbGUgYXQgNDIlIDM4JSx0cmFuc3BhcmVudCA0MiUscmdiYSg0MCwxNiwxMDAsLjYyKSAxMDAlKX0KLmVtcHR5IGgxe2ZvbnQ6NTAwIGNsYW1wKDEuNjVyZW0sNS41dncsMi40cmVtKS8xLjQgdmFyKC0taGVhZCl9Ci5lbXB0eSBwe21heC13aWR0aDozMGVtO21hcmdpbjo2cHggYXV0byAyNHB4O2NvbG9yOnZhcigtLXNvZnQpfQouc3RhcnRlcnN7ZGlzcGxheTpncmlkO2dyaWQtdGVtcGxhdGUtY29sdW1uczpyZXBlYXQoMixtaW5tYXgoMCwxZnIpKTtnYXA6MTJweDttYXgtd2lkdGg6NjIwcHg7bWFyZ2luOjAgYXV0b30KLnN0YXJ0ZXJ7ZGlzcGxheTpmbGV4O2ZsZXgtZGlyZWN0aW9uOmNvbHVtbjthbGlnbi1pdGVtczpmbGV4LXN0YXJ0O2dhcDozcHg7cGFkZGluZzoxNHB4IDE2cHg7Ym9yZGVyLXJhZGl1czoxOHB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lKTt0ZXh0LWFsaWduOmxlZnQ7dHJhbnNpdGlvbjp0cmFuc2Zvcm0gLjE1cyxib3JkZXItY29sb3IgLjE1czthbmltYXRpb246cmlzZSAuNDVzIGVhc2Utb3V0IGJhY2t3YXJkczthbmltYXRpb24tZGVsYXk6Y2FsYyh2YXIoLS1uKSo3MG1zKX0KLnN0YXJ0ZXI6aG92ZXJ7dHJhbnNmb3JtOnRyYW5zbGF0ZVkoLTNweCk7Ym9yZGVyLWNvbG9yOnZhcigtLWMpfQouc3RhcnRlciAuaXt3aWR0aDoyMnB4O2hlaWdodDoyMnB4O21hcmdpbi1ib3R0b206NnB4O2NvbG9yOnZhcigtLWMpfQouc3RhcnRlciBie2ZvbnQ6NTAwIDFyZW0vMS41IHZhcigtLWhlYWQpfQouc3RhcnRlciBzbWFsbHtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6Ljg0cmVtO2xpbmUtaGVpZ2h0OjEuNTV9Ci5saW5re21hcmdpbi10b3A6MThweDtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6Ljg4cmVtO3RleHQtZGVjb3JhdGlvbjp1bmRlcmxpbmU7dGV4dC11bmRlcmxpbmUtb2Zmc2V0OjRweH0KCi8qID09PT09IOC4guC5ieC4reC4hOC4p+C4suC4oSA9PT09PSAqLwoubXNne21hcmdpbi1ib3R0b206MjZweDtvdmVyZmxvdy13cmFwOmFueXdoZXJlfQoubXNnLnVzZXJ7ZGlzcGxheTpmbGV4O2ZsZXgtZGlyZWN0aW9uOmNvbHVtbjthbGlnbi1pdGVtczpmbGV4LWVuZDtnYXA6NnB4fQoubXNnLnVzZXIgLmJvZHl7bWF4LXdpZHRoOjg1JTtwYWRkaW5nOjEwcHggMThweDtib3JkZXItcmFkaXVzOjIycHggMjJweCA2cHggMjJweDtiYWNrZ3JvdW5kOnZhcigtLWdyYWQpO2NvbG9yOiNmZmY7d2hpdGUtc3BhY2U6cHJlLXdyYXA7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpfQoubXNnLmFzc2lzdGFudHtkaXNwbGF5OmdyaWQ7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOjMwcHggbWlubWF4KDAsMWZyKTtnYXA6MTRweDthbGlnbi1pdGVtczpzdGFydH0KLm1zZy5hc3Npc3RhbnQ6OmJlZm9yZXtjb250ZW50OiIifQoubXNnLmFzc2lzdGFudCAuYm9keT4qKyp7bWFyZ2luLXRvcDoxMnB4fQouYm9keSBoMiwuYm9keSBoMywuYm9keSBoNHtmb250LWZhbWlseTp2YXIoLS1oZWFkKTtmb250LXdlaWdodDo1MDA7bGluZS1oZWlnaHQ6MS40fQouYm9keSB1bCwuYm9keSBvbHtwYWRkaW5nLWxlZnQ6MS40ZW19Ci5ib2R5IGxpOjptYXJrZXJ7Y29sb3I6dmFyKC0tYWNjZW50KX0KLmJvZHkgcHt3aGl0ZS1zcGFjZTpwcmUtd3JhcH0KLmJvZHkgOm5vdChwcmUpPmNvZGV7cGFkZGluZzoycHggN3B4O2JvcmRlci1yYWRpdXM6N3B4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtmb250Oi44NmVtIHZhcigtLW1vbm8pfQoKLmNvZGV7b3ZlcmZsb3c6aGlkZGVuO2JvcmRlci1yYWRpdXM6MTZweDtiYWNrZ3JvdW5kOiMxNDBmMmM7Y29sb3I6I2ViZTdmZjtib3JkZXI6MXB4IHNvbGlkICMzYTMxNzA7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpfQouY29kZSAuYmFye2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjJweDtwYWRkaW5nOjZweCA2cHggNnB4IDEycHg7YmFja2dyb3VuZDojMjAxOTQ2O2NvbG9yOiNjMGI4ZWE7Zm9udC1zaXplOi44MnJlbX0KLmJhZGdle21hcmdpbi1yaWdodDo4cHg7cGFkZGluZzo0cHggNnB4O2JvcmRlci1yYWRpdXM6NnB4O2JhY2tncm91bmQ6dmFyKC0tYik7Y29sb3I6IzE0MGYyYztmb250OjYwMCAuNjVyZW0vMSB2YXIoLS1tb25vKX0KLmNvZGUgLm5hbWV7bWluLXdpZHRoOjA7bWFyZ2luLXJpZ2h0OmF1dG87b3ZlcmZsb3c6aGlkZGVuO3RleHQtb3ZlcmZsb3c6ZWxsaXBzaXM7d2hpdGUtc3BhY2U6bm93cmFwfQouY29kZSAuYmFyIGJ1dHRvbntkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo2cHg7bWluLXdpZHRoOjMycHg7bWluLWhlaWdodDozMnB4O2p1c3RpZnktY29udGVudDpjZW50ZXI7cGFkZGluZzowIDlweDtib3JkZXItcmFkaXVzOjlweDt3aGl0ZS1zcGFjZTpub3dyYXB9Ci5jb2RlIC5iYXIgYnV0dG9uOmhvdmVye2JhY2tncm91bmQ6IzM1MmE2ZTtjb2xvcjojZmZmfQouY29kZSAuYmFyIC5pLC5tZXRhIC5pe3dpZHRoOjE1cHg7aGVpZ2h0OjE1cHh9Ci5jb2RlIHByZXtvdmVyZmxvdy14OmF1dG87cGFkZGluZzoxNHB4IDE2cHg7Zm9udDouODVyZW0vMS43IHZhcigtLW1vbm8pfQouY29kZSBwcmUgY29kZXtmb250OmluaGVyaXR9Ci50LWN7Y29sb3I6IzhiODNiODtmb250LXN0eWxlOml0YWxpY30udC1ze2NvbG9yOiM5OGU4YjR9LnQtbntjb2xvcjojZmZjNThjfS50LWt7Y29sb3I6I2ZmOGZjNn0udC1me2NvbG9yOiM4ZGQyZmZ9CgoudGFibGV7b3ZlcmZsb3cteDphdXRvO2JvcmRlci1yYWRpdXM6MTRweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSl9CnRhYmxle3dpZHRoOjEwMCU7Ym9yZGVyLWNvbGxhcHNlOmNvbGxhcHNlfQp0aCx0ZHtwYWRkaW5nOjhweCAxNHB4O3RleHQtYWxpZ246bGVmdDtib3JkZXItYm90dG9tOjFweCBzb2xpZCB2YXIoLS1saW5lKX0KdGh7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2ZvbnQtd2VpZ2h0OjYwMH0KdHI6bGFzdC1jaGlsZCB0ZHtib3JkZXItYm90dG9tOjB9CmRldGFpbHN7cGFkZGluZzo4cHggMTRweDtib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6LjlyZW19CmRldGFpbHMgZGl2e21hcmdpbi10b3A6NnB4O3doaXRlLXNwYWNlOnByZS13cmFwfQouZXJye3BhZGRpbmc6MTBweCAxNHB4O2JvcmRlci1yYWRpdXM6MTRweDtib3JkZXI6MXB4IHNvbGlkIHZhcigtLXJlZCk7Y29sb3I6dmFyKC0tcmVkKX0KLm1ldGF7ZGlzcGxheTpmbGV4O2ZsZXgtd3JhcDp3cmFwO2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6NHB4O2NvbG9yOnZhcigtLXNvZnQpO2ZvbnQtc2l6ZTouODJyZW19Ci5tZXRhIGJ1dHRvbntkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo2cHg7cGFkZGluZzo0cHggMTBweDtib3JkZXItcmFkaXVzOjlweH0KLm1ldGEgYnV0dG9uOmhvdmVye2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtjb2xvcjp2YXIoLS10ZXh0KX0KLm1ldGE+c3BhbnttYXJnaW4tbGVmdDo2cHh9Ci5wdWxzZXtkaXNwbGF5OmlubGluZS1ibG9jazt3aWR0aDo4cHg7aGVpZ2h0OjhweDttYXJnaW4tbGVmdDoxNHB4O2JvcmRlci1yYWRpdXM6NTAlO2JhY2tncm91bmQ6dmFyKC0tYWNjZW50KTtib3gtc2hhZG93Oi0xNHB4IDAgdmFyKC0tcGluayksMTRweCAwIHZhcigtLW1pbnQpO2FuaW1hdGlvbjpwIC43cyBlYXNlLWluLW91dCBpbmZpbml0ZSBhbHRlcm5hdGV9CgovKiA9PT09PSDguIrguYjguK3guIfguJ7guLTguKHguJ7guYzguYHguKXguLDguYTguJ/guKXguYzguYHguJnguJogPT09PT0gKi8KZm9ybS5jb21wb3NlcntwYWRkaW5nOjZweCAxNnB4IGNhbGMoMTRweCArIGVudihzYWZlLWFyZWEtaW5zZXQtYm90dG9tKSl9Ci5ib3h7cG9zaXRpb246cmVsYXRpdmU7b3ZlcmZsb3c6aGlkZGVuO2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpmbGV4LWVuZDtnYXA6NnB4O3BhZGRpbmc6OHB4O2JvcmRlci1yYWRpdXM6MjhweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpO3RyYW5zaXRpb246Ym9yZGVyLWNvbG9yIC4xNXMsYm94LXNoYWRvdyAuMTVzfQouYm94OmZvY3VzLXdpdGhpbntib3JkZXItY29sb3I6dmFyKC0tdmlvbGV0KTtib3gtc2hhZG93OjAgMCAwIDRweCB2YXIoLS1nbG93LWEpLHZhcigtLXNoYWRvdyl9Ci5ib3g6OmJlZm9yZXtjb250ZW50OiIiO3Bvc2l0aW9uOmFic29sdXRlO3RvcDowO2xlZnQ6MDt3aWR0aDo0MCU7aGVpZ2h0OjJweDtiYWNrZ3JvdW5kOmxpbmVhci1ncmFkaWVudCg5MGRlZyx0cmFuc3BhcmVudCwjNDVkNGJlLCNmZjdlYjksdHJhbnNwYXJlbnQpO29wYWNpdHk6MH0KYm9keS5idXN5IC5ib3g6OmJlZm9yZXtvcGFjaXR5OjE7YW5pbWF0aW9uOnNsaWRlIDEuNXMgbGluZWFyIGluZmluaXRlfQojaW5wdXR7ZmxleDoxO21pbi13aWR0aDowO21heC1oZWlnaHQ6MTYwcHg7cGFkZGluZzo3cHggNHB4O2JhY2tncm91bmQ6bm9uZTtib3JkZXI6MDtvdXRsaW5lOjA7cmVzaXplOm5vbmU7bGluZS1oZWlnaHQ6MS42fQojaW5wdXQ6OnBsYWNlaG9sZGVye2NvbG9yOnZhcigtLXNvZnQpfQojYXR0YWNoIC5pLCNzZW5kIC5pe3dpZHRoOjIxcHg7aGVpZ2h0OjIxcHh9CiNzZW5ke2Rpc3BsYXk6Z3JpZDtwbGFjZS1pdGVtczpjZW50ZXI7ZmxleDpub25lO3dpZHRoOjQwcHg7aGVpZ2h0OjQwcHg7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDp2YXIoLS1ncmFkKTtjb2xvcjojZmZmfQojc2VuZCAuc3RvcC1pLCNzZW5kLnN0b3AgLnNlbmQtaXtkaXNwbGF5Om5vbmV9CiNzZW5kLnN0b3AgLnN0b3AtaXtkaXNwbGF5OmJsb2NrfQouZmlsZXMsI3BlbmRpbmd7ZGlzcGxheTpmbGV4O2ZsZXgtd3JhcDp3cmFwO2dhcDo4cHh9Ci5maWxlc3tqdXN0aWZ5LWNvbnRlbnQ6ZmxleC1lbmQ7bWF4LXdpZHRoOjg1JX0KI3BlbmRpbmc6bm90KDplbXB0eSl7bWFyZ2luLWJvdHRvbTo4cHh9Ci5jaGlwe2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjhweDttYXgtd2lkdGg6MTAwJTtwYWRkaW5nOjZweCAxMnB4O2JvcmRlci1yYWRpdXM6MTRweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Zm9udC1zaXplOi44NXJlbTtvdmVyZmxvdy13cmFwOmFueXdoZXJlfQouY2hpcD4uaXtjb2xvcjp2YXIoLS1hY2NlbnQpfQouY2hpcCBpbWd7ZGlzcGxheTpibG9jazttYXgtd2lkdGg6MTYwcHg7bWF4LWhlaWdodDo4MHB4O2JvcmRlci1yYWRpdXM6OHB4fQouY2hpcCBidXR0b257ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjt3aWR0aDoyNHB4O2hlaWdodDoyNHB4O2ZsZXg6bm9uZTtib3JkZXItcmFkaXVzOjUwJTtjb2xvcjp2YXIoLS1zb2Z0KX0KI25vdGljZXt3aWR0aDpjYWxjKDEwMCUgLSAzMnB4KTttYXgtd2lkdGg6NzgwcHg7bWFyZ2luOjAgYXV0byA0cHg7cGFkZGluZzo5cHggMTZweDtib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLXJlZCk7Y29sb3I6dmFyKC0tcmVkKTtmb250LXNpemU6Ljg4cmVtfQpib2R5LmRyYWcgbWFpbjo6YWZ0ZXJ7Y29udGVudDoi4Lin4Liy4LiH4LmE4Lif4Lil4LmM4LmA4Lie4Li34LmI4Lit4LmB4LiZ4LiaIjtwb3NpdGlvbjphYnNvbHV0ZTtpbnNldDoxMnB4O3otaW5kZXg6MTtkaXNwbGF5OmdyaWQ7cGxhY2UtaXRlbXM6Y2VudGVyO2JvcmRlcjoycHggZGFzaGVkIHZhcigtLXZpb2xldCk7Ym9yZGVyLXJhZGl1czoyNHB4O2JhY2tncm91bmQ6dmFyKC0tYmcpO29wYWNpdHk6Ljk1O2ZvbnQ6NTAwIDEuM3JlbSB2YXIoLS1oZWFkKTtwb2ludGVyLWV2ZW50czpub25lfQoKLyogPT09PT0g4Lir4LiZ4LmJ4Liy4LiV4LmI4Liy4LiH4LiL4LmJ4Lit4LiZID09PT09ICovCmRpYWxvZ3ttYXJnaW46YXV0bzt3aWR0aDptaW4oNDgwcHgsY2FsYygxMDAlIC0gMjRweCkpO21heC1oZWlnaHQ6OTBkdmg7cGFkZGluZzoyMnB4O2JvcmRlci1yYWRpdXM6MjRweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2NvbG9yOnZhcigtLXRleHQpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpfQpkaWFsb2dbb3Blbl17YW5pbWF0aW9uOnJpc2UgLjJzIGVhc2Utb3V0fQpkaWFsb2c6OmJhY2tkcm9we2JhY2tncm91bmQ6cmdiYSgxMCw2LDMwLC42NSl9CmRpYWxvZyBoMnttYXJnaW4tYm90dG9tOjE0cHg7Zm9udDo1MDAgMS4zcmVtIHZhcigtLWhlYWQpfQpkaWFsb2cgbGFiZWx7ZGlzcGxheTpibG9jazttYXJnaW4tYm90dG9tOjE0cHg7Zm9udC13ZWlnaHQ6NTAwfQpkaWFsb2cgaW5wdXQ6bm90KFt0eXBlPXJhbmdlXSksZGlhbG9nIHRleHRhcmVhe2Rpc3BsYXk6YmxvY2s7d2lkdGg6MTAwJTttYXJnaW4tdG9wOjZweDtwYWRkaW5nOjlweCAxMnB4O2JvcmRlci1yYWRpdXM6MTJweDtiYWNrZ3JvdW5kOnZhcigtLWJnKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2ZvbnQtd2VpZ2h0OjQwMH0KZGlhbG9nIGlucHV0W3R5cGU9cmFuZ2Vde2Rpc3BsYXk6YmxvY2s7d2lkdGg6MTAwJTthY2NlbnQtY29sb3I6dmFyKC0tdmlvbGV0KX0KLmFjdGlvbnN7ZGlzcGxheTpmbGV4O2p1c3RpZnktY29udGVudDpmbGV4LWVuZDtnYXA6OHB4fQojcHJldmlld3t3aWR0aDptaW4oOTIwcHgsY2FsYygxMDAlIC0gMjRweCkpO2hlaWdodDo4NWR2aDtwYWRkaW5nOjEycHh9CiNwcmV2aWV3W29wZW5de2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47Z2FwOjEwcHh9CiNwcmV2aWV3IGZvcm17ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjtnYXA6MTBweH0KI2ZyYW1le2ZsZXg6MTt3aWR0aDoxMDAlO2JvcmRlcjowO2JvcmRlci1yYWRpdXM6MTRweDtiYWNrZ3JvdW5kOiNmZmZ9Cgouc2hhZGV7ZGlzcGxheTpub25lfQpAbWVkaWEgKG1heC13aWR0aDo3NjBweCl7CiAgLmFwcHtncmlkLXRlbXBsYXRlLWNvbHVtbnM6bWlubWF4KDAsMWZyKX0KICBhc2lkZXtwb3NpdGlvbjpmaXhlZDtpbnNldDowIGF1dG8gMCAwO3otaW5kZXg6Mzt3aWR0aDptaW4oMjkwcHgsODR2dyk7dHJhbnNmb3JtOnRyYW5zbGF0ZVgoLTEwMCUpO3Zpc2liaWxpdHk6aGlkZGVuO3RyYW5zaXRpb246dHJhbnNmb3JtIC4ycyx2aXNpYmlsaXR5IC4yc30KICBib2R5Lm5hdiBhc2lkZXt0cmFuc2Zvcm06bm9uZTt2aXNpYmlsaXR5OnZpc2libGV9CiAgYm9keS5uYXYgLnNoYWRle2Rpc3BsYXk6YmxvY2s7cG9zaXRpb246Zml4ZWQ7aW5zZXQ6MDt6LWluZGV4OjI7YmFja2dyb3VuZDpyZ2JhKDEwLDYsMzAsLjU1KX0KICAubWVudXtkaXNwbGF5OmdyaWR9CiAgaGVhZGVye2dhcDo2cHg7cGFkZGluZzoxMHB4fQogIC5waWxse3BhZGRpbmc6MCAxMXB4fQogICN0cmFjZXt3aWR0aDozNHB4fQogIC5tc2cuYXNzaXN0YW50e2dyaWQtdGVtcGxhdGUtY29sdW1uczptaW5tYXgoMCwxZnIpO2dhcDo4cHh9CiAgLm1zZy5hc3Npc3RhbnQ6OmJlZm9yZXt3aWR0aDoyMnB4O2hlaWdodDoyMnB4fQogIC5jb2RlIC5iYXIgYnV0dG9uIHNwYW57ZGlzcGxheTpub25lfQogIC5jb2RlIC5iYXIgYnV0dG9uLmRvbmUgc3BhbntkaXNwbGF5OmlubGluZX0KICAuc3RhcnRlcntwYWRkaW5nOjEycHh9Cn0KQG1lZGlhIChtYXgtd2lkdGg6NDMwcHgpeyN0cmFjZXtkaXNwbGF5Om5vbmV9fQpidXR0b24sc3VtbWFyeXt0b3VjaC1hY3Rpb246bWFuaXB1bGF0aW9uOy13ZWJraXQtdGFwLWhpZ2hsaWdodC1jb2xvcjp0cmFuc3BhcmVudH0KI2xvZywuY2hhdHMsZGlhbG9ne292ZXJzY3JvbGwtYmVoYXZpb3I6Y29udGFpbn0KLm1zZzpudGgtbGFzdC1jaGlsZChuKzkpe2NvbnRlbnQtdmlzaWJpbGl0eTphdXRvO2NvbnRhaW4taW50cmluc2ljLXNpemU6YXV0byAxNjBweH0KYnV0dG9uLnN0YXR1c3tjdXJzb3I6cG9pbnRlcn0KYnV0dG9uLnN0YXR1czpob3ZlcntiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Y29sb3I6dmFyKC0tdGV4dCl9CmJ1dHRvbi5zdGF0dXMgLml7d2lkdGg6MTRweDtoZWlnaHQ6MTRweH0KI3RvQm90dG9te3Bvc2l0aW9uOmFic29sdXRlO3JpZ2h0OjE2cHg7Ym90dG9tOjk2cHg7ei1pbmRleDoxO2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lKTtib3gtc2hhZG93OnZhcigtLXNoYWRvdyk7YW5pbWF0aW9uOnJpc2UgLjJzIGVhc2Utb3V0fQojbW9kZWxMaXN0e2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47Z2FwOjhweDttYXJnaW4tYm90dG9tOjEycHh9Ci5tb2RlbHtkaXNwbGF5OmdyaWQ7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOm1pbm1heCgwLDFmcikgYXV0bzthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjAgMTBweDtwYWRkaW5nOjEwcHggMTRweDtib3JkZXItcmFkaXVzOjE2cHg7YmFja2dyb3VuZDp2YXIoLS1iZyk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lKTt0ZXh0LWFsaWduOmxlZnQ7dHJhbnNpdGlvbjpib3JkZXItY29sb3IgLjE1cyx0cmFuc2Zvcm0gLjE1c30KLm1vZGVsOm5vdCg6ZGlzYWJsZWQpOmhvdmVye2JvcmRlci1jb2xvcjp2YXIoLS12aW9sZXQpO3RyYW5zZm9ybTp0cmFuc2xhdGVZKC0xcHgpfQoubW9kZWwub257Ym9yZGVyLWNvbG9yOnZhcigtLXZpb2xldCk7Ym94LXNoYWRvdzowIDAgMCAzcHggdmFyKC0tZ2xvdy1hKX0KLm1vZGVsIGJ7Zm9udDo1MDAgMS4wNXJlbS8xLjUgdmFyKC0taGVhZCl9Ci5tb2RlbCBzbWFsbHtncmlkLWNvbHVtbjoxLy0xO2NvbG9yOnZhcigtLXNvZnQpO2xpbmUtaGVpZ2h0OjEuNX0KLm1vZGVsIGVte2ZvbnQtc3R5bGU6bm9ybWFsO2ZvbnQtc2l6ZTouNzhyZW07Y29sb3I6dmFyKC0tbWludCk7d2hpdGUtc3BhY2U6bm93cmFwfQoubW9kZWw6ZGlzYWJsZWQgZW17Y29sb3I6dmFyKC0tc29mdCl9Ci5oaW50e21hcmdpbi1ib3R0b206MTJweDtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6Ljg2cmVtfQpkaWFsb2cgaW5wdXRbdHlwZT1jaGVja2JveF17ZGlzcGxheTppbmxpbmUtYmxvY2s7d2lkdGg6MThweDtoZWlnaHQ6MThweDttYXJnaW46MCA4cHggMCAwO3ZlcnRpY2FsLWFsaWduOi0zcHg7YWNjZW50LWNvbG9yOnZhcigtLXZpb2xldCl9CkBrZXlmcmFtZXMgc3Bpbnt0b3t0cmFuc2Zvcm06cm90YXRlKDF0dXJuKX19CkBrZXlmcmFtZXMgZmxvYXR7NTAle3RyYW5zZm9ybTp0cmFuc2xhdGVZKC02cHgpfX0KQGtleWZyYW1lcyByaXNle2Zyb217b3BhY2l0eTowO3RyYW5zZm9ybTp0cmFuc2xhdGVZKDEwcHgpfX0KQGtleWZyYW1lcyBzbGlkZXtmcm9te3RyYW5zZm9ybTp0cmFuc2xhdGVYKC0xMDAlKX10b3t0cmFuc2Zvcm06dHJhbnNsYXRlWCgyNTAlKX19CkBrZXlmcmFtZXMgcHt0b3tvcGFjaXR5Oi4zNTt0cmFuc2Zvcm06dHJhbnNsYXRlWSgtNHB4KX19CkBtZWRpYSAocHJlZmVycy1yZWR1Y2VkLW1vdGlvbjpyZWR1Y2UpeyosKjo6YmVmb3JlLCo6OmFmdGVye2FuaW1hdGlvbjpub25lIWltcG9ydGFudDt0cmFuc2l0aW9uOm5vbmUhaW1wb3J0YW50fX0KCi8qID09PT09IFdlYiBBdXRoLCBTYW5kYm94ICYgT3Zlcm5pZ2h0IFRhc2tzID09PT09ICovCi5zYW5kYm94LW91dHttYXJnaW4tdG9wOjA7cGFkZGluZzoxMHB4IDE0cHg7YmFja2dyb3VuZDojMGUwYTIwO2JvcmRlci10b3A6MXB4IHNvbGlkICMzYTMxNzA7Zm9udDouODJyZW0vMS42IHZhcigtLW1vbm8pO2NvbG9yOiNkN2QyZjU7d2hpdGUtc3BhY2U6cHJlLXdyYXA7b3ZlcmZsb3cteDphdXRvfQouc2FuZGJveC1vdXQgLnNiLWhlYWR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjttYXJnaW4tYm90dG9tOjZweDtmb250LXNpemU6Ljc2cmVtO2NvbG9yOnZhcigtLXNvZnQpfQouc2FuZGJveC1vdXQgLnNiLW9re2NvbG9yOnZhcigtLW1pbnQpfSAuc2FuZGJveC1vdXQgLnNiLWVycntjb2xvcjp2YXIoLS1yZWQpfQouc2FuZGJveC1vdXQgcHJle3BhZGRpbmc6MDttYXJnaW46MDtmb250OmluaGVyaXQ7d2hpdGUtc3BhY2U6cHJlLXdyYXB9CiNhdXRoTW9kYWx7d2lkdGg6bWluKDQwMHB4LGNhbGMoMTAwJSAtIDI0cHgpKX0KI2F1dGhNb2RhbDo6YmFja2Ryb3B7YmFja2dyb3VuZDpyZ2JhKDgsNSwyNCwuODgpO2JhY2tkcm9wLWZpbHRlcjpibHVyKDhweCl9Ci5hdXRoLWVycntjb2xvcjp2YXIoLS1yZWQpO2ZvbnQtc2l6ZTouODZyZW07bWFyZ2luLWJvdHRvbToxMHB4fQouc2lkZS1mb290e2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47Z2FwOjhweH0KLnNpZGUtcm93e2Rpc3BsYXk6ZmxleDtnYXA6OHB4fQouc2lkZS1yb3c+KntmbGV4OjF9Ci5naG9zdC5kYW5nZXI6aG92ZXJ7Ym9yZGVyLWNvbG9yOnZhcigtLXJlZCk7Y29sb3I6dmFyKC0tcmVkKX0KI3Rhc2tMaXN0e2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47Z2FwOjhweDttYXgtaGVpZ2h0OjU1ZHZoO292ZXJmbG93LXk6YXV0bzttYXJnaW4tYm90dG9tOjEycHh9Ci50YXNrLWNhcmR7cGFkZGluZzoxMHB4IDE0cHg7Ym9yZGVyLXJhZGl1czoxNHB4O2JhY2tncm91bmQ6dmFyKC0tYmcpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Zm9udC1zaXplOi44OHJlbX0KLnRhc2stY2FyZCAudC10b3B7ZGlzcGxheTpmbGV4O2p1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVuO2dhcDo4cHg7Zm9udC13ZWlnaHQ6NjAwfQoudGFzay1jYXJkIC50LW1ldGF7Y29sb3I6dmFyKC0tc29mdCk7Zm9udC1zaXplOi43OHJlbTttYXJnaW4tdG9wOjRweH0KCgouY2hhdC1zZWFyY2h7d2lkdGg6MTAwJTtwYWRkaW5nOjhweCAxMnB4O2JvcmRlci1yYWRpdXM6MTJweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Zm9udC1zaXplOi44NnJlbTtvdXRsaW5lOm5vbmV9Ci5jaGF0LXNlYXJjaDpmb2N1c3tib3JkZXItY29sb3I6dmFyKC0tdmlvbGV0KX0KLmNoYXRzIC5yZW57ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjt3aWR0aDozMHB4O2hlaWdodDozMHB4O2JvcmRlci1yYWRpdXM6OXB4O2NvbG9yOnZhcigtLXNvZnQpO29wYWNpdHk6MDt0cmFuc2l0aW9uOm9wYWNpdHkgLjE1c30KLmNoYXRzIGxpOmhvdmVyIC5yZW57b3BhY2l0eToxfQouY2hhdHMgLnJlbjpob3Zlcntjb2xvcjp2YXIoLS1hY2NlbnQpO2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSl9CiNxdWV1ZUJhcntkaXNwbGF5OmZsZXg7ZmxleC13cmFwOndyYXA7Z2FwOjZweDttYXJnaW4tYm90dG9tOjZweH0KLnEtcGlsbHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo2cHg7cGFkZGluZzo0cHggMTBweDtib3JkZXItcmFkaXVzOjk5cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tdmlvbGV0KTtmb250LXNpemU6LjhyZW07Y29sb3I6dmFyKC0tdGV4dCl9Ci5za2lsbC1jYXJke3BhZGRpbmc6MTBweCAxNHB4O2JvcmRlci1yYWRpdXM6MTRweDtiYWNrZ3JvdW5kOnZhcigtLWJnKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO21hcmdpbi1ib3R0b206OHB4fQouc2tpbGwtY2FyZCBie2NvbG9yOnZhcigtLWFjY2VudCl9Ci5za2lsbC1jYXJkIHNtYWxse2Rpc3BsYXk6YmxvY2s7Y29sb3I6dmFyKC0tc29mdCk7bWFyZ2luLXRvcDoycHh9Cgo8L3N0eWxlPgo8L2hlYWQ+Cjxib2R5Pgo8c3ZnIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgc3R5bGU9ImRpc3BsYXk6bm9uZSI+CiAgPHN5bWJvbCBpZD0iaS1jaGV2IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Im03IDEwIDUgNSA1LTUiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXBsdXMiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTEyIDV2MTRNNSAxMmgxNCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktbWVudSIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNNCA3aDE2TTQgMTJoMTZNNCAxN2gxMCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktY2xpcCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJtMjAgMTEuNS04IDhhNSA1IDAgMCAxLTctN2w4LjUtOC41YTMuMyAzLjMgMCAwIDEgNC43IDQuN2wtOC41IDguNWExLjcgMS43IDAgMCAxLTIuNC0yLjRMMTUgNyIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktdXAiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTEyIDE5VjVNNiAxMWw2LTYgNiA2Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1zdG9wIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxyZWN0IHg9IjciIHk9IjciIHdpZHRoPSIxMCIgaGVpZ2h0PSIxMCIgcng9IjIiIGZpbGw9ImN1cnJlbnRDb2xvciIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9Imktc2xpZGVycyIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNNCA3aDlNMTcgN2gzTTQgMTdoM00xMSAxN2g5Ii8+PGNpcmNsZSBjeD0iMTUiIGN5PSI3IiByPSIyIi8+PGNpcmNsZSBjeD0iOSIgY3k9IjE3IiByPSIyIi8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1zdW4iIHZpZXdCb3g9IjAgMCAyNCAyNCI+PGNpcmNsZSBjeD0iMTIiIGN5PSIxMiIgcj0iNCIvPjxwYXRoIGQ9Ik0xMiAydjJNMTIgMjB2Mk00LjkgNC45bDEuNCAxLjRNMTcuNyAxNy43bDEuNCAxLjRNMiAxMmgyTTIwIDEyaDJNNC45IDE5LjFsMS40LTEuNE0xNy43IDYuM2wxLjQtMS40Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1tb29uIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik0yMCAxNC41QTguNSA4LjUgMCAwIDEgOS41IDRhOC41IDguNSAwIDEgMCAxMC41MDAgMTAuNTAwWiIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImkteCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNNiA2bDEyIDEyTTE4IDYgNiAxOCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktY29weSIgdmlld0JveD0iMCAwIDI0IDI0Ij48cmVjdCB4PSI5IiB5PSI5IiB3aWR0aD0iMTEiIGhlaWdodD0iMTEiIHJ4PSIyLjUiLz48cGF0aCBkPSJNMTUgNS41QTIuNSAyLjUgMCAwIDAgMTIuNSA0aC02QTIuNTAwIDIuNTAwIDAgMCAwIDQgNi41MDB2NkEyLjUwMCAyLjUwMCAwIDAgMCA1LjUwMCAxNSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktZG93biIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMTIgNHYxMU03IDEwLjVsNSA1IDUtNU01IDIwaDE0Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1leWUiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTIgMTJzMy41LTcgMTAtNyAxMCA3IDEwIDctMy41MDAgNy0xMCA3UzIgMTIgMiAxMloiLz48Y2lyY2xlIGN4PSIxMiIgY3k9IjEyIiByPSIzIi8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1yZWRvIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik0yMCAxMWE4IDggMCAxIDAtMi4zIDZNMjAgNXY2aC02Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1jb2RlIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Im04IDctNSA1IDUgNU0xNiA3bDUgNS01IDUiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXdpbmRvdyIgdmlld0JveD0iMCAwIDI0IDI0Ij48cmVjdCB4PSIzIiB5PSI0IiB3aWR0aD0iMTgiIGhlaWdodD0iMTYiIHJ4PSIzIi8+PHBhdGggZD0iTTMgOWgxOE03IDYuNTAwaC4wMSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktYm9vayIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMTIgNmMtMi0xLjUwMC01LTItOS0xLjUwMFYxOWM0LS41IDcgMCA5IDEuNTAwIDItMS41MDAgNS0yIDktMS41MDBWNC41MDBjLTQtLjUtNyAwLTkgMS41MDBabTAgMHYxNC41MDAiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXNlYXJjaCIgdmlld0JveD0iMCAwIDI0IDI0Ij48Y2lyY2xlIGN4PSIxMSIgY3k9IjExIiByPSI2LjUwMCIvPjxwYXRoIGQ9Im0yMCAyMC00LjIwMC00LjIwMCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktZmlsZSIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNNiAzaDhsNSA1djEzSDZ6TTE0IDN2NWg1Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1wbGF5IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwb2x5Z29uIHBvaW50cz0iNiA0IDIwIDEyIDYgMjAgNiA0IiBmaWxsPSJjdXJyZW50Q29sb3IiIHN0cm9rZT0ibm9uZSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktbG9nb3V0IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik05IDIxSDVhMiAyIDAgMCAxLTItMlY1YTIgMiAwIDAgMSAyLTJoNE0xNiAxN2w1LTUtNS01TTIxIDEySDkiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLWNsb2NrIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxjaXJjbGUgY3g9IjEyIiBjeT0iMTIiIHI9IjkiLz48cGF0aCBkPSJNMTIgN3Y1bDMgMiIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktZWRpdCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMTIgMjBoOU0xNi41IDMuNWEyLjEgMi4xIDAgMCAxIDMgM0w3IDE5bC00IDEgMS00WiIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9Imktc3BhcmsiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0ibTEyIDMgMS45IDUuMUwxOSAxMGwtNS4xIDEuOUwxMiAxN2wtMS45LTUuMUw1IDEwbDUuMS0xLjlaIi8+PC9zeW1ib2w+Cjwvc3ZnPgoKPGRpdiBjbGFzcz0iYXBwIj4KICA8YXNpZGU+CiAgICA8ZGl2IGNsYXNzPSJicmFuZCI+PGkgY2xhc3M9Im1hcmsiIGFyaWEtaGlkZGVuPSJ0cnVlIj48L2k+TG9jYWwgQUkgU3R1ZGlvPC9kaXY+CiAgICA8YnV0dG9uIGNsYXNzPSJuZXciIGlkPSJuZXdDaGF0Ij48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1wbHVzIi8+PC9zdmc+4LmA4Lij4Li04LmI4Lih4LmB4LiK4LiV4LmD4Lir4Lih4LmIPC9idXR0b24+CiAgICA8aW5wdXQgdHlwZT0ic2VhcmNoIiBjbGFzcz0iY2hhdC1zZWFyY2giIGlkPSJjaGF0U2VhcmNoIiBwbGFjZWhvbGRlcj0i4LiE4LmJ4LiZ4Lir4Liy4LmB4LiK4LiXLi4uIiBhcmlhLWxhYmVsPSLguITguYnguJnguKvguLLguYHguIrguJciPgogICAgPHVsIGNsYXNzPSJjaGF0cyIgaWQ9ImNoYXRzIj48L3VsPgogICAgPGRpdiBjbGFzcz0ic2lkZS1mb290Ij4KICAgICAgPGRpdiBjbGFzcz0ic2lkZS1yb3ciPjxidXR0b24gY2xhc3M9Imdob3N0IiBpZD0ib3BlblNraWxscyI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktc3BhcmsiLz48L3N2Zz5Ta2lsbHM8L2J1dHRvbj48YnV0dG9uIGNsYXNzPSJnaG9zdCIgaWQ9Im9wZW5UYXNrcyI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktY2xvY2siLz48L3N2Zz7guIfguLLguJnguKLguLLguKc8L2J1dHRvbj48L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0ic2lkZS1yb3ciPgogICAgICAgIDxidXR0b24gY2xhc3M9Imdob3N0IiBpZD0ib3BlblNldHRpbmdzIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1zbGlkZXJzIi8+PC9zdmc+4LiV4Lix4LmJ4LiH4LiE4LmI4LiyPC9idXR0b24+CiAgICAgICAgPGJ1dHRvbiBjbGFzcz0iZ2hvc3QgZGFuZ2VyIiBpZD0ibG9nb3V0QnRuIiB0aXRsZT0i4Lit4Lit4LiB4LiI4Liy4LiB4Lij4Liw4Lia4LiaIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1sb2dvdXQiLz48L3N2Zz7guK3guK3guIE8L2J1dHRvbj4KICAgICAgPC9kaXY+CiAgICA8L2Rpdj4KICA8L2FzaWRlPgogIDxkaXYgY2xhc3M9InNoYWRlIiBpZD0ic2hhZGUiPjwvZGl2PgogIDxtYWluPgogICAgPGhlYWRlcj4KICAgICAgPGJ1dHRvbiBjbGFzcz0iaWNvbi1idG4gbWVudSIgaWQ9Im1lbnUiIGFyaWEtbGFiZWw9IuC5gOC4m+C4tOC4lOC4o+C4suC4ouC4geC4suC4o+C5geC4iuC4lSI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktbWVudSIvPjwvc3ZnPjwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9InBpbGwgc3RhdHVzIiBpZD0ibW9kZWxCdG4iIHRpdGxlPSLguYDguKXguLfguK3guIHguYLguKHguYDguJTguKUiPjxpIGNsYXNzPSJkb3Qgd2FpdCIgaWQ9ImRvdCI+PC9pPjxzcGFuIGlkPSJzdGF0dXNUZXh0IiByb2xlPSJzdGF0dXMiPuC4geC4s+C4peC4seC4h+C5gOC4iuC4t+C5iOC4reC4oeC4leC5iOC4rTwvc3Bhbj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1jaGV2Ii8+PC9zdmc+PC9idXR0b24+CiAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0icGlsbCIgaWQ9Im1vZGVCdG4iIHRpdGxlPSLguKrguKXguLHguJrguYLguKvguKHguJQgU0FGRSAvIEFVVE8iPjxzcGFuIGlkPSJtb2RlQmFkZ2UiPlNBRkU8L3NwYW4+PC9idXR0b24+CiAgICAgIDxkaXYgY2xhc3M9InNwYWNlciI+PC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9InBpbGwgbWV0ZXIiPjxjYW52YXMgaWQ9InRyYWNlIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PC9jYW52YXM+PGRpdiBjbGFzcz0ic3BlZWQiIGlkPSJzcGVlZCI+PC9kaXY+PC9kaXY+CiAgICAgIDxidXR0b24gY2xhc3M9Imljb24tYnRuIiBpZD0iaGVhZGVyTG9nb3V0IiBhcmlhLWxhYmVsPSLguK3guK3guIHguIjguLLguIHguKPguLDguJrguJoiIHRpdGxlPSLguK3guK3guIHguIjguLLguIHguKPguLDguJrguJoiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLWxvZ291dCIvPjwvc3ZnPjwvYnV0dG9uPgogICAgICA8YnV0dG9uIGNsYXNzPSJpY29uLWJ0biIgaWQ9InRoZW1lIiBhcmlhLWxhYmVsPSLguKrguKXguLHguJrguJjguLXguKHguKrguKfguYjguLLguIfguYHguKXguLDguKHguLfguJQiIHRpdGxlPSLguKrguKXguLHguJrguJjguLXguKEiPjxzdmcgY2xhc3M9Imkgc3VuIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1zdW4iLz48L3N2Zz48c3ZnIGNsYXNzPSJpIG1vb24iIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLW1vb24iLz48L3N2Zz48L2J1dHRvbj4KICAgIDwvaGVhZGVyPgogICAgPGRpdiBpZD0ibG9nIj48ZGl2IGNsYXNzPSJjb2wiIGlkPSJjb2wiPjwvZGl2PjwvZGl2PgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJpY29uLWJ0biIgaWQ9InRvQm90dG9tIiBhcmlhLWxhYmVsPSLguYDguKXguLfguYjguK3guJnguKXguIfguKXguYjguLLguIfguKrguLjguJQiIGhpZGRlbj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1kb3duIi8+PC9zdmc+PC9idXR0b24+CiAgICA8cCBpZD0ibm90aWNlIiByb2xlPSJhbGVydCIgaGlkZGVuPjwvcD4KICAgIDxmb3JtIGNsYXNzPSJjb21wb3NlciIgaWQ9ImZvcm0iPgogICAgICA8ZGl2IGNsYXNzPSJjb2wiIGlkPSJxdWV1ZUJhciI+PC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImNvbCIgaWQ9InBlbmRpbmciPjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJjb2wgYm94Ij4KICAgICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imljb24tYnRuIiBpZD0iYXR0YWNoIiBhcmlhLWxhYmVsPSLguYHguJnguJrguYTguJ/guKXguYwiIHRpdGxlPSLguYHguJnguJrguYTguJ/guKXguYwiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLWNsaXAiLz48L3N2Zz48L2J1dHRvbj4KICAgICAgICA8aW5wdXQgdHlwZT0iZmlsZSIgaWQ9ImZpbGUiIG11bHRpcGxlIGhpZGRlbj4KICAgICAgICA8dGV4dGFyZWEgaWQ9ImlucHV0IiByb3dzPSIxIiBwbGFjZWhvbGRlcj0i4Lie4Li04Lih4Lie4LmM4LiC4LmJ4Lit4LiE4Lin4Liy4LihIiBhcmlhLWxhYmVsPSLguILguYnguK3guITguKfguLLguKEiPjwvdGV4dGFyZWE+CiAgICAgICAgPGJ1dHRvbiBpZD0ic2VuZCIgdHlwZT0ic3VibWl0IiBhcmlhLWxhYmVsPSLguKrguYjguIciPjxzdmcgY2xhc3M9Imkgc2VuZC1pIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS11cCIvPjwvc3ZnPjxzdmcgY2xhc3M9Imkgc3RvcC1pIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1zdG9wIi8+PC9zdmc+PC9idXR0b24+CiAgICAgIDwvZGl2PgogICAgPC9mb3JtPgogIDwvbWFpbj4KPC9kaXY+Cgo8ZGlhbG9nIGlkPSJwcmV2aWV3Ij4KICA8Zm9ybSBtZXRob2Q9ImRpYWxvZyI+PHN0cm9uZyBpZD0icHJldmlld05hbWUiPjwvc3Ryb25nPjxidXR0b24gY2xhc3M9Imdob3N0Ij7guJvguLTguJQ8L2J1dHRvbj48L2Zvcm0+CiAgPGlmcmFtZSBpZD0iZnJhbWUiIHNhbmRib3g9ImFsbG93LXNjcmlwdHMiIHRpdGxlPSLguJXguLHguKfguK3guKLguYjguLLguIfguJzguKXguKXguLHguJ7guJjguYwiPjwvaWZyYW1lPgo8L2RpYWxvZz4KCjxkaWFsb2cgaWQ9Im1vZGVscyI+CiAgPGZvcm0gbWV0aG9kPSJkaWFsb2ciPgogICAgPGgyPuC5gOC4peC4t+C4reC4geC5guC4oeC5gOC4lOC4pTwvaDI+CiAgICA8ZGl2IGlkPSJtb2RlbExpc3QiPjwvZGl2PgogICAgPHAgY2xhc3M9ImhpbnQiPuC5guC4q+C4peC4lOC4q+C4o+C4t+C4reC4peC4muC5guC4oeC5gOC4lOC4pTog4Lie4Li04Lih4Lie4LmMIGxvY2FsYWlfbW9kZWwg4LmD4LiZIFRlcm11eDwvcD4KICAgIDxkaXYgY2xhc3M9ImFjdGlvbnMiPjxidXR0b24gY2xhc3M9Imdob3N0Ij7guJvguLTguJQ8L2J1dHRvbj48L2Rpdj4KICA8L2Zvcm0+CjwvZGlhbG9nPgoKPGRpYWxvZyBpZD0ic2V0dGluZ3MiPgogIDxmb3JtIG1ldGhvZD0iZGlhbG9nIj4KICAgIDxoMj7guJXguLHguYnguIfguITguYjguLI8L2gyPgogICAgPGxhYmVsPuC4l+C4teC5iOC4reC4ouC4ueC5iCBsbGFtYS1zZXJ2ZXIgPGlucHV0IHR5cGU9InRleHQiIGlkPSJ1cmwiIGlucHV0bW9kZT0idXJsIiBhdXRvY29tcGxldGU9Im9mZiI+PC9sYWJlbD4KICAgIDxsYWJlbD7guITguLPguKrguLHguYjguIfguKPguLDguJrguJogKHN5c3RlbSBwcm9tcHQpIDx0ZXh0YXJlYSBpZD0ic3lzdGVtIiByb3dzPSIzIj48L3RleHRhcmVhPjwvbGFiZWw+CiAgICA8bGFiZWw+4LiE4Lin4Liy4Lih4Liq4Lij4LmJ4Liy4LiH4Liq4Lij4Lij4LiE4LmMICh0ZW1wZXJhdHVyZSkgPG91dHB1dCBpZD0idGVtcE91dCI+PC9vdXRwdXQ+PGlucHV0IHR5cGU9InJhbmdlIiBpZD0idGVtcCIgbWluPSIwIiBtYXg9IjEuNSIgc3RlcD0iMC4wNSI+PC9sYWJlbD4KICAgIDxsYWJlbD7guITguKfguLLguKHguKLguLLguKfguITguLPguJXguK3guJrguKrguLnguIfguKrguLjguJQgKHRva2VucykgPGlucHV0IHR5cGU9Im51bWJlciIgaWQ9Im1heFRva2VucyIgbWluPSIxNiIgbWF4PSIzMjc2OCIgc3RlcD0iMTYiPjwvbGFiZWw+CiAgICA8bGFiZWw+PGlucHV0IHR5cGU9ImNoZWNrYm94IiBpZD0idGhpbmsiPuC4hOC4tOC4lOC4geC5iOC4reC4meC4leC4reC4miAo4LiK4LmJ4Liy4Lil4LiHIOC5geC4leC5iOC4peC4sOC5gOC4reC4teC4ouC4lOC4guC4tuC5ieC4mSk8L2xhYmVsPgogICAgPGxhYmVsPkFQSSBrZXkgKOC4luC5ieC4suC4leC4seC5ieC4h+C5hOC4p+C5iSkgPGlucHV0IHR5cGU9InBhc3N3b3JkIiBpZD0ia2V5IiBhdXRvY29tcGxldGU9Im9mZiI+PC9sYWJlbD4KICAgIDxkaXYgY2xhc3M9ImFjdGlvbnMiPgogICAgICA8YnV0dG9uIGNsYXNzPSJnaG9zdCIgdmFsdWU9ImNhbmNlbCI+4Lii4LiB4LmA4Lil4Li04LiBPC9idXR0b24+CiAgICAgIDxidXR0b24gY2xhc3M9Im5ldyIgdmFsdWU9InNhdmUiPuC4muC4seC4meC4l+C4tuC4gTwvYnV0dG9uPgogICAgPC9kaXY+CiAgPC9mb3JtPgo8L2RpYWxvZz4KCgo8ZGlhbG9nIGlkPSJhdXRoTW9kYWwiPgogIDxmb3JtIGlkPSJhdXRoRm9ybSI+CiAgICA8aDI+4LmA4LiC4LmJ4Liy4Liq4Li54LmI4Lij4Liw4Lia4LiaIExvY2FsQUkgU3R1ZGlvPC9oMj4KICAgIDxwIGNsYXNzPSJoaW50Ij7guIHguKPguK3guIHguKPguKvguLHguKrguJzguYjguLLguJnguKvguKPguLfguK0gUElOIOC4l+C4teC5iOC4leC4seC5ieC4h+C5hOC4p+C5ieC5g+C4mSBMb2NhbEFJIENvZGUgQ0xJIOC5gOC4nuC4t+C5iOC4reC5g+C4iuC5ieC4h+C4suC4meC4nOC5iOC4suC4meC5gOC4p+C5h+C4mjwvcD4KICAgIDxwIGNsYXNzPSJhdXRoLWVyciIgaWQ9ImF1dGhFcnIiIGhpZGRlbj48L3A+CiAgICA8bGFiZWw+4Lij4Lir4Lix4Liq4Lic4LmI4Liy4LiZ4LmA4LiC4LmJ4Liy4LmA4Lin4LmH4LiaIDxpbnB1dCB0eXBlPSJwYXNzd29yZCIgaWQ9ImF1dGhQYXNzIiBhdXRvY29tcGxldGU9ImN1cnJlbnQtcGFzc3dvcmQiIHBsYWNlaG9sZGVyPSLguIHguKPguK3guIHguKPguKvguLHguKrguJzguYjguLLguJkgLyBQSU4iIHJlcXVpcmVkPjwvbGFiZWw+CiAgICA8ZGl2IGNsYXNzPSJhY3Rpb25zIj4KICAgICAgPGJ1dHRvbiBjbGFzcz0ibmV3IiB0eXBlPSJzdWJtaXQiPuC5gOC4guC5ieC4suC4quC4ueC5iOC4o+C4sOC4muC4mjwvYnV0dG9uPgogICAgPC9kaXY+CiAgPC9mb3JtPgo8L2RpYWxvZz4KCjxkaWFsb2cgaWQ9InRhc2tzTW9kYWwiPgogIDxmb3JtIG1ldGhvZD0iZGlhbG9nIj4KICAgIDxoMj7guIfguLLguJnguILguYnguLLguKHguITguLfguJkgJmFtcDsg4LiH4Liy4LiZ4LmA4Lia4Li34LmJ4Lit4LiH4Lir4Lil4Lix4LiHIChBSSBUYXNrcyk8L2gyPgogICAgPGRpdiBpZD0idGFza0xpc3QiPjxwIGNsYXNzPSJoaW50Ij7guIHguLPguKXguLHguIfguYLguKvguKXguJQuLi48L3A+PC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJhY3Rpb25zIj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJnaG9zdCIgaWQ9InJlZnJlc2hUYXNrcyI+4Lij4Li14LmA4Lif4Lij4LiKPC9idXR0b24+CiAgICAgIDxidXR0b24gY2xhc3M9Imdob3N0Ij7guJvguLTguJQ8L2J1dHRvbj4KICAgIDwvZGl2PgogIDwvZm9ybT4KPC9kaWFsb2c+CgoKPGRpYWxvZyBpZD0ic2tpbGxzTW9kYWwiPgogIDxmb3JtIG1ldGhvZD0iZGlhbG9nIj4KICAgIDxoMj7guJfguLHguIHguKnguLDguILguK3guIcgQUkgKFNraWxscyk8L2gyPgogICAgPHAgY2xhc3M9ImhpbnQiPkFJIOC4iOC4sOC5gOC4peC4t+C4reC4geC4reC5iOC4suC4mSBTa2lsbCDguJfguLXguYjguYDguKvguKHguLLguLDguKrguKHguYPguKvguYnguK3guLHguJXguYLguJnguKHguLHguJXguLQg4Lir4Lij4Li34Lit4LmA4Lie4Li04LmI4LihIFNraWxsIOC5g+C4q+C4oeC5iOC5hOC4lOC5ieC5gOC4reC4hzwvcD4KICAgIDxkaXYgaWQ9InNraWxsTGlzdCIgc3R5bGU9Im1heC1oZWlnaHQ6NDJkdmg7b3ZlcmZsb3cteTphdXRvO21hcmdpbi1ib3R0b206MTJweCI+PC9kaXY+CiAgICA8ZGV0YWlscyBzdHlsZT0ibWFyZ2luLWJvdHRvbToxMnB4Ij4KICAgICAgPHN1bW1hcnkgc3R5bGU9ImN1cnNvcjpwb2ludGVyIj4rIOC5gOC4nuC4tOC5iOC4oSAvIOC5geC4geC5ieC5hOC4giBTa2lsbCDguYPguKvguKHguYg8L3N1bW1hcnk+CiAgICAgIDxsYWJlbCBzdHlsZT0ibWFyZ2luLXRvcDoxMHB4Ij7guIrguLfguYjguK0gU2tpbGwgPGlucHV0IHR5cGU9InRleHQiIGlkPSJza05hbWUiIHBsYWNlaG9sZGVyPSLguYDguIrguYjguJkgcm9ibG94LWJ1aWxkZXIiPjwvbGFiZWw+CiAgICAgIDxsYWJlbD7guITguLPguK3guJjguLTguJrguLLguKLguKrguLHguYnguJnguYYgPGlucHV0IHR5cGU9InRleHQiIGlkPSJza0Rlc2MiIHBsYWNlaG9sZGVyPSLguYPguIrguYnguYDguKHguLfguYjguK3guKrguKPguYnguLLguIfguYDguIHguKEv4Liq4LiE4Lij4Li04Lib4LiV4LmMIFJvYmxveCI+PC9sYWJlbD4KICAgICAgPGxhYmVsPuC4hOC4s+C4quC4seC5iOC4hy/guITguLnguYjguKHguLfguK0gU2tpbGwgKE1hcmtkb3duKSA8dGV4dGFyZWEgaWQ9InNrQm9keSIgcm93cz0iNCIgcGxhY2Vob2xkZXI9IuC4guC4seC5ieC4meC4leC4reC4meC5geC4peC4sOC5geC4meC4p+C4l+C4suC4h+C4l+C4teC5iOC4leC5ieC4reC4h+C4geC4suC4o+C5g+C4q+C5iSBBSSDguJfguLPguJXguLLguKEuLi4iPjwvdGV4dGFyZWE+PC9sYWJlbD4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJuZXciIGlkPSJzYXZlU2tpbGxCdG4iIHN0eWxlPSJ3aWR0aDoxMDAlIj7guJrguLHguJnguJfguLbguIEgU2tpbGw8L2J1dHRvbj4KICAgIDwvZGV0YWlscz4KICAgIDxkaXYgY2xhc3M9ImFjdGlvbnMiPjxidXR0b24gY2xhc3M9Imdob3N0Ij7guJvguLTguJQ8L2J1dHRvbj48L2Rpdj4KICA8L2Zvcm0+CjwvZGlhbG9nPgoKPHNjcmlwdD4KInVzZSBzdHJpY3QiOwovKiA9PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0KICAgQUkgQ09OTkVDVE9SICDigJQgIOC4quC5iOC4p+C4meC5gOC4lOC4teC4ouC4p+C4l+C4teC5iOC4leC5ieC4reC4h+C5geC4geC5ieC5gOC4oeC4t+C5iOC4reC4iOC4sOC4leC5iOC4rSBBSSDguJXguLHguKfguK3guLfguYjguJkKICAg4LiE4LmI4Liy4LmA4Lij4Li04LmI4Lih4LiV4LmJ4LiZ4LiE4Li44Lii4LiB4Lix4LiaIGxsYW1hLXNlcnZlciAoQVBJIOC5geC4muC4miBPcGVuQUkpCgogICBjaGVja0FJKGNmZykgLT4gUHJvbWlzZTx7IHN0YXRlOiAib2siIHwgIndhaXQiIHwgIm9mZiIsIGxhYmVsOiBzdHJpbmcgfT4KCiAgIGFza0FJKHsgbWVzc2FnZXMsIGNmZywgc2lnbmFsLCBvblRleHQsIG9uVGhpbmsgfSkgLT4gUHJvbWlzZTx7IHRwcz86IG51bWJlciB9PgogICAgIG1lc3NhZ2VzIDogW3sgcm9sZTogInN5c3RlbSJ8InVzZXIifCJhc3Npc3RhbnQiLCBjb250ZW50IH1dCiAgICAgICAgICAgICAgICBjb250ZW50IOC5gOC4m+C5h+C4mSBzdHJpbmcg4Lir4Lij4Li34LitIGFycmF5IOC4guC4reC4hwogICAgICAgICAgICAgICAgeyB0eXBlOiJ0ZXh0IiwgdGV4dCB9IOC5geC4peC4sCB7IHR5cGU6ImltYWdlX3VybCIsIGltYWdlX3VybDp7IHVybDoiZGF0YTouLi4iIH0gfQogICAgIG9uVGV4dChzKSAg4LmA4Lij4Li14Lii4LiB4LiX4Li44LiB4LiE4Lij4Lix4LmJ4LiH4LiX4Li14LmI4LmE4LiU4LmJ4LiC4LmJ4Lit4LiE4Lin4Liy4Lih4LiE4Liz4LiV4Lit4Lia4LiK4Li04LmJ4LiZ4LmD4Lir4Lih4LmICiAgICAgb25UaGluayhzKSDguILguYnguK3guITguKfguLLguKHguILguLHguYnguJnguJXguK3guJnguIHguLLguKPguITguLTguJQgKOC5hOC4oeC5iOC4oeC4teC4geC5h+C5hOC4oeC5iOC4leC5ieC4reC4h+C5gOC4o+C4teC4ouC4gSkKICAgICBzaWduYWwgICAgIEFib3J0U2lnbmFsIOC4guC4reC4h+C4m+C4uOC5iOC4oSAi4Lir4Lii4Li44LiUIgogICAgIOC4luC5ieC4suC4nuC4peC4suC4lOC5g+C4q+C5iSB0aHJvdyBFcnJvciDguJ7guKPguYnguK3guKHguILguYnguK3guITguKfguLLguKHguJfguLXguYjguIjguLDguYHguKrguJTguIfguYPguKvguYnguJzguLnguYnguYPguIrguYkKICAgPT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09ICovCmNvbnN0IGFwaUJhc2UgPSBjZmcgPT4gKGNmZy51cmwudHJpbSgpIHx8IGRlZmF1bHRVcmwpLnJlcGxhY2UoL1wvKyQvLCAiIik7CmNvbnN0IGhlYWRlcnMgPSAoY2ZnLCBiYXNlID0ge30pID0+IGNmZy5rZXkgPyB7IC4uLmJhc2UsIEF1dGhvcml6YXRpb246IGBCZWFyZXIgJHtjZmcua2V5fWAgfSA6IGJhc2U7CmNvbnN0IGZldGNoT3B0cyA9IChjZmcsIGV4dHJhID0ge30pID0+ICh7IGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIC4uLmV4dHJhLCBoZWFkZXJzOiBoZWFkZXJzKGNmZywgZXh0cmEuaGVhZGVycyB8fCB7fSkgfSk7Cgphc3luYyBmdW5jdGlvbiBnZXRKU09OKGNmZywgcGF0aCkgewogIGNvbnN0IHJlcyA9IGF3YWl0IGZldGNoKGFwaUJhc2UoY2ZnKSArIHBhdGgsIGZldGNoT3B0cyhjZmcsIHsgY2FjaGU6ICJuby1zdG9yZSIsIHNpZ25hbDogQWJvcnRTaWduYWwudGltZW91dCg1MDAwKSB9KSk7CiAgaWYgKHJlcy5zdGF0dXMgPT09IDQwMSkgdGhyb3cgT2JqZWN0LmFzc2lnbihuZXcgRXJyb3IoIuC4leC5ieC4reC4h+C5gOC4guC5ieC4suC4quC4ueC5iOC4o+C4sOC4muC4muC4geC5iOC4reC4mSIpLCB7IHN0YXR1czogNDAxIH0pOwogIGlmICghcmVzLm9rKSB0aHJvdyBPYmplY3QuYXNzaWduKG5ldyBFcnJvcihgSFRUUCAke3Jlcy5zdGF0dXN9YCksIHsgc3RhdHVzOiByZXMuc3RhdHVzIH0pOwogIHJldHVybiByZXMuanNvbigpOwp9Cgphc3luYyBmdW5jdGlvbiBsaXN0TW9kZWxzKGNmZykgewogIGNvbnN0IFtzZXJ2ZXIsIGNhdGFsb2ddID0gYXdhaXQgUHJvbWlzZS5hbGwoW2dldEpTT04oY2ZnLCAiL3YxL21vZGVscyIpLCBnZXRKU09OKGNmZywgIi9tb2RlbHMuanNvbiIpLmNhdGNoKCgpID0+IG51bGwpXSk7CiAgY29uc3QgbGl2ZSA9IG5ldyBNYXAoKHNlcnZlci5kYXRhIHx8IFtdKS5tYXAobSA9PiBbbS5pZCwgbV0pKTsKICBjb25zdCBzdGF0ZU9mID0gbSA9PiBtPy5zdGF0dXM/LmZhaWxlZCA/ICJmYWlsZWQiIDogbT8uc3RhdHVzPy52YWx1ZSB8fCAibG9hZGVkIjsKICBjb25zdCBtb2RlbHMgPSAoY2F0YWxvZz8ubW9kZWxzIHx8IFtdKS5tYXAoYyA9PiAoeyAuLi5jLCBpbnN0YWxsZWQ6IGxpdmUuaGFzKGMuaWQpLCBzdGF0dXM6IHN0YXRlT2YobGl2ZS5nZXQoYy5pZCkpIH0pKTsKICBjb25zdCBzZWVuID0gbmV3IFNldChtb2RlbHMubWFwKG0gPT4gbS5pZCkpOwogIGZvciAoY29uc3QgW2lkLCBtXSBvZiBsaXZlKSB7CiAgICBpZiAoIXNlZW4uaGFzKGlkKSkgbW9kZWxzLnB1c2goeyBpZCwgbmFtZTogaWQuc3BsaXQoL1tcXC9dLykucG9wKCkucmVwbGFjZSgvXC5nZ3VmJC9pLCAiIiksIHNpemU6ICIiLCBub3RlOiAiIiwgaW5zdGFsbGVkOiB0cnVlLAogICAgICB2aXNpb246ICEhbS5hcmNoaXRlY3R1cmU/LmlucHV0X21vZGFsaXRpZXM/LmluY2x1ZGVzKCJpbWFnZSIpLCBzdGF0dXM6IHN0YXRlT2YobSkgfSk7CiAgfQogIHJldHVybiB7IG1vZGVscywgZmFsbGJhY2s6IGNhdGFsb2c/LmRlZmF1bHQgfTsKfQoKYXN5bmMgZnVuY3Rpb24gbG9hZE1vZGVsKGNmZywgaWQpIHsKICBhd2FpdCBmZXRjaChhcGlCYXNlKGNmZykgKyAiL21vZGVscy9sb2FkIiwgZmV0Y2hPcHRzKGNmZywgeyBtZXRob2Q6ICJQT1NUIiwgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgbW9kZWw6IGlkIH0pIH0pKS5jYXRjaCgoKSA9PiB7fSk7Cn0KCmxldCBhdXRoTG9ja2VkID0gZmFsc2U7CmFzeW5jIGZ1bmN0aW9uIGNoZWNrQXV0aEFuZFByb21wdCgpIHsKICB0cnkgewogICAgY29uc3Qgc3QgPSBhd2FpdCBnZXRKU09OKGNmZywgIi9hcGkvYXV0aC9zdGF0dXMiKTsKICAgIGlmIChzdC5hdXRoX3JlcXVpcmVkICYmICFzdC5hdXRoZW50aWNhdGVkKSB7CiAgICAgIGF1dGhMb2NrZWQgPSB0cnVlOwogICAgICBpZiAoISQoImF1dGhNb2RhbCIpLm9wZW4pICQoImF1dGhNb2RhbCIpLnNob3dNb2RhbCgpOwogICAgICByZXR1cm4gZmFsc2U7CiAgICB9CiAgICBhdXRoTG9ja2VkID0gZmFsc2U7CiAgICBpZiAoJCgiYXV0aE1vZGFsIikub3BlbikgJCgiYXV0aE1vZGFsIikuY2xvc2UoKTsKICAgIHJldHVybiB0cnVlOwogIH0gY2F0Y2ggewogICAgcmV0dXJuIHRydWU7CiAgfQp9Cgphc3luYyBmdW5jdGlvbiBjaGVja0FJKGNmZykgewogIHRyeSB7CiAgICBjb25zdCBva0F1dGggPSBhd2FpdCBjaGVja0F1dGhBbmRQcm9tcHQoKTsKICAgIGlmICghb2tBdXRoKSByZXR1cm4geyBzdGF0ZTogIm9mZiIsIGxhYmVsOiAi4LiB4Lij4Li44LiT4Liy4LmA4LiC4LmJ4Liy4Liq4Li54LmI4Lij4Liw4Lia4LiaIiwgbW9kZWxzOiBbXSB9OwogICAgY29uc3QgcmVzID0gYXdhaXQgZmV0Y2goYXBpQmFzZShjZmcpICsgIi9oZWFsdGgiLCBmZXRjaE9wdHMoY2ZnLCB7IHNpZ25hbDogQWJvcnRTaWduYWwudGltZW91dCg0MDAwKSB9KSk7CiAgICBpZiAocmVzLnN0YXR1cyA9PT0gNDAxKSB7IGNoZWNrQXV0aEFuZFByb21wdCgpOyByZXR1cm4geyBzdGF0ZTogIm9mZiIsIGxhYmVsOiAi4LiV4LmJ4Lit4LiH4LmA4LiC4LmJ4Liy4Liq4Li54LmI4Lij4Liw4Lia4LiaIiwgbW9kZWxzOiBbXSB9OyB9CiAgICBpZiAocmVzLnN0YXR1cyA9PT0gNTAzKSByZXR1cm4geyBzdGF0ZTogIndhaXQiLCBsYWJlbDogIuC4geC4s+C4peC4seC4h+C5gOC4o+C4tOC5iOC4oeC4o+C4sOC4muC4miIsIG1vZGVsczogW10gfTsKICAgIGlmICghcmVzLm9rKSByZXR1cm4geyBzdGF0ZTogIm9mZiIsIGxhYmVsOiBg4LmA4LiL4Li04Lij4LmM4Lif4LmA4Lin4Lit4Lij4LmM4LiV4Lit4LiaIEhUVFAgJHtyZXMuc3RhdHVzfWAsIG1vZGVsczogW10gfTsKICAgIGNvbnN0IHsgbW9kZWxzLCBmYWxsYmFjayB9ID0gYXdhaXQgbGlzdE1vZGVscyhjZmcpOwogICAgY29uc3QgcmVhZHkgPSBtb2RlbHMuZmlsdGVyKG0gPT4gbS5pbnN0YWxsZWQpOwogICAgY29uc3QgbW9kZWwgPSByZWFkeS5maW5kKG0gPT4gbS5pZCA9PT0gY2ZnLm1vZGVsKSB8fCByZWFkeS5maW5kKG0gPT4gbS5pZCA9PT0gZmFsbGJhY2spIHx8IHJlYWR5WzBdOwogICAgaWYgKCFtb2RlbCkgcmV0dXJuIHsgc3RhdGU6ICJvZmYiLCBsYWJlbDogIuC4ouC4seC4h+C5hOC4oeC5iOC4oeC4teC5guC4oeC5gOC4lOC4pSIsIG1vZGVscyB9OwogICAgY29uc3QgW3N0YXRlLCB0YWlsXSA9IG1vZGVsLnN0YXR1cyA9PT0gImZhaWxlZCIgPyBbIm9mZiIsICIg4LmC4Lir4Lil4LiU4LmE4Lih4LmI4LmE4LiU4LmJIl0gOiBtb2RlbC5zdGF0dXMgPT09ICJsb2FkaW5nIiA/IFsid2FpdCIsICIg4LiB4Liz4Lil4Lix4LiH4LmC4Lir4Lil4LiUIl0gOiBbIm9rIiwgIiJdOwogICAgcmV0dXJuIHsgc3RhdGUsIGxhYmVsOiBgJHttb2RlbC5uYW1lfSAke21vZGVsLnNpemV9YC50cmltKCkgKyB0YWlsLCBtb2RlbHMsIG1vZGVsIH07CiAgfSBjYXRjaCAoZSkgewogICAgaWYgKGUuc3RhdHVzID09PSA0MDEpIHsgY2hlY2tBdXRoQW5kUHJvbXB0KCk7IHJldHVybiB7IHN0YXRlOiAib2ZmIiwgbGFiZWw6ICLguJXguYnguK3guIfguYDguILguYnguLLguKrguLnguYjguKPguLDguJrguJoiLCBtb2RlbHM6IFtdIH07IH0KICAgIHJldHVybiB7IHN0YXRlOiAib2ZmIiwgbGFiZWw6ICLguKLguLHguIfguYTguKHguYjguYTguJTguYnguJXguYjguK0gQUkiLCBtb2RlbHM6IFtdIH07CiAgfQp9Cgphc3luYyBmdW5jdGlvbiBhc2tBSSh7IG1lc3NhZ2VzLCBjZmcsIG1vZGVsLCBzaWduYWwsIG9uVGV4dCwgb25UaGluayB9KSB7CiAgbGV0IHJlczsKICB0cnkgewogICAgcmVzID0gYXdhaXQgZmV0Y2goYXBpQmFzZShjZmcpICsgIi92MS9jaGF0L2NvbXBsZXRpb25zIiwgZmV0Y2hPcHRzKGNmZywgewogICAgICBtZXRob2Q6ICJQT1NUIiwKICAgICAgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sCiAgICAgIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgbW9kZWwsIG1lc3NhZ2VzLCB0ZW1wZXJhdHVyZTogY2ZnLnRlbXAsIG1heF90b2tlbnM6IGNmZy5tYXhUb2tlbnMsIHN0cmVhbTogdHJ1ZSwgY2hhdF90ZW1wbGF0ZV9rd2FyZ3M6IHsgZW5hYmxlX3RoaW5raW5nOiBjZmcudGhpbmsgfSB9KSwKICAgICAgc2lnbmFsCiAgICB9KSk7CiAgfSBjYXRjaCAoZSkgewogICAgaWYgKGUubmFtZSA9PT0gIkFib3J0RXJyb3IiKSB0aHJvdyBlOwogICAgdGhyb3cgbmV3IEVycm9yKGDguJXguLTguJTguJXguYjguK0gJHthcGlCYXNlKGNmZyl9IOC5hOC4oeC5iOC5hOC4lOC5iSDguJXguKPguKfguIjguKfguYjguLIgTG9jYWxBSSBDb2RlIENMSSDguYDguJvguLTguJTguYDguKfguYfguJrguK3guKLguLnguYhgKTsKICB9CiAgaWYgKHJlcy5zdGF0dXMgPT09IDQwMSkgeyBjaGVja0F1dGhBbmRQcm9tcHQoKTsgdGhyb3cgbmV3IEVycm9yKCLguYDguIvguKrguIrguLHguJnguKvguKHguJTguK3guLLguKLguLgg4LiB4Lij4Li44LiT4Liy4LmA4LiC4LmJ4Liy4Liq4Li54LmI4Lij4Liw4Lia4Lia4LmD4Lir4Lih4LmIIik7IH0KICBpZiAoIXJlcy5vaykgewogICAgY29uc3QgZGV0YWlsID0gYXdhaXQgcmVzLmpzb24oKS5jYXRjaCgoKSA9PiBudWxsKTsKICAgIGlmIChkZXRhaWw/LmVycm9yPy50eXBlID09PSAiZXhjZWVkX2NvbnRleHRfc2l6ZV9lcnJvciIpIHRocm93IE9iamVjdC5hc3NpZ24obmV3IEVycm9yKCLguILguYnguK3guITguKfguLLguKHguKvguKPguLfguK3guYTguJ/guKXguYzguKLguLLguKfguYDguIHguLTguJnguITguKfguLLguKHguIjguLPguILguK3guIfguYLguKHguYDguJTguKUiKSwgeyBjb2RlOiAiY3R4IiB9KTsKICAgIHRocm93IG5ldyBFcnJvcihkZXRhaWw/LmVycm9yPy5tZXNzYWdlIHx8IGDguYDguIvguLTguKPguYzguJ/guYDguKfguK3guKPguYzguJXguK3guJogSFRUUCAke3Jlcy5zdGF0dXN9YCk7CiAgfQogIGNvbnN0IHJlYWRlciA9IHJlcy5ib2R5LmdldFJlYWRlcigpLCBkZWNvZGVyID0gbmV3IFRleHREZWNvZGVyKCk7CiAgbGV0IGJ1ZmZlciA9ICIiLCB0cHM7CiAgZm9yICg7OykgewogICAgY29uc3QgeyB2YWx1ZSwgZG9uZSB9ID0gYXdhaXQgcmVhZGVyLnJlYWQoKTsKICAgIGJ1ZmZlciArPSBkb25lID8gZGVjb2Rlci5kZWNvZGUoKSArICJcbiIgOiBkZWNvZGVyLmRlY29kZSh2YWx1ZSwgeyBzdHJlYW06IHRydWUgfSk7CiAgICBjb25zdCBsaW5lcyA9IGJ1ZmZlci5zcGxpdCgiXG4iKTsKICAgIGJ1ZmZlciA9IGxpbmVzLnBvcCgpOwogICAgZm9yIChjb25zdCBsaW5lIG9mIGxpbmVzKSB7CiAgICAgIGlmICghbGluZS5zdGFydHNXaXRoKCJkYXRhOiIpKSBjb250aW51ZTsKICAgICAgY29uc3QgcGF5bG9hZCA9IGxpbmUuc2xpY2UoNSkudHJpbSgpOwogICAgICBpZiAoIXBheWxvYWQgfHwgcGF5bG9hZCA9PT0gIltET05FXSIpIGNvbnRpbnVlOwogICAgICBjb25zdCBqc29uID0gSlNPTi5wYXJzZShwYXlsb2FkKTsKICAgICAgaWYgKGpzb24uZXJyb3IpIHRocm93IG5ldyBFcnJvcihqc29uLmVycm9yLm1lc3NhZ2UgfHwgIuC5guC4oeC5gOC4lOC4peC4leC4reC4muC4geC4peC4seC4muC5hOC4oeC5iOC4quC4s+C5gOC4o+C5h+C4iCIpOwogICAgICBjb25zdCBkZWx0YSA9IGpzb24uY2hvaWNlcz8uWzBdPy5kZWx0YSB8fCB7fTsKICAgICAgaWYgKGRlbHRhLnJlYXNvbmluZ19jb250ZW50KSBvblRoaW5rKGRlbHRhLnJlYXNvbmluZ19jb250ZW50KTsKICAgICAgaWYgKGRlbHRhLmNvbnRlbnQpIG9uVGV4dChkZWx0YS5jb250ZW50KTsKICAgICAgaWYgKGpzb24udGltaW5ncz8ucHJlZGljdGVkX3Blcl9zZWNvbmQpIHRwcyA9IGpzb24udGltaW5ncy5wcmVkaWN0ZWRfcGVyX3NlY29uZDsKICAgIH0KICAgIGlmIChkb25lKSByZXR1cm4geyB0cHMgfTsKICB9Cn0KLyogPT09PT09PT09PT09PT09PT09PT09PT0g4LiI4Lia4Liq4LmI4Lin4LiZIEFJIENPTk5FQ1RPUiA9PT09PT09PT09PT09PT09PT09PT09PT0gKi8KCmNvbnN0ICQgPSBpZCA9PiBkb2N1bWVudC5nZXRFbGVtZW50QnlJZChpZCk7CmNvbnN0IGVzYyA9IHMgPT4gU3RyaW5nKHMpLnJlcGxhY2UoL1smPD4iJ10vZywgYyA9PiAoeyImIjoiJmFtcDsiLCI8IjoiJmx0OyIsIj4iOiImZ3Q7IiwnIic6IiZxdW90OyIsIiciOiImIzM5OyJ9W2NdKSk7CmNvbnN0IGxvYWQgPSAoaywgZCkgPT4geyB0cnkgeyByZXR1cm4gSlNPTi5wYXJzZShsb2NhbFN0b3JhZ2UuZ2V0SXRlbShrKSkgPz8gZDsgfSBjYXRjaCB7IHJldHVybiBkOyB9IH07CmNvbnN0IHNhdmUgPSAoaywgdikgPT4geyB0cnkgeyBsb2NhbFN0b3JhZ2Uuc2V0SXRlbShrLCBKU09OLnN0cmluZ2lmeSh2KSk7IHJldHVybiB0cnVlOyB9IGNhdGNoIHsgcmV0dXJuIGZhbHNlOyB9IH07Cgpjb25zdCBNQVhfVEVYVCA9IDIwMDAwMCwgTUFYX0lNQUdFID0gOCAqIDEwMjQgKiAxMDI0Owpjb25zdCBGSUxFX0hJTlQgPSAi4LmA4Lih4Li34LmI4Lit4Liq4LmI4LiH4LmC4LiE4LmJ4LiU4Lir4Lij4Li34Lit4LmA4LiZ4Li34LmJ4Lit4Lir4Liy4LiX4Li14LmI4LmA4Lib4LmH4LiZ4LmE4Lif4Lil4LmMIOC5g+C4q+C5ieC5g+C4quC5iOC5g+C4meC4muC4peC5h+C4reC4geC5guC4hOC5ieC4lOC5geC4peC4sOC4o+C4sOC4muC4uOC4oOC4suC4qeC4suC4geC4seC4muC4iuC4t+C5iOC4reC5hOC4n+C4peC5jOC4l+C4teC5iOC4muC4o+C4o+C4l+C4seC4lOC5gOC4m+C4tOC4lCDguYDguIrguYjguJkgYGBgcHl0aG9uIG1haW4ucHkiOwoKY29uc3QgZGVmYXVsdFVybCA9IGxvY2F0aW9uLnByb3RvY29sLnN0YXJ0c1dpdGgoImh0dHAiKSA/IGxvY2F0aW9uLm9yaWdpbiA6ICJodHRwOi8vMTI3LjAuMC4xOjgwODAiOwpjb25zdCBjZmcgPSBPYmplY3QuYXNzaWduKAogIHsgdXJsOiAiIiwgc3lzdGVtOiAi4LiE4Li44LiT4LmA4Lib4LmH4LiZ4Lic4Li54LmJ4LiK4LmI4Lin4Lii4LiX4Li14LmI4LiV4Lit4Lia4LmA4Lib4LmH4LiZ4Lig4Liy4Lip4Liy4LmE4LiX4LiiIOC4geC4o+C4sOC4iuC4seC4miDguYHguKXguLDguJbguLnguIHguJXguYnguK3guIciLCB0ZW1wOiAwLjcsIG1heFRva2VuczogMjA0OCwgbW9kZWw6ICIiLCB0aGluazogZmFsc2UsIGtleTogIiIgfSwKICBsb2FkKCJsYXMuY2ZnIiwge30pKTsKaWYgKGNmZy51cmwgPT09IGRlZmF1bHRVcmwpIGNmZy51cmwgPSAiIjsKCmxldCBjaGF0cyA9IGxvYWQoImxhcy53ZWJfY2hhdHMiLCBbXSk7CmxldCBjdXJyZW50ID0gY2hhdHNbMF0gfHwgbmV3Q2hhdE9iamVjdCgpOwpsZXQgY29udHJvbGxlciA9IG51bGw7CmxldCBwZW5kaW5nID0gW10sIHJlYWRpbmcgPSAwOwpsZXQgdmlldyA9IHsgbW9kZWxzOiBbXSB9OwpsZXQgc3RpY2sgPSB0cnVlOwpjb25zdCBzYW1wbGVzID0gW107CgpmdW5jdGlvbiBuZXdDaGF0T2JqZWN0KCkgewogIHJldHVybiB7IGlkOiBEYXRlLm5vdygpLnRvU3RyaW5nKDM2KSArIE1hdGgucmFuZG9tKCkudG9TdHJpbmcoMzYpLnNsaWNlKDIsIDYpLCB0aXRsZTogIuC5geC4iuC4leC5g+C4q+C4oeC5iCIsIG1lc3NhZ2VzOiBbXSB9Owp9Ci8qIOC4o+C4ueC4m+C4oOC4suC4nuC5hOC4oeC5iOC4luC4ueC4geC5gOC4geC5h+C4muC4peC4hyBsb2NhbFN0b3JhZ2Ug4LmA4Lie4Lij4Liy4Liw4LiI4Liw4LmA4LiV4LmH4Lih4LmA4Lij4LmH4LinICovCmZ1bmN0aW9uIHNsaW1DaGF0cyhsaXN0KSB7CiAgcmV0dXJuIGxpc3Quc2xpY2UoMCwgNTApLm1hcChjID0+ICh7IC4uLmMsIG1lc3NhZ2VzOiAoYy5tZXNzYWdlcyB8fCBbXSkubWFwKG0gPT4KICAgIG0uZmlsZXMgPyB7IC4uLm0sIGZpbGVzOiBtLmZpbGVzLm1hcChmID0+IGYuaW1hZ2UgPyB7IG5hbWU6IGYubmFtZSwgaW1hZ2U6IHRydWUgfSA6IGYpIH0gOiBtKSB9KSk7Cn0KZnVuY3Rpb24gcGVyc2lzdChjaGF0T2JqKSB7CiAgY29uc3Qgc2xpbSA9IHNsaW1DaGF0cyhjaGF0cyk7CiAgc2F2ZSgibGFzLndlYl9jaGF0cyIsIHNsaW0pOwogIGNvbnN0IHRhcmdldCA9IGNoYXRPYmogfHwgY3VycmVudDsKICBpZiAodGFyZ2V0ICYmIHRhcmdldC5tZXNzYWdlcyAmJiB0YXJnZXQubWVzc2FnZXMubGVuZ3RoKSB7CiAgICBjb25zdCBjbGVhblRhcmdldCA9IHNsaW1DaGF0cyhbdGFyZ2V0XSlbMF07CiAgICBmZXRjaChhcGlCYXNlKGNmZykgKyAiL2FwaS93ZWJfY2hhdHMiLCBmZXRjaE9wdHMoY2ZnLCB7CiAgICAgIG1ldGhvZDogIlBPU1QiLAogICAgICBoZWFkZXJzOiB7ICJDb250ZW50LVR5cGUiOiAiYXBwbGljYXRpb24vanNvbiIgfSwKICAgICAgYm9keTogSlNPTi5zdHJpbmdpZnkoY2xlYW5UYXJnZXQpCiAgICB9KSkuY2F0Y2goKCkgPT4ge30pOwogIH0KfQphc3luYyBmdW5jdGlvbiBzeW5jV2ViQ2hhdHNGcm9tU2VydmVyKCkgewogIHRyeSB7CiAgICBjb25zdCBkYXRhID0gYXdhaXQgZ2V0SlNPTihjZmcsICIvYXBpL3dlYl9jaGF0cyIpOwogICAgaWYgKEFycmF5LmlzQXJyYXkoZGF0YS5jaGF0cykpIHsKICAgICAgY2hhdHMgPSBkYXRhLmNoYXRzOwogICAgICBzYXZlKCJsYXMud2ViX2NoYXRzIiwgc2xpbUNoYXRzKGNoYXRzKSk7CiAgICAgIGlmICghY2hhdHMuc29tZShjID0+IGMuaWQgPT09IGN1cnJlbnQuaWQpKSB7CiAgICAgICAgY3VycmVudCA9IGNoYXRzWzBdIHx8IG5ld0NoYXRPYmplY3QoKTsKICAgICAgfSBlbHNlIHsKICAgICAgICBjdXJyZW50ID0gY2hhdHMuZmluZChjID0+IGMuaWQgPT09IGN1cnJlbnQuaWQpIHx8IGN1cnJlbnQ7CiAgICAgIH0KICAgICAgcmVuZGVyKCk7CiAgICB9CiAgfSBjYXRjaCB7fQp9CmxldCBub3RpY2VUaW1lcjsKZnVuY3Rpb24gbm90aWZ5KHRleHQpIHsKICBjb25zdCBuID0gJCgibm90aWNlIik7CiAgbi50ZXh0Q29udGVudCA9IHRleHQ7CiAgbi5oaWRkZW4gPSBmYWxzZTsKICBjbGVhclRpbWVvdXQobm90aWNlVGltZXIpOwogIG5vdGljZVRpbWVyID0gc2V0VGltZW91dCgoKSA9PiBuLmhpZGRlbiA9IHRydWUsIDUwMDApOwp9Cgpjb25zdCBpY29uID0gbiA9PiBgPHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktJHtufSIvPjwvc3ZnPmA7CgovKiAtLS0tLS0tLS0tIOC4o+C4sOC4muC4suC4ouC4quC4teC5guC4hOC5ieC4lCAtLS0tLS0tLS0tICovCmNvbnN0IHdvcmRzID0gcyA9PiBuZXcgU2V0KHMuc3BsaXQoIiAiKSk7CmNvbnN0IENMSUtFID0gewogIHJlOiAvKD88Yz5cL1wvW15cbl0qfFwvXCpbXHNcU10qP1wqXC8pfCg/PHM+Iig/OlxcLnxbXiJcXFxuXSkqInwnKD86XFwufFteJ1xcXG5dKSonfGAoPzpcXC58W15gXFxdKSpgKXwoPzxrPl5bIFx0XSojW2Etel0rKXwoPzxuPlxiKD86MHhbXGRhLWZdK3xcZCsoPzpcLlxkKyk/KVthLXpdKlxiKXwoPzx3PltBLVphLXpfXVx3KikvZ2ltLAogIHdvcmRzOiB3b3JkcygiYWJzdHJhY3QgYXNzZXJ0IGFzeW5jIGF1dG8gYXdhaXQgYm9vbCBib29sZWFuIGJyZWFrIGJ5dGUgY2FzZSBjYXRjaCBjaGFyIGNsYXNzIGNvbnN0IGNvbnN0ZXhwciBjb250aW51ZSBkZWZhdWx0IGRlbGV0ZSBkbyBkb3VibGUgZWxzZSBlbnVtIGV4cG9ydCBleHRlbmRzIGV4dGVybiBmYWxzZSBmaW5hbCBmaW5hbGx5IGZsb2F0IGZuIGZvciBmcm9tIGZ1bmMgZnVuY3Rpb24gZ290byBpZiBpbXBsIGltcGxlbWVudHMgaW1wb3J0IGluIGlubGluZSBpbnN0YW5jZW9mIGludCBpbnRlcmZhY2UgbGV0IGxvbmcgbWF0Y2ggbW9kIG11dCBuYW1lc3BhY2UgbmV3IG5pbCBudWxsIG51bGxwdHIgb2YgcGFja2FnZSBwcml2YXRlIHByb3RlY3RlZCBwdWIgcHVibGljIHJldHVybiBzaG9ydCBzaWduZWQgc2l6ZW9mIHN0YXRpYyBzdHJ1Y3Qgc3VwZXIgc3dpdGNoIHRlbXBsYXRlIHRoaXMgdGhyb3cgdGhyb3dzIHRydWUgdHJ5IHR5cGUgdHlwZWRlZiB0eXBlb2YgdW5kZWZpbmVkIHVuaW9uIHVuc2lnbmVkIHVzZSB1c2luZyB2YXIgdmlydHVhbCB2b2lkIHZvbGF0aWxlIHdoaWxlIHlpZWxkIikKfTsKY29uc3QgUFkgPSB7CiAgcmU6IC8oPzxjPiNbXlxuXSopfCg/PHM+IiIiW1xzXFNdKj8iIiJ8XCdcJ1wnW1xzXFNdKj9cJ1wnXCd8Iig/OlxcLnxbXiJcXFxuXSkqInwnKD86XFwufFteJ1xcXG5dKSonKXwoPzxuPlxiXGQrKD86XC5cZCspP1xiKXwoPzx3PltBLVphLXpfXVx3KikvZywKICB3b3Jkczogd29yZHMoImFuZCBhcyBhc3NlcnQgYXN5bmMgYXdhaXQgYnJlYWsgY2xhc3MgY29udGludWUgZGVmIGRlbCBlbGlmIGVsc2UgZXhjZXB0IEZhbHNlIGZpbmFsbHkgZm9yIGZyb20gZ2xvYmFsIGlmIGltcG9ydCBpbiBpcyBsYW1iZGEgTm9uZSBub25sb2NhbCBub3Qgb3IgcGFzcyByYWlzZSByZXR1cm4gc2VsZiBUcnVlIHRyeSB3aGlsZSB3aXRoIHlpZWxkIikKfTsKY29uc3QgU0ggPSB7CiAgcmU6IC8oPzxjPig/PCFcUykjW15cbl0qKXwoPzxzPiIoPzpcXC58W14iXFxdKSoifCdbXiddKicpfCg/PG4+XGJcZCtcYil8KD88dz5bQS1aYS16X11cdyopL2csCiAgd29yZHM6IHdvcmRzKCJjYXNlIGNkIGRvIGRvbmUgZWNobyBlbGlmIGVsc2UgZXNhYyBleGl0IGV4cG9ydCBmaSBmb3IgZnVuY3Rpb24gaWYgaW4gbG9jYWwgcmV0dXJuIHRoZW4gd2hpbGUiKQp9Owpjb25zdCBBU00gPSB7CiAgcmU6IC8oPzxjPjtbXlxuXSopfCg/PHM+IlteIlxuXSoifCdbXidcbl0qJyl8KD88bj5cYig/OjB4W1xkYS1mXSt8XGRbXGRhLWZdKmg/KVxiKXwoPzx3PltBLVphLXpfLl1cdyopL2dpLAogIGZvbGQ6IHRydWUsCiAgd29yZHM6IHdvcmRzKCJtb3YgbW92enggbW92c3ggcHVzaCBwb3AgYWRkIHN1YiBtdWwgaW11bCBkaXYgaWRpdiBpbmMgZGVjIGFuZCBvciB4b3Igbm90IG5lZyBzaGwgc2hyIHNhciBjbXAgdGVzdCBqbXAgamUgam5lIGp6IGpueiBqZyBqZ2UgamwgamxlIGphIGphZSBqYiBqYmUgY2FsbCByZXQgbGVhIG5vcCBpbnQgc3lzY2FsbCBsb29wIHNlY3Rpb24gZ2xvYmFsIGV4dGVybiBiaXRzIG9yZyBkYiBkdyBkZCBkcSByZXNiIHJlc3cgcmVzZCByZXNxIGVxdSByYXggcmJ4IHJjeCByZHggcnNpIHJkaSByYnAgcnNwIHI4IHI5IHIxMCByMTEgcjEyIHIxMyByMTQgcjE1IGVheCBlYnggZWN4IGVkeCBlc2kgZWRpIGVicCBlc3AgYXggYnggY3ggZHggYWwgYWggYmwgYmggY2wgY2ggZGwgZGgiKQp9Owpjb25zdCBDU1NMQU5HID0geyByZTogLyg/PGM+XC9cKltcc1xTXSo/XCpcLyl8KD88cz4iW14iXG5dKiJ8J1teJ1xuXSonKXwoPzxmPltcdy1dKyg/PVxzKjpbXnt9XG5dKls7fV0pKXwoPzxuPiNbXGRhLWZdezMsOH1cYnxcYlxkKyg/OlwuXGQrKT8oPzpweHxyZW18ZW18dm1heHx2aHx2d3xkdmh8bXN8c3xkZWd8ZnJ8JSk/KS9naSB9Owpjb25zdCBNQVJLVVAgPSB7IHJlOiAvKD88Yz48IS0tW1xzXFNdKj8tLT4pfCg/PGs+PFwvP1tBLVphLXohXVtcdzotXSp8XC8/Pil8KD88cz4oPzw9PSkoPzoiW14iXSoifCdbXiddKicpKXwoPzxmPig/PD1ccylbQS1aYS16XzpdW1x3Oi4tXSooPz09KSkvZyB9Owpjb25zdCBGQU1JTFkgPSB7IHB5OiBQWSwgc2g6IFNILCBhc206IEFTTSwgY3NzOiBDU1NMQU5HLCBqczogQ0xJS0UsIHRzOiBDTElLRSwgamF2YTogQ0xJS0UsIGM6IENMSUtFLCBjcHA6IENMSUtFLCBoOiBDTElLRSwgcnM6IENMSUtFLCBnbzogQ0xJS0UsIGpzb246IENMSUtFIH07CgovKiDguJfguLjguIHguIrguLTguYnguJnguJzguYjguLLguJkgZXNjKCkg4LiB4LmI4Lit4LiZ4LmA4LiC4LmJ4LiyIGlubmVySFRNTCAqLwpmdW5jdGlvbiB0aW50KHRleHQsIGxhbmcpIHsKICBsZXQgb3V0ID0gIiIsIGxhc3QgPSAwOwogIGZvciAoY29uc3QgbSBvZiB0ZXh0Lm1hdGNoQWxsKGxhbmcucmUpKSB7CiAgICBjb25zdCB0ID0gbVswXSwgZyA9IG0uZ3JvdXBzOwogICAgbGV0IHR5cGUgPSBbImMiLCAicyIsICJuIiwgImsiLCAiZiJdLmZpbmQoeCA9PiBnW3hdICE9PSB1bmRlZmluZWQpOwogICAgaWYgKCF0eXBlKSB0eXBlID0gbGFuZy53b3Jkcy5oYXMobGFuZy5mb2xkID8gdC50b0xvd2VyQ2FzZSgpIDogdCkgPyAiayIgOiB0ZXh0W20uaW5kZXggKyB0Lmxlbmd0aF0gPT09ICIoIiA/ICJmIiA6ICIiOwogICAgaWYgKCF0eXBlKSBjb250aW51ZTsKICAgIG91dCArPSBlc2ModGV4dC5zbGljZShsYXN0LCBtLmluZGV4KSkgKyBgPHNwYW4gY2xhc3M9InQtJHt0eXBlfSI+JHtlc2ModCl9PC9zcGFuPmA7CiAgICBsYXN0ID0gbS5pbmRleCArIHQubGVuZ3RoOwogIH0KICByZXR1cm4gb3V0ICsgZXNjKHRleHQuc2xpY2UobGFzdCkpOwp9CmZ1bmN0aW9uIGhpZ2hsaWdodChjb2RlLCBleHQpIHsKICBpZiAoY29kZS5sZW5ndGggPiAzMDAwMCkgcmV0dXJuIGVzYyhjb2RlKTsKICBpZiAoWyJodG1sIiwgImh0bSIsICJzdmciLCAieG1sIl0uaW5jbHVkZXMoZXh0KSkgewogICAgcmV0dXJuIGNvZGUuc3BsaXQoLyg8c2NyaXB0XGJbXj5dKj5bXHNcU10qPzxcL3NjcmlwdD58PHN0eWxlXGJbXj5dKj5bXHNcU10qPzxcL3N0eWxlPikvaSkubWFwKChwYXJ0LCBpKSA9PiB7CiAgICAgIGlmIChpICUgMiA9PT0gMCkgcmV0dXJuIHRpbnQocGFydCwgTUFSS1VQKTsKICAgICAgY29uc3Qgb3BlbiA9IHBhcnQuaW5kZXhPZigiPiIpICsgMSwgY2xvc2UgPSBwYXJ0Lmxhc3RJbmRleE9mKCI8LyIpOwogICAgICByZXR1cm4gdGludChwYXJ0LnNsaWNlKDAsIG9wZW4pLCBNQVJLVVApICsgdGludChwYXJ0LnNsaWNlKG9wZW4sIGNsb3NlKSwgL148c3R5bGUvaS50ZXN0KHBhcnQpID8gQ1NTTEFORyA6IENMSUtFKSArIHRpbnQocGFydC5zbGljZShjbG9zZSksIE1BUktVUCk7CiAgICB9KS5qb2luKCIiKTsKICB9CiAgcmV0dXJuIE9iamVjdC5oYXNPd24oRkFNSUxZLCBleHQpID8gdGludChjb2RlLCBGQU1JTFlbZXh0XSkgOiBlc2MoY29kZSk7Cn0KCi8qIC0tLS0tLS0tLS0gbWFya2Rvd24gKGVzY2FwZSDguIHguYjguK3guJkg4LmB4Lil4LmJ4Lin4LiE4LmI4Lit4Lii4LiI4Lix4LiU4Lij4Li54LibKSAtLS0tLS0tLS0tICovCmZ1bmN0aW9uIGlubGluZShzKSB7CiAgcmV0dXJuIGVzYyhzKS5zcGxpdCgvKGBbXmBdK2ApLykubWFwKHBhcnQgPT4KICAgIHBhcnQuc3RhcnRzV2l0aCgiYCIpICYmIHBhcnQuZW5kc1dpdGgoImAiKSAmJiBwYXJ0Lmxlbmd0aCA+IDIKICAgICAgPyBgPGNvZGU+JHtwYXJ0LnNsaWNlKDEsIC0xKX08L2NvZGU+YAogICAgICA6IHBhcnQucmVwbGFjZSgvXCpcKihbXipdKylcKlwqL2csICI8c3Ryb25nPiQxPC9zdHJvbmc+IikKICApLmpvaW4oIiIpOwp9CmNvbnN0IGNlbGxzID0gbGluZSA9PiBsaW5lLnRyaW0oKS5yZXBsYWNlKC9eXHx8XHwkL2csICIiKS5zcGxpdCgifCIpLm1hcChjID0+IGlubGluZShjLnRyaW0oKSkpOwpmdW5jdGlvbiB0ZXh0QmxvY2tzKGxpbmVzKSB7CiAgbGV0IG91dCA9ICIiLCBwYXJhID0gW10sIGxpc3QgPSBudWxsOwogIGNvbnN0IGZsdXNoUGFyYSA9ICgpID0+IHsgaWYgKHBhcmEubGVuZ3RoKSBvdXQgKz0gYDxwPiR7cGFyYS5tYXAoaW5saW5lKS5qb2luKCJcbiIpfTwvcD5gOyBwYXJhID0gW107IH07CiAgY29uc3QgZmx1c2hMaXN0ID0gKCkgPT4geyBpZiAobGlzdCkgb3V0ICs9IGA8LyR7bGlzdH0+YDsgbGlzdCA9IG51bGw7IH07CiAgZm9yIChsZXQgaSA9IDA7IGkgPCBsaW5lcy5sZW5ndGg7IGkrKykgewogICAgY29uc3QgbGluZSA9IGxpbmVzW2ldOwogICAgY29uc3QgaGVhZCA9IGxpbmUubWF0Y2goL14oI3sxLDR9KVxzKyguKikvKTsKICAgIGNvbnN0IGl0ZW0gPSBsaW5lLm1hdGNoKC9eXHMqKD86KFstKitdKXwoXGQrKVsuKV0pXHMrKC4qKS8pOwogICAgaWYgKGxpbmUuaW5jbHVkZXMoInwiKSAmJiAvXlxzKlx8P1xzKjo/LXsyLH06P1xzKihcfFxzKjo/LXsyLH06P1xzKikqXHw/XHMqJC8udGVzdChsaW5lc1tpICsgMV0gfHwgIiIpICYmIGxpbmVzW2kgKyAxXS5pbmNsdWRlcygifCIpKSB7CiAgICAgIGZsdXNoUGFyYSgpOyBmbHVzaExpc3QoKTsKICAgICAgY29uc3Qgcm93ID0gKHRhZywgbCkgPT4gYDx0cj4ke2NlbGxzKGwpLm1hcChjID0+IGA8JHt0YWd9PiR7Y308LyR7dGFnfT5gKS5qb2luKCIiKX08L3RyPmA7CiAgICAgIG91dCArPSBgPGRpdiBjbGFzcz0idGFibGUiPjx0YWJsZT48dGhlYWQ+JHtyb3coInRoIiwgbGluZSl9PC90aGVhZD48dGJvZHk+YDsKICAgICAgZm9yIChpICs9IDI7IGkgPCBsaW5lcy5sZW5ndGggJiYgbGluZXNbaV0uaW5jbHVkZXMoInwiKTsgaSsrKSBvdXQgKz0gcm93KCJ0ZCIsIGxpbmVzW2ldKTsKICAgICAgaS0tOwogICAgICBvdXQgKz0gYDwvdGJvZHk+PC90YWJsZT48L2Rpdj5gOwogICAgfSBlbHNlIGlmIChoZWFkKSB7CiAgICAgIGZsdXNoUGFyYSgpOyBmbHVzaExpc3QoKTsKICAgICAgY29uc3QgbiA9IE1hdGgubWluKGhlYWRbMV0ubGVuZ3RoICsgMSwgNCk7CiAgICAgIG91dCArPSBgPGgke259PiR7aW5saW5lKGhlYWRbMl0pfTwvaCR7bn0+YDsKICAgIH0gZWxzZSBpZiAoaXRlbSkgewogICAgICBmbHVzaFBhcmEoKTsKICAgICAgY29uc3QgdGFnID0gaXRlbVsxXSA/ICJ1bCIgOiAib2wiOwogICAgICBpZiAobGlzdCAhPT0gdGFnKSB7IGZsdXNoTGlzdCgpOyBvdXQgKz0gdGFnID09PSAib2wiID8gYDxvbCBzdGFydD0iJHtpdGVtWzJdfSI+YCA6ICI8dWw+IjsgbGlzdCA9IHRhZzsgfQogICAgICBvdXQgKz0gYDxsaT4ke2lubGluZShpdGVtWzNdKX08L2xpPmA7CiAgICB9IGVsc2UgaWYgKCFsaW5lLnRyaW0oKSkgewogICAgICBmbHVzaFBhcmEoKTsgZmx1c2hMaXN0KCk7CiAgICB9IGVsc2UgewogICAgICBmbHVzaExpc3QoKTsgcGFyYS5wdXNoKGxpbmUpOwogICAgfQogIH0KICBmbHVzaFBhcmEoKTsgZmx1c2hMaXN0KCk7CiAgcmV0dXJuIG91dDsKfQoKY29uc3QgRVhUID0geyBweXRob246ICJweSIsIHB5OiAicHkiLCBqYXZhc2NyaXB0OiAianMiLCBqczogImpzIiwgdHlwZXNjcmlwdDogInRzIiwgaHRtbDogImh0bWwiLCBjc3M6ICJjc3MiLCBqYXZhOiAiamF2YSIsCiAgYzogImMiLCBjcHA6ICJjcHAiLCAiYysrIjogImNwcCIsIGFzbTogImFzbSIsIG5hc206ICJhc20iLCBhc3NlbWJseTogImFzbSIsIGJhc2g6ICJzaCIsIHNoOiAic2giLCBzaGVsbDogInNoIiwKICBqc29uOiAianNvbiIsIGNzdjogImNzdiIsIHN2ZzogInN2ZyIsIG1hcmtkb3duOiAibWQiLCBtZDogIm1kIiwgcnVzdDogInJzIiwgZ286ICJnbyIsIGx1YTogImx1YSIsIHNxbDogInNxbCIsIHlhbWw6ICJ5bWwiIH07CmNvbnN0IHNhZmVOYW1lID0gbiA9PiBuLnNwbGl0KC9bXFwvXS8pLnBvcCgpLnJlcGxhY2UoL1teXHB7TH1ccHtNfVxwe059Ll8gLV0vZ3UsICJfIik7Cgpjb25zdCBCQURHRSA9IHsgcHk6ICIjN2ZjOGZmIiwganM6ICIjZmZkOTZhIiwgdHM6ICIjOGNiY2ZmIiwgaHRtbDogIiNmZjlmN2QiLCBjc3M6ICIjN2ZlM2QyIiwgamF2YTogIiNmZmI1NmUiLCBjOiAiI2E5YmJmZiIsIGNwcDogIiNhOWJiZmYiLCBhc206ICIjZmY5M2JiIiwgc2g6ICIjYTNlODkwIiB9Owpjb25zdCBiYXJCdXR0b24gPSAoYWN0LCBuYW1lLCBsYWJlbCkgPT4gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLWFjdD0iJHthY3R9IiBhcmlhLWxhYmVsPSIke2xhYmVsfSIgdGl0bGU9IiR7bGFiZWx9Ij4ke2ljb24obmFtZSl9PHNwYW4+JHtsYWJlbH08L3NwYW4+PC9idXR0b24+YDsKZnVuY3Rpb24gY29kZUJveChpbmZvLCBjb2RlLCBjbG9zZWQpIHsKICBjb25zdCB0b2tlbnMgPSBpbmZvLnNwbGl0KC9bXHM6XSsvKS5tYXAodCA9PiB0LnJlcGxhY2UoL14oZmlsZShuYW1lKT98dGl0bGUpPS9pLCAiIikucmVwbGFjZSgvXlsiJ118WyInXSQvZywgIiIpKS5maWx0ZXIoQm9vbGVhbik7CiAgY29uc3QgZmlsZSA9IHRva2Vucy5maW5kKHQgPT4gL1teLl1cLltBLVphLXowLTldezEsOH0kLy50ZXN0KHQpKTsKICBjb25zdCBsYW5nID0gKHRva2Vuc1swXSAmJiB0b2tlbnNbMF0gIT09IGZpbGUgPyB0b2tlbnNbMF0gOiBmaWxlPy5zcGxpdCgiLiIpLnBvcCgpIHx8ICIiKS50b0xvd2VyQ2FzZSgpOwogIGNvbnN0IG5hbWUgPSBzYWZlTmFtZShmaWxlIHx8IGBjb2RlLiR7T2JqZWN0Lmhhc093bihFWFQsIGxhbmcpID8gRVhUW2xhbmddIDogInR4dCJ9YCk7CiAgY29uc3QgZXh0ID0gbmFtZS5zcGxpdCgiLiIpLnBvcCgpLnRvTG93ZXJDYXNlKCk7CiAgY29uc3Qgdmlld2FibGUgPSBjbG9zZWQgJiYgKC9cLihodG1sP3xzdmcpJC9pLnRlc3QobmFtZSkgfHwgL15ccyooPCFkb2N0eXBlIGh0bWx8PGh0bWx8PHN2ZykvaS50ZXN0KGNvZGUpKTsKICByZXR1cm4gYDxkaXYgY2xhc3M9ImNvZGUiIGRhdGEtbmFtZT0iJHtlc2MobmFtZSl9Ij48ZGl2IGNsYXNzPSJiYXIiPjxiIGNsYXNzPSJiYWRnZSIgc3R5bGU9Ii0tYjoke09iamVjdC5oYXNPd24oQkFER0UsIGV4dCkgPyBCQURHRVtleHRdIDogIiNjNWJhZmYifSI+JHtlc2MoZXh0LnNsaWNlKDAsIDQpLnRvVXBwZXJDYXNlKCkpfTwvYj48c3BhbiBjbGFzcz0ibmFtZSI+JHtlc2MoZmlsZSA/IG5hbWUgOiBsYW5nIHx8ICJjb2RlIil9PC9zcGFuPiR7WyJweSIsImpzIiwic2giLCJiYXQiLCJwczEiLCJjIiwiY3BwIl0uaW5jbHVkZXMoZXh0KSA/IGJhckJ1dHRvbigic2FuZGJveCIsICJwbGF5IiwgIuC4o+C4seC4mSBTYW5kYm94IikgOiAiIn0ke3ZpZXdhYmxlID8gYmFyQnV0dG9uKCJwcmV2aWV3IiwgImV5ZSIsICLguYHguKrguJTguIfguJzguKUiKSA6ICIifSR7YmFyQnV0dG9uKCJkb3dubG9hZCIsICJkb3duIiwgIuC4lOC4suC4p+C4meC5jOC5guC4q+C4peC4lCIpfSR7YmFyQnV0dG9uKCJjb3B5Y29kZSIsICJjb3B5IiwgIuC4hOC4seC4lOC4peC4reC4gSIpfTwvZGl2PjxwcmU+PGNvZGU+JHtjbG9zZWQgPyBoaWdobGlnaHQoY29kZSwgZXh0KSA6IGVzYyhjb2RlKX08L2NvZGU+PC9wcmU+PC9kaXY+YDsKfQpmdW5jdGlvbiBtYXJrZG93bihzcmMpIHsKICBjb25zdCBsaW5lcyA9IHNyYy5zcGxpdCgiXG4iKTsKICBsZXQgb3V0ID0gIiIsIHRleHQgPSBbXTsKICBmb3IgKGxldCBpID0gMDsgaSA8IGxpbmVzLmxlbmd0aDsgaSsrKSB7CiAgICBjb25zdCBvcGVuID0gbGluZXNbaV0ubWF0Y2goL15bIFx0XSooYHszLH18fnszLH0pKFteYF0qKSQvKTsKICAgIGlmICghb3BlbikgeyB0ZXh0LnB1c2gobGluZXNbaV0pOyBjb250aW51ZTsgfQogICAgb3V0ICs9IHRleHRCbG9ja3ModGV4dCk7IHRleHQgPSBbXTsKICAgIGNvbnN0IGNsb3NlID0gbmV3IFJlZ0V4cChgXlsgXFx0XSoke29wZW5bMV1bMF19eyR7b3BlblsxXS5sZW5ndGh9LH1bIFxcdF0qJGApOwogICAgY29uc3QgYm9keSA9IFtdOwogICAgZm9yIChpKys7IGkgPCBsaW5lcy5sZW5ndGggJiYgIWNsb3NlLnRlc3QobGluZXNbaV0pOyBpKyspIGJvZHkucHVzaChsaW5lc1tpXSk7CiAgICBvdXQgKz0gY29kZUJveChvcGVuWzJdLnRyaW0oKSwgYm9keS5qb2luKCJcbiIpLCBpIDwgbGluZXMubGVuZ3RoKTsKICB9CiAgcmV0dXJuIG91dCArIHRleHRCbG9ja3ModGV4dCk7Cn0KCi8qIC0tLS0tLS0tLS0g4LmE4Lif4Lil4LmM4LmB4LiZ4LiaIC0tLS0tLS0tLS0gKi8KY29uc3QgcmVhZERhdGFVcmwgPSBmaWxlID0+IG5ldyBQcm9taXNlKChvaywgZmFpbCkgPT4gewogIGNvbnN0IHIgPSBuZXcgRmlsZVJlYWRlcigpOwogIHIub25sb2FkID0gKCkgPT4gb2soci5yZXN1bHQpOwogIHIub25lcnJvciA9ICgpID0+IGZhaWwoci5lcnJvcik7CiAgci5yZWFkQXNEYXRhVVJMKGZpbGUpOwp9KTsKYXN5bmMgZnVuY3Rpb24gcmVhZEF0dGFjaG1lbnQoZmlsZSkgewogIGlmICgvXmltYWdlXC8ocG5nfGpwZWd8d2VicHxnaWYpJC8udGVzdChmaWxlLnR5cGUpKSB7CiAgICBpZiAoZmlsZS5zaXplID4gTUFYX0lNQUdFKSB0aHJvdyBuZXcgRXJyb3IoYCR7ZmlsZS5uYW1lfSDguYPguKvguI3guYjguYDguIHguLTguJkgOCBNQmApOwogICAgcmV0dXJuIHsgbmFtZTogZmlsZS5uYW1lLCBpbWFnZTogdHJ1ZSwgZGF0YTogYXdhaXQgcmVhZERhdGFVcmwoZmlsZSkgfTsKICB9CiAgaWYgKGZpbGUuc2l6ZSA+IE1BWF9URVhUICogNCkgdGhyb3cgbmV3IEVycm9yKGAke2ZpbGUubmFtZX0g4LmD4Lir4LiN4LmI4LmA4LiB4Li04LiZ4LmE4LibYCk7CiAgY29uc3QgYnl0ZXMgPSBuZXcgVWludDhBcnJheShhd2FpdCBmaWxlLmFycmF5QnVmZmVyKCkpOwogIGlmIChieXRlcy5zdWJhcnJheSgwLCA4MDAwKS5pbmNsdWRlcygwKSkgdGhyb3cgbmV3IEVycm9yKGDguKLguLHguIfguK3guYjguLLguJkgJHtmaWxlLm5hbWV9IOC5hOC4oeC5iOC5hOC4lOC5iSDguKPguK3guIfguKPguLHguJrguYTguJ/guKXguYzguILguYnguK3guITguKfguLLguKEg4LmC4LiE4LmJ4LiUIOC5geC4peC4sOC4o+C4ueC4m+C4oOC4suC4nmApOwogIGxldCB0ZXh0OwogIHRyeSB7IHRleHQgPSBuZXcgVGV4dERlY29kZXIoInV0Zi04IiwgeyBmYXRhbDogdHJ1ZSB9KS5kZWNvZGUoYnl0ZXMpOyB9CiAgY2F0Y2ggeyB0ZXh0ID0gbmV3IFRleHREZWNvZGVyKCJ3aW5kb3dzLTg3NCIpLmRlY29kZShieXRlcyk7IH0KICBpZiAodGV4dC5zdGFydHNXaXRoKCIlUERGIikpIHRocm93IG5ldyBFcnJvcihg4Lii4Lix4LiH4Lit4LmI4Liy4LiZIFBERiDguYTguKHguYjguYTguJTguYk6ICR7ZmlsZS5uYW1lfWApOwogIGlmICh0ZXh0Lmxlbmd0aCA+IE1BWF9URVhUKSB0aHJvdyBuZXcgRXJyb3IoYCR7ZmlsZS5uYW1lfSDguKLguLLguKfguYDguIHguLTguJkgJHtNQVhfVEVYVC50b0xvY2FsZVN0cmluZygpfSDguJXguLHguKfguK3guLHguIHguKnguKNgKTsKICByZXR1cm4geyBuYW1lOiBmaWxlLm5hbWUsIHRleHQgfTsKfQphc3luYyBmdW5jdGlvbiBhZGRGaWxlcyhsaXN0KSB7CiAgY29uc3QgZmlsZXMgPSBbLi4ubGlzdF07CiAgcmVhZGluZysrOyBzZXRCdXN5KCEhY29udHJvbGxlcik7CiAgZm9yIChjb25zdCBmaWxlIG9mIGZpbGVzKSB7CiAgICB0cnkgewogICAgICBjb25zdCBpdGVtID0gYXdhaXQgcmVhZEF0dGFjaG1lbnQoZmlsZSk7CiAgICAgIHBlbmRpbmcucHVzaChpdGVtKTsgcmVuZGVyUGVuZGluZygpOwogICAgICBpZiAoaXRlbS5pbWFnZSAmJiB2aWV3Lm1vZGVsICYmICF2aWV3Lm1vZGVsLnZpc2lvbikgbm90aWZ5KGAke3ZpZXcubW9kZWwubmFtZX0g4Lit4LmI4Liy4LiZ4Lij4Li54Lib4LmE4Lih4LmI4LmE4LiU4LmJIOC4peC4reC4h+C4quC4peC4seC4muC5guC4oeC5gOC4lOC4pWApOwogICAgfQogICAgY2F0Y2ggKGUpIHsgbm90aWZ5KGUubWVzc2FnZSk7IH0KICB9CiAgcmVhZGluZy0tOyBzZXRCdXN5KCEhY29udHJvbGxlcik7Cn0KY29uc3QgZmlsZUNoaXAgPSBmID0+IGYuaW1hZ2UgJiYgZi5kYXRhCiAgPyBgPGltZyBzcmM9IiR7ZXNjKGYuZGF0YSl9IiBhbHQ9IiR7ZXNjKGYubmFtZSl9Ij5gCiAgOiBgJHtpY29uKCJmaWxlIil9PHNwYW4+JHtlc2MoZi5uYW1lKX08L3NwYW4+YDsKZnVuY3Rpb24gcmVuZGVyUGVuZGluZygpIHsKICAkKCJwZW5kaW5nIikuaW5uZXJIVE1MID0gcGVuZGluZy5tYXAoKGYsIGkpID0+CiAgICBgPGRpdiBjbGFzcz0iY2hpcCI+JHtmaWxlQ2hpcChmKX08YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1pPSIke2l9IiBhcmlhLWxhYmVsPSLguYDguK3guLIgJHtlc2MoZi5uYW1lKX0g4Lit4Lit4LiBIj4ke2ljb24oIngiKX08L2J1dHRvbj48L2Rpdj5gKS5qb2luKCIiKTsKfQoKLyogLS0tLS0tLS0tLSDguYHguKrguJTguIfguILguYnguK3guITguKfguLLguKEgLS0tLS0tLS0tLSAqLwpjb25zdCBTVEFSVEVSUyA9IFsKICB7IGljb246ICJjb2RlIiwgY29sb3I6ICJ2YXIoLS12aW9sZXQpIiwgdGl0bGU6ICLguYDguILguLXguKLguJnguYLguITguYnguJQiLCBub3RlOiAi4Lit4LmI4Liy4LiZ4LmE4Lif4Lil4LmMIENTViDguJTguYnguKfguKIgUHl0aG9uIOC5geC4peC5ieC4p+C4quC4o+C4uOC4m+C4nOC4pSIsIHByb21wdDogIuC5gOC4guC4teC4ouC4meC5guC4hOC5ieC4lCBQeXRob24g4Lit4LmI4Liy4LiZ4LmE4Lif4Lil4LmMIENTViDguYHguKXguYnguKfguKrguKPguLjguJvguJzguKUiIH0sCiAgeyBpY29uOiAid2luZG93IiwgY29sb3I6ICJ2YXIoLS1taW50KSIsIHRpdGxlOiAi4LiX4Liz4Lir4LiZ4LmJ4Liy4LmA4Lin4LmH4LiaIiwgbm90ZTogIuC4meC4suC4rOC4tOC4geC4suC4iOC4seC4muC5gOC4p+C4peC4suC5gOC4m+C5h+C4meC5hOC4n+C4peC5jCBIVE1MIiwgcHJvbXB0OiAi4LiX4Liz4Lir4LiZ4LmJ4Liy4LmA4Lin4LmH4Lia4LiZ4Liy4Lis4Li04LiB4Liy4LiI4Lix4Lia4LmA4Lin4Lil4Liy4LmA4Lib4LmH4LiZ4LmE4Lif4Lil4LmMIEhUTUwiIH0sCiAgeyBpY29uOiAiYm9vayIsIGNvbG9yOiAidmFyKC0tcGVhY2gpIiwgdGl0bGU6ICLguK3guJjguLTguJrguLLguKLguYPguKvguYnguYDguILguYnguLLguYPguIgiLCBub3RlOiAicG9pbnRlciDguYPguJnguKDguLLguKnguLIgQyDguJfguLPguIfguLLguJnguKLguLHguIfguYTguIciLCBwcm9tcHQ6ICLguK3guJjguLTguJrguLLguKLguKfguYjguLIgcG9pbnRlciDguYPguJnguKDguLLguKnguLIgQyDguJfguLPguIfguLLguJnguKLguLHguIfguYTguIciIH0sCiAgeyBpY29uOiAic2VhcmNoIiwgY29sb3I6ICJ2YXIoLS1waW5rKSIsIHRpdGxlOiAi4Lir4Liy4LiI4Li44LiU4Lic4Li04LiUIiwgbm90ZTogIuC5geC4meC4muC5hOC4n+C4peC5jOC5guC4hOC5ieC4lOC5g+C4q+C5ieC4iuC5iOC4p+C4ouC4leC4o+C4p+C4iCIsIGFjdDogImRlYnVnIiB9Cl07CmNvbnN0IFNBTVBMRSA9IFsKICAi4LiZ4Li14LmI4LiE4Li34Lit4LiV4Lix4Lin4Lit4Lii4LmI4Liy4LiH4LiB4Liy4Lij4LmB4Liq4LiU4LiH4Lic4LilIOC5hOC4oeC5iOC5hOC4lOC5ieC4oeC4suC4iOC4suC4gSBBSSIsICIiLAogICJ8IOC5geC4muC4muC4hOC4s+C4leC4reC4miB8IOC4l+C4s+C4reC4sOC5hOC4o+C5hOC4lOC5iSB8IiwgInwtLS18LS0tfCIsICJ8IOC4geC4peC5iOC4reC4h+C5guC4hOC5ieC4lCB8IOC4hOC4seC4lOC4peC4reC4gSDguKvguKPguLfguK3guJTguLLguKfguJnguYzguYLguKvguKXguJQgfCIsICJ8IOC5hOC4n+C4peC5jCBIVE1MIC8gU1ZHIHwg4LiB4LiU4LmB4Liq4LiU4LiH4Lic4Lil4LmE4LiU4LmJIHwiLCAiIiwKICAiYGBgcHl0aG9uIGhlbGxvLnB5IiwgImRlZiBncmVldChuYW1lKToiLCAiICAgICMg4LiX4Lix4LiB4LiX4Liy4Lii4LiV4Liy4Lih4LiK4Li34LmI4LitIiwgIiAgICByZXR1cm4gZlwi4Liq4Lin4Lix4Liq4LiU4Li1IHtuYW1lfVwiIiwgIiIsICJwcmludChncmVldChcImJvc3NcIikpIiwgImBgYCIsICIiLAogICJgYGBodG1sIGJ1dHRvbi5odG1sIiwgIjwhZG9jdHlwZSBodG1sPiIsICI8bWV0YSBjaGFyc2V0PVwidXRmLThcIj4iLCAiPHN0eWxlPmJ1dHRvbiB7IGZvbnQtc2l6ZTogMjRweDsgcGFkZGluZzogMTJweCAyNHB4OyB9PC9zdHlsZT4iLCAiPGJ1dHRvbiBvbmNsaWNrPVwidGhpcy50ZXh0Q29udGVudD0n4LiB4LiU4LmB4Lil4LmJ4LinJ1wiPuC4peC4reC4h+C4geC4lDwvYnV0dG9uPiIsICJgYGAiCl0uam9pbigiXG4iKTsKCmZ1bmN0aW9uIGZpbGxBc3Npc3RhbnQoZWwsIG0sIGlzTGFzdCwgYnVzeSkgewogIGxldCBodG1sID0gIiI7CiAgaWYgKG0ucmVhc29uaW5nKSBodG1sICs9IGA8ZGV0YWlscyR7ZWwucXVlcnlTZWxlY3RvcigiZGV0YWlsc1tvcGVuXSIpID8gIiBvcGVuIiA6ICIifT48c3VtbWFyeT7guILguLHguYnguJnguJXguK3guJnguIHguLLguKPguITguLTguJQ8L3N1bW1hcnk+PGRpdj4ke2VzYyhtLnJlYXNvbmluZyl9PC9kaXY+PC9kZXRhaWxzPmA7CiAgaWYgKG0uY29udGVudCkgaHRtbCArPSBtYXJrZG93bihtLmNvbnRlbnQpOwogIGlmIChidXN5ICYmICFtLmNvbnRlbnQpIGh0bWwgKz0gYDxwPjxpIGNsYXNzPSJwdWxzZSI+PC9pPjwvcD5gOwogIGlmIChtLmVycm9yKSBodG1sICs9IGA8cCBjbGFzcz0iZXJyIj4ke2VzYyhtLmVycm9yKX08L3A+YDsKICBpZiAoIWJ1c3kpIHsKICAgIGh0bWwgKz0gYDxkaXYgY2xhc3M9Im1ldGEiPmA7CiAgICBpZiAobS5jb250ZW50KSBodG1sICs9IGA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1hY3Q9ImNvcHkiPiR7aWNvbigiY29weSIpfTxzcGFuPuC4hOC4seC4lOC4peC4reC4gTwvc3Bhbj48L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1hY3Q9InNhdmUiPiR7aWNvbigiZG93biIpfTxzcGFuPuC4muC4seC4meC4l+C4tuC4geC5gOC4m+C5h+C4meC5hOC4n+C4peC5jDwvc3Bhbj48L2J1dHRvbj5gOwogICAgaWYgKGlzTGFzdCAmJiAhbS5zYW1wbGUpIGh0bWwgKz0gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLWFjdD0icmV0cnkiPiR7aWNvbigicmVkbyIpfTxzcGFuPuC4leC4reC4muC5g+C4q+C4oeC5iDwvc3Bhbj48L2J1dHRvbj5gOwogICAgY29uc3QgaW5mbyA9IFttLm1vZGVsLCBtLnRwcyAmJiBgJHttLnRwcy50b0ZpeGVkKDEpfSB0b2svc2BdLmZpbHRlcihCb29sZWFuKS5qb2luKCIgwrcgIik7CiAgICBpZiAoaW5mbykgaHRtbCArPSBgPHNwYW4+JHtlc2MoaW5mbyl9PC9zcGFuPmA7CiAgICBodG1sICs9IGA8L2Rpdj5gOwogIH0KICBlbC5xdWVyeVNlbGVjdG9yKCIuYm9keSIpLmlubmVySFRNTCA9IGh0bWw7Cn0KZnVuY3Rpb24gZW1wdHlTdGF0ZSgpIHsKICBjb25zdCBob3VyID0gbmV3IERhdGUoKS5nZXRIb3VycygpOwogIGNvbnN0IGhlbGxvID0gaG91ciA8IDUgPyAi4Lii4Lix4LiH4LmE4Lih4LmI4LiZ4Lit4LiZ4LmA4Lir4Lij4LitIiA6IGhvdXIgPCAxMiA/ICLguKrguKfguLHguKrguJTguLXguJXguK3guJnguYDguIrguYnguLIiIDogaG91ciA8IDE2ID8gIuC4quC4p+C4seC4quC4lOC4teC4leC4reC4meC4muC5iOC4suC4oiIgOiBob3VyIDwgMTkgPyAi4Liq4Lin4Lix4Liq4LiU4Li14LiV4Lit4LiZ4LmA4Lii4LmH4LiZIiA6ICLguKrguKfguLHguKrguJTguLXguJXguK3guJnguITguYjguLMiOwogIHJldHVybiBgPGRpdiBjbGFzcz0iZW1wdHkiPjxkaXYgY2xhc3M9Im9yYiIgYXJpYS1oaWRkZW49InRydWUiPjxpPjwvaT48L2Rpdj4KICAgIDxoMT4ke2hlbGxvfTxicj7guKfguLHguJnguJnguLXguYnguYPguKvguYnguIrguYjguKfguKLguK3guLDguYTguKPguJTguLU8L2gxPgogICAgPHA+4LmB4LiZ4Lia4LmE4Lif4Lil4LmM4LmC4LiE4LmJ4LiUIOC4guC5ieC4reC4hOC4p+C4suC4oSDguKvguKPguLfguK3guKPguLnguJvguKDguLLguJ4g4LmB4Lil4LmJ4Lin4LiW4Liy4Lih4LmE4LiU4LmJ4LmA4Lil4LiiPC9wPgogICAgPGRpdiBjbGFzcz0ic3RhcnRlcnMiPiR7U1RBUlRFUlMubWFwKChzLCBuKSA9PiBgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJzdGFydGVyIiBzdHlsZT0iLS1jOiR7cy5jb2xvcn07LS1uOiR7bn0iIGRhdGEtYWN0PSIke3MuYWN0IHx8ICJzdGFydGVyIn0iIGRhdGEtcHJvbXB0PSIke2VzYyhzLnByb21wdCB8fCAiIil9Ij4ke2ljb24ocy5pY29uKX08Yj4ke3MudGl0bGV9PC9iPjxzbWFsbD4ke3Mubm90ZX08L3NtYWxsPjwvYnV0dG9uPmApLmpvaW4oIiIpfTwvZGl2PgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJsaW5rIiBkYXRhLWFjdD0ic2FtcGxlIj7guJTguLnguJXguLHguKfguK3guKLguYjguLLguIfguIHguLLguKPguYHguKrguJTguIfguJzguKU8L2J1dHRvbj48L2Rpdj5gOwp9CmZ1bmN0aW9uIG1lc3NhZ2VFbChtLCBpKSB7CiAgY29uc3QgZWwgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJkaXYiKTsKICBlbC5jbGFzc05hbWUgPSBgbXNnICR7bS5yb2xlfWA7CiAgZWwuZGF0YXNldC5pID0gaTsKICBlbC5pbm5lckhUTUwgPSBgPGRpdiBjbGFzcz0iYm9keSI+PC9kaXY+YDsKICBpZiAobS5yb2xlID09PSAidXNlciIpIHsKICAgIGVsLmZpcnN0Q2hpbGQudGV4dENvbnRlbnQgPSBtLmNvbnRlbnQ7CiAgICBpZiAoIW0uY29udGVudCkgZWwuZmlyc3RDaGlsZC5yZW1vdmUoKTsKICAgIGlmIChtLmZpbGVzKSBlbC5pbnNlcnRBZGphY2VudEhUTUwoImFmdGVyYmVnaW4iLCBgPGRpdiBjbGFzcz0iZmlsZXMiPiR7bS5maWxlcy5tYXAoZiA9PiBgPGRpdiBjbGFzcz0iY2hpcCI+JHtmaWxlQ2hpcChmKX08L2Rpdj5gKS5qb2luKCIiKX08L2Rpdj5gKTsKICB9IGVsc2UgZmlsbEFzc2lzdGFudChlbCwgbSwgaSA9PT0gY3VycmVudC5tZXNzYWdlcy5sZW5ndGggLSAxLCBmYWxzZSk7CiAgcmV0dXJuIGVsOwp9CmZ1bmN0aW9uIHRvRW5kKCkgewogIGNvbnN0IGxvZyA9ICQoImxvZyIpOwogIGxvZy5zY3JvbGxUb3AgPSBsb2cuc2Nyb2xsSGVpZ2h0Owp9CmZ1bmN0aW9uIHJlbmRlcigpIHsKICBjb25zdCBjb2wgPSAkKCJjb2wiKTsKICBjb2wuaW5uZXJIVE1MID0gY3VycmVudC5tZXNzYWdlcy5sZW5ndGggPyAiIiA6IGVtcHR5U3RhdGUoKTsKICBjb2wuYXBwZW5kKC4uLmN1cnJlbnQubWVzc2FnZXMubWFwKG1lc3NhZ2VFbCkpOwogIHN0aWNrID0gdHJ1ZTsKICAkKCJ0b0JvdHRvbSIpLmhpZGRlbiA9IHRydWU7CiAgaWYgKGN1cnJlbnQubWVzc2FnZXMubGVuZ3RoKSB0b0VuZCgpOwogIGVsc2UgJCgibG9nIikuc2Nyb2xsVG9wID0gMDsKICByZW5kZXJDaGF0cygpOwp9CmNvbnN0IEZFTkNFID0gL15bIFx0XSooYHszLH18fnszLH0pKFteYF0qKSQvOwpjb25zdCB0b05vZGVzID0gaHRtbCA9PiB7IGNvbnN0IHQgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJ0ZW1wbGF0ZSIpOyB0LmlubmVySFRNTCA9IGh0bWw7IHJldHVybiBbLi4udC5jb250ZW50LmNoaWxkTm9kZXNdOyB9OwpmdW5jdGlvbiBzdHJlYW1lcihlbCwgbSkgewogIGNvbnN0IGJvZHkgPSBlbC5xdWVyeVNlbGVjdG9yKCIuYm9keSIpOwogIGNvbnN0IFtwdWxzZV0gPSB0b05vZGVzKGA8cD48aSBjbGFzcz0icHVsc2UiPjwvaT48L3A+YCk7CiAgbGV0IHBvcyA9IDAsIHNjYW4gPSAwLCBmZW5jZSA9IG51bGwsIHRhaWwgPSBbXSwgb3BlbiA9IG51bGwsIHRoaW5rID0gbnVsbDsKICBib2R5LnJlcGxhY2VDaGlsZHJlbihwdWxzZSk7CiAgcmV0dXJuICgpID0+IHsKICAgIGlmIChtLnJlYXNvbmluZykgewogICAgICBpZiAoIXRoaW5rKSB7CiAgICAgICAgYm9keS5wcmVwZW5kKC4uLnRvTm9kZXMoYDxkZXRhaWxzPjxzdW1tYXJ5PuC4guC4seC5ieC4meC4leC4reC4meC4geC4suC4o+C4hOC4tOC4lDwvc3VtbWFyeT48ZGl2PjwvZGl2PjwvZGV0YWlscz5gKSk7CiAgICAgICAgdGhpbmsgPSBib2R5LmZpcnN0Q2hpbGQubGFzdENoaWxkOwogICAgICB9CiAgICAgIGlmICh0aGluay50ZXh0Q29udGVudC5sZW5ndGggIT09IG0ucmVhc29uaW5nLmxlbmd0aCkgdGhpbmsudGV4dENvbnRlbnQgPSBtLnJlYXNvbmluZzsKICAgIH0KICAgIGNvbnN0IHNyYyA9IG0uY29udGVudDsKICAgIGlmICghc3JjKSByZXR1cm47CiAgICBwdWxzZS5yZW1vdmUoKTsKICAgIGxldCBjdXQgPSBwb3MsIG5sOwogICAgd2hpbGUgKChubCA9IHNyYy5pbmRleE9mKCJcbiIsIHNjYW4pKSA+PSAwKSB7CiAgICAgIGNvbnN0IGxpbmUgPSBzcmMuc2xpY2Uoc2NhbiwgbmwpOwogICAgICBpZiAoZmVuY2UpIHsKICAgICAgICBpZiAoZmVuY2UudGVzdChsaW5lKSkgeyBmZW5jZSA9IG51bGw7IGN1dCA9IG5sICsgMTsgfQogICAgICB9IGVsc2UgewogICAgICAgIGNvbnN0IGYgPSBsaW5lLm1hdGNoKEZFTkNFKTsKICAgICAgICBpZiAoZikgeyBjdXQgPSBzY2FuOyBmZW5jZSA9IG5ldyBSZWdFeHAoYF5bIFxcdF0qJHtmWzFdWzBdfXske2ZbMV0ubGVuZ3RofSx9WyBcXHRdKiRgKTsgfQogICAgICAgIGVsc2UgaWYgKCFsaW5lLnRyaW0oKSkgY3V0ID0gbmwgKyAxOwogICAgICB9CiAgICAgIHNjYW4gPSBubCArIDE7CiAgICB9CiAgICBpZiAoY3V0ID4gcG9zKSB7CiAgICAgIHRhaWwuZm9yRWFjaChuID0+IG4ucmVtb3ZlKCkpOwogICAgICB0YWlsID0gW107IG9wZW4gPSBudWxsOwogICAgICBib2R5LmFwcGVuZCguLi50b05vZGVzKG1hcmtkb3duKHNyYy5zbGljZShwb3MsIGN1dCkpKSk7CiAgICAgIHBvcyA9IGN1dDsKICAgIH0KICAgIGNvbnN0IHJlc3QgPSBzcmMuc2xpY2UocG9zKTsKICAgIGlmIChmZW5jZSAmJiBvcGVuKSB7CiAgICAgIG9wZW4udGV4dENvbnRlbnQgPSByZXN0LnNsaWNlKHJlc3QuaW5kZXhPZigiXG4iKSArIDEpLnJlcGxhY2UoL1xuWyBcdF0qKGB7Myx9fH57Myx9KVsgXHRdKiQvLCAiIik7CiAgICAgIHJldHVybjsKICAgIH0KICAgIHRhaWwuZm9yRWFjaChuID0+IG4ucmVtb3ZlKCkpOwogICAgdGFpbCA9IHRvTm9kZXMobWFya2Rvd24ocmVzdCkpOwogICAgYm9keS5hcHBlbmQoLi4udGFpbCk7CiAgICBvcGVuID0gZmVuY2UgJiYgcmVzdC5pbmNsdWRlcygiXG4iKSA/IHRhaWwuZmluZChuID0+IG4uY2xhc3NMaXN0Py5jb250YWlucygiY29kZSIpKT8ucXVlcnlTZWxlY3RvcigiY29kZSIpIDogbnVsbDsKICB9Owp9CmZ1bmN0aW9uIHJlbmRlckNoYXRzKCkgewogIGNvbnN0IHEgPSAoJCgiY2hhdFNlYXJjaCIpPy52YWx1ZSB8fCAiIikudHJpbSgpLnRvTG93ZXJDYXNlKCk7CiAgY29uc3QgZmlsdGVyZWQgPSBxID8gY2hhdHMuZmlsdGVyKGMgPT4gKGMudGl0bGUgfHwgIiIpLnRvTG93ZXJDYXNlKCkuaW5jbHVkZXMocSkpIDogY2hhdHM7CiAgJCgiY2hhdHMiKS5pbm5lckhUTUwgPSBmaWx0ZXJlZC5tYXAoYyA9PgogICAgYDxsaSBjbGFzcz0iJHtjLmlkID09PSBjdXJyZW50LmlkID8gIm9uIiA6ICIifSIgZGF0YS1pZD0iJHtlc2MoYy5pZCl9Ij4KICAgICAgPGJ1dHRvbiBjbGFzcz0ib3BlbiIgdGl0bGU9IiR7ZXNjKGMudGl0bGUpfSI+JHtlc2MoYy50aXRsZSl9PC9idXR0b24+CiAgICAgIDxidXR0b24gY2xhc3M9InJlbiIgYXJpYS1sYWJlbD0i4LmA4Lib4Lil4Li14LmI4Lii4LiZ4LiK4Li34LmI4Lit4LmB4LiK4LiVIiB0aXRsZT0i4LmA4Lib4Lil4Li14LmI4Lii4LiZ4LiK4Li34LmI4LitIj4ke2ljb24oImVkaXQiKX08L2J1dHRvbj4KICAgICAgPGJ1dHRvbiBjbGFzcz0iZGVsIiBhcmlhLWxhYmVsPSLguKXguJrguYHguIrguJXguJnguLXguYkiIHRpdGxlPSLguKXguJoiPiR7aWNvbigieCIpfTwvYnV0dG9uPjwvbGk+YCkuam9pbigiIik7Cn0KCi8qIC0tLS0tLS0tLS0g4LmA4Liq4LmJ4LiZ4LiE4Lin4Liy4Lih4LmA4Lij4LmH4LinIC0tLS0tLS0tLS0gKi8KZnVuY3Rpb24gZHJhd1RyYWNlKCkgewogIGNvbnN0IGN2ID0gJCgidHJhY2UiKSwgciA9IHdpbmRvdy5kZXZpY2VQaXhlbFJhdGlvIHx8IDE7CiAgY29uc3QgdyA9IGN2LmNsaWVudFdpZHRoLCBoID0gY3YuY2xpZW50SGVpZ2h0OwogIGlmIChjdi53aWR0aCAhPT0gTWF0aC5yb3VuZCh3ICogcikgfHwgY3YuaGVpZ2h0ICE9PSBNYXRoLnJvdW5kKGggKiByKSkgeyBjdi53aWR0aCA9IE1hdGgucm91bmQodyAqIHIpOyBjdi5oZWlnaHQgPSBNYXRoLnJvdW5kKGggKiByKTsgfQogIGNvbnN0IGcgPSBjdi5nZXRDb250ZXh0KCIyZCIpOwogIGcuc2V0VHJhbnNmb3JtKHIsIDAsIDAsIHIsIDAsIDApOwogIGcuY2xlYXJSZWN0KDAsIDAsIHcsIGgpOwogIGcuc3Ryb2tlU3R5bGUgPSBnZXRDb21wdXRlZFN0eWxlKGN2KS5jb2xvcjsgZy5saW5lV2lkdGggPSAyOyBnLmxpbmVKb2luID0gInJvdW5kIjsKICBnLmJlZ2luUGF0aCgpOwogIGNvbnN0IG4gPSA4MCwgbWF4ID0gTWF0aC5tYXgoMSwgLi4uc2FtcGxlcykgKiAxLjE1OwogIGZvciAobGV0IGkgPSAwOyBpIDwgbjsgaSsrKSB7CiAgICBjb25zdCB2ID0gc2FtcGxlc1tzYW1wbGVzLmxlbmd0aCAtIG4gKyBpXSB8fCAwOwogICAgY29uc3QgeCA9IGkgLyAobiAtIDEpICogdywgeSA9IGggLSAzIC0gdiAvIG1heCAqIChoIC0gOCk7CiAgICBpID8gZy5saW5lVG8oeCwgeSkgOiBnLm1vdmVUbyh4LCB5KTsKICB9CiAgZy5zdHJva2UoKTsKfQoKLyogLS0tLS0tLS0tLSDguKrguYjguIfguYHguKXguLDguKPguLHguJogLS0tLS0tLS0tLSAqLwpsZXQgaGVhbHRoU2VxID0gMCwgaGVhbHRoVGltZXIsIG1vZGVsc0h0bWwgPSAiIjsKZnVuY3Rpb24gc2hvd1N0YXR1cyhzdGF0ZSwgbGFiZWwpIHsKICBjb25zdCBkb3QgPSAiZG90ICIgKyAoc3RhdGUgPT09ICJvZmYiID8gIiIgOiBzdGF0ZSk7CiAgaWYgKCQoImRvdCIpLmNsYXNzTmFtZSAhPT0gZG90KSAkKCJkb3QiKS5jbGFzc05hbWUgPSBkb3Q7CiAgaWYgKCQoInN0YXR1c1RleHQiKS50ZXh0Q29udGVudCAhPT0gbGFiZWwpICQoInN0YXR1c1RleHQiKS50ZXh0Q29udGVudCA9IGxhYmVsOwp9CmZ1bmN0aW9uIHJlbmRlck1vZGVscygpIHsKICBjb25zdCB3b3JkID0gbSA9PiAhbS5pbnN0YWxsZWQgPyAi4Lii4Lix4LiH4LmE4Lih4LmI4LmC4Lir4Lil4LiUIiA6IHsgbG9hZGluZzogIuC4geC4s+C4peC4seC4h+C5guC4q+C4peC4lCIsIGxvYWRlZDogIuC5g+C4meC4q+C4meC5iOC4p+C4ouC4hOC4p+C4suC4oeC4iOC4syIsIGZhaWxlZDogIuC5guC4q+C4peC4lOC5hOC4oeC5iOC5hOC4lOC5iSIgfVttLnN0YXR1c10gfHwgIuC4nuC4o+C5ieC4reC4oSI7CiAgY29uc3QgaHRtbCA9IHZpZXcubW9kZWxzLm1hcChtID0+IGA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Im1vZGVsJHt2aWV3Lm1vZGVsPy5pZCA9PT0gbS5pZCA/ICIgb24iIDogIiJ9IiBkYXRhLWlkPSIke2VzYyhtLmlkKX0iJHttLmluc3RhbGxlZCA/ICIiIDogIiBkaXNhYmxlZCJ9PjxiPiR7ZXNjKGAke20ubmFtZX0gJHttLnNpemV9YCl9PC9iPjxlbT4ke3dvcmQobSl9PC9lbT48c21hbGw+JHtlc2MoW20ubm90ZSwgbS5tYiA/IGAkeyhtLm1iIC8gMTAyNCkudG9GaXhlZCgxKX0gR0JgIDogIiIsIG0udmlzaW9uID8gIuC4reC5iOC4suC4meC4o+C4ueC4m+C5hOC4lOC5iSIgOiAiIl0uZmlsdGVyKEJvb2xlYW4pLmpvaW4oIiDCtyAiKSl9PC9zbWFsbD48L2J1dHRvbj5gKS5qb2luKCIiKQogICAgfHwgYDxwIGNsYXNzPSJoaW50Ij7guJXguLTguJTguJXguYjguK3guYDguIvguLTguKPguYzguJ/guYDguKfguK3guKPguYzguYTguKHguYjguYTguJTguYk8L3A+YDsKICBpZiAoaHRtbCAhPT0gbW9kZWxzSHRtbCkgJCgibW9kZWxMaXN0IikuaW5uZXJIVE1MID0gbW9kZWxzSHRtbCA9IGh0bWw7Cn0KYXN5bmMgZnVuY3Rpb24gY2hlY2tIZWFsdGgoKSB7CiAgY29uc3Qgc2VxID0gKytoZWFsdGhTZXE7CiAgY2xlYXJUaW1lb3V0KGhlYWx0aFRpbWVyKTsKICBpZiAoIWRvY3VtZW50LmhpZGRlbikgewogICAgY29uc3QgcmVzdWx0ID0gYXdhaXQgY2hlY2tBSShjZmcpOwogICAgaWYgKHNlcSAhPT0gaGVhbHRoU2VxKSByZXR1cm47CiAgICB2aWV3ID0gcmVzdWx0OwogICAgc2hvd1N0YXR1cyh2aWV3LnN0YXRlLCB2aWV3LmxhYmVsKTsKICAgIGlmICgkKCJtb2RlbHMiKS5vcGVuKSByZW5kZXJNb2RlbHMoKTsKICB9CiAgaGVhbHRoVGltZXIgPSBzZXRUaW1lb3V0KGNoZWNrSGVhbHRoLCB2aWV3LnN0YXRlID09PSAid2FpdCIgPyAxMjAwIDogODAwMCk7Cn0KZnVuY3Rpb24gc2V0QnVzeShvbikgewogIGNvbnN0IGIgPSAkKCJzZW5kIik7CiAgYi5jbGFzc0xpc3QudG9nZ2xlKCJzdG9wIiwgb24pOwogIGIuc2V0QXR0cmlidXRlKCJhcmlhLWxhYmVsIiwgb24gPyAi4Lir4Lii4Li44LiUIiA6ICLguKrguYjguIciKTsKICBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC50b2dnbGUoImJ1c3kiLCBvbik7CiAgYi5kaXNhYmxlZCA9ICFvbiAmJiByZWFkaW5nID4gMDsKfQoKZnVuY3Rpb24gdG9BcGkobSwgdmlzaW9uKSB7CiAgaWYgKCFtLmZpbGVzKSByZXR1cm4gbS5jb250ZW50OwogIGxldCB0ZXh0ID0gbS5jb250ZW50OwogIGNvbnN0IGltYWdlcyA9IFtdOwogIGZvciAoY29uc3QgZiBvZiBtLmZpbGVzKSB7CiAgICBpZiAoZi5pbWFnZSkgewogICAgICBpZiAoZi5kYXRhICYmIHZpc2lvbikgaW1hZ2VzLnB1c2goeyB0eXBlOiAiaW1hZ2VfdXJsIiwgaW1hZ2VfdXJsOiB7IHVybDogZi5kYXRhIH0gfSk7CiAgICAgIGVsc2UgdGV4dCArPSBgXG5cbijguKPguLnguJsgJHtmLm5hbWV9ICR7Zi5kYXRhID8gIuC5guC4oeC5gOC4lOC4peC4meC4teC5ieC4reC5iOC4suC4meC5hOC4oeC5iOC5hOC4lOC5iSIgOiAi4LmE4Lih4LmI4LmE4LiU4LmJ4LiW4Li54LiB4LmA4LiB4LmH4Lia4LmE4Lin4LmJIn0pYDsKICAgIH0gZWxzZSB7CiAgICAgIGNvbnN0IGxvbmdlc3QgPSBNYXRoLm1heCgyLCAuLi4oZi50ZXh0Lm1hdGNoKC9gKy9nKSB8fCBbXSkubWFwKHMgPT4gcy5sZW5ndGgpKTsKICAgICAgY29uc3QgZmVuY2UgPSAiYCIucmVwZWF0KGxvbmdlc3QgKyAxKTsKICAgICAgdGV4dCArPSBgXG5cbuC5hOC4n+C4peC5jCAke2YubmFtZX1cbiR7ZmVuY2V9XG4ke2YudGV4dH1cbiR7ZmVuY2V9YDsKICAgIH0KICB9CiAgcmV0dXJuIGltYWdlcy5sZW5ndGggPyBbeyB0eXBlOiAidGV4dCIsIHRleHQgfSwgLi4uaW1hZ2VzXSA6IHRleHQ7Cn0KZnVuY3Rpb24gYnVpbGRIaXN0b3J5KG1lc3NhZ2VzLCB2aXNpb24pIHsKICBjb25zdCBwYXJ0cyA9IGMgPT4gdHlwZW9mIGMgPT09ICJzdHJpbmciID8gW3sgdHlwZTogInRleHQiLCB0ZXh0OiBjIH1dIDogYzsKICBjb25zdCBvdXQgPSBbeyByb2xlOiAic3lzdGVtIiwgY29udGVudDogW2NmZy5zeXN0ZW0udHJpbSgpLCBGSUxFX0hJTlRdLmZpbHRlcihCb29sZWFuKS5qb2luKCJcbiIpIH1dOwogIGZvciAoY29uc3QgbSBvZiBtZXNzYWdlcykgewogICAgaWYgKG0ucm9sZSA9PT0gImFzc2lzdGFudCIgJiYgIW0uY29udGVudCkgY29udGludWU7CiAgICBjb25zdCBjb250ZW50ID0gdG9BcGkobSwgdmlzaW9uKSwgcHJldiA9IG91dFtvdXQubGVuZ3RoIC0gMV07CiAgICBpZiAocHJldi5yb2xlID09PSBtLnJvbGUpIHByZXYuY29udGVudCA9IFsuLi5wYXJ0cyhwcmV2LmNvbnRlbnQpLCAuLi5wYXJ0cyhjb250ZW50KV07CiAgICBlbHNlIG91dC5wdXNoKHsgcm9sZTogbS5yb2xlLCBjb250ZW50IH0pOwogIH0KICByZXR1cm4gb3V0Owp9Cgphc3luYyBmdW5jdGlvbiBnZW5lcmF0ZSgpIHsKICBjb25zdCBjaGF0ID0gY3VycmVudDsKICBjb25zdCBtc2cgPSB7IHJvbGU6ICJhc3Npc3RhbnQiLCBjb250ZW50OiAiIiwgcmVhc29uaW5nOiAiIiB9OwogIGNvbnN0IGN0bCA9IGNvbnRyb2xsZXIgPSBuZXcgQWJvcnRDb250cm9sbGVyKCk7CiAgc2V0QnVzeSh0cnVlKTsKICAkKCJjb2wiKS5xdWVyeVNlbGVjdG9yQWxsKCJbZGF0YS1hY3Q9cmV0cnldIikuZm9yRWFjaChiID0+IGIucmVtb3ZlKCkpOwogIGNoYXQubWVzc2FnZXMucHVzaChtc2cpOwogIGNvbnN0IGVsID0gbWVzc2FnZUVsKG1zZywgY2hhdC5tZXNzYWdlcy5sZW5ndGggLSAxKTsKICBlbC5jbGFzc0xpc3QuYWRkKCJsaXZlIik7CiAgJCgiY29sIikuYXBwZW5kKGVsKTsKICBjb25zdCBwYWludCA9IHN0cmVhbWVyKGVsLCBtc2cpOwogIHN0aWNrID0gdHJ1ZTsKICB0b0VuZCgpOwogIHNhbXBsZXMubGVuZ3RoID0gMDsKCiAgbGV0IGZyYW1lID0gMCwgY291bnQgPSAwLCB0aWNrZWQgPSAwLCBsYXN0ID0gcGVyZm9ybWFuY2Uubm93KCk7CiAgY29uc3QgdGljayA9ICgpID0+IHsgZnJhbWUgPSAwOyBwYWludCgpOyBpZiAoc3RpY2spIHRvRW5kKCk7IH07CiAgY29uc3QgcHVzaCA9IGtleSA9PiBzID0+IHsgbXNnW2tleV0gKz0gczsgY291bnQrKzsgZnJhbWUgfHw9IHJlcXVlc3RBbmltYXRpb25GcmFtZSh0aWNrKTsgfTsKICBjb25zdCBtZXRlciA9IHNldEludGVydmFsKCgpID0+IHsKICAgIGNvbnN0IG5vdyA9IHBlcmZvcm1hbmNlLm5vdygpLCByYXRlID0gKGNvdW50IC0gdGlja2VkKSAvICgobm93IC0gbGFzdCkgLyAxMDAwKTsKICAgIHRpY2tlZCA9IGNvdW50OyBsYXN0ID0gbm93OwogICAgaWYgKCFjb3VudCkgcmV0dXJuOwogICAgc2FtcGxlcy5wdXNoKHJhdGUpOwogICAgaWYgKHNhbXBsZXMubGVuZ3RoID4gODApIHNhbXBsZXMuc2hpZnQoKTsKICAgICQoInNwZWVkIikudGV4dENvbnRlbnQgPSBgJHtyYXRlLnRvRml4ZWQoMSl9IHRvay9zYDsKICAgIGRyYXdUcmFjZSgpOwogIH0sIDQwMCk7CgogIHRyeSB7CiAgICBpZiAoIXZpZXcubW9kZWwpIGF3YWl0IGNoZWNrSGVhbHRoKCk7CiAgICBjb25zdCBtb2RlbCA9IHZpZXcubW9kZWw7CiAgICBtc2cubW9kZWwgPSBtb2RlbD8ubmFtZTsKICAgIGNvbnN0IGhpc3RvcnkgPSBidWlsZEhpc3RvcnkoY2hhdC5tZXNzYWdlcywgbW9kZWwgPyBtb2RlbC52aXNpb24gOiB0cnVlKTsKICAgIGlmIChtb2RlbCAmJiBtb2RlbC5zdGF0dXMgIT09ICJsb2FkZWQiKSBzZXRUaW1lb3V0KGNoZWNrSGVhbHRoLCA1MDApOwogICAgZm9yICg7OykgewogICAgICB0cnkgewogICAgICAgIGNvbnN0IHJlc3VsdCA9IGF3YWl0IGFza0FJKHsgbWVzc2FnZXM6IGhpc3RvcnksIGNmZywgbW9kZWw6IG1vZGVsPy5pZCwgc2lnbmFsOiBjdGwuc2lnbmFsLCBvblRleHQ6IHB1c2goImNvbnRlbnQiKSwgb25UaGluazogcHVzaCgicmVhc29uaW5nIikgfSk7CiAgICAgICAgaWYgKHJlc3VsdD8udHBzKSBtc2cudHBzID0gcmVzdWx0LnRwczsKICAgICAgICBicmVhazsKICAgICAgfSBjYXRjaCAoZSkgewogICAgICAgIGlmIChlLmNvZGUgIT09ICJjdHgiIHx8IGhpc3RvcnkubGVuZ3RoIDw9IDIpIHRocm93IGU7CiAgICAgICAgaGlzdG9yeS5zcGxpY2UoMSwgMik7CiAgICAgICAgbm90aWZ5KCLguJXguLHguJTguILguYnguK3guITguKfguLLguKHguYDguIHguYjguLLguK3guK3guIHguYPguKvguYnguJ7guK3guJTguLXguIHguLHguJrguITguKfguLLguKHguIjguLPguYLguKHguYDguJTguKUiKTsKICAgICAgfQogICAgfQogIH0gY2F0Y2ggKGUpIHsKICAgIGlmIChlLm5hbWUgIT09ICJBYm9ydEVycm9yIikgbXNnLmVycm9yID0gZS5tZXNzYWdlOwogIH0gZmluYWxseSB7CiAgICBjbGVhckludGVydmFsKG1ldGVyKTsKICAgIGNhbmNlbEFuaW1hdGlvbkZyYW1lKGZyYW1lKTsKICAgIGVsLmNsYXNzTGlzdC5yZW1vdmUoImxpdmUiKTsKICAgIGlmIChjb250cm9sbGVyID09PSBjdGwpIHsgY29udHJvbGxlciA9IG51bGw7IHNldEJ1c3koZmFsc2UpOyB9CiAgICBzZXRUaW1lb3V0KCgpID0+IHsKICAgICAgaWYgKCFjb250cm9sbGVyICYmIG1zZ1F1ZXVlLmxlbmd0aCkgewogICAgICAgIGNvbnN0IG5leHQgPSBtc2dRdWV1ZS5zaGlmdCgpOwogICAgICAgIHJlbmRlclF1ZXVlKCk7CiAgICAgICAgaWYgKG5leHQuZmlsZXMpIHBlbmRpbmcucHVzaCguLi5uZXh0LmZpbGVzKTsKICAgICAgICBzZW5kKG5leHQudGV4dCk7CiAgICAgIH0KICAgIH0sIDgwKTsKICAgIGlmIChtc2cudHBzKSAkKCJzcGVlZCIpLnRleHRDb250ZW50ID0gYCR7bXNnLnRwcy50b0ZpeGVkKDEpfSB0b2svc2A7CiAgICBpZiAoIW1zZy5jb250ZW50ICYmICFtc2cuZXJyb3IpIG1zZy5lcnJvciA9IGN0bC5zaWduYWwuYWJvcnRlZCA/ICLguKvguKLguLjguJTguIHguYjguK3guJnguYTguJTguYnguITguLPguJXguK3guJoiIDogIkFJIOC5hOC4oeC5iOC5hOC4lOC5ieC4quC5iOC4h+C4guC5ieC4reC4hOC4p+C4suC4oeC4geC4peC4seC4muC4oeC4siI7CiAgICBpZiAoZWwuaXNDb25uZWN0ZWQpIHsKICAgICAgZmlsbEFzc2lzdGFudChlbCwgbXNnLCB0cnVlLCBmYWxzZSk7CiAgICAgIGlmIChzdGljaykgdG9FbmQoKTsKICAgIH0KICAgIGlmIChtc2cuY29udGVudCAmJiAhY3RsLnNpZ25hbC5hYm9ydGVkKSBub3RpZnlXZWJGaW5pc2gobXNnLmNvbnRlbnQpOwogICAgcGVyc2lzdCgpOwogICAgY2hlY2tIZWFsdGgoKTsKICB9Cn0KCgpmdW5jdGlvbiBwbGF5V2ViQ2hpbWUoKSB7CiAgdHJ5IHsKICAgIGNvbnN0IGN0eCA9IG5ldyAod2luZG93LkF1ZGlvQ29udGV4dCB8fCB3aW5kb3cud2Via2l0QXVkaW9Db250ZXh0KSgpOwogICAgY29uc3Qgbm93ID0gY3R4LmN1cnJlbnRUaW1lOwogICAgWzU4Ny4zMywgODgwXS5mb3JFYWNoKChmcmVxLCBpZHgpID0+IHsKICAgICAgY29uc3Qgb3NjID0gY3R4LmNyZWF0ZU9zY2lsbGF0b3IoKSwgZ2FpbiA9IGN0eC5jcmVhdGVHYWluKCk7CiAgICAgIG9zYy50eXBlID0gInNpbmUiOyBvc2MuZnJlcXVlbmN5LnNldFZhbHVlQXRUaW1lKGZyZXEsIG5vdyArIGlkeCAqIDAuMDkpOwogICAgICBnYWluLmdhaW4uc2V0VmFsdWVBdFRpbWUoMC4wNiwgbm93ICsgaWR4ICogMC4wOSk7CiAgICAgIGdhaW4uZ2Fpbi5leHBvbmVudGlhbFJhbXBUb1ZhbHVlQXRUaW1lKDAuMDAwMSwgbm93ICsgaWR4ICogMC4wOSArIDAuMjUpOwogICAgICBvc2MuY29ubmVjdChnYWluKTsgZ2Fpbi5jb25uZWN0KGN0eC5kZXN0aW5hdGlvbik7CiAgICAgIG9zYy5zdGFydChub3cgKyBpZHggKiAwLjA5KTsgb3NjLnN0b3Aobm93ICsgaWR4ICogMC4wOSArIDAuMjYpOwogICAgfSk7CiAgfSBjYXRjaCB7fQp9CmZ1bmN0aW9uIG5vdGlmeVdlYkZpbmlzaChwcmV2aWV3KSB7CiAgcGxheVdlYkNoaW1lKCk7CiAgaWYgKCJOb3RpZmljYXRpb24iIGluIHdpbmRvdyAmJiBOb3RpZmljYXRpb24ucGVybWlzc2lvbiA9PT0gImdyYW50ZWQiICYmIGRvY3VtZW50LmhpZGRlbikgewogICAgdHJ5IHsgbmV3IE5vdGlmaWNhdGlvbigiTG9jYWxBSSBTdHVkaW8g4LiV4Lit4Lia4LmA4Liq4Lij4LmH4LiI4LmB4Lil4LmJ4LinIiwgeyBib2R5OiAocHJldmlldyB8fCAiIikuc2xpY2UoMCwgMTIwKSB9KTsgfSBjYXRjaCB7fQogIH0KfQoKZnVuY3Rpb24gc2VuZCh0ZXh0KSB7CiAgaWYgKCJOb3RpZmljYXRpb24iIGluIHdpbmRvdyAmJiBOb3RpZmljYXRpb24ucGVybWlzc2lvbiA9PT0gImRlZmF1bHQiKSBOb3RpZmljYXRpb24ucmVxdWVzdFBlcm1pc3Npb24oKS5jYXRjaCgoKSA9PiB7fSk7CiAgdGV4dCA9IHRleHQudHJpbSgpOwogIGlmICgoIXRleHQgJiYgIXBlbmRpbmcubGVuZ3RoKSB8fCBjb250cm9sbGVyIHx8IHJlYWRpbmcpIHJldHVybjsKICBpZiAoIWNoYXRzLmluY2x1ZGVzKGN1cnJlbnQpKSBjaGF0cy51bnNoaWZ0KGN1cnJlbnQpOwogIGlmICghY3VycmVudC5tZXNzYWdlcy5sZW5ndGgpIGN1cnJlbnQudGl0bGUgPSAodGV4dCB8fCBwZW5kaW5nWzBdLm5hbWUpLnNsaWNlKDAsIDQwKTsKICBjb25zdCBtZXNzYWdlID0geyByb2xlOiAidXNlciIsIGNvbnRlbnQ6IHRleHQgfTsKICBpZiAocGVuZGluZy5sZW5ndGgpIG1lc3NhZ2UuZmlsZXMgPSBwZW5kaW5nOwogIHBlbmRpbmcgPSBbXTsKICByZW5kZXJQZW5kaW5nKCk7CiAgY3VycmVudC5tZXNzYWdlcy5wdXNoKG1lc3NhZ2UpOwogIHBlcnNpc3QoKTsKICAkKCJpbnB1dCIpLnZhbHVlID0gIiI7CiAgZ3JvdygpOwogIGlmIChjdXJyZW50Lm1lc3NhZ2VzLmxlbmd0aCA9PT0gMSkgcmVuZGVyKCk7CiAgZWxzZSAkKCJjb2wiKS5hcHBlbmQobWVzc2FnZUVsKG1lc3NhZ2UsIGN1cnJlbnQubWVzc2FnZXMubGVuZ3RoIC0gMSkpOwogIGdlbmVyYXRlKCk7Cn0KCmFzeW5jIGZ1bmN0aW9uIGNvcHkodGV4dCwgYnV0dG9uKSB7CiAgY29uc3QgbGFiZWwgPSBidXR0b24ucXVlcnlTZWxlY3Rvcigic3BhbiIpIHx8IGJ1dHRvbjsKICBsYWJlbC5kYXRhc2V0LnRleHQgfHw9IGxhYmVsLnRleHRDb250ZW50OwogIHRyeSB7CiAgICBhd2FpdCBuYXZpZ2F0b3IuY2xpcGJvYXJkLndyaXRlVGV4dCh0ZXh0KTsKICB9IGNhdGNoIHsKICAgIC8vIGh0dHA6Ly88TEFOIElQPiDguYTguKHguYjguYPguIrguYggc2VjdXJlIGNvbnRleHQg4LiI4Li24LiH4LmE4Lih4LmI4Lih4Li1IGNsaXBib2FyZCBBUEkKICAgIGNvbnN0IHQgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJ0ZXh0YXJlYSIpOwogICAgdC52YWx1ZSA9IHRleHQ7IGRvY3VtZW50LmJvZHkuYXBwZW5kKHQpOyB0LnNlbGVjdCgpOwogICAgY29uc3Qgb2sgPSBkb2N1bWVudC5leGVjQ29tbWFuZCgiY29weSIpOwogICAgdC5yZW1vdmUoKTsKICAgIGlmICghb2spIHJldHVybiBub3RpZnkoIuC4hOC4seC4lOC4peC4reC4geC5hOC4oeC5iOC5hOC4lOC5iSDguKXguK3guIfguIHguJTguITguYnguLLguIfguYHguKXguYnguKfguYDguKXguLfguK3guIHguILguYnguK3guITguKfguLLguKEiKTsKICB9CiAgbGFiZWwudGV4dENvbnRlbnQgPSAi4LiE4Lix4LiU4Lil4Lit4LiB4LmB4Lil4LmJ4LinIjsKICBidXR0b24uY2xhc3NMaXN0LmFkZCgiZG9uZSIpOwogIHNldFRpbWVvdXQoKCkgPT4geyBsYWJlbC50ZXh0Q29udGVudCA9IGxhYmVsLmRhdGFzZXQudGV4dDsgYnV0dG9uLmNsYXNzTGlzdC5yZW1vdmUoImRvbmUiKTsgfSwgMTUwMCk7Cn0KZnVuY3Rpb24gZG93bmxvYWQobmFtZSwgdGV4dCkgewogIGNvbnN0IGEgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJhIik7CiAgYS5ocmVmID0gVVJMLmNyZWF0ZU9iamVjdFVSTChuZXcgQmxvYihbdGV4dF0sIHsgdHlwZTogInRleHQvcGxhaW47Y2hhcnNldD11dGYtOCIgfSkpOwogIGEuZG93bmxvYWQgPSBuYW1lOwogIGRvY3VtZW50LmJvZHkuYXBwZW5kKGEpOwogIGEuY2xpY2soKTsKICBhLnJlbW92ZSgpOwogIHNldFRpbWVvdXQoKCkgPT4gVVJMLnJldm9rZU9iamVjdFVSTChhLmhyZWYpLCAxMDAwMCk7Cn0KCi8qIC0tLS0tLS0tLS0g4LmA4Lir4LiV4Li44LiB4Liy4Lij4LiT4LmMIC0tLS0tLS0tLS0gKi8KZnVuY3Rpb24gZ3JvdygpIHsKICBjb25zdCB0ID0gJCgiaW5wdXQiKTsKICB0LnN0eWxlLmhlaWdodCA9ICJhdXRvIjsKICB0LnN0eWxlLmhlaWdodCA9IHQuc2Nyb2xsSGVpZ2h0ICsgInB4IjsKfQpmdW5jdGlvbiBzd2l0Y2hUbyhjaGF0KSB7CiAgY29udHJvbGxlcj8uYWJvcnQoKTsKICBjb250cm9sbGVyID0gbnVsbDsKICBzZXRCdXN5KGZhbHNlKTsKICBjdXJyZW50ID0gY2hhdDsKICBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC5yZW1vdmUoIm5hdiIpOwogIHJlbmRlcigpOwp9Cgpjb25zdCBtc2dRdWV1ZSA9IFtdOwpmdW5jdGlvbiByZW5kZXJRdWV1ZSgpIHsKICAkKCJxdWV1ZUJhciIpLmlubmVySFRNTCA9IG1zZ1F1ZXVlLm1hcCgocSwgaWR4KSA9PiBgPHNwYW4gY2xhc3M9InEtcGlsbCI+4LiE4Li04LinICR7aWR4ICsgMX06ICR7ZXNjKHEudGV4dC5zbGljZSgwLCAyOCkpfSA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgb25jbGljaz0ibXNnUXVldWUuc3BsaWNlKCR7aWR4fSwxKTtyZW5kZXJRdWV1ZSgpIj7DlzwvYnV0dG9uPjwvc3Bhbj5gKS5qb2luKCIiKTsKfQokKCJmb3JtIikuYWRkRXZlbnRMaXN0ZW5lcigic3VibWl0IiwgZSA9PiB7CiAgZS5wcmV2ZW50RGVmYXVsdCgpOwogIGNvbnN0IHZhbCA9ICQoImlucHV0IikudmFsdWUudHJpbSgpOwogIGlmICh2YWwgfHwgcGVuZGluZy5sZW5ndGgpIHsKICAgIGlmIChjb250cm9sbGVyKSB7CiAgICAgIG1zZ1F1ZXVlLnB1c2goeyB0ZXh0OiB2YWwsIGZpbGVzOiBwZW5kaW5nLmxlbmd0aCA/IFsuLi5wZW5kaW5nXSA6IG51bGwgfSk7CiAgICAgIHBlbmRpbmcgPSBbXTsgcmVuZGVyUGVuZGluZygpOyAkKCJpbnB1dCIpLnZhbHVlID0gIiI7IGdyb3coKTsgcmVuZGVyUXVldWUoKTsKICAgIH0gZWxzZSB7CiAgICAgIHNlbmQodmFsKTsKICAgIH0KICB9IGVsc2UgaWYgKGNvbnRyb2xsZXIpIHsKICAgIGNvbnRyb2xsZXIuYWJvcnQoKTsKICB9Cn0pOwokKCJpbnB1dCIpLmFkZEV2ZW50TGlzdGVuZXIoImlucHV0IiwgZ3Jvdyk7CiQoImlucHV0IikuYWRkRXZlbnRMaXN0ZW5lcigia2V5ZG93biIsIGUgPT4gewogIGlmIChlLmtleSA9PT0gIkVudGVyIiAmJiAhZS5zaGlmdEtleSAmJiAhZS5pc0NvbXBvc2luZyAmJiAhbWF0Y2hNZWRpYSgiKHBvaW50ZXI6Y29hcnNlKSIpLm1hdGNoZXMpIHsKICAgIGUucHJldmVudERlZmF1bHQoKTsKICAgICQoImZvcm0iKS5yZXF1ZXN0U3VibWl0KCk7CiAgfQp9KTsKJCgiaW5wdXQiKS5hZGRFdmVudExpc3RlbmVyKCJwYXN0ZSIsIGUgPT4gewogIGlmIChlLmNsaXBib2FyZERhdGEuZmlsZXMubGVuZ3RoKSB7IGUucHJldmVudERlZmF1bHQoKTsgYWRkRmlsZXMoZS5jbGlwYm9hcmREYXRhLmZpbGVzKTsgfQp9KTsKJCgiYXR0YWNoIikub25jbGljayA9ICgpID0+ICQoImZpbGUiKS5jbGljaygpOwokKCJmaWxlIikub25jaGFuZ2UgPSBlID0+IHsgYWRkRmlsZXMoZS50YXJnZXQuZmlsZXMpOyBlLnRhcmdldC52YWx1ZSA9ICIiOyB9OwokKCJwZW5kaW5nIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBlID0+IHsKICBjb25zdCBiID0gZS50YXJnZXQuY2xvc2VzdCgiYnV0dG9uIik7CiAgaWYgKGIpIHsgcGVuZGluZy5zcGxpY2UoTnVtYmVyKGIuZGF0YXNldC5pKSwgMSk7IHJlbmRlclBlbmRpbmcoKTsgfQp9KTsKY29uc3QgaGFzRmlsZXMgPSBlID0+IGUuZGF0YVRyYW5zZmVyPy50eXBlcy5pbmNsdWRlcygiRmlsZXMiKTsKYWRkRXZlbnRMaXN0ZW5lcigiZHJhZ292ZXIiLCBlID0+IHsgaWYgKGhhc0ZpbGVzKGUpKSB7IGUucHJldmVudERlZmF1bHQoKTsgZG9jdW1lbnQuYm9keS5jbGFzc0xpc3QuYWRkKCJkcmFnIik7IH0gfSk7CmFkZEV2ZW50TGlzdGVuZXIoImRyYWdsZWF2ZSIsIGUgPT4geyBpZiAoIWUucmVsYXRlZFRhcmdldCkgZG9jdW1lbnQuYm9keS5jbGFzc0xpc3QucmVtb3ZlKCJkcmFnIik7IH0pOwphZGRFdmVudExpc3RlbmVyKCJkcm9wIiwgZSA9PiB7CiAgZG9jdW1lbnQuYm9keS5jbGFzc0xpc3QucmVtb3ZlKCJkcmFnIik7CiAgaWYgKGhhc0ZpbGVzKGUpKSB7IGUucHJldmVudERlZmF1bHQoKTsgYWRkRmlsZXMoZS5kYXRhVHJhbnNmZXIuZmlsZXMpOyB9Cn0pOwoKJCgiY29sIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBlID0+IHsKICBjb25zdCBiID0gZS50YXJnZXQuY2xvc2VzdCgiW2RhdGEtYWN0XSIpOwogIGlmICghYikgcmV0dXJuOwogIGNvbnN0IGFjdCA9IGIuZGF0YXNldC5hY3Q7CiAgaWYgKGFjdCA9PT0gInN0YXJ0ZXIiKSByZXR1cm4gc2VuZChiLmRhdGFzZXQucHJvbXB0KTsKICBpZiAoYWN0ID09PSAiZGVidWciKSB7ICQoImlucHV0IikudmFsdWUgPSAi4LiK4LmI4Lin4Lii4Lir4Liy4LiI4Li44LiU4Lic4Li04LiU4LmD4LiZ4LmE4Lif4Lil4LmM4LiZ4Li14LmJIjsgZ3JvdygpOyByZXR1cm4gJCgiZmlsZSIpLmNsaWNrKCk7IH0KICBpZiAoYWN0ID09PSAic2FtcGxlIikgewogICAgY3VycmVudC50aXRsZSA9ICLguJXguLHguKfguK3guKLguYjguLLguIfguIHguLLguKPguYHguKrguJTguIfguJzguKUiOwogICAgY3VycmVudC5tZXNzYWdlcy5wdXNoKHsgcm9sZTogImFzc2lzdGFudCIsIGNvbnRlbnQ6IFNBTVBMRSwgc2FtcGxlOiB0cnVlIH0pOwogICAgY2hhdHMudW5zaGlmdChjdXJyZW50KTsKICAgIHJldHVybiByZW5kZXIoKTsKICB9CiAgY29uc3QgYm94ID0gYi5jbG9zZXN0KCIuY29kZSIpOwogIGlmIChib3gpIHsKICAgIGNvbnN0IGNvZGUgPSBib3gucXVlcnlTZWxlY3RvcigiY29kZSIpLnRleHRDb250ZW50OwogICAgaWYgKGFjdCA9PT0gImNvcHljb2RlIikgcmV0dXJuIGNvcHkoY29kZSwgYik7CiAgICBpZiAoYWN0ID09PSAiZG93bmxvYWQiKSByZXR1cm4gZG93bmxvYWQoYm94LmRhdGFzZXQubmFtZSwgY29kZSk7CiAgICBpZiAoYWN0ID09PSAic2FuZGJveCIpIHJldHVybiBydW5TYW5kYm94KGJveCwgY29kZSwgYik7CiAgICAkKCJwcmV2aWV3TmFtZSIpLnRleHRDb250ZW50ID0gYm94LmRhdGFzZXQubmFtZTsKICAgIC8vIHNhbmRib3gg4LmE4Lih4LmI4Lih4Li1IGFsbG93LXNhbWUtb3JpZ2luIOC5guC4hOC5ieC4lOC4l+C4teC5iCBBSSDguYDguILguLXguKLguJnguIjguLbguIfguYDguILguYnguLLguJbguLbguIfguYHguIrguJXguYHguKXguLAgbG9jYWxTdG9yYWdlIOC5hOC4oeC5iOC5hOC4lOC5iQogICAgJCgiZnJhbWUiKS5zcmNkb2MgPSAvXC5zdmckL2kudGVzdChib3guZGF0YXNldC5uYW1lKSA/IGA8bWV0YSBjaGFyc2V0PSJ1dGYtOCI+JHtjb2RlfWAgOiBjb2RlOwogICAgcmV0dXJuICQoInByZXZpZXciKS5zaG93TW9kYWwoKTsKICB9CiAgY29uc3QgaSA9IE51bWJlcihiLmNsb3Nlc3QoIi5tc2ciKS5kYXRhc2V0LmkpOwogIGlmIChhY3QgPT09ICJjb3B5IikgcmV0dXJuIGNvcHkoY3VycmVudC5tZXNzYWdlc1tpXS5jb250ZW50LCBiKTsKICBpZiAoYWN0ID09PSAic2F2ZSIpIHJldHVybiBkb3dubG9hZCgiYW5zd2VyLm1kIiwgY3VycmVudC5tZXNzYWdlc1tpXS5jb250ZW50KTsKICBpZiAoYWN0ID09PSAicmV0cnkiICYmICFjb250cm9sbGVyKSB7IGN1cnJlbnQubWVzc2FnZXMuc3BsaWNlKGksIDEpOyBiLmNsb3Nlc3QoIi5tc2ciKS5yZW1vdmUoKTsgZ2VuZXJhdGUoKTsgfQp9KTsKJCgicHJldmlldyIpLmFkZEV2ZW50TGlzdGVuZXIoImNsb3NlIiwgKCkgPT4gJCgiZnJhbWUiKS5zcmNkb2MgPSAiIik7CiQoImNoYXRzIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBlID0+IHsKICBjb25zdCBsaSA9IGUudGFyZ2V0LmNsb3Nlc3QoImxpIik7CiAgaWYgKCFsaSkgcmV0dXJuOwogIGNvbnN0IGNoYXQgPSBjaGF0cy5maW5kKGMgPT4gYy5pZCA9PT0gbGkuZGF0YXNldC5pZCk7CiAgaWYgKGUudGFyZ2V0LmNsb3Nlc3QoIi5yZW4iKSkgewogICAgY29uc3QgbnQgPSBwcm9tcHQoIuC4leC4seC5ieC4h+C4iuC4t+C5iOC4reC5geC4iuC4leC5g+C4q+C4oeC5iDoiLCBjaGF0LnRpdGxlKTsKICAgIGlmIChudCAmJiBudC50cmltKCkpIHsKICAgICAgY2hhdC50aXRsZSA9IG50LnRyaW0oKS5zbGljZSgwLCA2MCk7CiAgICAgIHBlcnNpc3QoY2hhdCk7CiAgICAgIHJlbmRlckNoYXRzKCk7CiAgICB9CiAgICByZXR1cm47CiAgfQogIGlmIChlLnRhcmdldC5jbG9zZXN0KCIuZGVsIikpIHsKICAgIGlmICghY29uZmlybShg4Lil4Lia4LmB4LiK4LiVICIke2NoYXQudGl0bGV9IiDguYPguIrguYjguYTguKvguKFgKSkgcmV0dXJuOwogICAgY2hhdHMgPSBjaGF0cy5maWx0ZXIoYyA9PiBjICE9PSBjaGF0KTsKICAgIHNhdmUoImxhcy53ZWJfY2hhdHMiLCBzbGltQ2hhdHMoY2hhdHMpKTsKICAgIGZldGNoKGFwaUJhc2UoY2ZnKSArICIvYXBpL3dlYl9jaGF0cy8iICsgZW5jb2RlVVJJQ29tcG9uZW50KGNoYXQuaWQpLCBmZXRjaE9wdHMoY2ZnLCB7IG1ldGhvZDogIkRFTEVURSIgfSkpLmNhdGNoKCgpID0+IHt9KTsKICAgIGNoYXQgPT09IGN1cnJlbnQgPyBzd2l0Y2hUbyhjaGF0c1swXSB8fCBuZXdDaGF0T2JqZWN0KCkpIDogcmVuZGVyQ2hhdHMoKTsKICB9IGVsc2UgewogICAgc3dpdGNoVG8oY2hhdCk7CiAgfQp9KTsKJCgibmV3Q2hhdCIpLm9uY2xpY2sgPSAoKSA9PiB7IHN3aXRjaFRvKG5ld0NoYXRPYmplY3QoKSk7ICQoImlucHV0IikuZm9jdXMoKTsgfTsKJCgibWVudSIpLm9uY2xpY2sgPSAoKSA9PiBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC5hZGQoIm5hdiIpOwokKCJzaGFkZSIpLm9uY2xpY2sgPSAoKSA9PiBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC5yZW1vdmUoIm5hdiIpOwokKCJvcGVuU2V0dGluZ3MiKS5vbmNsaWNrID0gKCkgPT4gewogIGRvY3VtZW50LmJvZHkuY2xhc3NMaXN0LnJlbW92ZSgibmF2Iik7CiAgZm9yIChjb25zdCBrIG9mIFsidXJsIiwgInN5c3RlbSIsICJ0ZW1wIiwgIm1heFRva2VucyIsICJrZXkiXSkgJChrKS52YWx1ZSA9IGNmZ1trXTsKICAkKCJ1cmwiKS5wbGFjZWhvbGRlciA9IGRlZmF1bHRVcmw7CiAgJCgidGhpbmsiKS5jaGVja2VkID0gY2ZnLnRoaW5rOwogICQoInRlbXBPdXQiKS50ZXh0Q29udGVudCA9IGNmZy50ZW1wOwogICQoInNldHRpbmdzIikucmV0dXJuVmFsdWUgPSAiIjsKICAkKCJzZXR0aW5ncyIpLnNob3dNb2RhbCgpOwp9OwokKCJ0ZW1wIikub25pbnB1dCA9IGUgPT4gJCgidGVtcE91dCIpLnRleHRDb250ZW50ID0gZS50YXJnZXQudmFsdWU7CiQoInNldHRpbmdzIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xvc2UiLCAoKSA9PiB7CiAgaWYgKCQoInNldHRpbmdzIikucmV0dXJuVmFsdWUgIT09ICJzYXZlIikgcmV0dXJuOwogIGNmZy51cmwgPSAkKCJ1cmwiKS52YWx1ZS50cmltKCkucmVwbGFjZSgvXC8rJC8sICIiKTsKICBpZiAoY2ZnLnVybCA9PT0gZGVmYXVsdFVybCkgY2ZnLnVybCA9ICIiOwogIGNmZy5rZXkgPSAkKCJrZXkiKS52YWx1ZS50cmltKCk7CiAgY2ZnLnRoaW5rID0gJCgidGhpbmsiKS5jaGVja2VkOwogIGNmZy5zeXN0ZW0gPSAkKCJzeXN0ZW0iKS52YWx1ZTsKICBjZmcudGVtcCA9IE51bWJlcigkKCJ0ZW1wIikudmFsdWUpOwogIGNmZy5tYXhUb2tlbnMgPSBNYXRoLm1pbigzMjc2OCwgTWF0aC5tYXgoMTYsIE51bWJlcigkKCJtYXhUb2tlbnMiKS52YWx1ZSkgfHwgMjA0OCkpOwogIHNhdmUoImxhcy5jZmciLCBjZmcpOwogIGNoZWNrSGVhbHRoKCk7Cn0pOwphZGRFdmVudExpc3RlbmVyKCJyZXNpemUiLCBkcmF3VHJhY2UpOwpmdW5jdGlvbiBhcHBseVRoZW1lKHRoZW1lKSB7CiAgZG9jdW1lbnQuZG9jdW1lbnRFbGVtZW50LmRhdGFzZXQudGhlbWUgPSB0aGVtZTsKICBkb2N1bWVudC5xdWVyeVNlbGVjdG9yKCdtZXRhW25hbWU9InRoZW1lLWNvbG9yIl0nKS5jb250ZW50ID0gdGhlbWUgPT09ICJsaWdodCIgPyAiI2Y2ZjRmZiIgOiAiIzE3MTEyZiI7CiAgZHJhd1RyYWNlKCk7Cn0KJCgidGhlbWUiKS5vbmNsaWNrID0gKCkgPT4gewogIGNvbnN0IG5leHQgPSBkb2N1bWVudC5kb2N1bWVudEVsZW1lbnQuZGF0YXNldC50aGVtZSA9PT0gImxpZ2h0IiA/ICJkYXJrIiA6ICJsaWdodCI7CiAgc2F2ZSgibGFzLnRoZW1lIiwgbmV4dCk7CiAgYXBwbHlUaGVtZShuZXh0KTsKfTsKYXBwbHlUaGVtZShsb2FkKCJsYXMudGhlbWUiLCBtYXRjaE1lZGlhKCIocHJlZmVycy1jb2xvci1zY2hlbWU6IGxpZ2h0KSIpLm1hdGNoZXMgPyAibGlnaHQiIDogImRhcmsiKSk7CgokKCJsb2ciKS5hZGRFdmVudExpc3RlbmVyKCJzY3JvbGwiLCAoKSA9PiB7CiAgY29uc3QgbG9nID0gJCgibG9nIik7CiAgc3RpY2sgPSBsb2cuc2Nyb2xsSGVpZ2h0IC0gbG9nLnNjcm9sbFRvcCAtIGxvZy5jbGllbnRIZWlnaHQgPCA4MDsKICAkKCJ0b0JvdHRvbSIpLmhpZGRlbiA9IHN0aWNrIHx8ICFjdXJyZW50Lm1lc3NhZ2VzLmxlbmd0aDsKfSwgeyBwYXNzaXZlOiB0cnVlIH0pOwokKCJ0b0JvdHRvbSIpLm9uY2xpY2sgPSAoKSA9PiB7IHN0aWNrID0gdHJ1ZTsgdG9FbmQoKTsgfTsKJCgibW9kZWxCdG4iKS5vbmNsaWNrID0gKCkgPT4geyByZW5kZXJNb2RlbHMoKTsgJCgibW9kZWxzIikuc2hvd01vZGFsKCk7IGNoZWNrSGVhbHRoKCk7IH07CiQoIm1vZGVsTGlzdCIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgYXN5bmMgZSA9PiB7CiAgY29uc3QgYiA9IGUudGFyZ2V0LmNsb3Nlc3QoImJ1dHRvbltkYXRhLWlkXSIpOwogIGlmICghYiB8fCBiLmRpc2FibGVkKSByZXR1cm47CiAgJCgibW9kZWxzIikuY2xvc2UoKTsKICBpZiAoY29udHJvbGxlcikgcmV0dXJuIG5vdGlmeSgi4Lir4Lii4Li44LiU4LiE4Liz4LiV4Lit4Lia4LiB4LmI4Lit4LiZ4Liq4Lil4Lix4Lia4LmC4Lih4LmA4LiU4LilIik7CiAgY2ZnLm1vZGVsID0gYi5kYXRhc2V0LmlkOwogIHNhdmUoImxhcy5jZmciLCBjZmcpOwogIGhlYWx0aFNlcSsrOwogIHZpZXcgPSB7IC4uLnZpZXcsIHN0YXRlOiAid2FpdCIsIG1vZGVsOiB2aWV3Lm1vZGVscy5maW5kKG0gPT4gbS5pZCA9PT0gY2ZnLm1vZGVsKSB9OwogIHNob3dTdGF0dXMoIndhaXQiLCBgJHt2aWV3Lm1vZGVsLm5hbWV9IOC4geC4s+C4peC4seC4h+C5guC4q+C4peC4lGApOwogIGF3YWl0IGxvYWRNb2RlbChjZmcsIGNmZy5tb2RlbCk7CiAgY2hlY2tIZWFsdGgoKTsKfSk7CmRvY3VtZW50LmFkZEV2ZW50TGlzdGVuZXIoInZpc2liaWxpdHljaGFuZ2UiLCAoKSA9PiB7IGlmICghZG9jdW1lbnQuaGlkZGVuKSBjaGVja0hlYWx0aCgpOyB9KTsKCmFzeW5jIGZ1bmN0aW9uIHJ1blNhbmRib3goYm94LCBjb2RlLCBidG4pIHsKICBjb25zdCBleHQgPSAoYm94LmRhdGFzZXQubmFtZS5zcGxpdCgiLiIpLnBvcCgpIHx8ICJweSIpLnRvTG93ZXJDYXNlKCk7CiAgY29uc3QgbGFuZ01hcCA9IHsgcHk6ICJweXRob24iLCBqczogImphdmFzY3JpcHQiLCBzaDogImJhc2giLCBiYXQ6ICJiYXRjaCIsIHBzMTogInBvd2Vyc2hlbGwiLCBjOiAiYyIsIGNwcDogImNwcCIgfTsKICBjb25zdCBsYW5nID0gbGFuZ01hcFtleHRdIHx8ICJweXRob24iOwogIGxldCBvdXQgPSBib3gucXVlcnlTZWxlY3RvcigiLnNhbmRib3gtb3V0Iik7CiAgaWYgKCFvdXQpIHsgb3V0ID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgiZGl2Iik7IG91dC5jbGFzc05hbWUgPSAic2FuZGJveC1vdXQiOyBib3guYXBwZW5kKG91dCk7IH0KICBvdXQuaW5uZXJIVE1MID0gYDxkaXYgY2xhc3M9InNiLWhlYWQiPjxzcGFuPuC4geC4s+C4peC4seC4h+C4o+C4seC4meC5g+C4mSBTYW5kYm94ICgke2VzYyhsYW5nKX0pLi4uPC9zcGFuPjwvZGl2PmA7CiAgYnRuLmRpc2FibGVkID0gdHJ1ZTsKICB0cnkgewogICAgY29uc3QgcmVzID0gYXdhaXQgZmV0Y2goYXBpQmFzZShjZmcpICsgIi9hcGkvc2FuZGJveCIsIGZldGNoT3B0cyhjZmcsIHsKICAgICAgbWV0aG9kOiAiUE9TVCIsCiAgICAgIGhlYWRlcnM6IHsgIkNvbnRlbnQtVHlwZSI6ICJhcHBsaWNhdGlvbi9qc29uIiB9LAogICAgICBib2R5OiBKU09OLnN0cmluZ2lmeSh7IGxhbmd1YWdlOiBsYW5nLCBjb2RlIH0pCiAgICB9KSk7CiAgICBpZiAocmVzLnN0YXR1cyA9PT0gNDAxKSB7IGNoZWNrQXV0aEFuZFByb21wdCgpOyBvdXQuaW5uZXJIVE1MID0gYDxkaXYgY2xhc3M9InNiLWVyciI+4LiB4Lij4Li44LiT4Liy4LmA4LiC4LmJ4Liy4Liq4Li54LmI4Lij4Liw4Lia4Lia4LiB4LmI4Lit4LiZPC9kaXY+YDsgcmV0dXJuOyB9CiAgICBjb25zdCBkYXRhID0gYXdhaXQgcmVzLmpzb24oKTsKICAgIGNvbnN0IG9rID0gZGF0YS5leGl0X2NvZGUgPT09IDAgJiYgIWRhdGEuZXJyb3I7CiAgICBjb25zdCB0ZXh0ID0gW2RhdGEuc3Rkb3V0LCBkYXRhLnN0ZGVyciwgZGF0YS5lcnJvcl0uZmlsdGVyKEJvb2xlYW4pLmpvaW4oIlxuIikudHJpbSgpIHx8ICIo4LmE4Lih4LmI4Lih4Li14LiC4LmJ4Lit4LiE4Lin4Liy4Lih4Lit4Lit4LiBKSI7CiAgICBvdXQuaW5uZXJIVE1MID0gYDxkaXYgY2xhc3M9InNiLWhlYWQiPjxzcGFuIGNsYXNzPSIke29rID8gInNiLW9rIiA6ICJzYi1lcnIifSI+JHtvayA/ICLinJMg4Liq4Liz4LmA4Lij4LmH4LiIIiA6ICLinJUg4Lic4Li04LiU4Lie4Lil4Liy4LiUIn0gKGV4aXQgJHtkYXRhLmV4aXRfY29kZSA/PyAiPyJ9IMK3ICR7ZGF0YS5lbGFwc2VkX3NlYyA/PyAwfXMpPC9zcGFuPjxidXR0b24gdHlwZT0iYnV0dG9uIiBvbmNsaWNrPSJ0aGlzLmNsb3Nlc3QoJy5zYW5kYm94LW91dCcpLnJlbW92ZSgpIj7guIvguYjguK3guJk8L2J1dHRvbj48L2Rpdj48cHJlPiR7ZXNjKHRleHQpfTwvcHJlPmA7CiAgfSBjYXRjaCAoZSkgewogICAgb3V0LmlubmVySFRNTCA9IGA8ZGl2IGNsYXNzPSJzYi1lcnIiPuC4o+C4seC4meC5hOC4oeC5iOC4quC4s+C5gOC4o+C5h+C4iDogJHtlc2MoZS5tZXNzYWdlKX08L2Rpdj5gOwogIH0gZmluYWxseSB7CiAgICBidG4uZGlzYWJsZWQgPSBmYWxzZTsKICB9Cn0KCiQoImF1dGhGb3JtIikuYWRkRXZlbnRMaXN0ZW5lcigic3VibWl0IiwgYXN5bmMgZSA9PiB7CiAgZS5wcmV2ZW50RGVmYXVsdCgpOwogIGNvbnN0IGVyckVsID0gJCgiYXV0aEVyciIpOwogIGVyckVsLmhpZGRlbiA9IHRydWU7CiAgdHJ5IHsKICAgIGNvbnN0IHJlcyA9IGF3YWl0IGZldGNoKGFwaUJhc2UoY2ZnKSArICIvYXBpL2xvZ2luIiwgZmV0Y2hPcHRzKGNmZywgewogICAgICBtZXRob2Q6ICJQT1NUIiwKICAgICAgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sCiAgICAgIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgcGFzc3dvcmQ6ICQoImF1dGhQYXNzIikudmFsdWUgfSkKICAgIH0pKTsKICAgIGNvbnN0IGRhdGEgPSBhd2FpdCByZXMuanNvbigpLmNhdGNoKCgpID0+ICh7fSkpOwogICAgaWYgKCFyZXMub2sgfHwgIWRhdGEub2spIHsKICAgICAgZXJyRWwudGV4dENvbnRlbnQgPSBkYXRhLmVycm9yIHx8ICLguKPguKvguLHguKrguJzguYjguLLguJnguYTguKHguYjguJbguLnguIHguJXguYnguK3guIciOwogICAgICBlcnJFbC5oaWRkZW4gPSBmYWxzZTsKICAgICAgcmV0dXJuOwogICAgfQogICAgJCgiYXV0aFBhc3MiKS52YWx1ZSA9ICIiOwogICAgYXV0aExvY2tlZCA9IGZhbHNlOwogICAgJCgiYXV0aE1vZGFsIikuY2xvc2UoKTsKICAgIGNoZWNrSGVhbHRoKCk7CiAgICBzeW5jV2ViQ2hhdHNGcm9tU2VydmVyKCk7CiAgICBzeW5jTW9kZVVJKCk7CiAgfSBjYXRjaCAoZXJyKSB7CiAgICBlcnJFbC50ZXh0Q29udGVudCA9ICLguYDguIrguLfguYjguK3guKHguJXguYjguK3guYDguIvguLTguKPguYzguJ/guYDguKfguK3guKPguYzguYTguKHguYjguYTguJTguYkiOwogICAgZXJyRWwuaGlkZGVuID0gZmFsc2U7CiAgfQp9KTsKCiQoImF1dGhNb2RhbCIpLmFkZEV2ZW50TGlzdGVuZXIoImNhbmNlbCIsIGUgPT4geyBpZiAoYXV0aExvY2tlZCkgZS5wcmV2ZW50RGVmYXVsdCgpOyB9KTsKCmFzeW5jIGZ1bmN0aW9uIGRvTG9nb3V0KCkgewogIHRyeSB7CiAgICBhd2FpdCBmZXRjaChhcGlCYXNlKGNmZykgKyAiL2FwaS9sb2dvdXQiLCBmZXRjaE9wdHMoY2ZnLCB7IG1ldGhvZDogIlBPU1QiIH0pKTsKICB9IGNhdGNoIHt9CiAgYXV0aExvY2tlZCA9IHRydWU7CiAgc2hvd1N0YXR1cygib2ZmIiwgIuC4reC4reC4geC4iOC4suC4geC4o+C4sOC4muC4muC5geC4peC5ieC4pyIpOwogICQoImF1dGhFcnIiKS5oaWRkZW4gPSB0cnVlOwogICQoImF1dGhNb2RhbCIpLnNob3dNb2RhbCgpOwp9CiQoImxvZ291dEJ0biIpLm9uY2xpY2sgPSBkb0xvZ291dDsKJCgiaGVhZGVyTG9nb3V0Iikub25jbGljayA9IGRvTG9nb3V0OwoKYXN5bmMgZnVuY3Rpb24gbG9hZFRhc2tzVUkoKSB7CiAgY29uc3QgbGlzdCA9ICQoInRhc2tMaXN0Iik7CiAgbGlzdC5pbm5lckhUTUwgPSBgPHAgY2xhc3M9ImhpbnQiPuC4geC4s+C4peC4seC4h+C5guC4q+C4peC4lC4uLjwvcD5gOwogIHRyeSB7CiAgICBjb25zdCBkYXRhID0gYXdhaXQgZ2V0SlNPTihjZmcsICIvYXBpL3Rhc2tzIik7CiAgICBjb25zdCB0YXNrcyA9IGRhdGEudGFza3MgfHwgW107CiAgICBpZiAoIXRhc2tzLmxlbmd0aCkgeyBsaXN0LmlubmVySFRNTCA9IGA8cCBjbGFzcz0iaGludCI+4Lii4Lix4LiH4LmE4Lih4LmI4Lih4Li14LiH4Liy4LiZ4LiC4LmJ4Liy4Lih4LiE4Li34LiZ4Lir4Lij4Li34Lit4LiE4Li04Lin4LiH4Liy4LiZIEFJPC9wPmA7IHJldHVybjsgfQogICAgbGlzdC5pbm5lckhUTUwgPSB0YXNrcy5tYXAodCA9PiBgPGRpdiBjbGFzcz0idGFzay1jYXJkIj48ZGl2IGNsYXNzPSJ0LXRvcCI+PHNwYW4+JHtlc2ModC50aXRsZSB8fCB0LmlkKX08L3NwYW4+PHNwYW4+JHtlc2ModC5zdGF0dXMpfTwvc3Bhbj48L2Rpdj48ZGl2IGNsYXNzPSJ0LW1ldGEiPuC4guC4seC5ieC4meC4leC4reC4mTogJHt0LnN0ZXBzX2RvbmUgfHwgMH0vJHt0Lm1heF9zdGVwcyB8fCAyNX0gwrcgJHtlc2ModC51cGRhdGVkX2F0IHx8ICIiKX08L2Rpdj4ke3QucmVzdWx0X3N1bW1hcnkgPyBgPGRpdiBjbGFzcz0idC1tZXRhIj4ke2VzYyh0LnJlc3VsdF9zdW1tYXJ5LnNsaWNlKDAsIDE4MCkpfTwvZGl2PmAgOiAiIn08L2Rpdj5gKS5qb2luKCIiKTsKICB9IGNhdGNoIChlKSB7CiAgICBsaXN0LmlubmVySFRNTCA9IGA8cCBjbGFzcz0iaGludCI+JHtlc2MoZS5tZXNzYWdlKX08L3A+YDsKICB9Cn0KJCgib3BlblRhc2tzIikub25jbGljayA9ICgpID0+IHsgZG9jdW1lbnQuYm9keS5jbGFzc0xpc3QucmVtb3ZlKCJuYXYiKTsgJCgidGFza3NNb2RhbCIpLnNob3dNb2RhbCgpOyBsb2FkVGFza3NVSSgpOyB9OwokKCJyZWZyZXNoVGFza3MiKS5vbmNsaWNrID0gbG9hZFRhc2tzVUk7CgoKYXN5bmMgZnVuY3Rpb24gc3luY01vZGVVSSgpIHsKICB0cnkgewogICAgY29uc3QgcmVzID0gYXdhaXQgZ2V0SlNPTihjZmcsICIvYXBpL21vZGUiKTsKICAgIGNvbnN0IG0gPSAocmVzLm1vZGUgfHwgInNhZmUiKS50b1VwcGVyQ2FzZSgpOwogICAgJCgibW9kZUJhZGdlIikudGV4dENvbnRlbnQgPSBtID09PSAiQVVUTyIgPyAi4pqhIEFVVE8iIDogIvCfm6EgU0FGRSI7CiAgICAkKCJtb2RlQnRuIikuc3R5bGUuYm9yZGVyQ29sb3IgPSBtID09PSAiQVVUTyIgPyAidmFyKC0tcGluaykiIDogInZhcigtLWxpbmUpIjsKICB9IGNhdGNoIHt9Cn0KJCgibW9kZUJ0biIpLm9uY2xpY2sgPSBhc3luYyAoKSA9PiB7CiAgdHJ5IHsKICAgIGNvbnN0IGN1ciA9ICQoIm1vZGVCYWRnZSIpLnRleHRDb250ZW50LmluY2x1ZGVzKCJBVVRPIikgPyAic2FmZSIgOiAiYXV0byI7CiAgICBhd2FpdCBmZXRjaChhcGlCYXNlKGNmZykgKyAiL2FwaS9tb2RlIiwgZmV0Y2hPcHRzKGNmZywgewogICAgICBtZXRob2Q6ICJQT1NUIiwKICAgICAgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sCiAgICAgIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgbW9kZTogY3VyIH0pCiAgICB9KSk7CiAgICBzeW5jTW9kZVVJKCk7CiAgfSBjYXRjaCAoZSkgeyBub3RpZnkoZS5tZXNzYWdlKTsgfQp9OwoKCiQoImNoYXRTZWFyY2giKT8uYWRkRXZlbnRMaXN0ZW5lcigiaW5wdXQiLCByZW5kZXJDaGF0cyk7CmFzeW5jIGZ1bmN0aW9uIGxvYWRTa2lsbHNVSSgpIHsKICBjb25zdCBsaXN0ID0gJCgic2tpbGxMaXN0Iik7CiAgbGlzdC5pbm5lckhUTUwgPSBgPHAgY2xhc3M9ImhpbnQiPuC4geC4s+C4peC4seC4h+C5guC4q+C4peC4lCBTa2lsbHMuLi48L3A+YDsKICB0cnkgewogICAgY29uc3QgZGF0YSA9IGF3YWl0IGdldEpTT04oY2ZnLCAiL2FwaS9za2lsbHMiKTsKICAgIGNvbnN0IGl0ZW1zID0gZGF0YS5za2lsbHMgfHwgW107CiAgICBsaXN0LmlubmVySFRNTCA9IGl0ZW1zLmxlbmd0aCA/IGl0ZW1zLm1hcChzID0+IGA8ZGl2IGNsYXNzPSJza2lsbC1jYXJkIj48Yj4ke2VzYyhzLm5hbWUpfTwvYj48c21hbGw+JHtlc2Mocy5kZXNjcmlwdGlvbil9PC9zbWFsbD48L2Rpdj5gKS5qb2luKCIiKSA6IGA8cCBjbGFzcz0iaGludCI+4Lii4Lix4LiH4LmE4Lih4LmI4Lih4Li1IFNraWxsPC9wPmA7CiAgfSBjYXRjaCAoZSkgeyBsaXN0LmlubmVySFRNTCA9IGA8cCBjbGFzcz0iaGludCI+JHtlc2MoZS5tZXNzYWdlKX08L3A+YDsgfQp9CiQoIm9wZW5Ta2lsbHMiKS5vbmNsaWNrID0gKCkgPT4geyBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC5yZW1vdmUoIm5hdiIpOyAkKCJza2lsbHNNb2RhbCIpLnNob3dNb2RhbCgpOyBsb2FkU2tpbGxzVUkoKTsgfTsKJCgic2F2ZVNraWxsQnRuIikub25jbGljayA9IGFzeW5jICgpID0+IHsKICBjb25zdCBuYW1lID0gJCgic2tOYW1lIikudmFsdWUudHJpbSgpLCBkZXNjcmlwdGlvbiA9ICQoInNrRGVzYyIpLnZhbHVlLnRyaW0oKSwgY29udGVudCA9ICQoInNrQm9keSIpLnZhbHVlLnRyaW0oKTsKICBpZiAoIW5hbWUgfHwgIWNvbnRlbnQpIHJldHVybiBub3RpZnkoIuC4geC4o+C4uOC4k+C4suC4geC4o+C4reC4geC4iuC4t+C5iOC4reC5geC4peC4sOC5gOC4meC4t+C5ieC4reC4q+C4siBTa2lsbCIpOwogIHRyeSB7CiAgICBhd2FpdCBmZXRjaChhcGlCYXNlKGNmZykgKyAiL2FwaS9za2lsbHMiLCBmZXRjaE9wdHMoY2ZnLCB7CiAgICAgIG1ldGhvZDogIlBPU1QiLCBoZWFkZXJzOiB7ICJDb250ZW50LVR5cGUiOiAiYXBwbGljYXRpb24vanNvbiIgfSwKICAgICAgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBuYW1lLCBkZXNjcmlwdGlvbiwgY29udGVudCB9KQogICAgfSkpOwogICAgJCgic2tOYW1lIikudmFsdWUgPSAiIjsgJCgic2tEZXNjIikudmFsdWUgPSAiIjsgJCgic2tCb2R5IikudmFsdWUgPSAiIjsKICAgIGxvYWRTa2lsbHNVSSgpOwogIH0gY2F0Y2ggKGUpIHsgbm90aWZ5KGUubWVzc2FnZSk7IH0KfTsKCnJlbmRlcigpOwpjaGVja0hlYWx0aCgpOwpzeW5jTW9kZVVJKCk7CnN5bmNXZWJDaGF0c0Zyb21TZXJ2ZXIoKTsKPC9zY3JpcHQ+CjwvYm9keT4KPC9odG1sPgo="


# ==============================================================================
# CODE SANDBOX (ISOLATED EXECUTION)
# ==============================================================================
class SandboxManager:
    def __init__(self, root: Path):
        self.root = root

    def run(self, language: str, code: str, timeout_sec: int = 30, keep_files: bool = False) -> dict[str, Any]:
        lang = (language or "python").strip().lower()
        alias = {"py": "python", "js": "javascript", "node": "javascript", "ps": "powershell", "ps1": "powershell", "bat": "batch", "cmd": "batch", "sh": "bash", "c++": "cpp"}
        lang = alias.get(lang, lang)
        timeout_sec = max(1, min(int(timeout_sec or 30), 120))

        run_id = f"sb_{int(time.time())}_{secrets.token_hex(3)}"
        work = self.root / run_id
        work.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()

        try:
            if lang == "python":
                f = work / "main.py"
                f.write_text(code, encoding="utf-8")
                cmd = [sys.executable, str(f)]
            elif lang == "javascript":
                node = shutil.which("node")
                if not node:
                    return {"error": "ไม่พบ Node.js ในเครื่อง (ติดตั้ง Node.js เพื่อรัน JavaScript)"}
                f = work / "main.js"
                f.write_text(code, encoding="utf-8")
                cmd = [node, str(f)]
            elif lang == "powershell":
                f = work / "main.ps1"
                f.write_text(code, encoding="utf-8-sig")
                cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f)]
            elif lang == "batch":
                f = work / "main.bat"
                f.write_text(code, encoding="utf-8")
                cmd = ["cmd.exe", "/c", str(f)]
            elif lang == "bash":
                sh_bin = shutil.which("bash")
                if not sh_bin:
                    return {"error": "ไม่พบ bash บน Windows"}
                f = work / "main.sh"
                f.write_text(code, encoding="utf-8")
                cmd = [sh_bin, str(f)]
            elif lang in ("c", "cpp"):
                comp = shutil.which("g++" if lang == "cpp" else "gcc")
                if not comp:
                    return {"error": f"ไม่พบ {'g++' if lang == 'cpp' else 'gcc'} ในเครื่อง"}
                f = work / ("main.cpp" if lang == "cpp" else "main.c")
                exe = work / "main.exe"
                f.write_text(code, encoding="utf-8")
                c_res = subprocess.run([comp, str(f), "-o", str(exe)], cwd=str(work), capture_output=True, text=True, timeout=timeout_sec, errors="replace")
                if c_res.returncode != 0:
                    return {
                        "language": lang,
                        "exit_code": c_res.returncode,
                        "stdout": c_res.stdout[-4000:],
                        "stderr": c_res.stderr[-4000:],
                        "elapsed_sec": round(time.perf_counter() - t0, 3),
                        "sandbox_dir": str(work),
                    }
                cmd = [str(exe)]
            else:
                return {"error": f"ไม่รองรับภาษา '{language}' (รองรับ: python, javascript, powershell, batch, bash, c, cpp)"}

            proc = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True, timeout=timeout_sec, errors="replace")
            files = [p.name for p in work.iterdir() if p.is_file() and not p.name.startswith("main.")]
            return {
                "language": lang,
                "exit_code": proc.returncode,
                "stdout": proc.stdout[-8000:],
                "stderr": proc.stderr[-4000:],
                "elapsed_sec": round(time.perf_counter() - t0, 3),
                "generated_files": files,
                "sandbox_dir": str(work) if keep_files or files else "(cleaned)",
            }
        except subprocess.TimeoutExpired:
            return {"error": f"รันเกินเวลา {timeout_sec} วินาที (Timeout)", "exit_code": -1, "elapsed_sec": round(time.perf_counter() - t0, 3)}
        except Exception as exc:
            return {"error": str(exc), "exit_code": -1}
        finally:
            if not keep_files:
                # Keep only if non-main files were generated; otherwise remove temp run folder
                try:
                    extras = [p for p in work.iterdir() if not p.name.startswith("main.")]
                    if not extras:
                        shutil.rmtree(work, ignore_errors=True)
                except Exception:
                    pass


SANDBOX_MANAGER = SandboxManager(SANDBOX_DIR)


def run_in_sandbox(language: str, code: str, timeout_sec: int = 30, keep_files: bool = False) -> dict[str, Any]:
    return SANDBOX_MANAGER.run(language=language, code=code, timeout_sec=timeout_sec, keep_files=keep_files)


# ==============================================================================
# OVERNIGHT AI TASK ORCHESTRATOR (AI-DIRECTED JUMPING + WAKE LOCK)
# ==============================================================================
class OvernightTaskManager:
    def __init__(self, tasks_dir: Path):
        self.tasks_dir = tasks_dir
        self.lock = threading.Lock()
        self.tasks: dict[str, dict[str, Any]] = {}
        self.cancel_flags: dict[str, threading.Event] = {}
        self.active_task_id: str | None = None
        self.cfg: dict[str, Any] = {}
        self._load_existing()

    def set_config(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg

    def _load_existing(self) -> None:
        for p in sorted(self.tasks_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:30]:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                self.tasks[data["id"]] = data
                if data.get("status") == "running":
                    data["status"] = "queued_resume"
            except Exception:
                pass

    def _save_task(self, task: dict[str, Any]) -> None:
        task["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        (self.tasks_dir / f"{task['id']}.json").write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")

    def _append_log(self, task_id: str, line: str) -> None:
        log_path = self.tasks_dir / f"{task_id}.log"
        stamp = datetime.now().strftime("%H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {line}\n")

    def _update_wake_lock(self) -> None:
        if not sys.platform.startswith("win"):
            return
        try:
            any_running = any(t.get("status") == "running" for t in self.tasks.values())
            # ES_CONTINUOUS | ES_SYSTEM_REQUIRED = 0x80000001; release = 0x80000000
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if any_running else 0x80000000)
        except Exception:
            pass

    def dispatch(self, title: str, goal: str, max_steps: int = 500, jumped_from: str = "") -> dict[str, Any]:
        task_id = f"task_{datetime.now().strftime('%m%d_%H%M%S')}_{secrets.token_hex(2)}"
        max_steps = max(1, min(int(max_steps or 500), 5000))
        task = {
            "id": task_id,
            "title": title,
            "goal": goal,
            "status": "running",
            "steps_done": 0,
            "max_steps": max_steps,
            "jumped_from": jumped_from,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "result_summary": "",
            "log_file": str(self.tasks_dir / f"{task_id}.log"),
        }
        ev = threading.Event()
        with self.lock:
            self.tasks[task_id] = task
            self.cancel_flags[task_id] = ev
            self.active_task_id = task_id
            self._save_task(task)
            self._update_wake_lock()

        self._append_log(task_id, f"STARTED: {title} | Goal: {goal}")
        t = threading.Thread(target=self._worker, args=(task_id,), daemon=True)
        t.start()
        return {"status": "started", "task_id": task_id, "title": title, "wake_lock": "active"}

    def jump_to(self, new_title: str, new_goal: str, from_task_id: str = "", pause_previous: bool = True, max_steps: int = 500) -> dict[str, Any]:
        src = from_task_id or self.active_task_id or ""
        if pause_previous and src and src in self.tasks:
            ev = self.cancel_flags.get(src)
            if ev:
                ev.set()
            with self.lock:
                if self.tasks[src]["status"] == "running":
                    self.tasks[src]["status"] = "paused_by_jump"
                    self.tasks[src]["result_summary"] = f"Jumped to new task: {new_title}"
                    self._save_task(self.tasks[src])
                    self._append_log(src, f"PAUSED_BY_JUMP -> {new_title}")
        return self.dispatch(title=new_title, goal=new_goal, max_steps=max_steps, jumped_from=src)

    def _worker(self, task_id: str) -> None:
        task = self.tasks[task_id]
        ev = self.cancel_flags[task_id]
        cfg = dict(self.cfg or load_config())
        system_prompt = (
            "คุณคือ LocalAI Autonomous Overnight Worker ที่ทำงานต่อเนื่องในพื้นหลังได้เอง "
            "เขียนไฟล์ แก้ไขไฟล์ รัน Sandbox ทดสอบโค้ด และทำงานให้เสร็จสมบูรณ์ตามเป้าหมาย "
            "เมื่อเสร็จสิ้นให้สรุปผลลัพธ์และไฟล์ที่สร้าง/แก้ไขทั้งหมดอย่างชัดเจน"
        )
        history: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": f"เป้าหมายงานข้ามคืน ({task['title']}):\n{task['goal']}"}]}]
        try:
            for step in range(1, task["max_steps"] + 1):
                if ev.is_set():
                    with self.lock:
                        if task["status"] == "running":
                            task["status"] = "cancelled"
                        self._save_task(task)
                    self._append_log(task_id, "CANCELLED / STOPPED")
                    return

                self._append_log(task_id, f"Step {step}/{task['max_steps']} calling AI...")
                try:
                    task_prompt = f"เป้าหมายงานข้ามคืน ({task['title']}):\n{task['goal']}"
                    if cfg.get("backend") == "ollama":
                        reply = run_ollama_turn(cfg, [], task_prompt, system_prompt=system_prompt, schemas=MAIN_BASE_SCHEMAS, label=f"Task:{task_id}")
                    else:
                        reply = run_gemini_turn(cfg, [], task_prompt, system_prompt=system_prompt, schemas=get_main_schemas(), label=f"Task:{task_id}")
                except Exception as exc:
                    self._append_log(task_id, f"Transient error at step {step}: {exc} — waiting 8s")
                    time.sleep(8)
                    continue

                with self.lock:
                    task["steps_done"] = step
                    task["result_summary"] = (reply or "")[:600]
                    self._save_task(task)
                self._append_log(task_id, f"Step {step} done: {(reply or '')[:200]}")

                # One full agentic turn in run_gemini_turn already loops tool calls until final answer!
                with self.lock:
                    task["status"] = "completed"
                    self._save_task(task)
                self._append_log(task_id, "COMPLETED")
                if STATE.get("notify_enabled", True):
                    send_windows_notification(f"งานข้ามคืนเสร็จแล้ว: {task['title']}", (reply or "")[:150])
                return
        except Exception as exc:
            with self.lock:
                task["status"] = "failed"
                task["result_summary"] = str(exc)
                self._save_task(task)
            self._append_log(task_id, f"FAILED: {exc}")
        finally:
            self._update_wake_lock()

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            items = sorted(self.tasks.values(), key=lambda x: x.get("updated_at", ""), reverse=True)[:20]
        return {"count": len(items), "tasks": items}

    def resume_pending(self) -> int:
        resumed = 0
        with self.lock:
            pending_ids = [tid for tid, t in self.tasks.items() if t.get("status") == "queued_resume"]
        for tid in pending_ids:
            with self.lock:
                self.tasks[tid]["status"] = "running"
                self.cancel_flags[tid] = threading.Event()
                self._save_task(self.tasks[tid])
            self._append_log(tid, "AUTO-RESUMED after restart")
            threading.Thread(target=self._worker, args=(tid,), daemon=True).start()
            resumed += 1
        if resumed:
            self._update_wake_lock()
        return resumed

    def cancel(self, task_id: str) -> dict[str, Any]:
        ev = self.cancel_flags.get(task_id)
        if ev:
            ev.set()
        with self.lock:
            if task_id in self.tasks:
                self.tasks[task_id]["status"] = "cancelled"
                self._save_task(self.tasks[task_id])
                self._update_wake_lock()
                return {"status": "cancelled", "task_id": task_id}
        return {"error": f"ไม่พบ task_id {task_id}"}


OVERNIGHT_MANAGER = OvernightTaskManager(TASKS_DIR)


def dispatch_overnight_task(title: str, goal: str, max_steps: int = 500) -> dict[str, Any]:
    return OVERNIGHT_MANAGER.dispatch(title=title, goal=goal, max_steps=max_steps)


def jump_to_task(new_title: str, new_goal: str, from_task_id: str = "", pause_previous: bool = True, max_steps: int = 500) -> dict[str, Any]:
    return OVERNIGHT_MANAGER.jump_to(new_title=new_title, new_goal=new_goal, from_task_id=from_task_id, pause_previous=pause_previous, max_steps=max_steps)


def check_overnight_tasks() -> dict[str, Any]:
    return OVERNIGHT_MANAGER.list_all()


def cancel_overnight_task(task_id: str) -> dict[str, Any]:
    return OVERNIGHT_MANAGER.cancel(task_id=task_id)


# ==============================================================================
# WEB SERVER + LAN + ANYWHERE TUNNEL + AUTH / LOGOUT MODE
# ==============================================================================
def _hash_password(password: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"



def save_web_chat(chat_obj: dict[str, Any]) -> dict[str, Any]:
    cid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(chat_obj.get("id", ""))) or f"web_{int(time.time())}"
    payload = {
        "id": cid,
        "title": str(chat_obj.get("title", "แชตใหม่"))[:80],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "messages": chat_obj.get("messages", [])[-100:],
    }
    (WEB_CHATS_DIR / f"{cid}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def list_web_chats(limit: int = 50) -> list[dict[str, Any]]:
    files = sorted(WEB_CHATS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in files[:limit]:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return out


def delete_web_chat(chat_id: str) -> bool:
    cid = re.sub(r"[^A-Za-z0-9_.-]", "_", chat_id)
    p = WEB_CHATS_DIR / f"{cid}.json"
    if p.exists():
        p.unlink()
        return True
    return False


class WebServerManager:
    def __init__(self):
        self.server: http.server.ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port: int = 8080
        self.sessions: dict[str, dict[str, Any]] = {}
        self.tunnel_proc: subprocess.Popen | None = None
        self.public_url: str = ""
        self.cfg: dict[str, Any] = {}
        self.lock = threading.Lock()
        self.last_plain_pin: str = ""

    def ensure_auth_configured(self, cfg: dict[str, Any], password: str = "") -> str:
        if password:
            salt = secrets.token_hex(8)
            cfg["web_auth_salt"] = salt
            cfg["web_auth_hash"] = _hash_password(password, salt)
            save_config(cfg)
            self.last_plain_pin = password
            return password
        if not cfg.get("web_auth_hash"):
            pin = secrets.token_hex(3).upper()  # 6-char easy PIN
            salt = secrets.token_hex(8)
            cfg["web_auth_salt"] = salt
            cfg["web_auth_hash"] = _hash_password(pin, salt)
            save_config(cfg)
            self.last_plain_pin = pin
            return pin
        return self.last_plain_pin or "(ใช้รหัสผ่านเดิมที่ตั้งไว้)"

    def verify_password(self, password: str) -> bool:
        cfg = self.cfg or load_config()
        salt = cfg.get("web_auth_salt", "")
        expected = cfg.get("web_auth_hash", "")
        if not expected:
            return True
        return secrets.compare_digest(_hash_password(password, salt), expected)

    def create_session(self, ip: str) -> str:
        tok = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[tok] = {"created": time.time(), "ip": ip}
        return tok

    def is_authenticated(self, handler: http.server.BaseHTTPRequestHandler) -> bool:
        cfg = self.cfg or load_config()
        if not cfg.get("web_auth_hash"):
            return True
        auth = handler.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
            if token in self.sessions or self.verify_password(token):
                return True
        raw_cookie = handler.headers.get("Cookie", "")
        if raw_cookie:
            c = http.cookies.SimpleCookie()
            try:
                c.load(raw_cookie)
                if "las_session" in c and c["las_session"].value in self.sessions:
                    return True
            except Exception:
                pass
        return False

    def logout_token(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        raw_cookie = handler.headers.get("Cookie", "")
        if raw_cookie:
            c = http.cookies.SimpleCookie()
            try:
                c.load(raw_cookie)
                if "las_session" in c:
                    self.sessions.pop(c["las_session"].value, None)
            except Exception:
                pass

    def logout_all(self) -> int:
        with self.lock:
            n = len(self.sessions)
            self.sessions.clear()
            return n

    def _start_cloudflared(self, port: int) -> str:
        cf = shutil.which("cloudflared")
        local_cf = BASE_DIR / "cloudflared.exe"
        if not cf and local_cf.exists():
            cf = str(local_cf)
        if not cf:
            try:
                url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
                urllib.request.urlretrieve(url, str(local_cf))
                cf = str(local_cf)
            except Exception:
                return ""
        try:
            self.stop_tunnel()
            self.tunnel_proc = subprocess.Popen(
                [cf, "tunnel", "--url", f"http://127.0.0.1:{port}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            )
            deadline = time.time() + 18
            while time.time() < deadline and self.tunnel_proc.poll() is None:
                line = self.tunnel_proc.stdout.readline()
                if not line:
                    time.sleep(0.2)
                    continue
                m = re.search(r"https://[a-z0-9-]+\\.trycloudflare\\.com", line, re.IGNORECASE)
                if m:
                    self.public_url = m.group(0)
                    return self.public_url
        except Exception:
            pass
        return ""

    def stop_tunnel(self) -> None:
        if self.tunnel_proc and self.tunnel_proc.poll() is None:
            self.tunnel_proc.terminate()
        self.tunnel_proc = None
        self.public_url = ""

    def start(self, cfg: dict[str, Any], port: int = 8080, public: bool = False, password: str = "", open_browser: bool = True) -> dict[str, Any]:
        self.cfg = cfg
        pin_info = self.ensure_auth_configured(cfg, password=password)

        if self.server is None:
            chosen = int(port or 8080)
            for p in range(chosen, chosen + 15):
                try:
                    self.server = _make_http_server(p, self)
                    self.port = p
                    break
                except OSError:
                    continue
            if self.server is None:
                return {"error": f"ไม่สามารถเปิดพอร์ต {chosen}-{chosen+14} ได้"}
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()

        if public and not self.public_url:
            self._start_cloudflared(self.port)

        lan_ip = _get_lan_ip()
        local_url = f"http://127.0.0.1:{self.port}"
        lan_url = f"http://{lan_ip}:{self.port}"
        if open_browser:
            try:
                webbrowser.open(local_url)
            except Exception:
                pass
        return {
            "status": "running",
            "local_url": local_url,
            "lan_url": lan_url,
            "public_url": self.public_url or "(ยังไม่ได้เปิด Public Tunnel — ส่ง public=true เพื่อเปิด)",
            "password_or_pin": pin_info,
            "active_sessions": len(self.sessions),
        }

    def stop(self) -> dict[str, Any]:
        self.stop_tunnel()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.sessions.clear()
        return {"status": "stopped"}

    def status(self) -> dict[str, Any]:
        if not self.server:
            return {"status": "stopped"}
        return {
            "status": "running",
            "local_url": f"http://127.0.0.1:{self.port}",
            "lan_url": f"http://{_get_lan_ip()}:{self.port}",
            "public_url": self.public_url or "(LAN/Local only)",
            "active_sessions": len(self.sessions),
        }


WEB_MANAGER = WebServerManager()


def _make_http_server(port: int, mgr: WebServerManager) -> http.server.ThreadingHTTPServer:
    html_bytes = base64.b64decode(EMBEDDED_WEB_UI_B64)

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, obj: Any, extra_headers: dict[str, str] | None = None) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(min(n, 10_000_000))
            return json.loads(raw.decode("utf-8")) if raw else {}

        def do_GET(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if path == "/ping":
                self._send_json(200, {"ok": True, "service": "LocalAI", "time": datetime.now().isoformat(timespec="seconds")})
                return
            if path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if path == "/api/auth/status":
                cfg = mgr.cfg or load_config()
                self._send_json(200, {
                    "auth_required": bool(cfg.get("web_auth_hash")),
                    "authenticated": mgr.is_authenticated(self),
                })
                return

            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return

            if path == "/health":
                self._send_json(200, {"status": "ok"})
                return

            if path == "/v1/models":
                cfg = mgr.cfg or load_config()
                active = cfg.get("gemini_model") if cfg.get("backend") == "gemini" else cfg.get("ollama_model")
                models = [
                    {"id": active or DEFAULT_GEMINI_MODEL, "architecture": {"input_modalities": ["text", "image"]}, "status": {"value": "loaded"}},
                    {"id": DEFAULT_GEMINI_MODEL, "architecture": {"input_modalities": ["text", "image"]}, "status": {"value": "loaded"}},
                ]
                self._send_json(200, {"data": models})
                return

            if path == "/models.json":
                cfg = mgr.cfg or load_config()
                active = cfg.get("gemini_model") if cfg.get("backend") == "gemini" else cfg.get("ollama_model")
                self._send_json(200, {
                    "default": active or DEFAULT_GEMINI_MODEL,
                    "models": [
                        {"id": active or DEFAULT_GEMINI_MODEL, "name": active or DEFAULT_GEMINI_MODEL, "size": cfg.get("backend", "gemini"), "note": "LocalAI Bot + Tools + Sandbox", "vision": cfg.get("backend") == "gemini"},
                    ],
                })
                return

            if path == "/api/tasks":
                self._send_json(200, OVERNIGHT_MANAGER.list_all())
                return

            if path == "/api/skills":
                data = self._read_json()
                res = SKILL_MANAGER.save_skill(str(data.get("name", "")), str(data.get("description", "")), str(data.get("content", "")))
                self._send_json(200, res)
                return

            if path == "/api/mode":
                self._send_json(200, {"mode": STATE.get("safety_mode", "safe")})
                return

            if path == "/api/web_chats":
                self._send_json(200, {"chats": list_web_chats(), "dir": str(WEB_CHATS_DIR)})
                return

            if path == "/api/skills":
                self._send_json(200, {"skills": SKILL_MANAGER.list_skills()})
                return

            if path == "/api/system":
                st = get_system_status()
                st["web_chats_dir"] = str(WEB_CHATS_DIR)
                st["terminal_chats_dir"] = str(CHATS_DIR)
                self._send_json(200, st)
                return

            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/login":
                data = self._read_json()
                pw = str(data.get("password", ""))
                if mgr.verify_password(pw):
                    tok = mgr.create_session(self.client_address[0])
                    self._send_json(200, {"ok": True}, {"Set-Cookie": f"las_session={tok}; Path=/; HttpOnly; SameSite=Lax"})
                else:
                    self._send_json(401, {"ok": False, "error": "รหัสผ่านไม่ถูกต้อง"})
                return

            if path == "/api/logout":
                mgr.logout_token(self)
                self._send_json(200, {"ok": True}, {"Set-Cookie": "las_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"})
                return

            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return

            if path == "/models/load":
                data = self._read_json()
                mid = str(data.get("model", "")).strip()
                if mid:
                    cfg = mgr.cfg or load_config()
                    if cfg.get("backend") == "ollama":
                        cfg["ollama_model"] = mid
                    else:
                        cfg["gemini_model"] = mid
                    save_config(cfg)
                self._send_json(200, {"ok": True})
                return

            if path == "/api/web_chats":
                data = self._read_json()
                saved = save_web_chat(data)
                self._send_json(200, {"ok": True, "chat": saved})
                return

            if path == "/api/mode":
                data = self._read_json()
                m = str(data.get("mode", "safe")).lower()
                if m in ("safe", "auto"):
                    STATE["safety_mode"] = m
                    cfg = mgr.cfg or load_config()
                    cfg["safety_mode"] = m
                    save_config(cfg)
                self._send_json(200, {"mode": STATE.get("safety_mode", "safe")})
                return

            if path == "/api/sandbox":
                data = self._read_json()
                res = SANDBOX_MANAGER.run(
                    language=str(data.get("language", "python")),
                    code=str(data.get("code", "")),
                    timeout_sec=int(data.get("timeout_sec", 30)),
                )
                self._send_json(200, res)
                return

            if path == "/v1/chat/completions":
                data = self._read_json()
                msgs = data.get("messages", [])
                cfg = dict(mgr.cfg or load_config())
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()

                def send_delta(content: str = "", reasoning: str = "") -> None:
                    delta = {}
                    if reasoning:
                        delta["reasoning_content"] = reasoning
                    if content:
                        delta["content"] = content
                    chunk = {"choices": [{"delta": delta}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                    self.wfile.flush()

                sse_lock = threading.Lock()
                sse_done = threading.Event()

                def _safe_send(raw_bytes: bytes) -> None:
                    with sse_lock:
                        try:
                            self.wfile.write(raw_bytes)
                            self.wfile.flush()
                        except Exception:
                            pass

                def _keepalive_loop() -> None:
                    while not sse_done.wait(12.0):
                        _safe_send(b": keepalive\n\n")

                threading.Thread(target=_keepalive_loop, daemon=True).start()
                WEB_STREAM_HOOK.fn = lambda msg: _safe_send(
                    f"data: {json.dumps({'choices': [{'delta': {'reasoning_content': msg}}]}, ensure_ascii=False)}\n\n".encode("utf-8")
                )
                try:
                    # Convert OpenAI chat messages to Gemini / Ollama format
                    sys_parts = [m["content"] for m in msgs if m.get("role") == "system" and isinstance(m.get("content"), str)]
                    sys_prompt = "\n".join(sys_parts) or "คุณคือ LocalAI Bot ผู้ช่วยอัจฉริยะบน Windows"
                    t0 = time.perf_counter()
                    if cfg.get("backend") == "ollama":
                        o_msgs = [m for m in msgs if m.get("role") != "system"]
                        last_txt = ""
                        if o_msgs and o_msgs[-1].get("role") == "user":
                            c_last = o_msgs.pop().get("content", "")
                            last_txt = c_last if isinstance(c_last, str) else "\n".join(x.get("text", "") for x in c_last if x.get("type") == "text")
                        reply = run_ollama_turn(cfg, o_msgs, last_txt, system_prompt=sys_prompt, schemas=MAIN_BASE_SCHEMAS, label="WebUI")
                    else:
                        g_hist = []
                        for m in msgs:
                            if m.get("role") == "system":
                                continue
                            role = "model" if m.get("role") == "assistant" else "user"
                            c = m.get("content", "")
                            parts = []
                            if isinstance(c, str):
                                parts.append({"text": c})
                            elif isinstance(c, list):
                                for item in c:
                                    if item.get("type") == "text":
                                        parts.append({"text": item.get("text", "")})
                                    elif item.get("type") == "image_url":
                                        url = item.get("image_url", {}).get("url", "")
                                        if "," in url:
                                            hdr, b64d = url.split(",", 1)
                                            mime = hdr.split(";")[0].replace("data:", "") or "image/png"
                                            parts.append({"inlineData": {"mimeType": mime, "data": b64d}})
                            if parts:
                                g_hist.append({"role": role, "parts": parts})
                        last_txt = ""
                        if g_hist and g_hist[-1].get("role") == "user":
                            last_parts = g_hist[-1].get("parts", [])
                            has_img = any("inlineData" in p for p in last_parts)
                            if not has_img:
                                g_hist.pop()
                                last_txt = "\n".join(p.get("text", "") for p in last_parts if "text" in p)
                            else:
                                last_txt = "กรุณาดูรูปภาพที่แนบด้านบนแล้วตอบตามคำขอ"
                        reply = run_gemini_turn(cfg, g_hist, last_txt, system_prompt=sys_prompt, schemas=get_main_schemas(), label="WebUI")
                    elapsed = max(0.1, time.perf_counter() - t0)
                    tps = len(reply) / 4.0 / elapsed
                    send_delta(content=reply)
                    self.wfile.write(f"data: {json.dumps({'choices': [], 'timings': {'predicted_per_second': tps}})}\n\n".encode("utf-8"))
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except Exception as exc:
                    err_obj = {"error": {"message": str(exc)}}
                    self.wfile.write(f"data: {json.dumps(err_obj, ensure_ascii=False)}\n\n".encode("utf-8"))
                    self.wfile.flush()
                return

            self._send_json(404, {"error": "Not found"})

        def do_DELETE(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return
            if path.startswith("/api/web_chats/"):
                cid = urllib.parse.unquote(path[len("/api/web_chats/"):])
                ok = delete_web_chat(cid)
                self._send_json(200, {"ok": ok})
                return
            self._send_json(404, {"error": "Not found"})

    class ReusableHTTPServer(http.server.ThreadingHTTPServer):
        allow_reuse_address = True

    return ReusableHTTPServer(("0.0.0.0", port), Handler)


def manage_web_server(action: str = "start", port: int = 8080, public: bool = False, password: str = "", open_browser: bool = True) -> dict[str, Any]:
    act = (action or "start").strip().lower()
    cfg = load_config()
    if act == "start":
        return WEB_MANAGER.start(cfg=cfg, port=port, public=public, password=password, open_browser=open_browser)
    if act == "stop":
        return WEB_MANAGER.stop()
    if act == "status":
        return WEB_MANAGER.status()
    if act == "set_password":
        if not password:
            return {"error": "กรุณาระบุ password ใหม่"}
        WEB_MANAGER.ensure_auth_configured(cfg, password=password)
        return {"status": "password_updated"}
    if act == "logout_all":
        cnt = WEB_MANAGER.logout_all()
        return {"status": "logged_out_all", "cleared_sessions": cnt}
    return {"error": f"ไม่รู้จัก action '{action}' (ใช้ start, stop, status, set_password, logout_all)"}




# ==============================================================================
# PRO SKILL SYSTEM (AI AUTO-DISCOVERY & UNLIMITED USER SKILLS)
# ==============================================================================
BUILTIN_PRO_SKILLS = {
    "coding-architect": (
        "ออกแบบสถาปัตยกรรมโค้ด แก้ไขหลายไฟล์ ทดสอบใน Sandbox และสร้างโปรเจกต์คุณภาพสูง",
        "# Coding Architect Skill\n1. ใช้ `search_files` / `search_content` สำรวจโค้ดก่อนแก้ไข\n2. แบ่งงานใหญ่ให้ `delegate_parallel_clones` ช่วยเขียนหลายไฟล์พร้อมกัน\n3. ทดสอบโค้ดทุกครั้งด้วย `run_in_sandbox` ก่อนส่งงาน\n4. ใช้ `edit_file` เพื่อแก้เฉพาะจุดอย่างแม่นยำ",
    ),
    "windows-automation": (
        "ควบคุม Windows ดูหน้าจอ คลิกเมาส์ พิมพ์คีย์บอร์ด จัดการหน้าต่าง และไฟล์ระบบ",
        "# Windows Automation Skill\n1. ใช้ `capture_screen` เพื่อดูหน้าจอและพิกัดจริงก่อนคลิก\n2. ใช้ `screen_action` คลิก/พิมพ์/กดคีย์ลัด\n3. ใช้ `inspect_system_files` และ `manage_windows_apps` จัดการไฟล์ระบบและโปรแกรม\n4. ใช้ `notify_user` แจ้งเตือนเมื่อทำงานเสร็จ",
    ),
    "web-and-cloud-ops": (
        "เปิดเว็บ Local AI Studio (LAN/Public), ตั้งรหัสผ่าน, รันบริการตลอด 24/7 และ Deploy Cloud",
        "# Web & Cloud Ops Skill\n1. เมื่อผู้ใช้สั่งเปิดเว็บ ให้เรียก `manage_web_server(action='start', open_browser=True)` ทันที (ใส่ `public=True` หากต้องการเข้าจากข้างนอก)\n2. ใช้ `deploy_always_on_service` สำหรับรันบอทหรือสคริปต์ตลอดเวลา 24/7",
    ),
    "week-long-autonomous": (
        "วางแผนและรันงานต่อเนื่องยาวนานข้ามคืนหรือเป็นสัปดาห์ พร้อม Checkpoint และ Self-Healing",
        "# Week-Long Autonomous Worker Skill\n1. ใช้ `dispatch_overnight_task` (ตั้ง `max_steps` ได้สูงสุด 5000 และ `max_hours` ได้ถึง 168 ชม. / 7 วัน)\n2. บันทึกความคืบหน้าลงไฟล์และ `remember_fact` เป็นระยะ\n3. ใช้ `jump_to_task` เพื่อสลับไปทำงานสำคัญแทรกได้ทันที",
    ),
}


class SkillManager:
    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.lock = threading.Lock()
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        for name, (desc, body) in BUILTIN_PRO_SKILLS.items():
            p = self.skills_dir / f"{name}.md"
            if not p.exists():
                p.write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body}\n", encoding="utf-8")

    def _parse_skill(self, p: Path) -> dict[str, str]:
        raw = p.read_text(encoding="utf-8", errors="replace")
        name = p.stem
        desc = ""
        body = raw
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, re.DOTALL)
        if m:
            hdr, body = m.group(1), m.group(2)
            for line in hdr.splitlines():
                if line.startswith("name:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("description:"):
                    desc = line.split(":", 1)[1].strip()
        return {"name": name, "description": desc or "Custom Skill", "content": body.strip(), "path": str(p)}

    def list_skills(self) -> list[dict[str, str]]:
        with self.lock:
            out = []
            for p in sorted(self.skills_dir.glob("*.md")):
                info = self._parse_skill(p)
                out.append({"name": info["name"], "description": info["description"]})
            return out

    def load_skill(self, name: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "-", (name or "").strip()).lower()
        p = self.skills_dir / f"{clean}.md"
        if not p.exists():
            # Fuzzy fallback
            for cand in self.skills_dir.glob("*.md"):
                if clean in cand.stem.lower():
                    p = cand
                    break
        if not p.exists():
            return {"error": f"ไม่พบ Skill '{name}'"}
        return self._parse_skill(p)

    def save_skill(self, name: str, description: str, content: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "-", (name or "").strip()).strip("-").lower()
        if not clean:
            return {"error": "ชื่อ Skill ไม่ถูกต้อง"}
        p = self.skills_dir / f"{clean}.md"
        p.write_text(f"---\nname: {clean}\ndescription: {description or 'Custom Skill'}\n---\n{content.strip()}\n", encoding="utf-8")
        return {"status": "saved", "name": clean, "path": str(p)}

    def delete_skill(self, name: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "-", (name or "").strip()).lower()
        p = self.skills_dir / f"{clean}.md"
        if p.exists():
            p.unlink()
            return {"status": "deleted", "name": clean}
        return {"error": f"ไม่พบ Skill '{name}'"}

    def catalog_prompt(self) -> str:
        items = self.list_skills()
        if not items:
            return ""
        lines = ["Skills ที่พร้อมให้ AI เลือกอ่านเองด้วย load_skill(name):"]
        for s in items:
            lines.append(f"- {s['name']}: {s['description']}")
        return "\n".join(lines)


SKILL_MANAGER = SkillManager(SKILLS_DIR)


def list_skills() -> dict[str, Any]:
    items = SKILL_MANAGER.list_skills()
    return {"count": len(items), "skills": items}


def load_skill(name: str) -> dict[str, Any]:
    return SKILL_MANAGER.load_skill(name=name)


def save_skill(name: str, description: str, content: str) -> dict[str, Any]:
    return SKILL_MANAGER.save_skill(name=name, description=description, content=content)


def delete_skill(name: str) -> dict[str, Any]:
    return SKILL_MANAGER.delete_skill(name=name)


# ==============================================================================
# UNLIMITED CUSTOM TOOL LEARNING (ANY LANGUAGE)
# ==============================================================================
class CustomToolManager:
    def __init__(self, tools_dir: Path):
        self.tools_dir = tools_dir
        self.lock = threading.Lock()
        self.tools: dict[str, dict[str, Any]] = {}
        self._load_all()

    def _load_all(self) -> None:
        for meta_file in sorted(self.tools_dir.glob("*.json")):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                name = meta.get("name", "")
                if name:
                    self.tools[name] = meta
            except Exception:
                pass

    def learn(self, name: str, description: str, language: str, code: str, parameters_json: str = "{}") -> dict[str, Any]:
        clean_name = re.sub(r"[^a-zA-Z0-9_]", "_", (name or "").strip()).strip("_").lower()
        if not clean_name:
            return {"error": "ชื่อ tool ไม่ถูกต้อง (ใช้ตัวอักษรอังกฤษ/ตัวเลข/_)"}
        lang = (language or "python").strip().lower()
        ext_map = {"python": "py", "py": "py", "javascript": "js", "js": "js", "node": "js", "powershell": "ps1", "ps1": "ps1", "batch": "bat", "bat": "bat", "bash": "sh", "sh": "sh", "c": "c", "cpp": "cpp"}
        ext = ext_map.get(lang, lang if lang.isalnum() else "py")
        try:
            params = json.loads(parameters_json) if parameters_json.strip() else {}
            if "type" not in params:
                params = {"type": "object", "properties": params}
        except Exception:
            params = {"type": "object", "properties": {"input": {"type": "string"}}}

        code_file = self.tools_dir / f"{clean_name}.{ext}"
        code_file.write_text(code, encoding="utf-8")
        meta = {
            "name": clean_name,
            "description": description or f"Custom tool ({lang})",
            "language": lang,
            "code_file": str(code_file),
            "parameters": params,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        (self.tools_dir / f"{clean_name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.lock:
            self.tools[clean_name] = meta
        return {"status": "learned", "name": clean_name, "language": lang, "file": str(code_file), "total_custom_tools": len(self.tools)}

    def forget(self, name: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", (name or "").strip()).lower()
        with self.lock:
            meta = self.tools.pop(clean, None)
        if not meta:
            return {"error": f"ไม่พบ custom tool '{name}'"}
        for p in (self.tools_dir / f"{clean}.json", Path(meta.get("code_file", ""))):
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass
        return {"status": "deleted", "name": clean}

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            items = [{"name": k, "language": v.get("language"), "description": v.get("description"), "created_at": v.get("created_at")} for k, v in self.tools.items()]
        return {"count": len(items), "tools": items}

    def schemas(self) -> list[dict[str, Any]]:
        with self.lock:
            return [{"name": m["name"], "description": m["description"], "parameters": m.get("parameters", {"type": "object", "properties": {}})} for m in self.tools.values()]

    def run_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            meta = self.tools.get(name)
        if not meta:
            return {"error": f"ไม่พบ custom tool '{name}'"}
        code_path = Path(meta["code_file"])
        if not code_path.exists():
            return {"error": f"ไม่พบไฟล์โค้ดของ tool '{name}'"}
        lang = meta.get("language", "python").lower()
        env = os.environ.copy()
        args_json = json.dumps(args or {}, ensure_ascii=False)
        env["LOCALAI_TOOL_ARGS"] = args_json

        if lang in ("python", "py"):
            cmd = [sys.executable, str(code_path)]
        elif lang in ("javascript", "js", "node"):
            node = shutil.which("node")
            if not node:
                return {"error": "ไม่พบ Node.js"}
            cmd = [node, str(code_path)]
        elif lang in ("powershell", "ps1"):
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(code_path)]
        elif lang in ("batch", "bat"):
            cmd = ["cmd.exe", "/c", str(code_path)]
        elif lang in ("bash", "sh"):
            sh_bin = shutil.which("bash") or "bash"
            cmd = [sh_bin, str(code_path)]
        else:
            code_txt = code_path.read_text(encoding="utf-8", errors="replace")
            return SANDBOX_MANAGER.run(lang, code_txt)

        try:
            proc = subprocess.run(cmd, input=args_json, env=env, capture_output=True, text=True, timeout=45, errors="replace")
            out = proc.stdout.strip()
            try:
                parsed = json.loads(out)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
            return {"exit_code": proc.returncode, "stdout": out[-6000:], "stderr": proc.stderr.strip()[-3000:]}
        except Exception as exc:
            return {"error": str(exc)}


CUSTOM_TOOL_MANAGER = CustomToolManager(CUSTOM_TOOLS_DIR)


def learn_custom_tool(name: str, description: str, language: str, code: str, parameters_json: str = "{}") -> dict[str, Any]:
    return CUSTOM_TOOL_MANAGER.learn(name=name, description=description, language=language, code=code, parameters_json=parameters_json)


def list_custom_tools() -> dict[str, Any]:
    return CUSTOM_TOOL_MANAGER.list_all()


def forget_custom_tool(name: str) -> dict[str, Any]:
    return CUSTOM_TOOL_MANAGER.forget(name=name)


# ==============================================================================
# ALWAYS-ON SERVICES (ANY LANGUAGE, AUTO-RESTART WATCHDOG, BOOT STARTUP)
# ==============================================================================
class AlwaysOnServiceManager:
    def __init__(self, services_dir: Path):
        self.services_dir = services_dir
        self.lock = threading.Lock()
        self.services: dict[str, dict[str, Any]] = {}
        self.stop_events: dict[str, threading.Event] = {}

    def _build_cmd(self, lang: str, svc_dir: Path, code: str) -> tuple[list[str], Path]:
        ext_map = {"python": "py", "py": "py", "javascript": "js", "js": "js", "node": "js", "powershell": "ps1", "ps1": "ps1", "batch": "bat", "bat": "bat", "bash": "sh", "sh": "sh", "go": "go", "c": "c", "cpp": "cpp"}
        ext = ext_map.get(lang, lang if lang.isalnum() else "py")
        src_file = svc_dir / f"service.{ext}"
        src_file.write_text(code, encoding="utf-8")

        if ext == "py":
            return [sys.executable, "-u", str(src_file)], src_file
        if ext == "js":
            return [shutil.which("node") or "node", str(src_file)], src_file
        if ext == "ps1":
            return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(src_file)], src_file
        if ext == "bat":
            return ["cmd.exe", "/c", str(src_file)], src_file
        if ext == "sh":
            return [shutil.which("bash") or "bash", str(src_file)], src_file
        if ext == "go":
            return [shutil.which("go") or "go", "run", str(src_file)], src_file
        if ext in ("c", "cpp"):
            comp = shutil.which("g++" if ext == "cpp" else "gcc") or ("g++" if ext == "cpp" else "gcc")
            exe = svc_dir / ("service.exe" if sys.platform.startswith("win") else "service.out")
            subprocess.run([comp, str(src_file), "-o", str(exe)], cwd=str(svc_dir), check=True)
            return [str(exe)], src_file
        return [sys.executable, "-u", str(src_file)], src_file

    def deploy(self, name: str, language: str, code: str, auto_restart: bool = True, start_on_boot: bool = False) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "_", (name or "svc").strip()).strip("_") or f"svc_{int(time.time())}"
        lang = (language or "python").strip().lower()
        svc_dir = self.services_dir / clean
        svc_dir.mkdir(parents=True, exist_ok=True)
        if not confirm_if_needed(f"เปิดบริการรันตลอด '{clean}' ({lang})"):
            return {"status": "cancelled"}
        try:
            cmd, src_file = self._build_cmd(lang, svc_dir, code)
        except Exception as exc:
            return {"error": f"คอมไพล์/เตรียมบริการไม่สำเร็จ: {exc}"}

        # Stop existing if redeploying
        self.stop(clean)

        log_file = svc_dir / "service.log"
        ev = threading.Event()
        rec = {
            "name": clean,
            "language": lang,
            "status": "running",
            "restarts": 0,
            "auto_restart": bool(auto_restart),
            "start_on_boot": bool(start_on_boot),
            "cmd": cmd,
            "src_file": str(src_file),
            "log_file": str(log_file),
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with self.lock:
            self.services[clean] = rec
            self.stop_events[clean] = ev

        if start_on_boot and sys.platform.startswith("win"):
            try:
                startup = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
                if startup.exists():
                    boot_bat = startup / f"LocalAI_Service_{clean}.bat"
                    boot_bat.write_text("@echo off" + chr(10) + "start /b "" " + " ".join(f'"{c}"' for c in cmd) + chr(10), encoding="utf-8")
            except Exception:
                pass

        def _watchdog() -> None:
            while not ev.is_set():
                try:
                    with open(log_file, "a", encoding="utf-8") as lf:
                        lf.write(f"[{datetime.now().strftime('%H:%M:%S')}] Starting: {' '.join(cmd)}\n")
                        lf.flush()
                        proc = subprocess.Popen(cmd, cwd=str(svc_dir), stdout=lf, stderr=subprocess.STDOUT)
                        while proc.poll() is None:
                            if ev.is_set():
                                proc.terminate()
                                break
                            time.sleep(0.5)
                        rc = proc.returncode
                except Exception as exc:
                    rc = -1
                    with open(log_file, "a", encoding="utf-8") as lf:
                        lf.write(f"[{datetime.now().strftime('%H:%M:%S')}] Error: {exc}\n")

                if ev.is_set() or not auto_restart:
                    with self.lock:
                        if clean in self.services:
                            self.services[clean]["status"] = "stopped" if ev.is_set() else f"exited({rc})"
                    return
                with self.lock:
                    if clean in self.services:
                        self.services[clean]["restarts"] += 1
                time.sleep(3)

        threading.Thread(target=_watchdog, daemon=True).start()
        return {"status": "running_always_on", "name": clean, "language": lang, "log_file": str(log_file), "auto_restart": auto_restart}

    def stop(self, name: str) -> dict[str, Any]:
        ev = self.stop_events.get(name)
        if ev:
            ev.set()
        with self.lock:
            if name in self.services:
                self.services[name]["status"] = "stopped"
                return {"status": "stopped", "name": name}
        return {"status": "not_running", "name": name}

    def manage(self, action: str = "list", name: str = "") -> dict[str, Any]:
        act = (action or "list").strip().lower()
        if act == "list":
            with self.lock:
                return {"count": len(self.services), "services": list(self.services.values())}
        if act == "stop" and name:
            return self.stop(name)
        if act == "logs" and name:
            lf = self.services_dir / name / "service.log"
            if lf.exists():
                return {"name": name, "logs": lf.read_text(encoding="utf-8", errors="replace")[-4000:]}
            return {"error": f"ไม่พบ log ของ '{name}'"}
        return {"error": "ใช้ action: list, stop, logs"}


SERVICE_MANAGER = AlwaysOnServiceManager(SERVICES_DIR)


def deploy_always_on_service(name: str, language: str, code: str, auto_restart: bool = True, start_on_boot: bool = False) -> dict[str, Any]:
    return SERVICE_MANAGER.deploy(name=name, language=language, code=code, auto_restart=auto_restart, start_on_boot=start_on_boot)


def manage_always_on_service(action: str = "list", name: str = "") -> dict[str, Any]:
    return SERVICE_MANAGER.manage(action=action, name=name)


class CloneManager:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        backend = cfg.get("backend", "gemini")
        self.max_workers = 8 if backend == "gemini" else PROFILE["max_clones_ollama"]
        self.executor = ThreadPoolExecutor(max_workers=self.max_workers)
        self.lock = threading.Lock()
        self.clones: dict[str, dict[str, Any]] = {}
        self.futures: list[Any] = []
        self.counter = 0

    def spawn(self, name: str, role: str, task: str, allow_tools: str = "coding") -> dict[str, Any]:
        with self.lock:
            self.counter += 1
            clone_id = f"ai_{self.counter}"
            record = {"id": clone_id, "name": name or f"Agent-{self.counter}", "role": role or "Specialist", "task": task, "allow_tools": allow_tools, "status": "running", "result": None}
            self.clones[clone_id] = record
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.update(f"Cloned {record['name']} ({role})...")
        fut = self.executor.submit(self._run_worker, clone_id, role, task, allow_tools)
        self.futures.append(fut)
        return {"clone_id": clone_id, "name": record["name"], "allow_tools": allow_tools, "status": "running"}

    def _run_worker(self, clone_id: str, role: str, task: str, allow_tools: str = "coding") -> None:
        proj = str(STATE["project_dir"]) if STATE["project_dir"] else "(ยังไม่ได้กำหนดโฟลเดอร์โปรเจกต์)"
        worker_prompt = f"คุณคือ AI โคลนเฉพาะทาง บทบาท: {role}\nโฟลเดอร์โปรเจกต์ปัจจุบัน: {proj}\nจงทำงานที่ได้รับมอบหมายให้สำเร็จเพื่อช่วยลดภาระ AI หลัก แล้วสรุปผลลัพธ์ภาษาไทยอย่างชัดเจน"
        worker_history: list[dict[str, Any]] = []
        if allow_tools == "full":
            w_schemas = get_main_schemas()
        elif allow_tools == "coding":
            w_schemas = CLONE_CODING_SCHEMAS
        else:
            w_schemas = CLONE_TOOL_SCHEMAS
        try:
            backend = self.cfg.get("backend", "gemini")
            if backend == "gemini":
                output = run_gemini_turn(self.cfg, worker_history, task, system_prompt=worker_prompt, schemas=w_schemas, label=clone_id)
            else:
                output = run_ollama_turn(self.cfg, worker_history, task, system_prompt=worker_prompt, schemas=w_schemas, label=clone_id)
            status = "done"
        except Exception as exc:
            output = f"เกิดข้อผิดพลาด: {exc}"
            status = "error"
        with self.lock:
            self.clones[clone_id]["status"] = status
            self.clones[clone_id]["result"] = output

    def wait_all(self) -> dict[str, Any]:
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.update("Waiting for cloned AI workers...")
        for fut in list(self.futures):
            fut.result()
        return self.list_all()

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            items = [dict(v) for v in self.clones.values()]
        return {"total": len(items), "max_parallel": self.max_workers, "clones": items}


CLONE_MANAGER: CloneManager | None = None


def spawn_clone_bot(name: str, role: str, task: str, allow_tools: str = "coding") -> dict[str, Any]:
    return CLONE_MANAGER.spawn(name=name, role=role, task=task, allow_tools=allow_tools) if CLONE_MANAGER else {"error": "ระบบโคลน AI ยังไม่พร้อม"}


def delegate_parallel_clones(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    if not CLONE_MANAGER:
        return {"error": "ระบบโคลน AI ยังไม่พร้อม"}
    spawned = []
    for item in tasks:
        spawned.append(CLONE_MANAGER.spawn(
            name=str(item.get("name", "Worker")),
            role=str(item.get("role", "Specialist")),
            task=str(item.get("task", "")),
            allow_tools=str(item.get("allow_tools", "coding")),
        ))
    res = CLONE_MANAGER.wait_all()
    return {"spawned": len(spawned), "results": res}


def wait_for_clones() -> dict[str, Any]:
    return CLONE_MANAGER.wait_all() if CLONE_MANAGER else {"error": "ระบบโคลน AI ยังไม่พร้อม"}


def list_clones() -> dict[str, Any]:
    return CLONE_MANAGER.list_all() if CLONE_MANAGER else {"error": "ระบบโคลน AI ยังไม่พร้อม"}


# ==============================================================================
# TOOL REGISTRIES
# ==============================================================================
TOOL_FUNCTIONS = {
    "set_project": set_project,
    "search_files": search_files,
    "search_content": search_content,
    "list_directory": list_directory,
    "read_text_file": read_text_file,
    "write_file": write_file,
    "edit_file": edit_file,
    "web_fetch": web_fetch,
    "open_url": open_url,
    "download_file": download_file,
    "launch_app": launch_app,
    "run_shell_command": run_shell_command,
    "run_background_task": run_background_task,
    "list_background_tasks": list_background_tasks,
    "stop_background_task": stop_background_task,
    "capture_screen": capture_screen,
    "screen_action": screen_action,
    "list_open_windows": list_open_windows,
    "clipboard_action": clipboard_action,
    "check_installed_tools": check_installed_tools,
    "get_system_status": get_system_status,
    "spawn_clone_bot": spawn_clone_bot,
    "wait_for_clones": wait_for_clones,
    "list_clones": list_clones,
    "run_in_sandbox": run_in_sandbox,
    "dispatch_overnight_task": dispatch_overnight_task,
    "jump_to_task": jump_to_task,
    "check_overnight_tasks": check_overnight_tasks,
    "cancel_overnight_task": cancel_overnight_task,
    "manage_web_server": manage_web_server,
    "fetch_internet_file": fetch_internet_file,
    "delegate_parallel_clones": delegate_parallel_clones,
    "system_power_or_service": system_power_or_service,
    "remember_fact": remember_fact,
    "recall_facts": recall_facts,
    "inspect_system_files": inspect_system_files,
    "notify_user": notify_user,
    "manage_windows_apps": manage_windows_apps,
    "manage_schedule": manage_schedule,
    "zip_or_unzip": zip_or_unzip,
    "system_media_or_volume": system_media_or_volume,
    "list_skills": list_skills,
    "load_skill": load_skill,
    "save_skill": save_skill,
    "delete_skill": delete_skill,
    "learn_custom_tool": learn_custom_tool,
    "list_custom_tools": list_custom_tools,
    "forget_custom_tool": forget_custom_tool,
    "deploy_always_on_service": deploy_always_on_service,
    "manage_always_on_service": manage_always_on_service,
}

SHARED_SCHEMAS = [
    {"name": "search_files", "description": "สแกนหาไฟล์แบบฉลาด (ค้นหาหลายที่อัตโนมัติ: auto, desktop, downloads, documents, home, และไดรฟ์อื่นๆ)", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "folder": {"type": "string"}, "extension": {"type": "string"}, "max_results": {"type": "integer"}}}},
    {"name": "search_content", "description": "ค้นหาข้อความหรือโค้ดภายในไฟล์ข้อความ/โค้ด (grep)", "parameters": {"type": "object", "properties": {"text_query": {"type": "string"}, "folder": {"type": "string"}, "extension": {"type": "string"}, "max_results": {"type": "integer"}}, "required": ["text_query"]}},
    {"name": "list_directory", "description": "ดูรายการไฟล์ในโฟลเดอร์", "parameters": {"type": "object", "properties": {"folder": {"type": "string"}, "max_items": {"type": "integer"}}}},
    {"name": "read_text_file", "description": "อ่านเนื้อหาไฟล์ข้อความหรือโค้ด", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["file_path"]}},
    {"name": "web_fetch", "description": "ดึงเนื้อหาข้อความจากหน้าเว็บ URL มาอ่านสรุป", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["url"]}},
    {"name": "list_open_windows", "description": "ดูโปรแกรมและชื่อแท็บ/หน้าต่างที่เปิดอยู่บน Windows", "parameters": {"type": "object", "properties": {}}},
    {"name": "check_installed_tools", "description": "เช็กโปรแกรมติดตั้งในเครื่อง (ffmpeg, blender, python, git, npx, yt-dlp)", "parameters": {"type": "object", "properties": {}}},
    {"name": "get_system_status", "description": "เช็ก RAM คงเหลือ พื้นที่ว่าง โหมด โปรเจกต์ และ MCP", "parameters": {"type": "object", "properties": {}}},
]

CLONE_TOOL_SCHEMAS = list(SHARED_SCHEMAS)
CLONE_CODING_SCHEMAS = SHARED_SCHEMAS + [
    {"name": "write_file", "description": "สร้างหรือเขียนไฟล์", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}}, "required": ["file_path", "content"]}},
    {"name": "edit_file", "description": "แก้ไข/แทรกข้อความในไฟล์เดิม", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "mode": {"type": "string"}, "text": {"type": "string"}, "target_text": {"type": "string"}}, "required": ["file_path", "mode", "text"]}},
    {"name": "run_in_sandbox", "description": "รันโค้ดใน Sandbox แยกปลอดภัย", "parameters": {"type": "object", "properties": {"language": {"type": "string"}, "code": {"type": "string"}, "timeout_sec": {"type": "integer"}}, "required": ["language", "code"]}},
    {"name": "fetch_internet_file", "description": "ดึงไฟล์/ZIP/โค้ดจากอินเทอร์เน็ตมาใช้งาน", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "save_to": {"type": "string"}, "filename": {"type": "string"}, "extract_archive": {"type": "boolean"}, "read_text": {"type": "boolean"}}, "required": ["url"]}},
]

MAIN_BASE_SCHEMAS = SHARED_SCHEMAS + [
    {"name": "set_project", "description": "สร้าง/กำหนดโฟลเดอร์โปรเจกต์เฉพาะเมื่อผู้ใช้สั่ง", "parameters": {"type": "object", "properties": {"target_path_or_name": {"type": "string"}}, "required": ["target_path_or_name"]}},
    {"name": "write_file", "description": "สร้างหรือเขียนไฟล์ใหม่ลงในโปรเจกต์หรือ path เต็ม (มีสำรองไฟล์และแสดง diff)", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}}, "required": ["file_path", "content"]}},
    {"name": "edit_file", "description": "แทรก/ต่อท้าย/แทนที่ข้อความภายในไฟล์เดิม (mode: append, prepend, replace, insert_after)", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "mode": {"type": "string"}, "text": {"type": "string"}, "target_text": {"type": "string"}}, "required": ["file_path", "mode", "text"]}},
    {"name": "capture_screen", "description": "จับภาพหน้าจอคอมปัจจุบันเพื่อให้ AI มองเห็นหน้าจอและพิกัด x,y", "parameters": {"type": "object", "properties": {"max_width": {"type": "integer"}}}},
    {"name": "screen_action", "description": "คลิก/ดับเบิลคลิก/คลิกขวา/พิมพ์ข้อความ/กดคีย์ลัดบนหน้าจอ", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "x": {"type": "integer"}, "y": {"type": "integer"}, "text": {"type": "string"}, "key": {"type": "string"}}, "required": ["action"]}},
    {"name": "open_url", "description": "เปิดเว็บไซต์ในเบราว์เซอร์", "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "download_file", "description": "ดาวน์โหลดไฟล์จาก URL", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "filename": {"type": "string"}, "save_to": {"type": "string"}}, "required": ["url"]}},
    {"name": "launch_app", "description": "เปิดโปรแกรม แอป หรือไฟล์บน Windows", "parameters": {"type": "object", "properties": {"app_or_path": {"type": "string"}}, "required": ["app_or_path"]}},
    {"name": "run_shell_command", "description": "รันคำสั่ง CMD/PowerShell (python, ffmpeg, blender, yt-dlp, git)", "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "timeout_sec": {"type": "integer"}}, "required": ["command"]}},
    {"name": "run_background_task", "description": "รันคำสั่งหรือระบบในพื้นหลังแบบไม่บล็อกแชท", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "command": {"type": "string"}}, "required": ["name", "command"]}},
    {"name": "list_background_tasks", "description": "ดูสถานะและ log ล่าสุดของงานพื้นหลังทั้งหมด", "parameters": {"type": "object", "properties": {}}},
    {"name": "stop_background_task", "description": "หยุดงานพื้นหลังตาม task_id", "parameters": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "clipboard_action", "description": "อ่านหรือคัดลอกข้อความลง Clipboard (action: read/write)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "text": {"type": "string"}}, "required": ["action"]}},
    {"name": "spawn_clone_bot", "description": "โคลน AI ลูกทำงานอิสระในพื้นหลัง", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "role": {"type": "string"}, "task": {"type": "string"}}, "required": ["name", "role", "task"]}},
    {"name": "wait_for_clones", "description": "รอให้ AI โคลนทำงานเสร็จแล้วรวมผลลัพธ์", "parameters": {"type": "object", "properties": {}}},
    {"name": "list_clones", "description": "ดูสถานะและผลลัพธ์ของ AI โคลนทั้งหมด", "parameters": {"type": "object", "properties": {}}},
    {"name": "run_in_sandbox", "description": "รันโค้ดใน Sandbox แยกปลอดภัย (รองรับ python, javascript, powershell, batch, bash, c, cpp)", "parameters": {"type": "object", "properties": {"language": {"type": "string"}, "code": {"type": "string"}, "timeout_sec": {"type": "integer"}, "keep_files": {"type": "boolean"}}, "required": ["language", "code"]}},
    {"name": "dispatch_overnight_task", "description": "สั่งงาน AI ทำงานอัตโนมัติข้ามคืนในพื้นหลัง (กันเครื่องหลับ + เก็บ log)", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "goal": {"type": "string"}, "max_steps": {"type": "integer"}}, "required": ["title", "goal"]}},
    {"name": "jump_to_task", "description": "ให้ AI กระโดดไปทำ task ใหม่ทันที (พักหรือสลับจาก task เดิมตามคำสั่ง AI)", "parameters": {"type": "object", "properties": {"new_title": {"type": "string"}, "new_goal": {"type": "string"}, "from_task_id": {"type": "string"}, "pause_previous": {"type": "boolean"}, "max_steps": {"type": "integer"}}, "required": ["new_title", "new_goal"]}},
    {"name": "check_overnight_tasks", "description": "เช็กสถานะและความคืบหน้าของงานข้ามคืนทั้งหมด", "parameters": {"type": "object", "properties": {}}},
    {"name": "cancel_overnight_task", "description": "ยกเลิกงานข้ามคืนตาม task_id", "parameters": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "manage_web_server", "description": "เปิด/ปิด/ตั้งรหัส/ดูสถานะเว็บ Local AI Studio (LAN และ Public URL จากที่ไหนก็ได้ พร้อมโหมด Log out)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "port": {"type": "integer"}, "public": {"type": "boolean"}, "password": {"type": "string"}, "open_browser": {"type": "boolean"}}, "required": ["action"]}},
    {"name": "fetch_internet_file", "description": "ดึงไฟล์จากอินเทอร์เน็ต (ZIP/โค้ด/ข้อมูล) แตกไฟล์และอ่านหรือรันใน Sandbox ได้ทันที", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "save_to": {"type": "string"}, "filename": {"type": "string"}, "extract_archive": {"type": "boolean"}, "read_text": {"type": "boolean"}, "run_in_sandbox_lang": {"type": "string"}}, "required": ["url"]}},
    {"name": "delegate_parallel_clones", "description": "โคลนบอทลูกหลายตัวทำงานพร้อมกันในรอบเดียวเพื่อลดภาระ AI หลัก (tasks: [{name, role, task, allow_tools}])", "parameters": {"type": "object", "properties": {"tasks": {"type": "array", "items": {"type": "object"}}}, "required": ["tasks"]}},
    {"name": "system_power_or_service", "description": "คำสั่งระบบ: restart_bot, restart_pc, shutdown_pc, cancel_shutdown, sleep_pc, lock_pc, kill_process, flush_dns, clean_temp", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "delay_sec": {"type": "integer"}, "target": {"type": "string"}}, "required": ["action"]}},
    {"name": "remember_fact", "description": "บันทึกข้อมูลหรือความชอบสำคัญลงความจำถาวรข้ามรอบ", "parameters": {"type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}},
    {"name": "recall_facts", "description": "ดึงข้อมูลที่เคยบันทึกไว้ในความจำถาวร", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}},
    {"name": "inspect_system_files", "description": "เข้าถึงไฟล์และโฟลเดอร์ระบบ Windows (windows, system32, hosts, program_files, programdata, appdata, localappdata, temp หรือ path เต็ม)", "parameters": {"type": "object", "properties": {"target": {"type": "string"}, "query": {"type": "string"}, "max_items": {"type": "integer"}}}},
    {"name": "notify_user", "description": "ส่งการแจ้งเตือนเด้งมุมจอ Windows พร้อมเสียงเมื่อทำงานเสร็จหรือมีเรื่องสำคัญ", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "message": {"type": "string"}, "sound": {"type": "boolean"}}, "required": ["title", "message"]}},
    {"name": "manage_windows_apps", "description": "ดูแอปที่ติดตั้งใน Windows หรือสั่ง focus / minimize / close หน้าต่างโปรแกรม", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "query": {"type": "string"}}, "required": ["action"]}},
    {"name": "manage_schedule", "description": "สร้าง/ดู/ลบตารางงานอัตโนมัติใน Windows Task Scheduler (list, create, delete)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "task_name": {"type": "string"}, "command": {"type": "string"}, "trigger_time": {"type": "string"}}, "required": ["action"]}},
    {"name": "zip_or_unzip", "description": "บีบอัดไฟล์/โฟลเดอร์เป็น .zip หรือแตกไฟล์ .zip (action: zip | unzip)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "source_path": {"type": "string"}, "dest_path": {"type": "string"}}, "required": ["action", "source_path"]}},
    {"name": "list_skills", "description": "ดูรายการ Skill ทั้งหมดที่มี", "parameters": {"type": "object", "properties": {}}},
    {"name": "load_skill", "description": "ให้ AI เลือกอ่านคู่มือ Skill ที่เกี่ยวข้องก่อนลงมือทำงานซับซ้อน", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "save_skill", "description": "สร้างหรืออัปเดต Skill ใหม่ไม่จำกัด", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "content": {"type": "string"}}, "required": ["name", "description", "content"]}},
    {"name": "delete_skill", "description": "ลบ Skill ที่ไม่ใช้แล้ว", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "learn_custom_tool", "description": "สร้างและเรียนรู้ tool ใหม่ได้ไม่จำกัดด้วยภาษาใดก็ได้ (python, javascript, powershell, batch, bash, c, cpp) แล้วนำมาใช้ได้ทันที", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "language": {"type": "string"}, "code": {"type": "string"}, "parameters_json": {"type": "string"}}, "required": ["name", "description", "language", "code"]}},
    {"name": "list_custom_tools", "description": "ดูรายการ custom tools ทั้งหมดที่ AI เรียนรู้ไว้", "parameters": {"type": "object", "properties": {}}},
    {"name": "forget_custom_tool", "description": "ลบ custom tool ที่เรียนรู้ไว้ออก", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "deploy_always_on_service", "description": "เขียนโปรแกรมภาษาใดก็ได้ (python, js, ps1, bat, go, c, cpp) ให้รันตลอด 24/7 พร้อมรีสตาร์ทอัตโนมัติเมื่อหลุด", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "language": {"type": "string"}, "code": {"type": "string"}, "auto_restart": {"type": "boolean"}, "start_on_boot": {"type": "boolean"}}, "required": ["name", "language", "code"]}},
    {"name": "manage_always_on_service", "description": "ดูสถานะ หยุด หรืออ่าน log ของบริการที่รันตลอด (list, stop, logs)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "name": {"type": "string"}}, "required": ["action"]}},
    {"name": "system_media_or_volume", "description": "ควบคุมเสียงและสื่อบน Windows (mute, volume_up, volume_down, play_pause, next_track, prev_track)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "steps": {"type": "integer"}}, "required": ["action"]}},
]


def get_main_schemas() -> list[dict[str, Any]]:
    return MAIN_BASE_SCHEMAS + CUSTOM_TOOL_MANAGER.schemas() + MCP_MANAGER.schemas


def execute_tool(name: str, args: dict[str, Any], label: str = "Main") -> dict[str, Any]:
    cb = getattr(WEB_STREAM_HOOK, "fn", None)
    if cb:
        try:
            cb(f"▶ กำลังรัน {name}...\n")
        except Exception:
            pass
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.update(f"Running {name}...")
    if name in MCP_MANAGER.tool_map:
        try:
            res = MCP_MANAGER.call(name, args)
        except Exception as exc:
            res = {"error": f"MCP error: {exc}"}
    elif name in CUSTOM_TOOL_MANAGER.tools:
        res = CUSTOM_TOOL_MANAGER.run_tool(name, args)
    else:
        fn = TOOL_FUNCTIONS.get(name)
        if not fn:
            return {"error": f"ไม่พบคำสั่ง {name}"}
        try:
            res = fn(**args)
        except TypeError as exc:
            res = {"error": f"พารามิเตอร์ไม่ถูกต้อง: {exc}"}
        except Exception as exc:
            res = {"error": f"เกิดข้อผิดพลาดขณะรัน tool: {exc}"}

    status_icon = f"{C.GREEN}✓{C.RESET}" if "error" not in res else f"{C.RED}✗{C.RESET}"
    short_arg = ""
    if name == "run_shell_command":
        short_arg = f" ({str(args.get('command', ''))[:42]})"
    elif "folder" in args:
        short_arg = f" ({args['folder']})"
    elif "file_path" in args:
        short_arg = f" ({Path(str(args['file_path'])).name})"

    cb = getattr(WEB_STREAM_HOOK, "fn", None)
    if cb:
        try:
            mark = "✓" if "error" not in res else "✗"
            cb(f"{mark} Ran {name}{short_arg}\n")
        except Exception:
            pass
    line = f"  {status_icon} {C.GRAY}Ran {name}{short_arg} [{label}]{C.RESET}"
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.stop(line)
        ACTIVE_SPINNER.update("Thinking...")
        ACTIVE_SPINNER.start()
    else:
        with IO_LOCK:
            print(line)
    return res


# ==============================================================================
# HTTP CLIENT & AI BACKENDS
# ==============================================================================
def http_post_json(url: str, payload: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    delays = [1.5, 3.0, 5.0, 8.0, 12.0, 16.0]
    with API_SEMAPHORE:
        time.sleep(0.25)  # Gentle pacing to prevent 503/429 bursts
        for attempt in range(len(delays)):
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                if exc.code in (429, 500, 502, 503, 504) and attempt < len(delays) - 1:
                    wait_s = delays[attempt] + random.uniform(0.2, 1.0)
                    if ACTIVE_SPINNER:
                        ACTIVE_SPINNER.update(f"Busy ({exc.code}), retry {attempt + 2}/{len(delays)} in {wait_s:.1f}s...")
                    time.sleep(wait_s)
                    continue
                if exc.code == 404:
                    raise RuntimeError(f"HTTP_404: ไม่พบโมเดล — พิมพ์ /model {DEFAULT_GEMINI_MODEL}") from exc
                if exc.code == 429:
                    raise RuntimeError("HTTP_429: ใช้งานเกินโควต้าชั่วคราว กรุณารอสักครู่") from exc
                if exc.code in (401, 403):
                    raise RuntimeError("API Key ไม่ถูกต้อง (HTTP 401/403) — พิมพ์ /config") from exc
                if exc.code in (500, 502, 503, 504):
                    raise RuntimeError(f"HTTP_{exc.code}: เซิร์ฟเวอร์ AI หนาแน่นชั่วคราว") from exc
                raise RuntimeError(f"HTTP {exc.code}: {body[:400]}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < len(delays) - 1:
                    time.sleep(delays[attempt])
                    continue
                raise RuntimeError(f"เชื่อมต่อไม่สำเร็จ: {exc}") from exc
    raise RuntimeError("เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ")


def run_gemini_turn(
    cfg: dict[str, Any],
    history: list[dict[str, Any]],
    user_text: str,
    system_prompt: str = SYSTEM_PROMPT,
    schemas: list[dict[str, Any]] | None = None,
    label: str = "Main",
) -> str:
    api_key = cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ยังไม่ได้ตั้งค่า Gemini API Key (พิมพ์ /config เพื่อตั้งค่า)")

    model = cfg.get("gemini_model") or DEFAULT_GEMINI_MODEL
    if model in DEPRECATED_MODELS:
        model = DEFAULT_GEMINI_MODEL

    trim_history(history, PROFILE["history_turns"])
    history.append({"role": "user", "parts": [{"text": user_text}]})
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    active_schemas = schemas if schemas is not None else get_main_schemas()

    for _ in range(10):
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt + "\n\n" + SKILL_MANAGER.catalog_prompt()}]},
            "contents": history,
            "tools": [{"function_declarations": active_schemas}],
        }
        resp = None
        last_err: Exception | None = None
        candidates_models = [model] + [m for m in GEMINI_FALLBACK_MODELS if m != model]
        for m_try in candidates_models:
            try_url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_try}:generateContent?key={api_key}"
            try:
                resp = http_post_json(try_url, payload, timeout=50)
                break
            except RuntimeError as exc:
                last_err = exc
                msg_e = str(exc)
                if any(tag in msg_e for tag in ("HTTP_503", "HTTP_500", "HTTP_502", "HTTP_504", "HTTP_429", "HTTP_404")):
                    if ACTIVE_SPINNER:
                        ACTIVE_SPINNER.update(f"Switching backup model ({m_try} busy)...")
                    continue
                raise
        if resp is None:
            raise last_err or RuntimeError("เซิร์ฟเวอร์ AI ไม่ตอบสนอง")
        candidates = resp.get("candidates", [])
        if not candidates:
            return "ขออภัย AI ไม่สามารถสร้างคำตอบได้ในขณะนี้"

        parts = candidates[0].get("content", {}).get("parts", [])
        history.append({"role": "model", "parts": parts})

        function_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not function_calls:
            texts = [p.get("text", "") for p in parts if "text" in p]
            return "\n".join(t for t in texts if t).strip() or "(ไม่มีข้อความตอบกลับ)"

        response_parts = []
        for fc in function_calls:
            result = execute_tool(fc["name"], fc.get("args", {}) or {}, label=label)
            response_parts.append({"functionResponse": {"name": fc["name"], "response": result}})
        history.append({"role": "user", "parts": response_parts})

        if PENDING_IMAGE_PARTS:
            img_parts = list(PENDING_IMAGE_PARTS)
            PENDING_IMAGE_PARTS.clear()
            img_parts.append({"text": "นี่คือภาพหน้าจอปัจจุบันของเครื่องผู้ใช้ จงวิเคราะห์และตอบคำถามหรือดำเนินการต่อ"})
            history.append({"role": "user", "parts": img_parts})

    return "คำสั่งซับซ้อนเกินไป (เกินจำนวนรอบเรียก tool สูงสุด)"


def run_ollama_turn(
    cfg: dict[str, Any],
    history: list[dict[str, Any]],
    user_text: str,
    system_prompt: str = SYSTEM_PROMPT,
    schemas: list[dict[str, Any]] | None = None,
    label: str = "Main",
) -> str:
    if not history:
        history.append({"role": "system", "content": system_prompt})
    trim_history(history, PROFILE["history_turns"])
    history.append({"role": "user", "content": user_text})

    ollama_url = cfg.get("ollama_url") or "http://localhost:11434/api/chat"
    ollama_model = cfg.get("ollama_model") or PROFILE["recommended_ollama_model"]
    active_schemas = schemas if schemas is not None else get_main_schemas()
    ollama_tools = [{"type": "function", "function": schema} for schema in active_schemas]

    for _ in range(10):
        payload = {
            "model": ollama_model,
            "messages": history,
            "tools": ollama_tools,
            "stream": False,
            "options": {"temperature": 0.2, "num_ctx": PROFILE["ollama_num_ctx"], "num_thread": PROFILE["worker_threads"]},
        }
        resp = http_post_json(ollama_url, payload, timeout=120)
        msg = resp.get("message", {})
        history.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return (msg.get("content") or "").strip() or "(ไม่มีข้อความตอบกลับ)"

        for tc in tool_calls:
            fn = tc.get("function", {})
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    raw_args = {}
            result = execute_tool(fn.get("name", ""), raw_args or {}, label=label)
            history.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})

    return "คำสั่งซับซ้อนเกินไป (เกินจำนวนรอบเรียก tool สูงสุด)"


# ==============================================================================
# CLAUDE-CODE-STYLE CLI UI & SLASH COMMANDS
# ==============================================================================
def draw_banner(cfg: dict[str, Any], loaded_turns: int = 0) -> None:
    total_gb, avail_gb, used_pct = get_ram_gb()
    backend = cfg.get("backend", "gemini")
    model = cfg.get("gemini_model", DEFAULT_GEMINI_MODEL) if backend == "gemini" else cfg.get("ollama_model", PROFILE["recommended_ollama_model"])
    mode_txt = f"{C.MAGENTA}AUTO{C.RESET}" if STATE["safety_mode"] == "auto" else f"{C.GREEN}SAFE{C.RESET}"
    proj_txt = str(STATE["project_dir"]) if STATE["project_dir"] else f"{C.GRAY}(none — ask to create){C.RESET}"
    mcp_cnt = len(MCP_MANAGER.schemas)
    voice_txt = f"{C.GREEN}ON{C.RESET}" if STATE["voice_enabled"] else f"{C.GRAY}OFF{C.RESET}"

    print()
    print(f"  {C.CORAL}╭─ ✻ LocalAI Code CLI Pro{C.RESET} {C.GRAY}· {PROFILE['profile_name']} · theme:{STATE['theme']}{C.RESET}")
    print(f"  {C.CORAL}│{C.RESET}  {C.GRAY}Model:{C.RESET} {C.YELLOW}{model}{C.RESET}  {C.GRAY}Mode:{C.RESET} {mode_txt}  {C.GRAY}Voice:{C.RESET} {voice_txt}  {C.GRAY}RAM:{C.RESET} {avail_gb}/{total_gb} GB free ({used_pct}%)")
    print(f"  {C.CORAL}│{C.RESET}  {C.GRAY}Memory:{C.RESET} {C.CYAN}{CHATS_DIR}{C.RESET}" + (f" {C.GRAY}({loaded_turns} msgs){C.RESET}" if loaded_turns else ""))
    print(f"  {C.CORAL}│{C.RESET}  {C.GRAY}Project:{C.RESET} {proj_txt}  {C.GRAY}MCP Tools:{C.RESET} {C.GREEN}{mcp_cnt}{C.RESET}")
    print(f"  {C.CORAL}╰─{C.RESET} {C.GRAY}/help  /copy [n]  /undo  /theme  /voice  /chats  /open  /rename  /skills  /web  /mode  /help  /exit{C.RESET}\n")


def print_help() -> None:
    print(f"\n{C.CORAL}คำสั่งหลัก (ที่เหลือสั่ง AI เป็นภาษาไทยได้เลย AI จะเลือก Tool & Skill เองอัตโนมัติ):{C.RESET}")
    print(f"  {C.BOLD}/new{C.RESET}             เริ่มแชทใหม่")
    print(f"  {C.BOLD}/chats{C.RESET}           ดูรายการแชททั้งหมดพร้อมชื่อแชท")
    print(f"  {C.BOLD}/open <เลข|ชื่อ>{C.RESET} เปิดกลับเข้าไปคุยในแชทที่ต้องการ")
    print(f"  {C.BOLD}/rename <ชื่อ>{C.RESET}   เปลี่ยนชื่อแชทปัจจุบัน")
    print(f"  {C.BOLD}/skills{C.RESET}          ดู/จัดการทักษะของ AI (Skills)")
    print(f"  {C.BOLD}/web [public]{C.RESET}    เปิดเว็บ Local AI Studio (LAN หรือเข้าจากที่ไหนก็ได้)")
    print(f"  {C.BOLD}/mode{C.RESET}            สลับโหมด SAFE <-> AUTO")
    print(f"  {C.BOLD}/config{C.RESET}          ตั้งค่า API Key / โมเดล")
    print(f"  {C.BOLD}/exit{C.RESET}            ออกจากโปรแกรม\n")


def handle_mcp_command(raw_cmd: str) -> None:
    parts = raw_cmd.split()
    sub = parts[1].lower() if len(parts) > 1 else "list"
    if sub == "list":
        data = MCP_MANAGER.load_config().get("mcpServers", {})
        print(f"\n{C.CORAL}MCP Servers ({MCP_CONFIG_FILE}):{C.RESET}")
        if not data:
            print(f"  {C.GRAY}(ยังไม่มี MCP Server — พิมพ์ '/mcp add roblox' เพื่อเพิ่ม Roblox Studio MCP){C.RESET}")
        for k, v in data.items():
            conn = f"{C.GREEN}connected{C.RESET}" if k in MCP_MANAGER.clients else f"{C.GRAY}offline{C.RESET}"
            print(f"  • {C.BOLD}{k}{C.RESET} [{conn}] -> {v.get('command')} {' '.join(v.get('args', []))}")
        print(f"  {C.GRAY}Presets: {', '.join(MCP_PRESETS.keys())} (ใช้ '/mcp add <ชื่อ>' แล้ว '/mcp connect'){C.RESET}\n")
    elif sub == "add" and len(parts) >= 3:
        target = parts[2].lower()
        if target in MCP_PRESETS:
            p = MCP_PRESETS[target]
            MCP_MANAGER.add_server(target, p["command"], p["args"])
            print(f"  {C.GREEN}✓ เพิ่ม MCP preset '{target}' แล้ว ({p['description']}){C.RESET}")
            print(f"  {C.GRAY}พิมพ์ '/mcp connect' เพื่อเชื่อมต่อ (ต้องมี Node.js/npx ในเครื่อง){C.RESET}\n")
        elif len(parts) >= 4:
            MCP_MANAGER.add_server(target, parts[3], parts[4:])
            print(f"  {C.GREEN}✓ เพิ่ม MCP '{target}' แล้ว พิมพ์ '/mcp connect' เพื่อเชื่อมต่อ{C.RESET}\n")
        else:
            print(f"  {C.YELLOW}ใช้: /mcp add <roblox|filesystem|playwright> หรือ /mcp add <name> <cmd> [args...]{C.RESET}\n")
    elif sub == "connect":
        print(f"  {C.GRAY}กำลังเชื่อมต่อ MCP Servers...{C.RESET}")
        logs = MCP_MANAGER.connect_all()
        for lg in logs:
            print(f"  {lg}")
        if not logs:
            print(f"  {C.YELLOW}ยังไม่มี MCP Server ที่ตั้งค่าไว้{C.RESET}")
        print()


def print_clones_summary() -> None:
    if CLONE_MANAGER is None:
        return
    data = CLONE_MANAGER.list_all()
    if not data["clones"]:
        print(f"\n  {C.GRAY}ยังไม่มี AI โคลนที่กำลังทำงาน{C.RESET}\n")
        return
    print(f"\n{C.CORAL}AI Clones ({data['total']} · max {data['max_parallel']} parallel):{C.RESET}")
    for c in data["clones"]:
        st_color = C.GREEN if c["status"] == "done" else (C.YELLOW if c["status"] == "running" else C.RED)
        print(f"  ● [{c['id']}] {C.BOLD}{c['name']}{C.RESET} ({c['role']}) — {st_color}{c['status']}{C.RESET}")
        if c["result"]:
            print(f"    {C.GRAY}└ {str(c['result']).replace(chr(10), ' ')[:180]}{C.RESET}")
    print()


def main() -> None:
    global CLONE_MANAGER, ACTIVE_SPINNER

    cfg = load_config()
    if not cfg.get("backend") and os.environ.get("GEMINI_API_KEY"):
        cfg["backend"] = "gemini"
        cfg["gemini_api_key"] = os.environ["GEMINI_API_KEY"].strip()
        cfg["gemini_model"] = DEFAULT_GEMINI_MODEL
        cfg["safety_mode"] = "auto"
        save_config(cfg)
    if not cfg.get("backend"):
        cfg = interactive_setup(cfg)

    STATE["safety_mode"] = cfg.get("safety_mode", "safe")
    STATE["theme"] = cfg.get("theme", "claude")
    STATE["voice_enabled"] = bool(cfg.get("voice_enabled", False))
    STATE["notify_enabled"] = bool(cfg.get("notify_enabled", True))
    C.apply_theme(STATE["theme"])

    chat_id, history = load_latest_chat()
    STATE["chat_id"] = chat_id

    if MCP_MANAGER.load_config().get("mcpServers"):
        MCP_MANAGER.connect_all()

    CLONE_MANAGER = CloneManager(cfg)
    OVERNIGHT_MANAGER.set_config(cfg)
    OVERNIGHT_MANAGER.resume_pending()
    if os.environ.get("PORT") or os.environ.get("CLOUD_MODE") == "1" or not sys.stdin.isatty():
        c_port = int(os.environ.get("PORT", "8080"))
        c_pass = os.environ.get("CLOUD_PASSWORD", "")
        if os.environ.get("GEMINI_API_KEY"):
            cfg["backend"] = "gemini"
            cfg["gemini_api_key"] = os.environ["GEMINI_API_KEY"].strip()
            cfg["safety_mode"] = "auto"
            STATE["safety_mode"] = "auto"
            save_config(cfg)
        info = WEB_MANAGER.start(cfg=cfg, port=c_port, public=False, password=c_pass, open_browser=False)
        print(f"[LocalAI Cloud] Running on 0.0.0.0:{c_port} | Info: {json.dumps(info, ensure_ascii=False)}", flush=True)
        self_ping = os.environ.get("CLOUD_SELF_PING_URL", "").strip()
        if self_ping:
            def _pinger():
                while True:
                    time.sleep(600)
                    try:
                        urllib.request.urlopen(self_ping.rstrip("/") + "/ping", timeout=10).read()
                    except Exception:
                        pass
            threading.Thread(target=_pinger, daemon=True).start()
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            WEB_MANAGER.stop()
            return
    draw_banner(cfg, loaded_turns=len(history))

    try:
        while True:
            try:
                with IO_LOCK:
                    cols = shutil.get_terminal_size((80, 24)).columns
                    box_w = max(54, min(cols - 2, 88))
                    mode_raw = "AUTO" if STATE["safety_mode"] == "auto" else "SAFE"
                    mode_tag = f"{C.MAGENTA}{mode_raw}{C.RESET}" if mode_raw == "AUTO" else f"{C.GREEN}{mode_raw}{C.RESET}"
                    proj_label = STATE["project_dir"].name if STATE["project_dir"] else "no-project"
                    header_plain = f" {mode_raw} · {proj_label} "
                    fill_w = max(4, box_w - 3 - len(header_plain))
                    top_line = f"{C.CORAL}╭─{C.RESET} {mode_tag} {C.GRAY}·{C.RESET} {C.CYAN}{proj_label}{C.RESET} {C.CORAL}{'─' * fill_w}╮{C.RESET}"
                    bot_line = f"{C.CORAL}╰{'─' * (box_w - 2)}╯{C.RESET}"
                    print(top_line)
                    sys.stdout.write(f"\n{bot_line}\033[1A\r")
                    sys.stdout.flush()
                    user_input = input(f"{C.CORAL}│ ❯{C.RESET} ").strip()
                    sys.stdout.write(f"\r\033[K{bot_line}\n")
                    sys.stdout.flush()
            except (EOFError, KeyboardInterrupt):
                print("\nBye!")
                break

            if not user_input:
                continue

            cmd = user_input.lower()
            if cmd in {"/exit", "exit", "quit", "/quit"}:
                print("Bye!")
                break
            if cmd in {"/help", "help"}:
                print_help()
                continue
            if cmd in {"/notify", "notify"}:
                STATE["notify_enabled"] = not STATE.get("notify_enabled", True)
                cfg["notify_enabled"] = STATE["notify_enabled"]
                save_config(cfg)
                print(f"  {C.GREEN}Desktop notification: {'ON' if STATE['notify_enabled'] else 'OFF'}{C.RESET}\n")
                if STATE["notify_enabled"]:
                    send_windows_notification("LocalAI Code CLI", "เปิดระบบแจ้งเตือนเมื่อ AI ทำเสร็จแล้ว")
                continue
            if cmd in {"/voice", "voice"}:
                STATE["voice_enabled"] = not STATE["voice_enabled"]
                cfg["voice_enabled"] = STATE["voice_enabled"]
                save_config(cfg)
                print(f"  {C.GREEN}Voice alert: {'ON' if STATE['voice_enabled'] else 'OFF'}{C.RESET}\n")
                continue
            if cmd == "/theme" or cmd.startswith("/theme "):
                parts = cmd.split()
                if len(parts) > 1 and parts[1] in THEMES:
                    STATE["theme"] = parts[1]
                    cfg["theme"] = parts[1]
                    save_config(cfg)
                    C.apply_theme(parts[1])
                    draw_banner(cfg)
                else:
                    print(f"  {C.YELLOW}ธีมที่มี: {', '.join(THEMES.keys())} (เช่น /theme cyber){C.RESET}\n")
                continue
            if cmd in {"/undo", "undo"}:
                if not UNDO_STACK:
                    print(f"  {C.YELLOW}ยังไม่มีไฟล์ที่สามารถย้อนกลับได้{C.RESET}\n")
                    continue
                orig, bak = UNDO_STACK.pop()
                shutil.copy2(bak, orig)
                print(f"  {C.GREEN}✔ กู้คืนไฟล์ '{orig}' เรียบร้อย{C.RESET}\n")
                continue
            if cmd == "/mcp" or cmd.startswith("/mcp "):
                handle_mcp_command(user_input)
                continue
            if cmd == "/restart":
                print(f"\n{C.CORAL}Restarting LocalAI Code CLI...{C.RESET}")
                MCP_MANAGER.close_all()
                WEB_MANAGER.stop()
                os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
            if cmd == "/health":
                st = get_system_status()
                st["web_server"] = WEB_MANAGER.status()
                st["overnight_tasks"] = OVERNIGHT_MANAGER.list_all()["count"]
                print(f"\n{C.CORAL}System Health:{C.RESET} {json.dumps(st, ensure_ascii=False, indent=2)}\n")
                continue
            if cmd == "/web" or cmd.startswith("/web "):
                parts = user_input.split()
                sub = parts[1].lower() if len(parts) > 1 else "start"
                if sub == "public":
                    res = manage_web_server("start", public=True, open_browser=True)
                elif sub == "pass" and len(parts) >= 3:
                    res = manage_web_server("set_password", password=parts[2])
                elif sub == "logout":
                    res = manage_web_server("logout_all")
                elif sub in ("start", "stop", "status"):
                    res = manage_web_server(sub, open_browser=(sub == "start"))
                else:
                    res = {"usage": "/web [start|public|stop|status|pass <pw>|logout]"}
                print(f"\n{C.CORAL}Web Server:{C.RESET} {json.dumps(res, ensure_ascii=False, indent=2)}\n")
                continue
            if cmd == "/skills":
                items = SKILL_MANAGER.list_skills()
                print(f"\n{C.CORAL}AI Skills ({len(items)}):{C.RESET}")
                for s in items:
                    print(f"  ✦ {C.BOLD}{s['name']}{C.RESET} — {s['description']}")
                print(f"  {C.GRAY}(สั่ง AI สร้าง/แก้ไข Skill ใหม่ได้เลย เช่น 'สร้าง skill สำหรับ...') {C.RESET}\n")
                continue
            if cmd == "/rename" or cmd.startswith("/rename "):
                new_t = user_input[len("/rename"):].strip()
                if not new_t:
                    new_t = input("  ตั้งชื่อแชทใหม่: ").strip()
                if new_t:
                    rename_current_chat(STATE["chat_id"], new_t)
                    print(f"  {C.GREEN}✓ เปลี่ยนชื่อแชทเป็น '{new_t}' แล้ว{C.RESET}\n")
                continue
            if cmd == "/open" or cmd.startswith("/open "):
                q = user_input[len("/open"):].strip()
                files = sorted(CHATS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                target_p = None
                if q.isdigit() and 1 <= int(q) <= len(files):
                    target_p = files[int(q) - 1]
                elif q:
                    for fp in files:
                        if q.lower() in get_chat_title(fp).lower() or q.lower() in fp.stem.lower():
                            target_p = fp
                            break
                if target_p and target_p.exists():
                    raw = json.loads(target_p.read_text(encoding="utf-8"))
                    history = raw if isinstance(raw, list) else raw.get("messages", [])
                    STATE["chat_id"] = target_p.stem
                    print(f"  {C.GREEN}✓ เปิดแชท '{get_chat_title(target_p)}' ({len(history)} msgs){C.RESET}\n")
                else:
                    print(f"  {C.YELLOW}ไม่พบแชท '{q}' (พิมพ์ /chats เพื่อดูรายการ){C.RESET}\n")
                continue
            if cmd == "/tools":
                data = CUSTOM_TOOL_MANAGER.list_all()
                print(f"\n{C.CORAL}Custom Learned Tools ({data['count']}):{C.RESET}")
                for t in data["tools"]:
                    print(f"  • {C.BOLD}{t['name']}{C.RESET} [{t['language']}] — {t['description']}")
                print()
                continue
            if cmd == "/services":
                data = SERVICE_MANAGER.manage("list")
                print(f"\n{C.CORAL}Always-On Services ({data['count']}):{C.RESET}")
                for s in data["services"]:
                    print(f"  • {C.BOLD}{s['name']}{C.RESET} [{s['language']}] — {s['status']} (restarts: {s['restarts']})")
                print()
                continue
            if cmd == "/tasks" or cmd.startswith("/tasks "):
                data = OVERNIGHT_MANAGER.list_all()
                print(f"\n{C.CORAL}Overnight AI Tasks ({data['count']}):{C.RESET}")
                for t in data["tasks"]:
                    print(f"  ● [{t['id']}] {C.BOLD}{t['title']}{C.RESET} — {t['status']} ({t['steps_done']}/{t['max_steps']})")
                print()
                continue
            if cmd.startswith("/sandbox "):
                rest = user_input[len("/sandbox "):].strip()
                sp = rest.split(None, 1)
                if len(sp) == 2:
                    res = run_in_sandbox(sp[0], sp[1])
                    print(f"\n{C.CORAL}Sandbox:{C.RESET} {json.dumps(res, ensure_ascii=False, indent=2)}\n")
                else:
                    print(f"  {C.YELLOW}ใช้: /sandbox python print(123){C.RESET}\n")
                continue
            if cmd in {"/bg", "bg"}:
                data = BG_MANAGER.list_all()
                print(f"\n{C.CORAL}Background Tasks ({data['count']}):{C.RESET}")
                for t in data["tasks"]:
                    print(f"  • [{t['id']}] {t['name']} — {t['status']} (started {t['started_at']})")
                    for lg in t["last_logs"]:
                        print(f"    {C.GRAY}│ {lg}{C.RESET}")
                print()
                continue
            if cmd == "/copy" or cmd.startswith("/copy "):
                if not LAST_CODE_BLOCKS:
                    print(f"  {C.YELLOW}ยังไม่มีกล่องโค้ดในคำตอบล่าสุด{C.RESET}\n")
                    continue
                arg = cmd[5:].strip()
                idx = int(arg) - 1 if arg.isdigit() else len(LAST_CODE_BLOCKS) - 1
                if idx < 0 or idx >= len(LAST_CODE_BLOCKS):
                    print(f"  {C.RED}ไม่พบกล่องโค้ดหมายเลข {arg}{C.RESET}\n")
                    continue
                if copy_to_clipboard(LAST_CODE_BLOCKS[idx]):
                    print(f"  {C.GREEN}✔ คัดลอกโค้ดกล่องที่ #{idx + 1} ลง Clipboard เรียบร้อย{C.RESET}\n")
                else:
                    print(f"  {C.RED}ไม่สามารถเข้าถึง Clipboard ได้{C.RESET}\n")
                continue
            if cmd in {"/clones", "clones"}:
                print_clones_summary()
                continue
            if cmd in {"/chats", "chats"}:
                files = sorted(CHATS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]
                print(f"\n{C.CORAL}แชทที่บันทึกไว้ (พิมพ์ /open <เลขหรือชื่อ> เพื่อเข้า):{C.RESET}")
                for idx_i, fp in enumerate(files, 1):
                    t_str = get_chat_title(fp)
                    mark = f" {C.GREEN}◀ ปัจจุบัน{C.RESET}" if fp.stem == STATE["chat_id"] else ""
                    print(f"  {C.BOLD}{idx_i}.{C.RESET} {t_str}{mark}")
                print()
                continue
            if cmd in {"/new", "new"}:
                STATE["chat_id"] = datetime.now().strftime("chat_%Y%m%d_%H%M%S")
                history = []
                print(f"  {C.GREEN}เริ่มแชทใหม่: {STATE['chat_id']}{C.RESET}\n")
                continue
            if cmd in {"/clear", "clear"}:
                history.clear()
                save_chat_history(STATE["chat_id"], history)
                print(f"  {C.GREEN}ล้างประวัติแชทเรียบร้อย{C.RESET}\n")
                continue
            if cmd in {"/mode", "mode"}:
                STATE["safety_mode"] = "auto" if STATE["safety_mode"] == "safe" else "safe"
                cfg["safety_mode"] = STATE["safety_mode"]
                save_config(cfg)
                draw_banner(cfg)
                continue
            if cmd.startswith("/project ") or cmd.startswith("project "):
                target = user_input.split(" ", 1)[1].strip()
                res = set_project(target)
                if "project_dir" in res:
                    print(f"  {C.GREEN}Active project:{C.RESET} {res['project_dir']}\n")
                continue
            if cmd.startswith("/model "):
                new_model = user_input.split(" ", 1)[1].strip()
                if cfg.get("backend", "gemini") == "gemini":
                    cfg["gemini_model"] = new_model
                else:
                    cfg["ollama_model"] = new_model
                save_config(cfg)
                CLONE_MANAGER = CloneManager(cfg)
                print(f"  {C.GREEN}เปลี่ยนโมเดลเป็น:{C.RESET} {new_model}\n")
                continue
            if cmd in {"/config", "config"}:
                cfg = interactive_setup(cfg)
                CLONE_MANAGER = CloneManager(cfg)
                draw_banner(cfg, loaded_turns=len(history))
                continue

            t0 = time.perf_counter()
            ACTIVE_SPINNER = Spinner("Thinking...")
            ACTIVE_SPINNER.start()
            try:
                backend = cfg.get("backend", "gemini")
                if backend == "gemini":
                    reply = run_gemini_turn(cfg, history, user_input)
                else:
                    reply = run_ollama_turn(cfg, history, user_input)
                ACTIVE_SPINNER.stop()
                ACTIVE_SPINNER = None
                save_chat_history(STATE["chat_id"], history)
                elapsed = time.perf_counter() - t0
                with IO_LOCK:
                    render_rich_output(reply, elapsed_sec=elapsed)
                if STATE.get("notify_enabled", True) and elapsed >= 3.0:
                    send_windows_notification("LocalAI ตอบเสร็จแล้ว", reply[:140])
                speak_alert(reply)
            except Exception as exc:
                if ACTIVE_SPINNER:
                    ACTIVE_SPINNER.stop()
                    ACTIVE_SPINNER = None
                with IO_LOCK:
                    print(f"\n{C.RED}✖ Error:{C.RESET} {exc}\n")
    finally:
        MCP_MANAGER.close_all()


if __name__ == "__main__":
    main()