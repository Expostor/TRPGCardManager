import importlib.util
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable

from .store import Store

PLUGIN_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


class PluginContext:
    """Controlled context object passed to a plugin's backend.py handle() / resolve_media()."""

    def __init__(
        self,
        plugin_id: str,
        plugin_dir: Path,
        store: Store,
        api: Any,
        resolve_card_path: Callable[[str], tuple[Path | None, Path | None, str]],
    ):
        self.plugin_id = plugin_id
        self.plugin_dir = plugin_dir
        self.data_dir = store.data_dir / "plugins_data" / plugin_id
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = store
        self.api = api
        self.resolve_card_path = resolve_card_path


class PluginManager:
    def __init__(
        self,
        plugins_dir: Path,
        store: Store,
        resolve_card_path: Callable[[str], tuple[Path | None, Path | None, str]],
    ):
        self.plugins_dir = plugins_dir
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self.store = store
        self._resolve_card_path = resolve_card_path
        self._api: Any = None
        self._modules: dict[str, Any] = {}

    def bind_api(self, api: Any) -> None:
        self._api = api

    def _disabled_set(self) -> set[str]:
        raw = self.store.config.get("disabledPlugins", [])
        return {str(x) for x in raw} if isinstance(raw, list) else set()

    def _read_manifest(self, folder: Path) -> dict[str, Any] | None:
        manifest_path = folder / "plugin.json"
        if not manifest_path.exists() or not manifest_path.is_file():
            return None
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        pid = str(data.get("id") or folder.name).strip()
        if not PLUGIN_ID_RE.match(pid):
            return None
        entry = str(data.get("entry") or "").strip()
        style = str(data.get("style") or "").strip()
        backend = str(data.get("backend") or "").strip()
        return {
            "id": pid,
            "folder": folder.name,
            "path": str(folder),
            "name": str(data.get("name") or pid).strip(),
            "version": str(data.get("version") or "0.1.0").strip(),
            "author": str(data.get("author") or "").strip(),
            "description": str(data.get("description") or "").strip(),
            "entry": entry if (entry and (folder / entry).is_file()) else "",
            "style": style if (style and (folder / style).is_file()) else "",
            "backend": backend if (backend and (folder / backend).is_file()) else "",
            "permissions": list(data.get("permissions") or []) if isinstance(data.get("permissions"), list) else [],
        }

    def list_plugins(self, only_enabled: bool = False) -> list[dict[str, Any]]:
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        disabled = self._disabled_set()
        items: list[dict[str, Any]] = []
        for entry in sorted(self.plugins_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.name.startswith(".") or entry.name.startswith("_"):
                continue
            mf = self._read_manifest(entry)
            if not mf:
                continue
            enabled = mf["id"] not in disabled
            if only_enabled and not enabled:
                continue
            item = dict(mf)
            item.pop("path", None)
            item["enabled"] = enabled
            items.append(item)
        return items

    def _find_plugin_folder(self, plugin_id: str) -> tuple[Path | None, dict[str, Any] | None]:
        if not PLUGIN_ID_RE.match(plugin_id):
            return None, None
        for entry in self.plugins_dir.iterdir():
            if not entry.is_dir():
                continue
            mf = self._read_manifest(entry)
            if mf and mf["id"] == plugin_id:
                return entry, mf
        return None, None

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        folder, mf = self._find_plugin_folder(plugin_id)
        if not folder or not mf:
            return {"ok": False, "error": f"找不到插件：{plugin_id}"}
        disabled = self._disabled_set()
        if enabled:
            disabled.discard(plugin_id)
        else:
            disabled.add(plugin_id)
            self._modules.pop(plugin_id, None)
        self.store.update_config({"disabledPlugins": sorted(disabled)})
        return {"ok": True, "plugins": self.list_plugins()}

    def resolve_asset(self, plugin_id: str, rel_path: str) -> Path | None:
        folder, mf = self._find_plugin_folder(plugin_id)
        if not folder or not mf:
            return None
        if plugin_id in self._disabled_set():
            return None
        clean_rel = rel_path.lstrip("/\\")
        if not clean_rel:
            return None
        target = (folder / clean_rel).resolve()
        try:
            target.relative_to(folder.resolve())
        except ValueError:
            return None
        return target if target.is_file() else None

    def _load_backend_module(self, plugin_id: str) -> tuple[Any | None, PluginContext | None, str]:
        folder, mf = self._find_plugin_folder(plugin_id)
        if not folder or not mf:
            return None, None, f"找不到插件：{plugin_id}"
        if plugin_id in self._disabled_set():
            return None, None, f"插件 {plugin_id} 当前未启用"
        if not mf.get("backend"):
            return None, None, f"插件 {plugin_id} 未提供后端模块"
        backend_path = (folder / mf["backend"]).resolve()
        try:
            backend_path.relative_to(folder.resolve())
        except ValueError:
            return None, None, "非法的后端文件路径"
        if not backend_path.is_file():
            return None, None, "后端文件不存在"

        ctx = PluginContext(plugin_id, folder, self.store, self._api, self._resolve_card_path)
        mod = self._modules.get(plugin_id)
        if mod is None:
            mod_name = f"trpg_plugin_{re.sub(r'[^a-zA-Z0-9_]', '_', plugin_id)}"
            spec = importlib.util.spec_from_file_location(mod_name, str(backend_path))
            if not spec or not spec.loader:
                return None, None, "无法加载插件后端模块"
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            try:
                spec.loader.exec_module(mod)
            except Exception as exc:
                sys.modules.pop(mod_name, None)
                return None, None, f"插件后端初始化失败：{exc}"
            self._modules[plugin_id] = mod
        return mod, ctx, ""

    def call_backend(self, plugin_id: str, action: str, payload: Any = None) -> dict[str, Any]:
        mod, ctx, err = self._load_backend_module(plugin_id)
        if err or not mod or not ctx:
            return {"ok": False, "error": err or "加载失败"}
        handler = getattr(mod, "handle", None)
        if not callable(handler):
            return {"ok": False, "error": "插件后端缺少 handle(action, payload, ctx) 函数"}
        try:
            res = handler(str(action or ""), payload if payload is not None else {}, ctx)
            if isinstance(res, dict):
                res.setdefault("ok", True)
                return res
            return {"ok": True, "data": res}
        except Exception as exc:
            return {"ok": False, "error": f"插件执行异常：{exc}"}

    def resolve_media(self, plugin_id: str, subpath: str, query: dict[str, list[str]]) -> Path | None:
        mod, ctx, err = self._load_backend_module(plugin_id)
        if err or not mod or not ctx:
            return None
        resolver = getattr(mod, "resolve_media", None)
        if not callable(resolver):
            return None
        try:
            res = resolver(subpath, query, ctx)
            if not res:
                return None
            p = Path(res).resolve()
            return p if p.is_file() else None
        except Exception:
            return None

    def install_from_zip(self, zip_path: Path) -> dict[str, Any]:
        if not zip_path.exists() or not zip_path.is_file():
            return {"ok": False, "error": "找不到插件压缩包"}
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = [n for n in zf.namelist() if not n.startswith("__MACOSX/")]
                manifest_entry = None
                prefix = ""
                if "plugin.json" in names:
                    manifest_entry = "plugin.json"
                else:
                    for n in names:
                        parts = n.strip("/").split("/")
                        if len(parts) == 2 and parts[1] == "plugin.json":
                            manifest_entry = n
                            prefix = parts[0] + "/"
                            break
                if not manifest_entry:
                    return {"ok": False, "error": "压缩包内未找到 plugin.json 清单文件"}
                mf = json.loads(zf.read(manifest_entry).decode("utf-8"))
                pid = str(mf.get("id") or "").strip()
                if not PLUGIN_ID_RE.match(pid):
                    return {"ok": False, "error": f"plugin.json 中的插件 ID 不合法：{pid!r}"}

                dest_dir = (self.plugins_dir / pid).resolve()
                dest_dir.relative_to(self.plugins_dir.resolve())
                if dest_dir.exists():
                    self._modules.pop(pid, None)
                    shutil.rmtree(dest_dir)
                dest_dir.mkdir(parents=True, exist_ok=True)

                for n in names:
                    if prefix and not n.startswith(prefix):
                        continue
                    rel = n[len(prefix):] if prefix else n
                    if not rel or rel.endswith("/"):
                        continue
                    target = (dest_dir / rel).resolve()
                    try:
                        target.relative_to(dest_dir)
                    except ValueError:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zf.read(n))

            disabled = self._disabled_set()
            disabled.discard(pid)
            self.store.update_config({"disabledPlugins": sorted(disabled)})
            return {"ok": True, "pluginId": pid, "plugins": self.list_plugins()}
        except Exception as exc:
            return {"ok": False, "error": f"安装插件失败：{exc}"}

    def remove_plugin(self, plugin_id: str) -> dict[str, Any]:
        folder, mf = self._find_plugin_folder(plugin_id)
        if not folder or not mf:
            return {"ok": False, "error": f"找不到插件：{plugin_id}"}
        self._modules.pop(plugin_id, None)
        try:
            shutil.rmtree(folder)
        except Exception as exc:
            return {"ok": False, "error": f"卸载插件失败：{exc}"}
        disabled = self._disabled_set()
        disabled.discard(plugin_id)
        self.store.update_config({"disabledPlugins": sorted(disabled)})
        return {"ok": True, "plugins": self.list_plugins()}
