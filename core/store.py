import json
import os
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "sourceDir": "",
    "rulebookDir": "",
    "rulebookEnabled": True,
    "logDir": "",
    "logEnabled": True,
    "moduleDir": "",
    "moduleEnabled": True,
    "artDir": "",
    "exportDir": "",
    "showBackups": False,
    "autoWatch": True,
    "openExportAfter": True,
    "clickOutsideClose": True,
    "defaultKind": "character",
    "defaultView": "grid",
    "customSystems": [],
    "windowWidth": 1360,
    "windowHeight": 860,
    "profile": {
        "nickname": "调查员",
        "bio": "多规则跑团档案馆",
        "avatar": None,
        "since": "",
        "roleTendency": "PL为主",
        "formats": ["文字"],
        "platforms": ["QQ"],
        "schedule": ["周末", "晚上"],
        "focus": ["RP", "剧情"],
        "ripAttitude": "合理就能接受",
        "avoidNote": "",
    },
    "achievementsEnabled": True,
    "cardDensity": "normal",
    "lanPort": 18765,
    "lanAllowUpload": False,
    "lanPin": "",
    "onboardingDone": False,
    "disabledPlugins": [],
    "commonTags": {
        "character": ["常用", "待续团", "美强惨", "搞笑役"],
        "character::COC": ["常用", "1920s", "现代", "秘密团", "调查向", "战斗向", "社交向", "美强惨", "待续团"],
        "character::红心杯": ["从者", "御主", "一审", "二审", "终版", "高难", "常用"],
        "character::DND / PF": ["前排", "施法者", "辅助", "潜行", "跑团中", "常用"],
        "module": ["单人/1v1", "多人团", "短团", "长团", "秘密团", "推理", "探索", "恐怖", "日式", "美式", "高评分"],
        "rulebook": ["核心规则", "扩展/村规", "怪物图鉴", "职业技能", "背景设定", "速查表"],
        "log": ["已完结", "连载中", "高光名场面", "茶番", "刀子", "喜剧", "秘密团"],
        "template": ["主力模板", "自动计算", "美化版", "精简版"],
        "other": ["GM工具", "速查表", "杂项"],
    },
}


class Store:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "cache" / "thumbs").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "custom_covers").mkdir(parents=True, exist_ok=True)

        self.config_path = self.data_dir / "config.json"
        self.meta_path = self.data_dir / "metadata.json"
        self.parse_cache_path = self.data_dir / "parse_cache.json"
        self.achievements_path = self.data_dir / "achievements.json"

        is_first_run = not self.config_path.exists()
        self.config: dict[str, Any] = self._load_json(self.config_path, DEFAULT_CONFIG.copy())
        for k, v in DEFAULT_CONFIG.items():
            if k == "profile":
                prof = dict(DEFAULT_CONFIG["profile"])
                if isinstance(self.config.get("profile"), dict):
                    prof.update(self.config["profile"])
                self.config["profile"] = prof
            elif k == "commonTags":
                ct = {sk: list(sv) for sk, sv in DEFAULT_CONFIG["commonTags"].items()}
                if isinstance(self.config.get("commonTags"), dict):
                    for sk, sv in self.config["commonTags"].items():
                        if isinstance(sv, list):
                            ct[sk] = [str(x).strip() for x in sv if str(x).strip()]
                self.config["commonTags"] = ct
            else:
                self.config.setdefault(k, v)

        # Existing users upgrading from older versions already have sourceDir configured
        if not is_first_run and str(self.config.get("sourceDir") or "").strip():
            if "onboardingDone" not in self._load_json(self.config_path, {}):
                self.config["onboardingDone"] = True
                self.save_config()

        # First-run zero-config setup: create default library/ folders beside the app
        if is_first_run or not str(self.config.get("sourceDir") or "").strip():
            lib_root = self.data_dir.parent / "library"
            defaults = {
                "sourceDir": lib_root / "人物卡",
                "rulebookDir": lib_root / "规则书",
                "logDir": lib_root / "跑团Log",
                "moduleDir": lib_root / "跑团模组",
            }
            changed = False
            for key, folder in defaults.items():
                if not str(self.config.get(key) or "").strip():
                    folder.mkdir(parents=True, exist_ok=True)
                    self.config[key] = str(folder)
                    changed = True
            if changed or is_first_run:
                self.save_config()

        self.meta: dict[str, dict[str, Any]] = self._load_json(self.meta_path, {})
        self.parse_cache: dict[str, dict[str, Any]] = self._load_json(self.parse_cache_path, {})
        self.achievements: dict[str, str] = self._load_json(self.achievements_path, {})

    def _load_json(self, path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _save_json(self, path: Path, data: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    def save_config(self) -> None:
        self._save_json(self.config_path, self.config)

    def save_meta(self) -> None:
        self._save_json(self.meta_path, self.meta)

    def save_parse_cache(self) -> None:
        self._save_json(self.parse_cache_path, self.parse_cache)

    def save_achievements(self) -> None:
        self._save_json(self.achievements_path, self.achievements)

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        for k, v in patch.items():
            if k in DEFAULT_CONFIG:
                self.config[k] = v
        self.save_config()
        return self.config

    def get_card_meta(self, key: str) -> dict[str, Any]:
        return self.meta.get(key, {})

    def update_card_meta(self, key: str, patch: dict[str, Any]) -> dict[str, Any]:
        cur = self.meta.get(key, {}).copy()
        for k, v in patch.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        if cur:
            self.meta[key] = cur
        else:
            self.meta.pop(key, None)
        self.save_meta()
        return cur

    def rename_key(self, old_key: str, new_key: str) -> None:
        if old_key == new_key:
            return
        meta_changed = False
        cache_changed = False
        if old_key in self.meta:
            self.meta[new_key] = self.meta.pop(old_key)
            meta_changed = True
        if old_key in self.parse_cache:
            self.parse_cache[new_key] = self.parse_cache.pop(old_key)
            cache_changed = True
        if meta_changed:
            self.save_meta()
        if cache_changed:
            self.save_parse_cache()
