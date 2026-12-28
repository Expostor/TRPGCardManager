import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .log_reader import is_generic_log_name, parse_log_summary_cached
from .parser import parse_file_cached
from .store import Store

SUPPORTED_EXTS = {".xlsx", ".xls", ".docx", ".doc", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".md"}

TEMPLATE_KEYWORDS = (
    "空白卡", "白卡", "自动卡", "半自动", "模板", "白板卡",
    "空白角色卡", "空白人物卡", "人物卡0.", "角色卡v", "角色卡 v",
    "角色卡 1.", "角色卡1.", "自动计算", "自动填写", "自动人物卡",
    "拓展版", "传教用", "英雄空白卡", "答题空白卡",
)

OTHER_KEYWORDS = ("gm表", "gm统计", "复制粘贴专用", "角色卡4k", "空白人物卡.jpg")

SYSTEM_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("COC", ("coc", "克苏鲁", "喵苏鲁", "brp", "dark eras")),
    ("红心杯", ("红心杯", "从者白卡", "御主白卡")),
    ("空想杯", ("空想",)),
    ("胜率杯", ("胜率杯", "3.1c", "3.2a")),
    ("其他圣杯战", ("黑幕杯", "龙巢杯", "量天杯", "风驰杯", "白纸圣杯")),
    ("无限", ("无限",)),
    ("宝可梦", ("宝可梦",)),
    ("最终物语", ("最终物语", "fabula")),
    ("宏观界域", ("宏观界域",)),
    ("DND / PF", ("dnd", "5e", "pf自动", "pathfinder", "3r自动", "龙人")),
    ("蔚蓝档案", ("蔚蓝档案",)),
    ("行于泰拉", ("泰拉",)),
    ("诡秘", ("诡秘", "密教")),
    ("赛博朋克", ("赛博朋克", "cyberpunk", "red自动卡")),
    ("战锤", ("战锤", "wfrp", "warhammer")),
    ("黑暗世界", ("darkness", "黑暗世界", "狼人", "hunter the vigil")),
    ("问道寻仙", ("问道寻仙", "寻仙")),
    ("其他规则", ()),
]

RULEBOOK_EXTS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".txt", ".md", ".epub"}
LOG_EXTS = {".txt", ".md", ".docx", ".doc", ".html", ".htm", ".log"}
MODULE_EXTS = {".pdf", ".docx", ".doc", ".txt", ".md", ".epub", ".zip", ".rar", ".7z", ".xlsx", ".xls", ".html", ".htm", ".png", ".jpg", ".jpeg", ".webp"}


def detect_system(filename: str) -> str:
    low = filename.lower()
    for sys_name, keywords in SYSTEM_RULES:
        if keywords and any(kw in low for kw in keywords):
            return sys_name
    return "其他规则"


def detect_kind_and_name(filename: str, stem: str) -> tuple[str, str]:
    low = filename.lower()
    if any(kw in low for kw in OTHER_KEYWORDS):
        return "other", stem

    # Files named like "规则——角色名" or "红心杯从者角色空白卡——爱丽丝"
    if "——" in stem:
        parts = stem.split("——")
        tail = parts[-1].strip()
        # Exclude template files that happen to contain "——" like "胜率杯——从者角色卡全购点制3.1C"
        if tail and not any(kw in tail.lower() for kw in ("角色卡", "人物卡", "空白卡", "白卡", "模板")):
            return "character", tail

    if any(kw in low for kw in TEMPLATE_KEYWORDS):
        return "template", stem

    # Fallback: if it's a pdf/doc with "角色卡"/"人物卡" and no character name separator
    if any(kw in low for kw in ("角色卡", "人物卡")):
        return "template", stem

    return "other", stem


def is_backup_file(name: str) -> bool:
    return ".bak" in name.lower()


def is_temp_lock_file(name: str) -> bool:
    return name.startswith("~$") or name.startswith(".")


def scan_library(store: Store) -> dict[str, Any]:
    raw_source = str(store.config.get("sourceDir", "") or "").strip()
    source_dir = Path(raw_source) if raw_source else None
    show_backups = bool(store.config.get("showBackups", False))
    thumb_dir = store.data_dir / "cache" / "thumbs"

    cards: list[dict[str, Any]] = []
    backups_hidden = 0
    cache_dirty = False
    before_cache_len = len(store.parse_cache)

    if source_dir is not None and source_dir.exists() and source_dir.is_dir():
        for entry in sorted(source_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file():
                continue
            name = entry.name
            if is_temp_lock_file(name):
                continue

            backup = is_backup_file(name)
            if backup and not show_backups:
                backups_hidden += 1
                continue

            ext = entry.suffix.lower()
            if not backup and ext not in SUPPORTED_EXTS:
                continue

            rel_key = name
            stem = entry.stem
            auto_system = detect_system(name)
            auto_kind, auto_title = detect_kind_and_name(name, stem)
            if backup:
                auto_kind = "other"

            st = entry.stat()
            mtime_iso = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")

            # Parse only character cards and non-backup files (templates skip deep parsing to stay fast)
            parsed_info: dict[str, Any] = {"parsed": {}, "thumb": None}
            if not backup and (auto_kind == "character" or ext in {".png", ".jpg", ".jpeg", ".webp"}):
                old_sig = store.parse_cache.get(rel_key, {}).get("sig")
                parsed_info = parse_file_cached(entry, rel_key, thumb_dir, store.parse_cache)
                if store.parse_cache.get(rel_key, {}).get("sig") != old_sig:
                    cache_dirty = True

            meta = store.get_card_meta(rel_key)
            system = meta.get("system") or auto_system
            kind = meta.get("kind") or auto_kind
            display_name = meta.get("displayName") or auto_title
            tags = meta.get("tags") or []
            note = meta.get("note") or ""
            starred = bool(meta.get("starred", False))
            ripped = bool(meta.get("ripped", False) or meta.get("status") == "dead")
            history = meta.get("history") or []
            custom_cover = meta.get("customCover")

            cover_url = None
            if custom_cover == "__none__":
                cover_url = None
            elif custom_cover:
                if custom_cover.startswith("art:"):
                    cover_url = f"/art/{custom_cover[4:]}"
                else:
                    cover_url = f"/custom_covers/{custom_cover}"
            elif parsed_info.get("thumb"):
                cover_url = f"/thumbs/{parsed_info['thumb']}"

            cards.append({
                "id": rel_key,
                "fileName": name,
                "fullPath": str(entry),
                "source": "cards",
                "ext": ext.lstrip(".") or ("bak" if backup else ""),
                "size": st.st_size,
                "mtime": st.st_mtime,
                "mtimeText": mtime_iso,
                "isBackup": backup,
                "system": system,
                "autoSystem": auto_system,
                "kind": kind,
                "autoKind": auto_kind,
                "displayName": display_name,
                "tags": tags,
                "note": note,
                "starred": starred,
                "ripped": ripped,
                "history": history,
                "customCover": custom_cover,
                "coverUrl": cover_url,
                "parsed": parsed_info.get("parsed", {}),
            })

    # Scan rulebooks directory recursively if enabled
    rulebook_count = 0
    rb_enabled = bool(store.config.get("rulebookEnabled", True))
    raw_rb = str(store.config.get("rulebookDir", "") or "").strip()
    rb_dir = Path(raw_rb) if raw_rb else None
    if rb_enabled and rb_dir is not None and rb_dir.exists() and rb_dir.is_dir():
        for entry in sorted(rb_dir.rglob("*"), key=lambda p: p.as_posix().lower()):
            if not entry.is_file():
                continue
            name = entry.name
            if is_temp_lock_file(name) or is_backup_file(name):
                continue
            ext = entry.suffix.lower()
            if ext not in RULEBOOK_EXTS:
                continue
            rel_posix = entry.relative_to(rb_dir).as_posix()
            card_id = f"rb::{rel_posix}"
            parent_rel = entry.parent.relative_to(rb_dir).as_posix() if entry.parent != rb_dir else ""
            auto_system = detect_system(f"{parent_rel} {name}")
            st = entry.stat()
            mtime_iso = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")

            meta = store.get_card_meta(card_id)
            system = meta.get("system") or auto_system
            display_name = meta.get("displayName") or entry.stem
            tags = meta.get("tags") or []
            note = meta.get("note") or ""
            starred = bool(meta.get("starred", False))
            custom_cover = meta.get("customCover")

            cover_url = None
            if custom_cover and custom_cover != "__none__":
                if custom_cover.startswith("art:"):
                    cover_url = f"/art/{custom_cover[4:]}"
                else:
                    cover_url = f"/custom_covers/{custom_cover}"

            cards.append({
                "id": card_id,
                "fileName": name,
                "relPath": rel_posix,
                "subFolder": parent_rel,
                "fullPath": str(entry),
                "source": "rulebooks",
                "ext": ext.lstrip("."),
                "size": st.st_size,
                "mtime": st.st_mtime,
                "mtimeText": mtime_iso,
                "isBackup": False,
                "system": system,
                "autoSystem": auto_system,
                "kind": "rulebook",
                "autoKind": "rulebook",
                "displayName": display_name,
                "tags": tags,
                "note": note,
                "starred": starred,
                "ripped": False,
                "history": [],
                "customCover": custom_cover,
                "coverUrl": cover_url,
                "parsed": {"folder": parent_rel} if parent_rel else {},
            })
            rulebook_count += 1

    # Scan TRPG logs directory recursively if enabled
    log_enabled = bool(store.config.get("logEnabled", True))
    raw_log = str(store.config.get("logDir", "") or "").strip()
    log_dir = Path(raw_log) if raw_log else None
    if log_enabled and log_dir is not None and log_dir.exists() and log_dir.is_dir():
        for entry in sorted(log_dir.rglob("*"), key=lambda p: p.as_posix().lower()):
            if not entry.is_file():
                continue
            name = entry.name
            if is_temp_lock_file(name) or is_backup_file(name):
                continue
            ext = entry.suffix.lower()
            if ext not in LOG_EXTS:
                continue
            rel_posix = entry.relative_to(log_dir).as_posix()
            card_id = f"log::{rel_posix}"
            parent_rel = entry.parent.relative_to(log_dir).as_posix() if entry.parent != log_dir else ""
            auto_system = detect_system(f"{parent_rel} {name}")
            st = entry.stat()
            mtime_iso = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")

            old_sig = store.parse_cache.get(card_id, {}).get("sig")
            log_summary = parse_log_summary_cached(entry, card_id, store.parse_cache)
            if store.parse_cache.get(card_id, {}).get("sig") != old_sig:
                cache_dirty = True

            meta = store.get_card_meta(card_id)
            system = meta.get("system") or auto_system
            auto_title = entry.stem
            if log_summary.get("logTitle") and is_generic_log_name(entry.stem):
                auto_title = log_summary["logTitle"]
            display_name = meta.get("displayName") or auto_title
            tags = meta.get("tags") or []
            note = meta.get("note") or ""
            starred = bool(meta.get("starred", False))
            custom_cover = meta.get("customCover")

            cover_url = None
            if custom_cover:
                if custom_cover.startswith("art:"):
                    cover_url = f"/art/{custom_cover[4:]}"
                else:
                    cover_url = f"/custom_covers/{custom_cover}"

            parsed_log = dict(log_summary)
            if parent_rel:
                parsed_log["folder"] = parent_rel

            cards.append({
                "id": card_id,
                "fileName": name,
                "relPath": rel_posix,
                "subFolder": parent_rel,
                "fullPath": str(entry),
                "source": "logs",
                "ext": ext.lstrip("."),
                "size": st.st_size,
                "mtime": st.st_mtime,
                "mtimeText": mtime_iso,
                "isBackup": False,
                "system": system,
                "autoSystem": auto_system,
                "kind": "log",
                "autoKind": "log",
                "displayName": display_name,
                "tags": tags,
                "note": note,
                "starred": starred,
                "ripped": False,
                "history": [],
                "customCover": custom_cover,
                "coverUrl": cover_url,
                "parsed": parsed_log,
            })

    # Scan TRPG modules / scenarios directory recursively if enabled
    mod_enabled = bool(store.config.get("moduleEnabled", True))
    raw_mod = str(store.config.get("moduleDir", "") or "").strip()
    mod_dir = Path(raw_mod) if raw_mod else None
    if mod_enabled and mod_dir is not None and mod_dir.exists() and mod_dir.is_dir():
        for entry in sorted(mod_dir.rglob("*"), key=lambda p: p.as_posix().lower()):
            if not entry.is_file():
                continue
            name = entry.name
            if is_temp_lock_file(name) or is_backup_file(name):
                continue
            ext = entry.suffix.lower()
            if ext not in MODULE_EXTS:
                continue
            rel_posix = entry.relative_to(mod_dir).as_posix()
            card_id = f"mod::{rel_posix}"
            parent_rel = entry.parent.relative_to(mod_dir).as_posix() if entry.parent != mod_dir else ""
            auto_system = detect_system(f"{parent_rel} {name}")
            st = entry.stat()
            mtime_iso = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")

            meta = store.get_card_meta(card_id)
            system = meta.get("system") or auto_system
            display_name = meta.get("displayName") or entry.stem
            tags = meta.get("tags") or []
            note = meta.get("note") or ""
            starred = bool(meta.get("starred", False))
            custom_cover = meta.get("customCover")

            cover_url = None
            if custom_cover and custom_cover != "__none__":
                if custom_cover.startswith("art:"):
                    cover_url = f"/art/{custom_cover[4:]}"
                else:
                    cover_url = f"/custom_covers/{custom_cover}"

            parsed_mod: dict[str, Any] = {}
            if parent_rel:
                parsed_mod["folder"] = parent_rel

            cards.append({
                "id": card_id,
                "fileName": name,
                "relPath": rel_posix,
                "subFolder": parent_rel,
                "fullPath": str(entry),
                "source": "modules",
                "ext": ext.lstrip("."),
                "size": st.st_size,
                "mtime": st.st_mtime,
                "mtimeText": mtime_iso,
                "isBackup": False,
                "system": system,
                "autoSystem": auto_system,
                "kind": "module",
                "autoKind": "module",
                "displayName": display_name,
                "tags": tags,
                "note": note,
                "starred": starred,
                "ripped": False,
                "history": [],
                "playStatus": str(meta.get("playStatus") or "unplayed"),
                "players": str(meta.get("players") or ""),
                "duration": str(meta.get("duration") or ""),
                "era": str(meta.get("era") or ""),
                "rating": int(meta.get("rating") or 0),
                "customCover": custom_cover,
                "coverUrl": cover_url,
                "parsed": parsed_mod,
            })

    if cache_dirty or len(store.parse_cache) != before_cache_len:
        store.save_parse_cache()

    # Fold merged multi-format variants into their primary card
    card_by_id = {c["id"]: c for c in cards}
    merged_children: dict[str, list[dict[str, Any]]] = {}
    folded_ids: set[str] = set()
    for c in cards:
        meta = store.metadata.get(c["id"], {})
        target_id = str(meta.get("mergedInto") or "").strip()
        if target_id and target_id != c["id"] and target_id in card_by_id:
            t_parent = str(store.metadata.get(target_id, {}).get("mergedInto") or "").strip()
            if t_parent and t_parent in card_by_id and t_parent != c["id"]:
                target_id = t_parent
            merged_children.setdefault(target_id, []).append(c)
            folded_ids.add(c["id"])

    visible_cards: list[dict[str, Any]] = []
    for c in cards:
        if c["id"] in folded_ids:
            continue
        children = merged_children.get(c["id"], [])
        c["variants"] = [
            {
                "id": ch["id"],
                "fileName": ch["fileName"],
                "ext": ch["ext"],
                "size": ch["size"],
                "mtime": ch["mtime"],
                "displayName": ch["displayName"],
            }
            for ch in children
        ]
        all_exts = [c["ext"]]
        for ch in children:
            if ch["ext"] and ch["ext"] not in all_exts:
                all_exts.append(ch["ext"])
        c["allExts"] = all_exts
        visible_cards.append(c)
    cards = visible_cards

    sys_counts: dict[str, int] = {}
    all_tags: dict[str, int] = {}
    kind_counts = {"character": 0, "template": 0, "other": 0, "rulebook": 0, "log": 0, "module": 0}
    starred_count = 0

    for c in cards:
        sys_counts[c["system"]] = sys_counts.get(c["system"], 0) + 1
        kind_counts[c["kind"]] = kind_counts.get(c["kind"], 0) + 1
        if c["starred"]:
            starred_count += 1
        for t in c["tags"]:
            all_tags[t] = all_tags.get(t, 0) + 1

    preset_order = [s[0] for s in SYSTEM_RULES]
    custom_systems = store.config.get("customSystems", [])
    seen = set()
    systems = []
    for s in preset_order + custom_systems + sorted(sys_counts.keys()):
        if s not in seen and (s in sys_counts or s in custom_systems):
            seen.add(s)
            systems.append({"name": s, "count": sys_counts.get(s, 0)})

    tags_list = [{"name": k, "count": v} for k, v in sorted(all_tags.items(), key=lambda x: (-x[1], x[0]))]

    return {
        "cards": cards,
        "systems": systems,
        "tags": tags_list,
        "stats": {
            "total": len(cards) - kind_counts["rulebook"] - kind_counts["log"] - kind_counts["module"],
            "allWithRulebooks": len(cards),
            "character": kind_counts["character"],
            "template": kind_counts["template"],
            "other": kind_counts["other"],
            "rulebook": kind_counts["rulebook"],
            "log": kind_counts["log"],
            "module": kind_counts["module"],
            "starred": starred_count,
            "backupsHidden": backups_hidden,
        },
        "config": store.config,
    }
