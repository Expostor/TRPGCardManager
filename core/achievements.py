from datetime import datetime
from typing import Any


def compute_achievements(
    cards: list[dict[str, Any]],
    config: dict[str, Any],
    saved_unlocked: dict[str, str],
) -> tuple[list[dict[str, Any]], dict[str, str], list[dict[str, Any]]]:
    """
    Evaluate TRPG achievements from current library & profile data.
    Returns (achievement_list, updated_unlocked_map, newly_unlocked_list).
    Unlocked achievements are sticky (never revoked once earned).
    """
    chars = [c for c in cards if c.get("kind") == "character"]
    templates = [c for c in cards if c.get("kind") == "template"]
    rulebooks = [c for c in cards if c.get("kind") == "rulebook"]
    logs = [c for c in cards if c.get("kind") == "log"]
    modules = [c for c in cards if c.get("kind") == "module"]
    kp_modules = [c for c in modules if c.get("playStatus") == "played_kp"]
    coc_chars = [c for c in chars if c.get("system") == "COC"]
    grail_chars = [c for c in chars if c.get("system") in {"红心杯", "空想杯", "胜率杯", "其他圣杯战"}]
    ripped_chars = [c for c in chars if c.get("ripped")]
    tagged_or_noted = [c for c in cards if (c.get("tags") or c.get("note") or c.get("customCover"))]
    hist_total = sum(len(c.get("history") or []) for c in chars)
    distinct_systems = {c.get("system") for c in cards if c.get("system") and c.get("system") != "其他规则"}

    # COC stat extremes
    max_luck = max((int(c["parsed"]["stats"].get("LUCK", 0)) for c in coc_chars if c.get("parsed", {}).get("stats")), default=0)
    max_app = max((int(c["parsed"]["stats"].get("APP", 0)) for c in coc_chars if c.get("parsed", {}).get("stats")), default=0)
    max_int_edu = max(
        (
            max(int(c["parsed"]["stats"].get("INT", 0)), int(c["parsed"]["stats"].get("EDU", 0)))
            for c in coc_chars
            if c.get("parsed", {}).get("stats")
        ),
        default=0,
    )
    max_str = max((int(c["parsed"]["stats"].get("STR", 0)) for c in coc_chars if c.get("parsed", {}).get("stats")), default=0)
    max_pow = max((int(c["parsed"]["stats"].get("POW", 0)) for c in coc_chars if c.get("parsed", {}).get("stats")), default=0)
    min_hp = min(
        (int(c["parsed"]["vitals"].get("HP", 99)) for c in coc_chars if c.get("parsed", {}).get("vitals", {}).get("HP")),
        default=99,
    )

    profile = config.get("profile") or {}
    profile_filled = bool(
        (profile.get("nickname") or "").strip()
        and (profile.get("formats") or profile.get("platforms") or profile.get("focus") or profile.get("bio"))
    )

    defs = [
        # Collection milestones
        ("char_10", "车卡入门", "收集满 10 张角色卡", "🎭", "收藏", len(chars), 10),
        ("char_50", "角色档案馆", "收集满 50 张角色卡", "🗂️", "收藏", len(chars), 50),
        ("char_100", "百卡大户", "收集满 100 张角色卡", "👑", "收藏", len(chars), 100),
        ("tpl_30", "空白卡囤囤鼠", "收藏满 30 张不同空白模板卡", "📄", "收藏", len(templates), 30),
        ("rb_20", "规则研读者", "规则书库收录满 20 本规则书", "📘", "书库", len(rulebooks), 20),
        ("rb_100", "移动跑团图书馆", "规则书库收录满 100 本规则书", "📚", "书库", len(rulebooks), 100),
        # System mastery
        ("sys_multi", "杂食跑团人", "涉猎至少 8 种不同跑团规则", "🌈", "规则", len(distinct_systems), 8),
        ("coc_30", "资深调查员", "拥有至少 30 张 COC 角色卡", "🐙", "规则", len(coc_chars), 30),
        ("grail_20", "圣杯战常客", "红心杯/空想杯/胜率杯角色卡达 20 张", "🏆", "规则", len(grail_chars), 20),
        # COC stat memes
        ("coc_luck", "欧皇降临", "拥有幸运 (LUCK) ≥ 80 的 COC 调查员", "🍀", "整活", max_luck, 80),
        ("coc_app", "颜值天花板", "拥有外貌 (APP) ≥ 85 的 COC 调查员", "✨", "整活", max_app, 85),
        ("coc_brain", "最强大脑", "拥有智力 (INT) 或教育 (EDU) ≥ 85 的调查员", "🧠", "整活", max_int_edu, 85),
        ("coc_str", "怪力战神", "拥有力量 (STR) ≥ 80 的 COC 调查员", "💪", "整活", max_str, 80),
        ("coc_pow", "稳如老狗", "拥有意志 (POW) ≥ 80 的 COC 调查员", "🛡️", "整活", max_pow, 80),
        ("coc_glass", "脆皮调查员", "拥有生命值 (HP) ≤ 9 的 COC 调查员", "🩹", "整活", 1 if min_hp <= 9 else 0, 1),
        # Activity & Archive
        ("first_rip", "光荣撕卡", "至少标记 1 张已撕卡的角色", "💀", "经历", len(ripped_chars), 1),
        ("rip_5", "撕卡收藏家", "累计标记 5 张已撕卡的角色", "🪦", "经历", len(ripped_chars), 5),
        ("hist_1", "模组行者", "记录至少 1 条跑团履历", "📖", "经历", hist_total, 1),
        ("curator_10", "精致整理师", "给至少 10 张卡打标签、写备注或换封面", "🏷️", "经历", len(tagged_or_noted), 10),
        ("pl_ready", "PL 名片就绪", "在个人简介中填写你的跑团偏好", "🪪", "经历", 1 if profile_filled else 0, 1),
        ("log_1", "史官初成", "在跑团 Log 库中收录至少 1 篇跑团记录", "📜", "经历", len(logs), 1),
        ("log_10", "卷帙浩繁", "在跑团 Log 库中收录 10 篇跑团记录", "🏛️", "经历", len(logs), 10),
        ("mod_5", "模组收藏家", "在模组库中收录至少 5 份跑团模组", "🗺️", "书库", len(modules), 5),
        ("mod_kp_1", "守秘人初体验", "将至少 1 份模目标记为「已带 (KP/GM)」", "👑", "经历", len(kp_modules), 1),
    ]

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    unlocked_map = dict(saved_unlocked or {})
    newly_unlocked: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []

    for aid, title, desc, icon, cat, cur, target in defs:
        reached = cur >= target
        was_unlocked = aid in unlocked_map
        if reached and not was_unlocked:
            unlocked_map[aid] = now_str
            newly_unlocked.append({"id": aid, "title": title, "icon": icon, "desc": desc})
        is_unlocked = reached or was_unlocked
        items.append({
            "id": aid,
            "title": title,
            "desc": desc,
            "icon": icon,
            "category": cat,
            "current": min(cur, target) if is_unlocked else cur,
            "rawCurrent": cur,
            "target": target,
            "unlocked": is_unlocked,
            "unlockedAt": unlocked_map.get(aid, ""),
        })

    return items, unlocked_map, newly_unlocked
