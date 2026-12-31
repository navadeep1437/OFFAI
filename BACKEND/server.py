"""OFFAI Backend Server: Google Drive persistence, 1-day auto-purge, key-point memory, and llama.cpp."""

from __future__ import annotations

import argparse
import atexit
import base64
import json
import logging
import mimetypes
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hardware import HardwareProfile, detect_hardware
from storage import ChatStorage

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = ROOT_DIR / "FRONTEND"
CONFIG_PATH = BACKEND_DIR / "config.json"
RUNTIME_DIR = BACKEND_DIR / "runtime"
LLAMA_SERVER_EXE = RUNTIME_DIR / "llama-server.exe"
OCR_SCRIPT = BACKEND_DIR / "ocr_screen.ps1"

# Strict Google Drive storage (H:\My Drive\OFFAI)
GDRIVE_ROOT = Path(r"H:\My Drive\OFFAI")
if Path(r"H:\My Drive").exists():
    STORAGE_ROOT = GDRIVE_ROOT
else:
    # Fallback only if H:\My Drive is unmounted; keeps temp data out of repo
    STORAGE_ROOT = Path(tempfile.gettempdir()) / "OFFAI_fallback"

DATA_DIR = STORAGE_ROOT / "data"
LOG_DIR = STORAGE_ROOT / "logs"
EXPORTS_DIR = STORAGE_ROOT / "exports"
GDRIVE_MODELS_DIR = GDRIVE_ROOT / "models" if Path(r"H:\My Drive").exists() else None

LOG_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "offai.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("offai")


def _find_free_port(preferred: int, host: str = "127.0.0.1") -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 40)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def _open_desktop_app(url: str) -> None:
    """Open OFFAI as a standalone desktop app window (Edge/Chrome --app mode) if available."""
    candidates = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for exe in candidates:
        if exe and Path(exe).exists():
            try:
                subprocess.Popen([str(exe), f"--app={url}", "--new-window"])
                return
            except Exception:
                continue
    webbrowser.open(url)


class OFFAIState:
    def __init__(self) -> None:
        self.config: dict = self._load_config()
        self.storage = ChatStorage(DATA_DIR / "offai_history.db")
        retention = int(self.config.get("retention_hours", 24))
        purged = self.storage.purge_old_conversations(retention)
        if purged:
            logger.info("Auto-purged %d conversation(s) older than %dh.", purged, retention)
        self.hardware: HardwareProfile = detect_hardware(LLAMA_SERVER_EXE)
        self._apply_auto_tune()
        self.llama_port: int = _find_free_port(int(self.config.get("llama_port", 8422)))
        self.web_port: int = _find_free_port(int(self.config.get("port", 8421)))
        if self.web_port == self.llama_port:
            self.web_port = _find_free_port(self.llama_port + 1)
        self.llama_proc: subprocess.Popen | None = None
        self.llama_ready: bool = False
        self.llama_error: str | None = None
        self._llama_lock = threading.Lock()
        self._llama_log_handle = None
        self._schedule_purge_loop()

    def _schedule_purge_loop(self) -> None:
        def _tick() -> None:
            try:
                retention = int(self.config.get("retention_hours", 24))
                purged = self.storage.purge_old_conversations(retention)
                if purged:
                    logger.info("Periodic purge removed %d old conversation(s).", purged)
            except Exception as exc:
                logger.warning("Periodic purge error: %s", exc)
            finally:
                t = threading.Timer(3600.0, _tick)
                t.daemon = True
                t.start()

        t = threading.Timer(3600.0, _tick)
        t.daemon = True
        t.start()

    def _load_config(self) -> dict:
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def save_config(self) -> None:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=2)

    def _apply_auto_tune(self) -> None:
        if self.config.get("auto_tune", True):
            self.config["threads"] = self.hardware.recommended_threads
            self.config["gpu_layers"] = self.hardware.recommended_gpu_layers
            self.config["context_length"] = self.hardware.recommended_ctx_size
            self.config["batch_size"] = self.hardware.recommended_batch_size
            self.save_config()

    def resolve_model_path(self) -> Path:
        raw = self.config.get("model_path", "")
        if raw:
            p = Path(raw)
            if p.is_absolute() and p.exists():
                return p
            p_rel = (BACKEND_DIR / raw).resolve()
            if p_rel.exists():
                return p_rel
        if GDRIVE_MODELS_DIR and GDRIVE_MODELS_DIR.exists():
            for name in ("qwen2.5-3b-instruct-q4_k_m.gguf", "Llama-3.2-1B-Instruct-Q4_K_M.gguf"):
                cand = GDRIVE_MODELS_DIR / name
                if cand.exists():
                    return cand
            ggufs = sorted(GDRIVE_MODELS_DIR.glob("*.gguf"))
            if ggufs:
                return ggufs[0]
        return (BACKEND_DIR / "models/Llama-3.2-1B-Instruct-Q4_K_M.gguf").resolve()

    def list_available_models(self) -> list[dict]:
        found = []
        search_dirs = [BACKEND_DIR / "models"]
        if GDRIVE_MODELS_DIR and GDRIVE_MODELS_DIR.exists():
            search_dirs.insert(0, GDRIVE_MODELS_DIR)
        current = self.resolve_model_path()
        seen = set()
        for d in search_dirs:
            if not d.exists():
                continue
            for f in d.glob("*.gguf"):
                rp = f.resolve()
                if str(rp) in seen:
                    continue
                seen.add(str(rp))
                found.append(
                    {
                        "name": f.name,
                        "path": str(f),
                        "size_gb": round(f.stat().st_size / (1024**3), 2),
                        "is_active": str(rp) == str(current.resolve()),
                        "location": "Google Drive" if "My Drive" in str(f) else "Local",
                    }
                )
        return found

    def start_llama(self) -> None:
        with self._llama_lock:
            self.stop_llama()
            model_path = self.resolve_model_path()
            if not LLAMA_SERVER_EXE.exists():
                self.llama_error = f"Inference runtime missing: {LLAMA_SERVER_EXE}"
                logger.error(self.llama_error)
                return
            if not model_path.exists():
                self.llama_error = f"Model file missing: {model_path}"
                logger.error(self.llama_error)
                return

            cmd = [
                str(LLAMA_SERVER_EXE),
                "-m",
                str(model_path),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.llama_port),
                "-c",
                str(int(self.config.get("context_length", 4096))),
                "-t",
                str(int(self.config.get("threads", 4))),
                "-ngl",
                str(int(self.config.get("gpu_layers", 0))),
                "-b",
                str(int(self.config.get("batch_size", 256))),
                "--no-ui",
            ]
            if int(self.config.get("gpu_layers", 0)) > 0 and self.hardware.vulkan_device:
                cmd.extend(["-dev", self.hardware.vulkan_device])

            logger.info("Starting llama-server on 127.0.0.1:%s with %s", self.llama_port, model_path.name)
            self._llama_log_handle = open(
                LOG_DIR / "llama_server.log", "w", encoding="utf-8", errors="replace"
            )
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.llama_ready = False
            self.llama_error = None
            self.llama_proc = subprocess.Popen(
                cmd,
                cwd=str(RUNTIME_DIR),
                stdout=self._llama_log_handle,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )

        deadline = time.monotonic() + 150.0
        health_url = f"http://127.0.0.1:{self.llama_port}/health"
        while time.monotonic() < deadline:
            if self.llama_proc and self.llama_proc.poll() is not None:
                self.llama_error = (
                    f"llama-server exited with code {self.llama_proc.returncode}. "
                    f"Check {LOG_DIR / 'llama_server.log'}"
                )
                logger.error(self.llama_error)
                return
            try:
                with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                    if resp.status == 200:
                        self.llama_ready = True
                        self.llama_error = None
                        logger.info("llama-server is ready.")
                        return
            except Exception:
                time.sleep(0.4)

        self.llama_error = "Timed out waiting for local model server to become ready."
        logger.error(self.llama_error)

    def stop_llama(self) -> None:
        if self.llama_proc is not None:
            try:
                if self.llama_proc.poll() is None:
                    self.llama_proc.terminate()
                    try:
                        self.llama_proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.llama_proc.kill()
            except Exception as exc:
                logger.warning("Error stopping llama-server: %s", exc)
            finally:
                self.llama_proc = None
                self.llama_ready = False
        if self._llama_log_handle is not None:
            try:
                self._llama_log_handle.close()
            except Exception:
                pass
            self._llama_log_handle = None

    def extract_key_points_async(self, user_text: str) -> None:
        """Extract concise personal/project key points in background without adding chat latency."""
        triggers = (
            "my name is",
            "i am ",
            "i'm ",
            "i use ",
            "remember ",
            "my project",
            "my laptop",
            "my goal",
            "save this",
            "i prefer",
            "i work on",
        )
        lower = user_text.lower()
        if not any(t in lower for t in triggers) or len(user_text) < 12:
            return

        def _worker() -> None:
            # Fast pattern capture + optional LLM distillation
            for sent in re.split(r"[.!?\n]+", user_text):
                s = sent.strip()
                if any(t in s.lower() for t in triggers) and 10 <= len(s) <= 180:
                    self.storage.add_memory(s, category="user_fact")

        threading.Thread(target=_worker, daemon=True).start()


STATE: OFFAIState | None = None


class OFFAIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, payload: dict | list, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.split("?", 1)[0].lstrip("/")
        if not clean:
            clean = "index.html"
        target = (FRONTEND_DIR / clean).resolve()
        if not str(target).startswith(str(FRONTEND_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return
        mime, _ = mimetypes.guess_type(str(target))
        if not mime:
            mime = "application/octet-stream"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header(
            "Content-Type",
            f"{mime}; charset=utf-8" if mime.startswith("text/") or mime == "application/javascript" else mime,
        )
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        assert STATE is not None
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/status":
            model_path = STATE.resolve_model_path()
            model_gb = round(model_path.stat().st_size / (1024**3), 2) if model_path.exists() else 0.0
            self._send_json(
                {
                    "status": "ready" if STATE.llama_ready else ("error" if STATE.llama_error else "starting"),
                    "error": STATE.llama_error,
                    "offline": True,
                    "model_name": model_path.name,
                    "model_size_gb": model_gb,
                    "storage_drive": str(DATA_DIR),
                    "is_gdrive": "My Drive" in str(DATA_DIR),
                    "retention_hours": int(STATE.config.get("retention_hours", 24)),
                    "models": STATE.list_available_models(),
                    "hardware": STATE.hardware.to_dict(),
                    "settings": {
                        "temperature": STATE.config.get("temperature", 0.65),
                        "top_p": STATE.config.get("top_p", 0.9),
                        "max_tokens": STATE.config.get("max_tokens", 1024),
                        "repeat_penalty": STATE.config.get("repeat_penalty", 1.1),
                        "system_prompt": STATE.config.get("system_prompt", ""),
                        "context_length": STATE.config.get("context_length", 4096),
                        "threads": STATE.config.get("threads", 4),
                        "gpu_layers": STATE.config.get("gpu_layers", 0),
                    },
                }
            )
            return

        if path == "/api/memories":
            self._send_json({"memories": STATE.storage.list_memories()})
            return

        if path == "/api/conversations":
            q = (qs.get("q") or [""])[0]
            self._send_json({"conversations": STATE.storage.list_conversations(q)})
            return

        if path.startswith("/api/conversations/"):
            rest = path[len("/api/conversations/"):].strip("/")
            if rest.endswith("/export"):
                conv_id = rest[: -len("/export")].strip("/")
                conv = STATE.storage.get_conversation(conv_id)
                if conv is None:
                    self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
                    return
                lines = [f"# {conv['title']}\n"]
                for m in conv.get("messages", []):
                    role = "User" if m["role"] == "user" else "OFFAI"
                    lines.append(f"## {role}\n\n{m['content']}\n")
                md_text = "\n".join(lines)
                # Also save backup copy to H:\My Drive\OFFAI\exports\
                try:
                    (EXPORTS_DIR / f"offai-{conv_id}.md").write_text(md_text, encoding="utf-8")
                except Exception:
                    pass
                md_bytes = md_text.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="offai-{conv_id}.md"')
                self.send_header("Content-Length", str(len(md_bytes)))
                self.end_headers()
                self.wfile.write(md_bytes)
                return
            conv = STATE.storage.get_conversation(rest)
            if conv is None:
                self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json(conv)
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        assert STATE is not None
        path = self.path.split("?", 1)[0]

        if path == "/api/conversations":
            body = self._read_json()
            conv = STATE.storage.create_conversation(body.get("title", "New Chat"))
            self._send_json(conv, HTTPStatus.CREATED)
            return

        if path == "/api/memories":
            body = self._read_json()
            mem = STATE.storage.add_memory(body.get("content", ""), body.get("category", "manual"))
            if not mem:
                self._send_json({"error": "Invalid or duplicate memory."}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json(mem, HTTPStatus.CREATED)
            return

        if path == "/api/settings":
            body = self._read_json()
            restart_needed = False
            for key in ("temperature", "top_p", "max_tokens", "repeat_penalty", "system_prompt"):
                if key in body:
                    STATE.config[key] = body[key]
            if "model_path" in body and body["model_path"] != STATE.config.get("model_path"):
                STATE.config["model_path"] = body["model_path"]
                restart_needed = True
            STATE.save_config()
            if restart_needed:
                threading.Thread(target=STATE.start_llama, daemon=True).start()
            self._send_json({"ok": True, "settings": STATE.config, "restarting": restart_needed})
            return

        if path == "/api/chat":
            self._handle_chat()
            return

        if path == "/api/cmd/run":
            self._handle_cmd_run()
            return

        if path == "/api/screen/ocr":
            self._handle_screen_ocr()
            return

        if path == "/api/shutdown":
            self._send_json({"ok": True, "message": "Shutting down OFFAI..."})
            threading.Timer(0.25, lambda: os._exit(0) if not STATE else (STATE.stop_llama(), os._exit(0))).start()
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_PATCH(self) -> None:
        assert STATE is not None
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/conversations/"):
            conv_id = path[len("/api/conversations/"):].strip("/")
            body = self._read_json()
            ok = STATE.storage.rename_conversation(conv_id, body.get("title", ""))
            if not ok:
                self._send_json({"error": "Rename failed"}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True})
            return
        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        assert STATE is not None
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/conversations/"):
            conv_id = path[len("/api/conversations/"):].strip("/")
            ok = STATE.storage.delete_conversation(conv_id)
            if not ok:
                self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True})
            return
        if path.startswith("/api/memories/"):
            mem_id_str = path[len("/api/memories/"):].strip("/")
            try:
                mem_id = int(mem_id_str)
            except ValueError:
                self._send_json({"error": "Invalid ID"}, HTTPStatus.BAD_REQUEST)
                return
            ok = STATE.storage.delete_memory(mem_id)
            self._send_json({"ok": ok})
            return
        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _handle_chat(self) -> None:
        assert STATE is not None
        if not STATE.llama_ready:
            self._send_json(
                {"error": STATE.llama_error or "Model is still loading, please wait."},
                HTTPStatus.SERVICE_UNAVAILABLE,
            )
            return

        body = self._read_json()
        conv_id = body.get("conversation_id")
        user_text = (body.get("message") or "").strip()
        screen_context = (body.get("screen_context") or "").strip()
        file_context = (body.get("file_context") or "").strip()

        if not user_text and not screen_context and not file_context:
            self._send_json({"error": "Message cannot be empty."}, HTTPStatus.BAD_REQUEST)
            return

        display_user_text = user_text or "Analyze my shared screen."
        if not conv_id or STATE.storage.get_conversation(conv_id) is None:
            conv = STATE.storage.create_conversation()
            conv_id = conv["id"]

        # Store ONLY clean user message (never raw screen OCR dump)
        STATE.storage.add_message(conv_id, "user", display_user_text)
        STATE.extract_key_points_async(display_user_text)

        conv = STATE.storage.get_conversation(conv_id)
        assert conv is not None

        system_prompt = STATE.config.get(
            "system_prompt",
            "You are OFFAI, a fast, intelligent, completely offline AI assistant.",
        )
        memories = STATE.storage.list_memories(limit=15)
        if memories:
            mem_lines = "\n".join(f"- {m['content']}" for m in memories)
            system_prompt = f"{system_prompt}\n\n[Key-Point User Memory]\n{mem_lines}"

        history_msgs = conv["messages"][-20:]
        messages_payload = [{"role": "system", "content": system_prompt}]
        for idx, m in enumerate(history_msgs):
            if m["role"] not in ("user", "assistant"):
                continue
            content = m["content"]
            # Inject hidden screen/file context only into the latest user turn for the LLM
            if idx == len(history_msgs) - 1 and m["role"] == "user":
                extras = []
                if screen_context:
                    extras.append(
                        f"[Private Screen Context - answer the user's question using this without dumping raw OCR text]\n{screen_context[:3500]}"
                    )
                if file_context:
                    extras.append(f"[Attached Local File Context]\n{file_context[:4000]}")
                if extras:
                    content = f"{content}\n\n" + "\n\n".join(extras)
            messages_payload.append({"role": m["role"], "content": content})

        llama_req_body = json.dumps(
            {
                "messages": messages_payload,
                "stream": True,
                "temperature": float(STATE.config.get("temperature", 0.65)),
                "top_p": float(STATE.config.get("top_p", 0.9)),
                "repeat_penalty": float(STATE.config.get("repeat_penalty", 1.1)),
                "max_tokens": int(STATE.config.get("max_tokens", 1024)),
            }
        ).encode("utf-8")

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def emit(event_obj: dict) -> None:
            chunk = f"data: {json.dumps(event_obj, ensure_ascii=False)}\n\n".encode("utf-8")
            self.wfile.write(chunk)
            self.wfile.flush()

        emit({"type": "meta", "conversation_id": conv_id, "title": conv["title"]})

        req = urllib.request.Request(
            f"http://127.0.0.1:{STATE.llama_port}/v1/chat/completions",
            data=llama_req_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        full_reply: list[str] = []
        token_count = 0
        t_start = time.perf_counter()
        t_first_token: float | None = None

        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk_json = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk_json.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content")
                    if piece:
                        if t_first_token is None:
                            t_first_token = time.perf_counter()
                        token_count += 1
                        full_reply.append(piece)
                        emit({"type": "delta", "content": piece})
        except (BrokenPipeError, ConnectionResetError):
            logger.info("Client disconnected during streaming.")
        except Exception as exc:
            logger.exception("Inference error: %s", exc)
            emit({"type": "error", "error": f"Inference failed: {exc}"})

        elapsed = max(0.001, time.perf_counter() - (t_first_token or t_start))
        tps = round(token_count / elapsed, 1) if token_count > 0 else 0.0
        assistant_text = "".join(full_reply).strip()
        if assistant_text:
            STATE.storage.add_message(conv_id, "assistant", assistant_text, tokens_per_sec=tps)

        try:
            emit({"type": "done", "conversation_id": conv_id, "tokens_per_sec": tps})
        except Exception:
            pass

    def _handle_cmd_run(self) -> None:
        body = self._read_json()
        command = (body.get("command") or "").strip()
        if not command:
            self._send_json({"error": "Command cannot be empty."}, HTTPStatus.BAD_REQUEST)
            return
        if len(command) > 2000:
            self._send_json({"error": "Command too long."}, HTTPStatus.BAD_REQUEST)
            return

        logger.info("Executing user-approved CMD command: %s", command)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["cmd.exe", "/c", command],
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=creationflags,
                cwd=str(ROOT_DIR),
                encoding="utf-8",
                errors="replace",
            )
            self._send_json(
                {
                    "ok": proc.returncode == 0,
                    "returncode": proc.returncode,
                    "stdout": proc.stdout[-8000:],
                    "stderr": proc.stderr[-4000:],
                }
            )
        except subprocess.TimeoutExpired:
            self._send_json(
                {"ok": False, "returncode": -1, "stdout": "", "stderr": "Command timed out after 30s."},
                HTTPStatus.OK,
            )
        except Exception as exc:
            self._send_json({"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc)}, HTTPStatus.OK)

    def _handle_screen_ocr(self) -> None:
        if not OCR_SCRIPT.exists():
            self._send_json({"error": "OCR script missing."}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return
        body = self._read_json()
        data_url = body.get("image_base64") or ""
        if "," in data_url:
            data_url = data_url.split(",", 1)[1]
        if not data_url:
            self._send_json({"error": "No image data provided."}, HTTPStatus.BAD_REQUEST)
            return

        try:
            img_bytes = base64.b64decode(data_url)
        except Exception:
            self._send_json({"error": "Invalid base64 image."}, HTTPStatus.BAD_REQUEST)
            return

        tmp_path = None
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".png", dir=tempfile.gettempdir(), delete=False
            ) as tmp:
                tmp.write(img_bytes)
                tmp_path = tmp.name

            proc = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(OCR_SCRIPT),
                    "-ImagePath",
                    tmp_path,
                ],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=creationflags,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                self._send_json(
                    {"ok": False, "error": proc.stderr.strip() or "OCR failed."},
                    HTTPStatus.OK,
                )
                return
            text = (proc.stdout or "").strip()
            self._send_json({"ok": True, "text": text[:6000]})
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.OK)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


def main() -> int:
    global STATE
    parser = argparse.ArgumentParser(description="OFFAI Local Offline AI Server")
    parser.add_argument("--no-browser", action="store_true", help="Do not open app/browser automatically")
    parser.add_argument("--check-only", action="store_true", help="Run hardware detection and exit")
    args = parser.parse_args()

    # Single-instance guard: if OFFAI is already running on preferred port, open its window and exit
    if not args.check_only:
        cfg_tmp = {}
        if CONFIG_PATH.exists():
            try:
                cfg_tmp = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        pref_host = cfg_tmp.get("host", "127.0.0.1")
        pref_port = int(cfg_tmp.get("port", 8421))
        existing_url = f"http://{pref_host}:{pref_port}"
        try:
            with urllib.request.urlopen(f"{existing_url}/api/status", timeout=1.2) as r:
                if r.status == 200:
                    logger.info("OFFAI already running at %s; focusing existing instance.", existing_url)
                    if not args.no_browser and cfg_tmp.get("open_browser", True):
                        if cfg_tmp.get("app_mode", True):
                            _open_desktop_app(existing_url)
                        else:
                            webbrowser.open(existing_url)
                    return 0
        except Exception:
            pass

    STATE = OFFAIState()
    if args.check_only:
        print(
            json.dumps(
                {
                    "hardware": STATE.hardware.to_dict(),
                    "config": STATE.config,
                    "storage_root": str(STORAGE_ROOT),
                    "model": str(STATE.resolve_model_path()),
                },
                indent=2,
            )
        )
        return 0

    atexit.register(STATE.stop_llama)

    def _sig_handler(signum, frame):
        STATE.stop_llama()
        sys.exit(0)

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)

    loader_thread = threading.Thread(target=STATE.start_llama, daemon=True)
    loader_thread.start()

    host = STATE.config.get("host", "127.0.0.1")
    server = ThreadingHTTPServer((host, STATE.web_port), OFFAIHandler)
    url = f"http://{host}:{STATE.web_port}"
    logger.info("OFFAI running at %s | Storage: %s", url, STORAGE_ROOT)

    if not args.no_browser and STATE.config.get("open_browser", True):
        if STATE.config.get("app_mode", True):
            threading.Timer(0.6, lambda: _open_desktop_app(url)).start()
        else:
            threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STATE.stop_llama()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
