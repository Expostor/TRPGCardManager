import base64
import ctypes
from ctypes import wintypes
import hashlib
import io
import json
import mimetypes
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import webview
from PIL import Image

from core.achievements import compute_achievements
from core.exporter import export_character_card_png, export_pl_profile_png
from core.lan import classify_upload_file, generate_qr_svg, get_lan_ips
from core.log_reader import export_colored_log_html, parse_log_entries, read_log_raw_text
from core.parser import safe_zip_read
from core.plugins import PluginManager
from core.scanner import scan_library
from core.store import Store
from core.updater import APP_VERSION, RELEASES_PAGE_URL, check_for_updates

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR

WEB_DIR = RESOURCE_DIR / "web"
DATA_DIR = APP_DIR / "data"
PLUGINS_DIR = APP_DIR / "plugins"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
TEXT_EXTS = {".txt", ".md", ".log", ".json"}


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def send_to_recycle_bin(paths: list[Path]) -> tuple[bool, str]:
    if not paths:
        return False, "未指定文件"
    # Double-null-terminated string of absolute paths
    from_buf = "\0".join(str(p.resolve()) for p in paths) + "\0\0"
    op = _SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = 3  # FO_DELETE
    op.pFrom = from_buf
    op.pTo = None
    # FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI
    op.fFlags = 0x0004 | 0x0010 | 0x0040 | 0x0400
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res != 0:
        return False, f"移入回收站失败（错误码 {res}），文件可能正在被 WPS / Excel 占用"
    if op.fAnyOperationsAborted:
        return False, "操作被取消或部分文件未能移入回收站"
    return True, ""


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _resolve_card_file(store: Store, card_id: str) -> tuple[Path | None, Path | None, str]:
    if card_id.startswith("rb::"):
        raw_root = str(store.config.get("rulebookDir", "") or "").strip()
        rel = card_id[4:]
        prefix = "rb::"
    elif card_id.startswith("log::"):
        raw_root = str(store.config.get("logDir", "") or "").strip()
        rel = card_id[5:]
        prefix = "log::"
    elif card_id.startswith("mod::"):
        raw_root = str(store.config.get("moduleDir", "") or "").strip()
        rel = card_id[5:]
        prefix = "mod::"
    else:
        raw_root = str(store.config.get("sourceDir", "") or "").strip()
        rel = card_id
        prefix = ""
    if not raw_root:
        return None, None, prefix
    root_dir = Path(raw_root).resolve()
    target = (root_dir / rel).resolve()
    try:
        target.relative_to(root_dir)
    except ValueError:
        return None, None, prefix
    return root_dir, target, prefix


def _safe_filename(name: str) -> str:
    clean = Path(name).name
    clean = "".join(c for c in clean if c not in '<>:"/\\|?*' and ord(c) >= 32).strip()
    return clean or "untitled"


def _unique_dest_path(dest_dir: Path, filename: str) -> Path:
    safe_name = _safe_filename(filename)
    dest = dest_dir / safe_name
    if not dest.exists():
        return dest
    stem = Path(safe_name).stem
    suffix = Path(safe_name).suffix
    idx = 2
    while True:
        cand = dest_dir / f"{stem} ({idx}){suffix}"
        if not cand.exists():
            return cand
        idx += 1


def _build_library_payload(store: Store, sanitize_paths: bool = False) -> dict[str, Any]:
    lib = scan_library(store)
    if store.config.get("achievementsEnabled", True):
        achs, updated_map, newly = compute_achievements(lib["cards"], store.config, store.achievements)
        if updated_map != store.achievements:
            store.achievements = updated_map
            store.save_achievements()
        lib["achievements"] = achs
        lib["newlyUnlocked"] = newly
    else:
        lib["achievements"] = []
        lib["newlyUnlocked"] = []
    lib["profile"] = store.config.get("profile", {})
    if sanitize_paths:
        sanitized_cards = []
        for c in lib.get("cards", []):
            item = dict(c)
            item.pop("fullPath", None)
            sanitized_cards.append(item)
        lib["cards"] = sanitized_cards
        lib["config"] = {
            "cardDensity": store.config.get("cardDensity", "normal"),
            "achievementsEnabled": store.config.get("achievementsEnabled", True),
            "defaultView": store.config.get("defaultView", "grid"),
            "lanAllowUpload": bool(store.config.get("lanAllowUpload", False)),
        }
    return lib


class LanServerManager:
    def __init__(self, store: Store, plugin_mgr: PluginManager | None = None):
        self.store = store
        self.plugin_mgr = plugin_mgr
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port: int = int(store.config.get("lanPort", 18765) or 18765)
        self.tokens: set[str] = set()
        self._lock = threading.Lock()

    def is_running(self) -> bool:
        return self.server is not None

    def get_status(self) -> dict[str, Any]:
        ips = get_lan_ips()
        running = self.is_running()
        port = self.port if running else int(self.store.config.get("lanPort", 18765) or 18765)
        urls = [f"http://{ip}:{port}" for ip in ips]
        return {
            "running": running,
            "port": port,
            "ips": ips,
            "urls": urls,
            "primaryUrl": urls[0] if urls else f"http://127.0.0.1:{port}",
            "allowUpload": bool(self.store.config.get("lanAllowUpload", False)),
            "pin": str(self.store.config.get("lanPin", "") or ""),
        }

    def start(self, port: int | None = None, allow_upload: bool | None = None, pin: str | None = None) -> dict[str, Any]:
        with self._lock:
            if allow_upload is not None:
                self.store.update_config({"lanAllowUpload": bool(allow_upload)})
            if pin is not None:
                clean_pin = "".join(c for c in str(pin).strip() if c.isalnum())[:12]
                if clean_pin != str(self.store.config.get("lanPin", "") or ""):
                    self.tokens.clear()
                self.store.update_config({"lanPin": clean_pin})
            target_port = int(port or self.store.config.get("lanPort", 18765) or 18765)
            target_port = max(1024, min(target_port, 65535))
            if self.server is not None and self.port == target_port:
                return {"ok": True, "status": self.get_status()}
            if self.server is not None:
                self._stop_locked()
            handler_cls = make_http_handler(self.store, is_lan=True, lan_mgr=self, plugin_mgr=self.plugin_mgr)
            try:
                srv = ThreadingHTTPServer(("0.0.0.0", target_port), handler_cls)
            except OSError:
                # Port busy: fallback to an ephemeral free port
                srv = ThreadingHTTPServer(("0.0.0.0", 0), handler_cls)
                target_port = int(srv.server_address[1])
            self.server = srv
            self.port = target_port
            self.store.update_config({"lanPort": target_port})
            self.thread = threading.Thread(target=srv.serve_forever, daemon=True)
            self.thread.start()
            return {"ok": True, "status": self.get_status()}

    def _stop_locked(self) -> None:
        if self.server is not None:
            srv = self.server
            self.server = None
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        self.tokens.clear()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_locked()
            return {"ok": True, "status": self.get_status()}

    def update_options(self, allow_upload: bool | None = None, pin: str | None = None) -> dict[str, Any]:
        with self._lock:
            if allow_upload is not None:
                self.store.update_config({"lanAllowUpload": bool(allow_upload)})
            if pin is not None:
                clean_pin = "".join(c for c in str(pin).strip() if c.isalnum())[:12]
                if clean_pin != str(self.store.config.get("lanPin", "") or ""):
                    self.tokens.clear()
                self.store.update_config({"lanPin": clean_pin})
            return {"ok": True, "status": self.get_status()}


def make_http_handler(
    store: Store,
    is_lan: bool = False,
    lan_mgr: LanServerManager | None = None,
    plugin_mgr: PluginManager | None = None,
):
    thumb_dir = store.data_dir / "cache" / "thumbs"
    custom_dir = store.data_dir / "custom_covers"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _send_json(self, obj: Any, status: int = 200) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self, max_bytes: int = 80 * 1024 * 1024) -> dict[str, Any] | None:
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
            except ValueError:
                return None
            if length <= 0 or length > max_bytes:
                return None
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception:
                return None

        def _check_lan_auth(self, query: dict[str, list[str]]) -> bool:
            if not is_lan:
                return True
            pin = str(store.config.get("lanPin", "") or "").strip()
            if not pin:
                return True
            tok = self.headers.get("X-Auth-Token", "").strip()
            if not tok and "token" in query:
                tok = (query.get("token") or [""])[0].strip()
            return bool(lan_mgr and tok and tok in lan_mgr.tokens)

        def _serve_file(self, file_path: Path, cache_control: str = "no-cache", download_name: str | None = None, inline: bool = True) -> None:
            if not file_path.exists() or not file_path.is_file():
                self.send_error(404)
                return
            mime, _ = mimetypes.guess_type(str(file_path))
            if not mime:
                mime = "application/octet-stream"
            data = file_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache_control)
            if download_name:
                disp = "inline" if inline else "attachment"
                encoded = urllib.parse.quote(download_name)
                self.send_header("Content-Disposition", f"{disp}; filename*=UTF-8''{encoded}")
            self.end_headers()
            self.wfile.write(data)

        def _serve_file_range(self, file_path: Path, cache_control: str = "no-cache") -> None:
            if not file_path.exists() or not file_path.is_file():
                self.send_error(404)
                return
            mime, _ = mimetypes.guess_type(str(file_path))
            if not mime:
                mime = "application/octet-stream"
            file_size = file_path.stat().st_size
            range_hdr = self.headers.get("Range")
            if range_hdr and range_hdr.startswith("bytes="):
                spec = range_hdr[6:].split(",")[0].strip()
                parts = spec.split("-")
                try:
                    start = int(parts[0]) if parts[0] else 0
                    end = int(parts[1]) if len(parts) > 1 and parts[1] else file_size - 1
                except ValueError:
                    start, end = 0, file_size - 1
                start = max(0, min(start, file_size - 1))
                end = max(start, min(end, file_size - 1))
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", mime)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.send_header("Cache-Control", cache_control)
                self.end_headers()
                with file_path.open("rb") as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = f.read(min(65536, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(file_size))
            self.send_header("Cache-Control", cache_control)
            self.end_headers()
            with file_path.open("rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            raw_path = urllib.parse.unquote(parsed.path)
            query = urllib.parse.parse_qs(parsed.query)

            # Public info & QR endpoints
            if raw_path == "/api/info":
                pin = str(store.config.get("lanPin", "") or "").strip()
                self._send_json({
                    "mode": "lan" if is_lan else "desktop",
                    "pinRequired": bool(is_lan and pin),
                    "authenticated": self._check_lan_auth(query),
                    "allowUpload": True if not is_lan else bool(store.config.get("lanAllowUpload", False)),
                    "appName": "跑团人物卡管理器",
                })
                return

            if raw_path == "/api/qr":
                text = (query.get("text") or [""])[0].strip()
                if not text:
                    self.send_error(400)
                    return
                svg = generate_qr_svg(text).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
                self.send_header("Content-Length", str(len(svg)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(svg)
                return

            # Protected API endpoints
            if raw_path == "/api/library":
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                self._send_json(_build_library_payload(store, sanitize_paths=is_lan))
                return

            if raw_path == "/api/log":
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                card_id = (query.get("id") or [""])[0]
                _, target, _ = _resolve_card_file(store, card_id)
                if not target or not target.exists() or not target.is_file():
                    self._send_json({"ok": False, "error": "找不到该 Log 文件"}, 404)
                    return
                try:
                    raw_text = read_log_raw_text(target)
                    parsed_log = parse_log_entries(raw_text)
                    self._send_json({"ok": True, "fileName": target.name, **parsed_log})
                except Exception as exc:
                    self._send_json({"ok": False, "error": f"解析 Log 失败：{exc}"}, 500)
                return

            if raw_path == "/api/text":
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                card_id = (query.get("id") or [""])[0]
                _, target, _ = _resolve_card_file(store, card_id)
                if not target or not target.exists() or not target.is_file():
                    self._send_json({"ok": False, "error": "找不到该文件"}, 404)
                    return
                try:
                    text = read_log_raw_text(target)
                    self._send_json({"ok": True, "fileName": target.name, "content": text})
                except Exception as exc:
                    self._send_json({"ok": False, "error": f"读取失败：{exc}"}, 500)
                return

            if raw_path == "/api/download":
                if not self._check_lan_auth(query):
                    self.send_error(401)
                    return
                card_id = (query.get("id") or [""])[0]
                inline = (query.get("inline") or ["1"])[0] != "0"
                _, target, _ = _resolve_card_file(store, card_id)
                if not target or not target.exists() or not target.is_file():
                    self.send_error(404)
                    return
                self._serve_file(target, "no-cache", download_name=target.name, inline=inline)
                return

            if raw_path == "/" or raw_path == "/index.html":
                self._serve_file(WEB_DIR / "index.html")
                return

            if raw_path == "/icon.png":
                self._serve_file(RESOURCE_DIR / "icon.png", "public, max-age=86400")
                return

            if raw_path.startswith("/thumbs/"):
                name = Path(raw_path[len("/thumbs/"):]).name
                self._serve_file(thumb_dir / name, "public, max-age=86400")
                return

            if raw_path.startswith("/custom_covers/"):
                name = Path(raw_path[len("/custom_covers/"):]).name
                self._serve_file(custom_dir / name, "public, max-age=86400")
                return

            if raw_path.startswith("/art/"):
                raw_art = str(store.config.get("artDir", "") or "").strip()
                if not raw_art:
                    self.send_error(404)
                    return
                art_root = Path(raw_art).resolve()
                rel = raw_path[len("/art/"):].lstrip("/\\")
                target = (art_root / rel).resolve()
                try:
                    target.relative_to(art_root)
                except ValueError:
                    self.send_error(403)
                    return
                self._serve_file(target, "public, max-age=3600")
                return

            if raw_path.startswith("/embedded/"):
                rest = raw_path[len("/embedded/"):]
                if "/" not in rest:
                    self.send_error(400)
                    return
                card_id, media_path = rest.split("/", 1)
                _, target, _ = _resolve_card_file(store, card_id)
                if not target or not target.exists() or target.suffix.lower() not in {".xlsx", ".docx"}:
                    self.send_error(404)
                    return
                try:
                    with zipfile.ZipFile(target, "r") as z:
                        if media_path not in z.namelist():
                            self.send_error(404)
                            return
                        data = safe_zip_read(z, media_path)
                    mime, _ = mimetypes.guess_type(media_path)
                    self.send_response(200)
                    self.send_header("Content-Type", mime or "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "public, max-age=300")
                    self.end_headers()
                    self.wfile.write(data)
                except Exception:
                    self.send_error(500)
                return

            if raw_path == "/api/plugins":
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                items = plugin_mgr.list_plugins(only_enabled=True) if plugin_mgr else []
                self._send_json({"ok": True, "plugins": items})
                return

            if raw_path.startswith("/plugins/"):
                if not plugin_mgr:
                    self.send_error(404)
                    return
                rest = raw_path[len("/plugins/"):]
                if "/" not in rest:
                    self.send_error(404)
                    return
                pid, rel_asset = rest.split("/", 1)
                asset_path = plugin_mgr.resolve_asset(pid, rel_asset)
                if not asset_path:
                    self.send_error(404)
                    return
                self._serve_file_range(asset_path, "no-cache")
                return

            if raw_path.startswith("/api/plugin-file/"):
                if not self._check_lan_auth(query):
                    self.send_error(401)
                    return
                if not plugin_mgr:
                    self.send_error(404)
                    return
                rest = raw_path[len("/api/plugin-file/"):]
                if "/" not in rest:
                    self.send_error(400)
                    return
                pid, subpath = rest.split("/", 1)
                media_path = plugin_mgr.resolve_media(pid, subpath, query)
                if not media_path:
                    self.send_error(404)
                    return
                self._serve_file_range(media_path, "no-cache")
                return

            # Static files under web/
            rel = raw_path.lstrip("/")
            target = (WEB_DIR / rel).resolve()
            try:
                target.relative_to(WEB_DIR.resolve())
            except ValueError:
                self.send_error(403)
                return
            self._serve_file(target)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            raw_path = urllib.parse.unquote(parsed.path)
            query = urllib.parse.parse_qs(parsed.query)

            if raw_path == "/api/auth":
                body = self._read_json_body(4096) or {}
                pin = str(store.config.get("lanPin", "") or "").strip()
                if not is_lan or not pin:
                    self._send_json({"ok": True, "token": ""})
                    return
                supplied = str(body.get("pin") or "").strip()
                if supplied != pin:
                    self._send_json({"ok": False, "error": "口令错误，请重试"}, 403)
                    return
                tok = secrets.token_hex(16)
                if lan_mgr:
                    lan_mgr.tokens.add(tok)
                self._send_json({"ok": True, "token": tok})
                return

            if raw_path == "/api/classify":
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                if is_lan and not store.config.get("lanAllowUpload", False):
                    self._send_json({"ok": False, "error": "电脑端未开启局域网上传权限"}, 403)
                    return
                body = self._read_json_body(20 * 1024 * 1024)
                if not body or not isinstance(body.get("files"), list):
                    self._send_json({"ok": False, "error": "参数无效"}, 400)
                    return
                results = []
                for item in body["files"]:
                    fname = str(item.get("name") or "")
                    b64 = str(item.get("sampleB64") or "")
                    try:
                        sample = base64.b64decode(b64) if b64 else b""
                    except Exception:
                        sample = b""
                    info = classify_upload_file(fname, sample)
                    results.append({"name": fname, **info})
                self._send_json({"ok": True, "results": results})
                return

            if raw_path == "/api/upload":
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                if is_lan and not store.config.get("lanAllowUpload", False):
                    self._send_json({"ok": False, "error": "电脑端未开启局域网上传权限"}, 403)
                    return
                body = self._read_json_body(120 * 1024 * 1024)
                if not body or not isinstance(body.get("items"), list):
                    self._send_json({"ok": False, "error": "上传数据无效"}, 400)
                    return
                dir_map = {
                    "cards": str(store.config.get("sourceDir", "") or "").strip(),
                    "rulebooks": str(store.config.get("rulebookDir", "") or "").strip(),
                    "logs": str(store.config.get("logDir", "") or "").strip(),
                    "modules": str(store.config.get("moduleDir", "") or "").strip(),
                }
                imported: list[dict[str, str]] = []
                errors: list[str] = []
                for item in body["items"]:
                    fname = str(item.get("name") or "")
                    target_key = str(item.get("target") or "cards")
                    b64 = str(item.get("dataB64") or "")
                    if target_key not in dir_map:
                        target_key = "cards"
                    dest_str = dir_map[target_key]
                    if not dest_str:
                        label = {"cards": "人物卡", "rulebooks": "规则书", "logs": "跑团 Log", "modules": "跑团模组"}[target_key]
                        errors.append(f"{fname}：尚未在设置中配置{label}目录")
                        continue
                    dest_dir = Path(dest_str)
                    try:
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        raw_bytes = base64.b64decode(b64)
                        dest_file = _unique_dest_path(dest_dir, fname)
                        dest_file.write_bytes(raw_bytes)
                        imported.append({"name": dest_file.name, "target": target_key})
                    except Exception as exc:
                        errors.append(f"{fname}：{exc}")
                self._send_json({
                    "ok": len(imported) > 0,
                    "count": len(imported),
                    "imported": imported,
                    "errors": errors,
                    "library": _build_library_payload(store, sanitize_paths=is_lan),
                })
                return

            if raw_path.startswith("/api/plugin/"):
                if not self._check_lan_auth(query):
                    self._send_json({"ok": False, "error": "需要访问口令", "authRequired": True}, 401)
                    return
                if not plugin_mgr:
                    self._send_json({"ok": False, "error": "插件系统未启用"}, 503)
                    return
                rest = raw_path[len("/api/plugin/"):]
                if "/" not in rest:
                    self._send_json({"ok": False, "error": "缺少插件动作名"}, 400)
                    return
                pid, action = rest.split("/", 1)
                body = self._read_json_body(20 * 1024 * 1024) or {}
                res = plugin_mgr.call_backend(pid, action, body)
                self._send_json(res, 200 if res.get("ok") else 400)
                return

            self.send_error(404)

    return Handler


def start_local_server(store: Store, plugin_mgr: PluginManager | None = None) -> int:
    port = find_free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_http_handler(store, is_lan=False, plugin_mgr=plugin_mgr))
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return port


class DesktopApi:
    def __init__(self, store: Store, lan_mgr: LanServerManager, plugin_mgr: PluginManager | None = None):
        self.store = store
        self.lan_mgr = lan_mgr
        self.plugin_mgr = plugin_mgr
        self._window: webview.Window | None = None

    def list_plugins(self) -> dict[str, Any]:
        items = self.plugin_mgr.list_plugins(only_enabled=False) if self.plugin_mgr else []
        return {"ok": True, "plugins": items, "pluginsDir": str(PLUGINS_DIR)}

    def set_plugin_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        if not self.plugin_mgr:
            return {"ok": False, "error": "插件系统未启用"}
        return self.plugin_mgr.set_enabled(plugin_id, bool(enabled))

    def remove_plugin(self, plugin_id: str) -> dict[str, Any]:
        if not self.plugin_mgr:
            return {"ok": False, "error": "插件系统未启用"}
        return self.plugin_mgr.remove_plugin(plugin_id)

    def install_plugin_zip(self) -> dict[str, Any]:
        if not self._window or not self.plugin_mgr:
            return {"ok": False, "error": "窗口未就绪"}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("插件压缩包 (*.zip)",),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        zpath = Path(result[0] if isinstance(result, (list, tuple)) else result)
        return self.plugin_mgr.install_from_zip(zpath)

    def open_plugins_dir(self) -> dict[str, Any]:
        PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(PLUGINS_DIR))
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def call_plugin_backend(self, plugin_id: str, action: str, payload: Any = None) -> dict[str, Any]:
        if not self.plugin_mgr:
            return {"ok": False, "error": "插件系统未启用"}
        return self.plugin_mgr.call_backend(plugin_id, action, payload)

    def get_lan_status(self) -> dict[str, Any]:
        return {"ok": True, "status": self.lan_mgr.get_status()}

    def start_lan_share(self, port: int = 18765, allow_upload: bool = False, pin: str = "") -> dict[str, Any]:
        return self.lan_mgr.start(port=port, allow_upload=allow_upload, pin=pin)

    def stop_lan_share(self) -> dict[str, Any]:
        return self.lan_mgr.stop()

    def update_lan_options(self, allow_upload: bool = False, pin: str = "") -> dict[str, Any]:
        return self.lan_mgr.update_options(allow_upload=allow_upload, pin=pin)

    def get_app_version(self) -> dict[str, Any]:
        return {"ok": True, "version": APP_VERSION, "releasesPageUrl": RELEASES_PAGE_URL}

    def check_updates(self) -> dict[str, Any]:
        return check_for_updates(APP_VERSION)

    def open_external_url(self, url: str) -> dict[str, Any]:
        clean = str(url or "").strip()
        if not (clean.startswith("https://") or clean.startswith("http://")):
            return {"ok": False, "error": "不支持的链接"}
        webbrowser.open(clean)
        return {"ok": True}

    def export_backup_zip(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        from datetime import datetime
        default_name = f"TRPGCardBox-backup-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
        result = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=default_name,
            file_types=("备份压缩包 (*.zip)",),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        out_path = Path(result[0] if isinstance(result, (list, tuple)) else result)
        if out_path.suffix.lower() != ".zip":
            out_path = out_path.with_suffix(".zip")
        try:
            self.store.save_config()
            self.store.save_meta()
            self.store.save_achievements()
            with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fname in ("config.json", "metadata.json", "achievements.json"):
                    fpath = self.store.data_dir / fname
                    if fpath.exists():
                        zf.write(fpath, arcname=fname)
                covers_dir = self.store.data_dir / "custom_covers"
                if covers_dir.exists():
                    for cf in covers_dir.iterdir():
                        if cf.is_file():
                            zf.write(cf, arcname=f"custom_covers/{cf.name}")
            return {"ok": True, "path": str(out_path)}
        except Exception as exc:
            return {"ok": False, "error": f"导出备份失败：{exc}"}

    def import_backup_zip(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=("备份压缩包 (*.zip)",),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        in_path = Path(result[0] if isinstance(result, (list, tuple)) else result)
        if not in_path.exists():
            return {"ok": False, "error": "找不到所选备份文件"}
        try:
            with zipfile.ZipFile(in_path, "r") as zf:
                names = set(zf.namelist())
                if not (names & {"config.json", "metadata.json", "achievements.json"}):
                    return {"ok": False, "error": "这不是有效的跑团人物卡管理器备份包"}
                restored_parts: list[str] = []
                if "metadata.json" in names:
                    meta_obj = json.loads(zf.read("metadata.json").decode("utf-8"))
                    if isinstance(meta_obj, dict):
                        self.store.meta = meta_obj
                        self.store.save_meta()
                        restored_parts.append("卡片分类/标签/履历/撕卡")
                if "achievements.json" in names:
                    ach_obj = json.loads(zf.read("achievements.json").decode("utf-8"))
                    if isinstance(ach_obj, dict):
                        self.store.achievements = ach_obj
                        self.store.save_achievements()
                        restored_parts.append("成就记录")
                if "config.json" in names:
                    cfg_obj = json.loads(zf.read("config.json").decode("utf-8"))
                    if isinstance(cfg_obj, dict):
                        # Preserve current machine's existing folder paths if backup paths don't exist here
                        for dir_key in ("sourceDir", "rulebookDir", "logDir", "moduleDir", "artDir", "exportDir"):
                            b_dir = str(cfg_obj.get(dir_key) or "").strip()
                            if b_dir and not Path(b_dir).exists():
                                cfg_obj.pop(dir_key, None)
                        self.store.update_config(cfg_obj)
                        restored_parts.append("个人档案与外观设置")
                covers_dir = self.store.data_dir / "custom_covers"
                covers_dir.mkdir(parents=True, exist_ok=True)
                cover_cnt = 0
                for nm in names:
                    if nm.startswith("custom_covers/") and not nm.endswith("/"):
                        safe_nm = Path(nm).name
                        if safe_nm:
                            (covers_dir / safe_nm).write_bytes(zf.read(nm))
                            cover_cnt += 1
                if cover_cnt:
                    restored_parts.append(f"{cover_cnt} 张自定义封面/头像")
            return {"ok": True, "summary": "、".join(restored_parts), "library": self.get_library()}
        except Exception as exc:
            return {"ok": False, "error": f"还原备份失败：{exc}"}

    def bind_window(self, window: webview.Window) -> None:
        self._window = window

    def _resolve_card_path(self, card_id: str) -> tuple[Path | None, Path | None, str]:
        """Return (root_dir, resolved_path, prefix) safely for cards, rulebooks, and logs."""
        if card_id.startswith("rb::"):
            root_dir = Path(self.store.config.get("rulebookDir", "")).resolve()
            rel = card_id[4:]
            prefix = "rb::"
        elif card_id.startswith("log::"):
            root_dir = Path(self.store.config.get("logDir", "")).resolve()
            rel = card_id[5:]
            prefix = "log::"
        elif card_id.startswith("mod::"):
            root_dir = Path(self.store.config.get("moduleDir", "")).resolve()
            rel = card_id[5:]
            prefix = "mod::"
        else:
            root_dir = Path(self.store.config.get("sourceDir", "")).resolve()
            rel = card_id
            prefix = ""
        target = (root_dir / rel).resolve()
        try:
            target.relative_to(root_dir)
        except ValueError:
            return None, None, prefix
        return root_dir, target, prefix

    def get_library(self) -> dict[str, Any]:
        lib = scan_library(self.store)
        if self.store.config.get("achievementsEnabled", True):
            achs, updated_map, newly = compute_achievements(lib["cards"], self.store.config, self.store.achievements)
            if updated_map != self.store.achievements:
                self.store.achievements = updated_map
                self.store.save_achievements()
            lib["achievements"] = achs
            lib["newlyUnlocked"] = newly
        else:
            lib["achievements"] = []
            lib["newlyUnlocked"] = []
        return lib

    def reset_achievements(self) -> dict[str, Any]:
        self.store.achievements = {}
        self.store.save_achievements()
        return {"ok": True, "library": self.get_library()}

    def get_dir_signature(self) -> str:
        source_dir = Path(self.store.config.get("sourceDir", ""))
        if not source_dir.exists() or not source_dir.is_dir():
            return ""
        parts: list[str] = []
        try:
            for entry in sorted(source_dir.iterdir(), key=lambda p: p.name.lower()):
                if entry.is_file() and not entry.name.startswith("~$"):
                    st = entry.stat()
                    parts.append(f"{entry.name}|{st.st_mtime_ns}|{st.st_size}")
        except OSError:
            return ""
        return hashlib.md5("\n".join(parts).encode("utf-8")).hexdigest()

    def update_card(self, card_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "system", "kind", "displayName", "tags", "note", "starred", "customCover", "ripped", "history",
            "playStatus", "players", "duration", "era", "rating",
        }
        clean = {k: v for k, v in patch.items() if k in allowed}
        if "playStatus" in clean:
            st_val = str(clean["playStatus"] or "unplayed").strip()
            clean["playStatus"] = st_val if st_val in {"unplayed", "playing", "played_pl", "played_kp"} else "unplayed"
        for str_k in ("players", "duration", "era"):
            if str_k in clean:
                sv = str(clean[str_k] or "").strip()
                clean[str_k] = sv if sv else None
        if "rating" in clean:
            try:
                rv = max(0, min(5, int(clean["rating"] or 0)))
                clean["rating"] = rv if rv > 0 else None
            except Exception:
                clean["rating"] = None
        # Clean tags list
        if "tags" in clean and isinstance(clean["tags"], list):
            seen = set()
            tags = []
            for t in clean["tags"]:
                s = str(t).strip()
                if s and s not in seen:
                    seen.add(s)
                    tags.append(s)
            clean["tags"] = tags
        if "displayName" in clean and isinstance(clean["displayName"], str) and not clean["displayName"].strip():
            clean["displayName"] = None
        if "note" in clean and isinstance(clean["note"], str) and not clean["note"].strip():
            clean["note"] = None
        if "ripped" in clean:
            clean["ripped"] = True if clean["ripped"] else None
            clean["status"] = None  # migrate away from legacy status field
        if "history" in clean:
            if isinstance(clean["history"], list):
                cleaned_h = []
                for item in clean["history"]:
                    if isinstance(item, dict) and str(item.get("module", "")).strip():
                        entry = {
                            "module": str(item.get("module", "")).strip(),
                            "date": str(item.get("date", "")).strip(),
                            "summary": str(item.get("summary", "")).strip(),
                        }
                        lid = str(item.get("logId", "") or "").strip()
                        if lid:
                            entry["logId"] = lid
                        cleaned_h.append(entry)
                clean["history"] = cleaned_h if cleaned_h else None
            else:
                clean["history"] = None

        self.store.update_card_meta(card_id, clean)
        return {"ok": True, "library": self.get_library()}

    def batch_update_cards(self, card_ids: list[str], patch: dict[str, Any]) -> dict[str, Any]:
        if not card_ids:
            return {"ok": False, "error": "未选中任何卡片"}
        changed = 0
        for cid in card_ids:
            cur = self.store.meta.get(cid, {}).copy()
            if "system" in patch:
                val = patch["system"]
                if val is None or (isinstance(val, str) and not val.strip()):
                    cur.pop("system", None)
                else:
                    cur["system"] = str(val).strip()
            if "kind" in patch and patch["kind"] in ("character", "template", "other"):
                cur["kind"] = patch["kind"]
            if "starred" in patch:
                cur["starred"] = bool(patch["starred"])
            if "ripped" in patch:
                if patch["ripped"]:
                    cur["ripped"] = True
                else:
                    cur.pop("ripped", None)
                cur.pop("status", None)
            if "addTags" in patch and isinstance(patch["addTags"], list):
                existing = list(cur.get("tags") or [])
                for t in patch["addTags"]:
                    s = str(t).strip()
                    if s and s not in existing:
                        existing.append(s)
                cur["tags"] = existing
            if "removeTags" in patch and isinstance(patch["removeTags"], list):
                rem = {str(t).strip() for t in patch["removeTags"]}
                existing = [t for t in (cur.get("tags") or []) if t not in rem]
                if existing:
                    cur["tags"] = existing
                else:
                    cur.pop("tags", None)
            if cur:
                self.store.meta[cid] = cur
            else:
                self.store.meta.pop(cid, None)
            changed += 1
        self.store.save_meta()
        return {"ok": True, "count": changed, "library": self.get_library()}

    def move_cards_to_bucket(self, card_ids: list[str], target_bucket: str) -> dict[str, Any]:
        if not card_ids:
            return {"ok": False, "error": "未选中任何文件"}
        bucket_map = {
            "cards": ("sourceDir", "", "人物卡"),
            "rulebooks": ("rulebookDir", "rb::", "规则书"),
            "logs": ("logDir", "log::", "跑团 Log"),
            "modules": ("moduleDir", "mod::", "跑团模组"),
        }
        if target_bucket not in bucket_map:
            return {"ok": False, "error": f"不支持的目标库：{target_bucket}"}
        dir_key, new_prefix, label = bucket_map[target_bucket]
        raw_dest = str(self.store.config.get(dir_key, "") or "").strip()
        if not raw_dest:
            return {"ok": False, "error": f"尚未在设置中配置「{label}」文件夹路径"}
        dest_dir = Path(raw_dest).resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)

        moved = 0
        errors: list[str] = []
        for cid in card_ids:
            _, src, _ = self._resolve_card_path(cid)
            if not src or not src.exists() or not src.is_file():
                errors.append(f"{cid}：文件不存在")
                continue
            try:
                if src.parent.resolve() == dest_dir:
                    continue
            except Exception:
                pass
            dst = _unique_dest_path(dest_dir, src.name)
            try:
                shutil.move(str(src), str(dst))
            except PermissionError:
                errors.append(f"{src.name}：文件可能正被其他软件占用")
                continue
            except Exception as exc:
                errors.append(f"{src.name}：{exc}")
                continue
            rel_posix = dst.relative_to(dest_dir).as_posix()
            new_id = f"{new_prefix}{rel_posix}" if new_prefix else dst.name
            self.store.rename_key(cid, new_id)
            if target_bucket != "cards":
                # Ensure card doesn't carry a stale character/template kind override
                self.store.update_card_meta(new_id, {"kind": None})
            moved += 1

        if moved == 0 and errors:
            return {"ok": False, "error": errors[0], "errors": errors}
        return {
            "ok": True,
            "moved": moved,
            "label": label,
            "errors": errors,
            "library": self.get_library(),
        }

    def export_card_png(self, card_id: str) -> dict[str, Any]:
        lib = scan_library(self.store)
        card = next((c for c in lib["cards"] if c["id"] == card_id), None)
        if not card:
            return {"ok": False, "error": "找不到该人物卡"}

        cover_file: Path | None = None
        cover_url = card.get("coverUrl") or ""
        if cover_url.startswith("/custom_covers/"):
            cover_file = self.store.data_dir / "custom_covers" / Path(cover_url).name
        elif cover_url.startswith("/thumbs/"):
            cover_file = self.store.data_dir / "cache" / "thumbs" / Path(cover_url).name

        out_dir_cfg = str(self.store.config.get("exportDir") or "").strip()
        out_dir = Path(out_dir_cfg) if out_dir_cfg else (APP_DIR / "output")
        profile = self.store.config.get("profile") or {}
        owner_name = str(profile.get("nickname") or "").strip()
        try:
            out_path = export_character_card_png(card, cover_file, out_dir, owner_name=owner_name)
            if self.store.config.get("openExportAfter", True):
                try:
                    subprocess.Popen(["explorer", f"/select,{out_path}"])
                except Exception:
                    pass
            return {"ok": True, "path": str(out_path), "fileName": out_path.name}
        except Exception as e:
            return {"ok": False, "error": f"导出失败：{e}"}

    def _build_preview_payload(self, png_path: Path) -> dict[str, Any]:
        raw = png_path.read_bytes()
        w, h = 0, 0
        try:
            with Image.open(io.BytesIO(raw)) as im:
                w, h = im.size
        except Exception:
            pass
        b64 = base64.b64encode(raw).decode("ascii")
        return {
            "ok": True,
            "dataUrl": f"data:image/png;base64,{b64}",
            "previewFile": png_path.name,
            "suggestedName": png_path.name,
            "width": w,
            "height": h,
            "sizeKB": max(1, round(len(raw) / 1024)),
        }

    def preview_card_png(self, card_id: str) -> dict[str, Any]:
        lib = scan_library(self.store)
        card = next((c for c in lib["cards"] if c["id"] == card_id), None)
        if not card:
            return {"ok": False, "error": "找不到该人物卡"}

        cover_file: Path | None = None
        cover_url = card.get("coverUrl") or ""
        if cover_url.startswith("/custom_covers/"):
            cover_file = self.store.data_dir / "custom_covers" / Path(cover_url).name
        elif cover_url.startswith("/thumbs/"):
            cover_file = self.store.data_dir / "cache" / "thumbs" / Path(cover_url).name

        preview_dir = self.store.data_dir / "cache" / "export_preview"
        preview_dir.mkdir(parents=True, exist_ok=True)
        for old in preview_dir.glob("*.png"):
            try:
                old.unlink()
            except Exception:
                pass

        profile = self.store.config.get("profile") or {}
        owner_name = str(profile.get("nickname") or "").strip()
        try:
            out_path = export_character_card_png(card, cover_file, preview_dir, owner_name=owner_name)
            return self._build_preview_payload(out_path)
        except Exception as e:
            return {"ok": False, "error": f"生成预览失败：{e}"}

    def preview_pl_card_png(self) -> dict[str, Any]:
        lib = scan_library(self.store)
        prof = dict(self.store.config.get("profile") or {})
        av_url = str(prof.get("avatar") or "")
        av_file = None
        if av_url.startswith("/custom_covers/"):
            av_file = self.store.data_dir / "custom_covers" / Path(av_url).name
        elif (RESOURCE_DIR / "icon.png").exists():
            av_file = RESOURCE_DIR / "icon.png"

        preview_dir = self.store.data_dir / "cache" / "export_preview"
        preview_dir.mkdir(parents=True, exist_ok=True)
        for old in preview_dir.glob("*.png"):
            try:
                old.unlink()
            except Exception:
                pass
        try:
            out_path = export_pl_profile_png(prof, lib["stats"], av_file, preview_dir)
            return self._build_preview_payload(out_path)
        except Exception as e:
            return {"ok": False, "error": f"生成名片预览失败：{e}"}

    def confirm_save_preview_png(self, preview_file: str, mode: str = "default") -> dict[str, Any]:
        preview_dir = (self.store.data_dir / "cache" / "export_preview").resolve()
        src = (preview_dir / Path(str(preview_file or "")).name).resolve()
        try:
            src.relative_to(preview_dir)
        except ValueError:
            return {"ok": False, "error": "非法预览文件路径"}
        if not src.is_file():
            return {"ok": False, "error": "预览图片已失效，请重新生成"}

        if mode == "save_as":
            if not self._window:
                return {"ok": False, "error": "窗口未就绪"}
            out_dir_cfg = str(self.store.config.get("exportDir") or "").strip()
            init_dir = str(Path(out_dir_cfg)) if out_dir_cfg else str(APP_DIR / "output")
            Path(init_dir).mkdir(parents=True, exist_ok=True)
            picked = self._window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=init_dir,
                save_filename=src.name,
                file_types=("PNG 图片 (*.png)",),
            )
            if not picked:
                return {"ok": False, "cancelled": True}
            target_str = picked[0] if isinstance(picked, (list, tuple)) else str(picked)
            dst = Path(target_str)
            if dst.suffix.lower() != ".png":
                dst = dst.with_suffix(".png")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        else:
            out_dir_cfg = str(self.store.config.get("exportDir") or "").strip()
            out_dir = Path(out_dir_cfg) if out_dir_cfg else (APP_DIR / "output")
            out_dir.mkdir(parents=True, exist_ok=True)
            dst = out_dir / src.name
            idx = 2
            while dst.exists():
                dst = out_dir / f"{src.stem} ({idx}){src.suffix}"
                idx += 1
            shutil.copy2(src, dst)

        if self.store.config.get("openExportAfter", True):
            try:
                subprocess.Popen(["explorer", f"/select,{dst}"])
            except Exception:
                pass
        return {"ok": True, "path": str(dst), "fileName": dst.name}

    def rename_file(self, card_id: str, new_stem: str, sync_display_name: bool = True) -> dict[str, Any]:
        root_dir, src, prefix = self._resolve_card_path(card_id)
        if not root_dir or not src:
            return {"ok": False, "error": "非法文件路径"}
        if not src.exists():
            return {"ok": False, "error": f"文件不存在：{card_id}"}

        clean_stem = new_stem.strip()
        if not clean_stem:
            return {"ok": False, "error": "文件名不能为空"}
        if any(ch in clean_stem for ch in '<>:"/\\|?*'):
            return {"ok": False, "error": '文件名不能包含 <>:"/\\|?* 等字符'}

        new_name = f"{clean_stem}{src.suffix}"
        if new_name == src.name:
            if sync_display_name:
                self.store.update_card_meta(card_id, {"displayName": clean_stem})
            return {"ok": True, "newId": card_id, "library": self.get_library()}

        dst = (src.parent / new_name).resolve()
        if dst.exists() and dst.name.lower() != src.name.lower():
            return {"ok": False, "error": f"已存在同名文件：{new_name}"}

        try:
            src.rename(dst)
        except PermissionError:
            return {"ok": False, "error": "文件可能正在被 WPS / Excel / Word 打开，请先关闭后再重命名"}
        except Exception as e:
            return {"ok": False, "error": f"重命名失败：{e}"}

        new_id = f"{prefix}{dst.relative_to(root_dir).as_posix()}" if prefix else dst.name
        self.store.rename_key(card_id, new_id)
        if sync_display_name:
            self.store.update_card_meta(new_id, {"displayName": clean_stem})
        return {"ok": True, "newId": new_id, "library": self.get_library()}

    def duplicate_file(self, card_id: str) -> dict[str, Any]:
        root_dir, src, prefix = self._resolve_card_path(card_id)
        if not root_dir or not src:
            return {"ok": False, "error": "非法文件路径"}
        if not src.exists():
            return {"ok": False, "error": f"文件不存在：{card_id}"}

        stem = src.stem
        suffix = src.suffix
        dst = src.parent / f"{stem}_副本{suffix}"
        idx = 2
        while dst.exists():
            dst = src.parent / f"{stem}_副本{idx}{suffix}"
            idx += 1

        try:
            shutil.copy2(src, dst)
        except Exception as e:
            return {"ok": False, "error": f"复制失败：{e}"}

        new_id = f"{prefix}{dst.relative_to(root_dir).as_posix()}" if prefix else dst.name
        old_meta = self.store.get_card_meta(card_id)
        if old_meta:
            copied = old_meta.copy()
            if copied.get("displayName"):
                copied["displayName"] = f"{copied['displayName']} (副本)"
            self.store.update_card_meta(new_id, copied)

        return {"ok": True, "newId": new_id, "library": self.get_library()}

    def delete_files(self, card_ids: list[str]) -> dict[str, Any]:
        if not card_ids:
            return {"ok": False, "error": "未选中任何文件"}
        targets: list[tuple[str, Path]] = []
        for cid in card_ids:
            root_dir, p, _ = self._resolve_card_path(cid)
            if not root_dir or not p:
                return {"ok": False, "error": f"非法路径：{cid}"}
            if p.exists() and p.is_file():
                targets.append((cid, p))

        if not targets:
            return {"ok": False, "error": "目标文件不存在"}

        ok, err = send_to_recycle_bin([p for _, p in targets])
        if not ok:
            return {"ok": False, "error": err}

        meta_dirty = False
        cache_dirty = False
        for cid, _ in targets:
            if cid in self.store.meta:
                self.store.meta.pop(cid, None)
                meta_dirty = True
            if cid in self.store.parse_cache:
                self.store.parse_cache.pop(cid, None)
                cache_dirty = True
        if meta_dirty:
            self.store.save_meta()
        if cache_dirty:
            self.store.save_parse_cache()

        return {"ok": True, "count": len(targets), "library": self.get_library()}

    def import_files(self, bucket: str = "cards") -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        if bucket == "rulebooks":
            dir_key = "rulebookDir"
            file_types = (
                "规则书文档 (*.pdf;*.docx;*.doc;*.xlsx;*.xls;*.txt;*.md;*.epub)",
                "所有文件 (*.*)",
            )
        elif bucket == "logs":
            dir_key = "logDir"
            file_types = (
                "跑团 Log 文件 (*.txt;*.md;*.docx;*.html;*.htm;*.log)",
                "所有文件 (*.*)",
            )
        elif bucket == "modules":
            dir_key = "moduleDir"
            file_types = (
                "跑团模组与剧本 (*.pdf;*.docx;*.doc;*.txt;*.md;*.epub;*.zip;*.rar;*.7z)",
                "所有文件 (*.*)",
            )
        else:
            dir_key = "sourceDir"
            file_types = (
                "人物卡与文档 (*.xlsx;*.xls;*.docx;*.doc;*.pdf;*.txt;*.md;*.png;*.jpg;*.jpeg;*.webp)",
                "所有文件 (*.*)",
            )
        target_dir = Path(self.store.config.get(dir_key, "")).resolve()
        target_dir.mkdir(parents=True, exist_ok=True)

        try:
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=True,
                file_types=file_types,
            )
        except Exception:
            result = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=True,
                file_types=file_types,
            )
        if not result:
            return {"ok": False, "cancelled": True}

        imported: list[str] = []
        for raw_path in result:
            src = Path(raw_path).resolve()
            if not src.exists() or not src.is_file():
                continue
            dst = target_dir / src.name
            if src == dst:
                continue
            idx = 1
            while dst.exists():
                dst = target_dir / f"{src.stem}_{idx}{src.suffix}"
                idx += 1
            try:
                shutil.copy2(src, dst)
                imported.append(dst.name)
            except Exception:
                continue

        return {"ok": True, "count": len(imported), "imported": imported, "library": self.get_library()}

    def create_log_from_text(self, title: str, system_name: str, content: str) -> dict[str, Any]:
        log_dir = Path(self.store.config.get("logDir", "")).resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
        clean_title = title.strip()
        if not clean_title:
            return {"ok": False, "error": "请输入跑团 Log 标题 / 模组名"}
        if any(ch in clean_title for ch in '<>:"/\\|?*'):
            return {"ok": False, "error": '文件名不能包含 <>:"/\\|?* 等字符'}
        if not content.strip():
            return {"ok": False, "error": "请先粘贴跑团 Log 内容"}

        sys_clean = system_name.strip()
        stem = f"{sys_clean}——{clean_title}" if sys_clean and "——" not in clean_title else clean_title
        if not stem.lower().endswith((".txt", ".md")):
            fname = f"{stem}.txt"
        else:
            fname = stem

        dst = log_dir / fname
        idx = 2
        while dst.exists():
            dst = log_dir / f"{Path(fname).stem}_{idx}{Path(fname).suffix}"
            idx += 1

        try:
            dst.write_text(content, encoding="utf-8")
        except Exception as e:
            return {"ok": False, "error": f"保存 Log 失败：{e}"}

        card_id = f"log::{dst.name}"
        self.store.update_card_meta(card_id, {"system": sys_clean or None, "displayName": clean_title})
        return {"ok": True, "newId": card_id, "fileName": dst.name, "library": self.get_library()}

    def read_log_colored(self, card_id: str) -> dict[str, Any]:
        _, target, _ = self._resolve_card_path(card_id)
        if not target or not target.exists():
            return {"ok": False, "error": "找不到该 Log 文件"}
        try:
            raw = read_log_raw_text(target)
            parsed = parse_log_entries(raw)
            return {
                "ok": True,
                "fileName": target.name,
                "title": target.stem,
                **parsed,
            }
        except Exception as e:
            return {"ok": False, "error": f"解析 Log 失败：{e}"}

    def export_log_html(self, card_id: str, hide_ooc: bool = False) -> dict[str, Any]:
        _, target, _ = self._resolve_card_path(card_id)
        if not target or not target.exists():
            return {"ok": False, "error": "找不到该 Log 文件"}
        try:
            raw = read_log_raw_text(target)
            parsed = parse_log_entries(raw)
            out_dir_cfg = str(self.store.config.get("exportDir") or "").strip()
            out_dir = Path(out_dir_cfg) if out_dir_cfg else (APP_DIR / "output")
            out_path = export_colored_log_html(target.stem, parsed, out_dir, hide_ooc=hide_ooc)
            if self.store.config.get("openExportAfter", True):
                try:
                    subprocess.Popen(["explorer", f"/select,{out_path}"])
                except Exception:
                    pass
            return {"ok": True, "fileName": out_path.name, "path": str(out_path)}
        except Exception as e:
            return {"ok": False, "error": f"导出染色 HTML 失败：{e}"}

    def read_text_file(self, card_id: str) -> dict[str, Any]:
        _, target, _ = self._resolve_card_path(card_id)
        if not target or not target.exists():
            return {"ok": False, "error": "文件不存在"}
        if target.suffix.lower() not in TEXT_EXTS:
            return {"ok": False, "error": "仅支持在线编辑文本文件 (.txt/.md)"}
        raw = target.read_bytes()
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return {"ok": True, "content": raw.decode(enc), "fileName": target.name}
            except UnicodeDecodeError:
                continue
        return {"ok": True, "content": raw.decode("utf-8", errors="replace"), "fileName": target.name}

    def save_text_file(self, card_id: str, content: str) -> dict[str, Any]:
        _, target, _ = self._resolve_card_path(card_id)
        if not target:
            return {"ok": False, "error": "非法路径"}
        if target.suffix.lower() not in TEXT_EXTS:
            return {"ok": False, "error": "仅支持保存文本文件 (.txt/.md)"}
        try:
            target.write_text(content, encoding="utf-8")
            return {"ok": True, "library": self.get_library()}
        except Exception as e:
            return {"ok": False, "error": f"保存失败：{e}"}

    def create_text_file(self, title: str, content: str = "") -> dict[str, Any]:
        source_dir = Path(self.store.config.get("sourceDir", "")).resolve()
        clean = title.strip()
        if not clean:
            return {"ok": False, "error": "请输入文件名"}
        if any(ch in clean for ch in '<>:"/\\|?*'):
            return {"ok": False, "error": '文件名不能包含 <>:"/\\|?* 等字符'}
        if not clean.lower().endswith((".txt", ".md")):
            clean += ".txt"
        dst = source_dir / clean
        if dst.exists():
            return {"ok": False, "error": f"已存在同名文件：{clean}"}
        try:
            dst.write_text(content, encoding="utf-8")
            return {"ok": True, "newId": dst.name, "library": self.get_library()}
        except Exception as e:
            return {"ok": False, "error": f"创建失败：{e}"}

    def reset_card_meta(self, card_id: str) -> dict[str, Any]:
        self.store.meta.pop(card_id, None)
        self.store.save_meta()
        return {"ok": True, "library": self.get_library()}

    def open_file(self, card_id: str) -> dict[str, Any]:
        _, target, _ = self._resolve_card_path(card_id)
        if not target or not target.exists():
            return {"ok": False, "error": f"文件不存在：{card_id}"}
        try:
            os.startfile(str(target))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def reveal_file(self, card_id: str) -> dict[str, Any]:
        _, target, _ = self._resolve_card_path(card_id)
        if not target or not target.exists():
            return {"ok": False, "error": f"文件不存在：{card_id}"}
        try:
            subprocess.Popen(["explorer", f"/select,{target}"])
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_source_dir(self) -> dict[str, Any]:
        source_dir = Path(self.store.config.get("sourceDir", ""))
        if not source_dir.exists():
            return {"ok": False, "error": f"目录不存在：{source_dir}"}
        try:
            os.startfile(str(source_dir))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def create_from_template(
        self,
        template_id: str,
        character_name: str,
        system_name: str,
        open_after: bool = True,
    ) -> dict[str, Any]:
        source_dir = Path(self.store.config.get("sourceDir", ""))
        src = (source_dir / template_id).resolve()
        if not src.exists():
            return {"ok": False, "error": "找不到选中的空白模板文件"}

        char_clean = character_name.strip()
        if not char_clean:
            return {"ok": False, "error": "请输入角色名"}

        # Sanitize Windows forbidden filename chars
        for ch in '<>:"/\\|?*':
            char_clean = char_clean.replace(ch, "_")

        prefix = system_name.strip()
        for ch in '<>:"/\\|?*':
            prefix = prefix.replace(ch, "_")

        new_stem = f"{prefix}——{char_clean}" if prefix else char_clean
        dst = source_dir / f"{new_stem}{src.suffix}"
        if dst.exists():
            return {"ok": False, "error": f"已存在同名文件：{dst.name}"}

        try:
            shutil.copy2(src, dst)
        except Exception as e:
            return {"ok": False, "error": f"复制模板失败：{e}"}

        # Save metadata so it immediately shows under the chosen system & as character
        self.store.update_card_meta(
            dst.name,
            {
                "system": system_name.strip() or None,
                "kind": "character",
                "displayName": char_clean,
            },
        )

        if open_after:
            try:
                os.startfile(str(dst))
            except Exception:
                pass

        return {"ok": True, "newId": dst.name, "library": self.get_library()}

    def pick_cover_image(self, card_id: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        art_dir = self.store.config.get("artDir", "")
        initial_dir = art_dir if art_dir and Path(art_dir).exists() else self.store.config.get("sourceDir", "")
        try:
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                directory=initial_dir,
                allow_multiple=False,
                file_types=("图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",),
            )
        except Exception:
            result = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=initial_dir,
                allow_multiple=False,
                file_types=("图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",),
            )
        if not result:
            return {"ok": False, "cancelled": True}

        chosen = Path(result[0])
        if not chosen.exists():
            return {"ok": False, "error": "所选图片不存在"}

        try:
            cover_hash = hashlib.md5(f"{card_id}|{chosen}|{chosen.stat().st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
            out_name = f"{cover_hash}.webp"
            out_path = self.store.data_dir / "custom_covers" / out_name
            with Image.open(chosen) as img:
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGBA")
                    bg = Image.new("RGB", img.size, (26, 29, 36))
                    bg.paste(img, mask=img.split()[-1])
                    img = bg
                else:
                    img = img.convert("RGB")
                img.thumbnail((640, 640), Image.Resampling.LANCZOS)
                img.save(out_path, format="WEBP", quality=86)

            self.store.update_card_meta(card_id, {"customCover": out_name})
            return {"ok": True, "library": self.get_library()}
        except Exception as e:
            return {"ok": False, "error": f"处理封面失败：{e}"}

    def clear_cover_image(self, card_id: str) -> dict[str, Any]:
        self.store.update_card_meta(card_id, {"customCover": None})
        return {"ok": True, "library": self.get_library()}

    def list_art_images(self, query: str = "") -> dict[str, Any]:
        art_root = Path(self.store.config.get("artDir", ""))
        if not art_root.exists() or not art_root.is_dir():
            return {"ok": False, "items": [], "error": f"图库目录不存在：{art_root}"}
        q = query.strip().lower()
        items: list[dict[str, str]] = []
        for p in sorted(art_root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
                continue
            rel = p.relative_to(art_root).as_posix()
            if q and q not in rel.lower():
                continue
            items.append({
                "rel": rel,
                "name": p.stem,
                "folder": p.parent.name if p.parent != art_root else "根目录",
                "url": "/art/" + urllib.parse.quote(rel),
            })
            if len(items) >= 120:
                break
        return {"ok": True, "items": items, "artDir": str(art_root)}

    def set_art_cover(self, card_id: str, rel_path: str) -> dict[str, Any]:
        art_root = Path(self.store.config.get("artDir", "")).resolve()
        target = (art_root / rel_path).resolve()
        try:
            target.relative_to(art_root)
        except ValueError:
            return {"ok": False, "error": "非法图片路径"}
        if not target.exists():
            return {"ok": False, "error": "图片不存在"}
        try:
            cover_hash = hashlib.md5(f"{card_id}|{target}|{target.stat().st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
            out_name = f"{cover_hash}.webp"
            out_path = self.store.data_dir / "custom_covers" / out_name
            with Image.open(target) as img:
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGBA")
                    bg = Image.new("RGB", img.size, (26, 29, 36))
                    bg.paste(img, mask=img.split()[-1])
                    img = bg
                else:
                    img = img.convert("RGB")
                img.thumbnail((640, 640), Image.Resampling.LANCZOS)
                img.save(out_path, format="WEBP", quality=86)
            self.store.update_card_meta(card_id, {"customCover": out_name})
            return {"ok": True, "library": self.get_library()}
        except Exception as e:
            return {"ok": False, "error": f"应用封面失败：{e}"}

    def list_embedded_images(self, card_id: str) -> dict[str, Any]:
        source_dir = Path(self.store.config.get("sourceDir", "")).resolve()
        target = (source_dir / card_id).resolve()
        try:
            target.relative_to(source_dir)
        except ValueError:
            return {"ok": False, "items": [], "error": "非法路径"}
        if not target.exists():
            return {"ok": False, "items": [], "error": "文件不存在"}
        ext = target.suffix.lower()
        if ext not in {".xlsx", ".docx"}:
            return {"ok": False, "items": [], "error": "仅 .xlsx / .docx 文件支持提取卡内图片"}

        prefix = "/media/" if ext == ".xlsx" else "word/media/"
        items: list[dict[str, Any]] = []
        try:
            with zipfile.ZipFile(target, "r") as z:
                for info in z.infolist():
                    low = info.filename.lower()
                    if prefix not in low or not any(low.endswith(e) for e in IMAGE_EXTS):
                        continue
                    if info.file_size < 1024:
                        continue
                    try:
                        raw = safe_zip_read(z, info.filename)
                        with Image.open(io.BytesIO(raw)) as img:
                            w, h = img.size
                    except Exception:
                        continue
                    items.append({
                        "mediaPath": info.filename,
                        "name": Path(info.filename).name,
                        "width": w,
                        "height": h,
                        "size": info.file_size,
                        "url": "/embedded/" + urllib.parse.quote(card_id) + "/" + urllib.parse.quote(info.filename),
                    })
        except Exception as e:
            return {"ok": False, "items": [], "error": f"读取文件失败：{e}"}

        items.sort(key=lambda x: (-x["size"], x["name"]))
        return {"ok": True, "items": items, "fileName": target.name}

    def set_embedded_cover(self, card_id: str, media_path: str) -> dict[str, Any]:
        source_dir = Path(self.store.config.get("sourceDir", "")).resolve()
        target = (source_dir / card_id).resolve()
        try:
            target.relative_to(source_dir)
        except ValueError:
            return {"ok": False, "error": "非法路径"}
        if not target.exists():
            return {"ok": False, "error": "文件不存在"}
        try:
            with zipfile.ZipFile(target, "r") as z:
                if media_path not in z.namelist():
                    return {"ok": False, "error": "找不到该内嵌图片"}
                raw = safe_zip_read(z, media_path)
            cover_hash = hashlib.md5(f"{card_id}|emb|{media_path}|{len(raw)}".encode("utf-8")).hexdigest()[:16]
            out_name = f"{cover_hash}.webp"
            out_path = self.store.data_dir / "custom_covers" / out_name
            with Image.open(io.BytesIO(raw)) as img:
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGBA")
                    bg = Image.new("RGB", img.size, (26, 29, 36))
                    bg.paste(img, mask=img.split()[-1])
                    img = bg
                else:
                    img = img.convert("RGB")
                img.thumbnail((640, 640), Image.Resampling.LANCZOS)
                img.save(out_path, format="WEBP", quality=86)
            self.store.update_card_meta(card_id, {"customCover": out_name})
            return {"ok": True, "library": self.get_library()}
        except Exception as e:
            return {"ok": False, "error": f"设置封面失败：{e}"}

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        self.store.update_config(patch)
        return {"ok": True, "library": self.get_library()}

    def update_profile(self, profile_patch: dict[str, Any]) -> dict[str, Any]:
        cur = dict(self.store.config.get("profile") or {})
        if isinstance(profile_patch, dict):
            for k in ("nickname", "bio", "since", "roleTendency", "ripAttitude", "avoidNote"):
                if k in profile_patch:
                    cur[k] = str(profile_patch[k] or "").strip()
            for k in ("formats", "platforms", "schedule", "focus"):
                if k in profile_patch and isinstance(profile_patch[k], list):
                    cur[k] = [str(x).strip() for x in profile_patch[k] if str(x).strip()]
        if not cur.get("nickname"):
            cur["nickname"] = "调查员"
        self.store.update_config({"profile": cur})
        return {"ok": True, "profile": cur, "library": self.get_library()}

    def export_pl_card_png(self) -> dict[str, Any]:
        lib = scan_library(self.store)
        prof = dict(self.store.config.get("profile") or {})
        av_url = str(prof.get("avatar") or "")
        av_file = None
        if av_url.startswith("/custom_covers/"):
            av_file = self.store.data_dir / "custom_covers" / Path(av_url).name
        elif (RESOURCE_DIR / "icon.png").exists():
            av_file = RESOURCE_DIR / "icon.png"

        out_dir_cfg = str(self.store.config.get("exportDir") or "").strip()
        out_dir = Path(out_dir_cfg) if out_dir_cfg else (APP_DIR / "output")
        try:
            out_path = export_pl_profile_png(prof, lib["stats"], av_file, out_dir)
            if self.store.config.get("openExportAfter", True):
                try:
                    subprocess.Popen(["explorer", f"/select,{out_path}"])
                except Exception:
                    pass
            return {"ok": True, "path": str(out_path), "fileName": out_path.name}
        except Exception as e:
            return {"ok": False, "error": f"导出名片失败：{e}"}

    def pick_avatar_image(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        art_dir = self.store.config.get("artDir", "")
        initial_dir = art_dir if art_dir and Path(art_dir).exists() else self.store.config.get("sourceDir", "")
        try:
            result = self._window.create_file_dialog(
                webview.FileDialog.OPEN,
                directory=initial_dir,
                allow_multiple=False,
                file_types=("图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",),
            )
        except Exception:
            result = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=initial_dir,
                allow_multiple=False,
                file_types=("图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",),
            )
        if not result:
            return {"ok": False, "cancelled": True}
        chosen = Path(result[0])
        if not chosen.exists():
            return {"ok": False, "error": "所选图片不存在"}
        try:
            h = hashlib.md5(f"avatar|{chosen}|{chosen.stat().st_mtime_ns}".encode("utf-8")).hexdigest()[:12]
            out_name = f"profile_avatar_{h}.webp"
            out_path = self.store.data_dir / "custom_covers" / out_name
            with Image.open(chosen) as img:
                img = img.convert("RGBA")
                side = min(img.width, img.height)
                left = (img.width - side) // 2
                top = (img.height - side) // 2
                img = img.crop((left, top, left + side, top + side)).resize((256, 256), Image.Resampling.LANCZOS)
                bg = Image.new("RGB", (256, 256), (26, 29, 36))
                bg.paste(img, mask=img.split()[-1])
                bg.save(out_path, format="WEBP", quality=88)
            cur = dict(self.store.config.get("profile") or {})
            cur["avatar"] = f"/custom_covers/{out_name}"
            self.store.update_config({"profile": cur})
            return {"ok": True, "profile": cur, "library": self.get_library()}
        except Exception as e:
            return {"ok": False, "error": f"设置头像失败：{e}"}

    def clear_avatar(self) -> dict[str, Any]:
        cur = dict(self.store.config.get("profile") or {})
        cur["avatar"] = None
        self.store.update_config({"profile": cur})
        return {"ok": True, "profile": cur, "library": self.get_library()}

    def pick_directory(self, config_key: str) -> dict[str, Any]:
        if config_key not in {"sourceDir", "rulebookDir", "logDir", "moduleDir", "artDir", "exportDir"}:
            return {"ok": False, "error": "不支持的配置项"}
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        cur_val = str(self.store.config.get(config_key) or "")
        init_dir = cur_val if cur_val and Path(cur_val).exists() else str(APP_DIR)
        try:
            result = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=init_dir)
        except Exception:
            result = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=init_dir)
        if not result:
            return {"ok": False, "cancelled": True}
        new_dir = str(Path(result[0]))
        self.store.update_config({config_key: new_dir})
        return {"ok": True, "dir": new_dir, "library": self.get_library()}

    def open_directory(self, which: str) -> dict[str, Any]:
        if which == "data":
            target = self.store.data_dir
        elif which == "export":
            cfg = str(self.store.config.get("exportDir") or "").strip()
            target = Path(cfg) if cfg else (APP_DIR / "output")
            target.mkdir(parents=True, exist_ok=True)
        elif which in {"sourceDir", "rulebookDir", "logDir", "moduleDir", "artDir"}:
            target = Path(str(self.store.config.get(which) or ""))
            if which in {"logDir", "moduleDir"}:
                target.mkdir(parents=True, exist_ok=True)
        else:
            return {"ok": False, "error": "未知目录"}
        if not target.exists():
            return {"ok": False, "error": f"目录不存在：{target}"}
        try:
            os.startfile(str(target))
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def clear_parse_cache(self) -> dict[str, Any]:
        self.store.parse_cache.clear()
        self.store.save_parse_cache()
        thumb_dir = self.store.data_dir / "cache" / "thumbs"
        if thumb_dir.exists():
            for f in thumb_dir.iterdir():
                if f.is_file():
                    try:
                        f.unlink()
                    except Exception:
                        pass
        return {"ok": True, "library": self.get_library()}

    def pick_source_dir(self) -> dict[str, Any]:
        return self.pick_directory("sourceDir")

    def add_custom_system(self, name: str) -> dict[str, Any]:
        clean = name.strip()
        if not clean:
            return {"ok": False, "error": "分类名不能为空"}
        cur = list(self.store.config.get("customSystems", []))
        if clean not in cur:
            cur.append(clean)
            self.store.update_config({"customSystems": cur})
        return {"ok": True, "library": self.get_library()}

    def find_duplicates(self) -> dict[str, Any]:
        import re as _re

        lib = scan_library(self.store)
        cards = lib.get("cards") or []

        # 1. Exact duplicates by file size -> SHA-256
        by_size: dict[int, list[tuple[dict[str, Any], Path]]] = {}
        resolved_all: list[tuple[dict[str, Any], Path]] = []
        for c in cards:
            _, fpath, _ = _resolve_card_file(self.store, c["id"])
            if not fpath or not fpath.is_file():
                continue
            resolved_all.append((c, fpath))
            sz = int(c.get("size") or fpath.stat().st_size)
            by_size.setdefault(sz, []).append((c, fpath))

        by_hash: dict[str, list[dict[str, Any]]] = {}
        for sz, group in by_size.items():
            if len(group) < 2:
                continue
            for c, fpath in group:
                try:
                    h = hashlib.sha256()
                    with fpath.open("rb") as fp:
                        for chunk in iter(lambda: fp.read(256 * 1024), b""):
                            h.update(chunk)
                    digest = h.hexdigest()
                    by_hash.setdefault(digest, []).append(c)
                except Exception:
                    continue

        exact_groups: list[dict[str, Any]] = []
        exact_id_to_group: dict[str, str] = {}
        for digest, items in by_hash.items():
            if len(items) < 2:
                continue
            items.sort(key=lambda x: (1 if x.get("starred") else 0, float(x.get("mtime") or 0), int(x.get("size") or 0)), reverse=True)
            for idx, it in enumerate(items):
                exact_id_to_group[it["id"]] = digest
            exact_groups.append({
                "key": digest[:12],
                "label": items[0].get("displayName") or items[0].get("fileName"),
                "items": [
                    {
                        "id": it["id"],
                        "displayName": it.get("displayName") or it.get("fileName"),
                        "fileName": it.get("fileName"),
                        "system": it.get("system") or "",
                        "kind": it.get("kind") or "",
                        "size": int(it.get("size") or 0),
                        "mtime": float(it.get("mtime") or 0),
                        "starred": bool(it.get("starred")),
                        "recommended": idx == 0,
                    }
                    for idx, it in enumerate(items)
                ],
            })
        exact_groups.sort(key=lambda g: len(g["items"]), reverse=True)

        # 2. Similar / multi-version duplicates by normalized name + system + kind
        def _norm_dup_name(c: dict[str, Any]) -> str:
            raw = str((c.get("parsed") or {}).get("name") or c.get("displayName") or Path(c.get("fileName") or "").stem)
            s = raw.strip().lower()
            # Strip rule prefixes
            s = _re.sub(r"^(coc7?|dnd|pf|红心杯|空想杯|胜率杯|无限|最终物语|赛博朋克|战锤)[—\-_\s]+", "", s)
            s = _re.sub(r"^(从者|御主|角色空白卡|人物卡|角色卡|空白卡|白卡)[—\-_\s]*", "", s)
            # Strip bracketed version notes & trailing copy markers
            s = _re.sub(r"[（(【\[][^）)】\]]*[）)】\]]", "", s)
            s = _re.sub(r"(一审调|一审平衡|一审|二审|三审|终版|新版|改|副本|pl空白|空白|未处理|copy|\d+)$", "", s.strip())
            s = _re.sub(r"[\s\-_—·・.]+", "", s)
            return s

        sim_buckets: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for c, _ in resolved_all:
            if c.get("kind") == "template":
                continue
            norm = _norm_dup_name(c)
            if len(norm) < 2:
                continue
            key = (str(c.get("kind") or ""), str(c.get("system") or ""), norm)
            sim_buckets.setdefault(key, []).append(c)

        similar_groups: list[dict[str, Any]] = []
        for (kind, sys_name, norm), items in sim_buckets.items():
            if len(items) < 2:
                continue
            # Skip if every item in this group is already in the exact same SHA-256 group
            exact_tags = {exact_id_to_group.get(it["id"]) for it in items}
            if len(exact_tags) == 1 and next(iter(exact_tags)) is not None:
                continue
            items.sort(key=lambda x: (1 if x.get("starred") else 0, float(x.get("mtime") or 0), int(x.get("size") or 0)), reverse=True)
            similar_groups.append({
                "key": f"{kind}:{sys_name}:{norm}",
                "label": f"{items[0].get('displayName') or norm}（{sys_name}）",
                "items": [
                    {
                        "id": it["id"],
                        "displayName": it.get("displayName") or it.get("fileName"),
                        "fileName": it.get("fileName"),
                        "system": it.get("system") or "",
                        "kind": it.get("kind") or "",
                        "size": int(it.get("size") or 0),
                        "mtime": float(it.get("mtime") or 0),
                        "starred": bool(it.get("starred")),
                        "recommended": idx == 0,
                    }
                    for idx, it in enumerate(items)
                ],
            })
        similar_groups.sort(key=lambda g: len(g["items"]), reverse=True)

        return {
            "ok": True,
            "exactGroups": exact_groups,
            "similarGroups": similar_groups,
            "scannedCount": len(resolved_all),
        }

    def merge_cards(self, primary_id: str, child_ids: list[str]) -> dict[str, Any]:
        primary_id = str(primary_id or "").strip()
        if not primary_id:
            return {"ok": False, "error": "缺少主卡 ID"}
        clean_children = [str(cid).strip() for cid in (child_ids or []) if str(cid).strip() and str(cid).strip() != primary_id]
        if not clean_children:
            return {"ok": False, "error": "至少需要选择 1 张要合并的副卡"}

        # Ensure primary itself is not marked mergedInto anything
        p_meta = dict(self.store.metadata.get(primary_id, {}))
        p_meta.pop("mergedInto", None)
        p_tags = list(p_meta.get("tags") or [])

        merged_count = 0
        for cid in clean_children:
            c_meta = dict(self.store.metadata.get(cid, {}))
            for t in c_meta.get("tags") or []:
                if t and t not in p_tags:
                    p_tags.append(t)
            if not p_meta.get("customCover") and c_meta.get("customCover"):
                p_meta["customCover"] = c_meta["customCover"]
            # Re-parent any existing sub-variants of cid to primary_id
            for oid, ometa in list(self.store.metadata.items()):
                if ometa.get("mergedInto") == cid:
                    self.store.update_card_meta(oid, {"mergedInto": primary_id})
            self.store.update_card_meta(cid, {"mergedInto": primary_id})
            merged_count += 1

        if p_tags:
            p_meta["tags"] = p_tags
        self.store.metadata[primary_id] = p_meta
        self.store.save_metadata()
        return {"ok": True, "mergedCount": merged_count, "library": self.get_library()}

    def unmerge_card(self, child_id: str) -> dict[str, Any]:
        child_id = str(child_id or "").strip()
        if not child_id:
            return {"ok": False, "error": "缺少卡片 ID"}
        meta = dict(self.store.metadata.get(child_id, {}))
        if "mergedInto" in meta:
            meta.pop("mergedInto", None)
            if meta:
                self.store.metadata[child_id] = meta
            else:
                self.store.metadata.pop(child_id, None)
            self.store.save_metadata()
        return {"ok": True, "library": self.get_library()}

    def set_primary_variant(self, current_primary_id: str, new_primary_id: str) -> dict[str, Any]:
        old_id = str(current_primary_id or "").strip()
        new_id = str(new_primary_id or "").strip()
        if not old_id or not new_id or old_id == new_id:
            return {"ok": False, "error": "参数无效"}
        old_meta = dict(self.store.metadata.get(old_id, {}))
        new_meta = dict(self.store.metadata.get(new_id, {}))
        new_meta.pop("mergedInto", None)
        # Preserve shared card metadata (displayName/tags/note/starred/ripped/history/customCover) on the new primary
        for k in ("displayName", "system", "tags", "note", "starred", "ripped", "history", "customCover"):
            if old_meta.get(k) and not new_meta.get(k):
                new_meta[k] = old_meta[k]
        self.store.metadata[new_id] = new_meta
        # Re-point all variants + old primary to new_id
        for oid, ometa in list(self.store.metadata.items()):
            if oid != new_id and ometa.get("mergedInto") == old_id:
                ometa["mergedInto"] = new_id
                self.store.metadata[oid] = ometa
        old_meta["mergedInto"] = new_id
        self.store.metadata[old_id] = old_meta
        self.store.save_metadata()
        return {"ok": True, "newPrimaryId": new_id, "library": self.get_library()}


def main() -> None:
    try:
        store = Store(DATA_DIR)
        plugin_mgr = PluginManager(PLUGINS_DIR, store, lambda cid: _resolve_card_file(store, cid))
        port = start_local_server(store, plugin_mgr)
        lan_mgr = LanServerManager(store, plugin_mgr)
        api = DesktopApi(store, lan_mgr, plugin_mgr)
        plugin_mgr.bind_api(api)

        w = int(store.config.get("windowWidth", 1360) or 1360)
        h = int(store.config.get("windowHeight", 860) or 860)
        w = max(960, min(w, 2560))
        h = max(620, min(h, 1600))

        window = webview.create_window(
            title="跑团人物卡管理器 · TRPG Card Box",
            url=f"http://127.0.0.1:{port}/index.html",
            js_api=api,
            width=w,
            height=h,
            min_size=(960, 620),
            background_color="#14161c",
        )

        def on_closing() -> None:
            try:
                lan_mgr.stop()
            except Exception:
                pass
            try:
                cw, ch = int(window.width), int(window.height)
                if cw >= 960 and ch >= 620:
                    store.update_config({"windowWidth": cw, "windowHeight": ch})
            except Exception:
                pass

        window.events.closing += on_closing
        api.bind_window(window)
        icon_path = RESOURCE_DIR / "icon.ico"
        webview.start(debug=False, icon=str(icon_path) if icon_path.exists() else None)
    except Exception:
        import traceback
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "crash.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
