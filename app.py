import ctypes
from ctypes import wintypes
import hashlib
import io
import mimetypes
import os
import shutil
import socket
import subprocess
import sys
import threading
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import webview
from PIL import Image

from core.achievements import compute_achievements
from core.exporter import export_character_card_png, export_pl_profile_png
from core.log_reader import export_colored_log_html, parse_log_entries, read_log_raw_text
from core.parser import safe_zip_read
from core.scanner import scan_library
from core.store import Store

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR

WEB_DIR = RESOURCE_DIR / "web"
DATA_DIR = APP_DIR / "data"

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


def start_local_server(store: Store) -> int:
    port = find_free_port()
    thumb_dir = store.data_dir / "cache" / "thumbs"
    custom_dir = store.data_dir / "custom_covers"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _serve_file(self, file_path: Path, cache_control: str = "no-cache") -> None:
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
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            raw_path = urllib.parse.unquote(parsed.path)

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
                art_root = Path(store.config.get("artDir", "")).resolve()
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
                if card_id.startswith("rb::"):
                    root_dir = Path(store.config.get("rulebookDir", "")).resolve()
                    rel_part = card_id[4:]
                elif card_id.startswith("log::"):
                    root_dir = Path(store.config.get("logDir", "")).resolve()
                    rel_part = card_id[5:]
                else:
                    root_dir = Path(store.config.get("sourceDir", "")).resolve()
                    rel_part = card_id
                target = (root_dir / rel_part).resolve()
                try:
                    target.relative_to(root_dir)
                except ValueError:
                    self.send_error(403)
                    return
                if not target.exists() or target.suffix.lower() not in {".xlsx", ".docx"}:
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

            # Static files under web/
            rel = raw_path.lstrip("/")
            target = (WEB_DIR / rel).resolve()
            try:
                target.relative_to(WEB_DIR.resolve())
            except ValueError:
                self.send_error(403)
                return
            self._serve_file(target)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return port


class DesktopApi:
    def __init__(self, store: Store):
        self.store = store
        self._window: webview.Window | None = None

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
        allowed = {"system", "kind", "displayName", "tags", "note", "starred", "customCover", "ripped", "history"}
        clean = {k: v for k, v in patch.items() if k in allowed}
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
                        cleaned_h.append({
                            "module": str(item.get("module", "")).strip(),
                            "date": str(item.get("date", "")).strip(),
                            "summary": str(item.get("summary", "")).strip(),
                        })
                clean["history"] = cleaned_h if cleaned_h else None
            else:
                clean["history"] = None

        self.store.update_card_meta(card_id, clean)
        return {"ok": True, "library": scan_library(self.store)}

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
        return {"ok": True, "count": changed, "library": scan_library(self.store)}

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

    def rename_file(self, card_id: str, new_stem: str) -> dict[str, Any]:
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
            return {"ok": True, "newId": card_id, "library": scan_library(self.store)}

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
        return {"ok": True, "newId": new_id, "library": scan_library(self.store)}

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

        return {"ok": True, "newId": new_id, "library": scan_library(self.store)}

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

        return {"ok": True, "count": len(targets), "library": scan_library(self.store)}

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
            return {"ok": True, "library": scan_library(self.store)}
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
            return {"ok": True, "newId": dst.name, "library": scan_library(self.store)}
        except Exception as e:
            return {"ok": False, "error": f"创建失败：{e}"}

    def reset_card_meta(self, card_id: str) -> dict[str, Any]:
        self.store.meta.pop(card_id, None)
        self.store.save_meta()
        return {"ok": True, "library": scan_library(self.store)}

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

        return {"ok": True, "newId": dst.name, "library": scan_library(self.store)}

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
            return {"ok": True, "library": scan_library(self.store)}
        except Exception as e:
            return {"ok": False, "error": f"处理封面失败：{e}"}

    def clear_cover_image(self, card_id: str) -> dict[str, Any]:
        self.store.update_card_meta(card_id, {"customCover": None})
        return {"ok": True, "library": scan_library(self.store)}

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
            return {"ok": True, "library": scan_library(self.store)}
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
            return {"ok": True, "library": scan_library(self.store)}
        except Exception as e:
            return {"ok": False, "error": f"设置封面失败：{e}"}

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        self.store.update_config(patch)
        return {"ok": True, "library": scan_library(self.store)}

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
            return {"ok": True, "profile": cur, "library": scan_library(self.store)}
        except Exception as e:
            return {"ok": False, "error": f"设置头像失败：{e}"}

    def clear_avatar(self) -> dict[str, Any]:
        cur = dict(self.store.config.get("profile") or {})
        cur["avatar"] = None
        self.store.update_config({"profile": cur})
        return {"ok": True, "profile": cur, "library": scan_library(self.store)}

    def pick_directory(self, config_key: str) -> dict[str, Any]:
        if config_key not in {"sourceDir", "rulebookDir", "logDir", "artDir", "exportDir"}:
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
        return {"ok": True, "dir": new_dir, "library": scan_library(self.store)}

    def open_directory(self, which: str) -> dict[str, Any]:
        if which == "data":
            target = self.store.data_dir
        elif which == "export":
            cfg = str(self.store.config.get("exportDir") or "").strip()
            target = Path(cfg) if cfg else (APP_DIR / "output")
            target.mkdir(parents=True, exist_ok=True)
        elif which in {"sourceDir", "rulebookDir", "logDir", "artDir"}:
            target = Path(str(self.store.config.get(which) or ""))
            if which == "logDir":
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
        return {"ok": True, "library": scan_library(self.store)}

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
        return {"ok": True, "library": scan_library(self.store)}


def main() -> None:
    try:
        store = Store(DATA_DIR)
        port = start_local_server(store)
        api = DesktopApi(store)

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
