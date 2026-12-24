import re
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

FONT_REGULAR_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\msyh.ttf",
]
FONT_BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]

SYSTEM_RGB = {
    "COC": (92, 158, 130),
    "红心杯": (212, 92, 114),
    "空想杯": (123, 123, 229),
    "胜率杯": (216, 146, 56),
    "其他圣杯战": (178, 105, 158),
    "无限": (78, 146, 212),
    "宝可梦": (224, 159, 62),
    "最终物语": (152, 106, 214),
    "宏观界域": (71, 168, 189),
    "DND / PF": (200, 98, 70),
    "蔚蓝档案": (63, 164, 232),
    "行于泰拉": (124, 141, 158),
    "诡秘": (156, 112, 86),
}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = FONT_BOLD_CANDIDATES if bold else FONT_REGULAR_CANDIDATES
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int) -> list[str]:
    lines: list[str] = []
    for para in text.splitlines():
        if not para.strip():
            lines.append("")
            continue
        cur = ""
        for ch in para:
            test = cur + ch
            if draw.textlength(test, font=font) <= max_width:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def _draw_ripped_ribbon(cover_img: Image.Image) -> Image.Image:
    """Overlay a diagonal red '已撕卡 · R.I.P' ribbon across the portrait."""
    w, h = cover_img.size
    # Slightly desaturate portrait
    gray = cover_img.convert("L").convert("RGBA")
    out = Image.blend(cover_img.convert("RGBA"), gray, 0.45)

    ribbon_layer = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ribbon_layer)
    cx, cy = w, h
    band_h = max(36, int(h * 0.14))
    rd.rectangle([0, cy - band_h // 2, w * 2, cy + band_h // 2], fill=(185, 36, 44, 225))
    rd.line([(0, cy - band_h // 2 + 3), (w * 2, cy - band_h // 2 + 3)], fill=(255, 220, 220, 180), width=2)
    rd.line([(0, cy + band_h // 2 - 3), (w * 2, cy + band_h // 2 - 3)], fill=(255, 220, 220, 180), width=2)

    font = _load_font(max(20, int(band_h * 0.56)), bold=True)
    label = "已 撕 卡  ·  R.I.P"
    tw = rd.textlength(label, font=font)
    rd.text((cx - tw / 2, cy - band_h * 0.34), label, font=font, fill=(255, 248, 248, 255))

    rotated = ribbon_layer.rotate(24, resample=Image.Resampling.BICUBIC)
    crop_x = (rotated.width - w) // 2
    crop_y = (rotated.height - h) // 2
    cropped = rotated.crop((crop_x, crop_y, crop_x + w, crop_y + h))
    return Image.alpha_composite(out, cropped)


def export_character_card_png(
    card: dict[str, Any],
    cover_file: Path | None,
    output_dir: Path,
    owner_name: str = "",
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    W = 960
    PAD = 36
    COVER_W = 260
    COVER_H = 340
    RIGHT_X = PAD + COVER_W + 30
    RIGHT_W = W - RIGHT_X - PAD

    sys_name = card.get("system") or "其他规则"
    accent = SYSTEM_RGB.get(sys_name, (228, 163, 83))
    parsed = card.get("parsed") or {}
    history = card.get("history") or []
    note = (card.get("note") or "").strip()
    tags = card.get("tags") or []
    ripped = bool(card.get("ripped"))

    f_title = _load_font(32, bold=True)
    f_sub = _load_font(17, bold=False)
    f_sec = _load_font(15, bold=True)
    f_body = _load_font(15, bold=False)
    f_small = _load_font(13, bold=False)
    f_stat_v = _load_font(20, bold=True)

    # Pre-measure bottom content height (history + note)
    dummy = Image.new("RGBA", (W, 100))
    dd = ImageDraw.Draw(dummy)

    note_lines = _wrap_text(dd, note, f_body, W - PAD * 2 - 28) if note else []
    extra_h = 0
    if history:
        extra_h += 44 + len(history[:6]) * 30 + 14
    if note_lines:
        extra_h += 44 + len(note_lines[:8]) * 24 + 16

    top_h = PAD + COVER_H + 24
    # If right side has stats + skills, ensure enough height
    right_needed = 120
    if parsed.get("vitals"):
        right_needed += 56
    if parsed.get("stats"):
        right_needed += 150
    if parsed.get("topSkills"):
        right_needed += 76
    top_h = max(top_h, PAD + right_needed + 24)

    H = top_h + extra_h + 44
    canvas = Image.new("RGBA", (W, H), (20, 23, 30, 255))
    draw = ImageDraw.Draw(canvas)

    # Outer card border & subtle top accent bar
    draw.rounded_rectangle([12, 12, W - 12, H - 12], radius=22, fill=(28, 32, 42, 255), outline=(54, 62, 80, 255), width=2)
    draw.rounded_rectangle([14, 14, W - 14, 22], radius=4, fill=(*accent, 230))

    # Draw cover portrait
    cover_box = Image.new("RGBA", (COVER_W, COVER_H), (36, 41, 54, 255))
    if cover_file and cover_file.exists():
        try:
            with Image.open(cover_file) as src:
                src = src.convert("RGBA")
                scale = max(COVER_W / src.width, COVER_H / src.height)
                nw, nh = int(src.width * scale), int(src.height * scale)
                src = src.resize((nw, nh), Image.Resampling.LANCZOS)
                left = (nw - COVER_W) // 2
                top = max(0, int((nh - COVER_H) * 0.2))
                cover_box = src.crop((left, top, left + COVER_W, top + COVER_H))
        except Exception:
            pass
    else:
        cd = ImageDraw.Draw(cover_box)
        initial = (card.get("displayName") or "?")[:1].upper()
        f_mono = _load_font(84, bold=True)
        tw = cd.textlength(initial, font=f_mono)
        cd.text(((COVER_W - tw) / 2, COVER_H * 0.30), initial, font=f_mono, fill=(*accent, 255))
        sw = cd.textlength(sys_name, font=f_sub)
        cd.text(((COVER_W - sw) / 2, COVER_H * 0.68), sys_name, font=f_sub, fill=(160, 170, 190, 255))

    if ripped:
        cover_box = _draw_ripped_ribbon(cover_box)

    # Rounded mask for cover
    mask = Image.new("L", (COVER_W, COVER_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, COVER_W, COVER_H], radius=16, fill=255)
    canvas.paste(cover_box, (PAD, PAD + 6), mask)
    draw.rounded_rectangle([PAD, PAD + 6, PAD + COVER_W, PAD + 6 + COVER_H], radius=16, outline=(*accent, 140), width=2)

    # Right side: Title + Pills
    y = PAD + 6
    title = card.get("displayName") or card.get("fileName") or "未命名角色"
    draw.text((RIGHT_X, y), title[:24], font=f_title, fill=(242, 244, 248, 255))
    y += 46

    # Pills row (system, ripped, tags) - use pre-blended dark tinted pill backgrounds for crisp contrast
    def tint(rgb, amt=0.22):
        return (int(28 + (rgb[0] - 28) * amt), int(32 + (rgb[1] - 32) * amt), int(42 + (rgb[2] - 42) * amt), 255)

    px = RIGHT_X
    pills = [(sys_name, tint(accent, 0.30), (242, 248, 244, 255))]
    if ripped:
        pills.append(("已撕卡 · RIP", (158, 32, 38, 255), (255, 242, 242, 255)))
    for t in tags[:4]:
        pills.append((f"#{t}", tint((228, 163, 83), 0.28), (248, 214, 152, 255)))

    for text, bg_c, fg_c in pills:
        tw = draw.textlength(text, font=f_small)
        pw = int(tw + 18)
        if px + pw > W - PAD:
            break
        draw.rounded_rectangle([px, y, px + pw, y + 26], radius=8, fill=bg_c)
        draw.text((px + 9, y + 4), text, font=f_small, fill=fg_c)
        px += pw + 8
    y += 38

    # Meta line (occupation, era, gender, age, role, alignment)
    meta_parts = []
    if parsed.get("name") and parsed["name"] != title:
        meta_parts.append(parsed["name"])
    if parsed.get("era"):
        meta_parts.append(parsed["era"])
    if parsed.get("occupation"):
        meta_parts.append(parsed["occupation"])
    if parsed.get("gender"):
        meta_parts.append(parsed["gender"])
    if parsed.get("age"):
        meta_parts.append(f"{parsed['age']}岁")
    if parsed.get("role"):
        meta_parts.append(parsed["role"])
    if parsed.get("alignment"):
        meta_parts.append(parsed["alignment"])
    if meta_parts:
        draw.text((RIGHT_X, y), "  ·  ".join(meta_parts)[:52], font=f_sub, fill=(176, 186, 204, 255))
        y += 30

    # Vitals row (HP / SAN / MP / MOV)
    vitals = parsed.get("vitals") or {}
    if vitals:
        vx = RIGHT_X
        for k in ("HP", "SAN", "MP", "MOV"):
            if k not in vitals:
                continue
            bw = 112
            draw.rounded_rectangle([vx, y, vx + bw, y + 44], radius=10, fill=(36, 42, 56, 255), outline=(58, 66, 86, 255))
            draw.text((vx + 12, y + 6), k, font=f_small, fill=(142, 152, 172, 255))
            val_str = str(vitals[k])
            vw = draw.textlength(val_str, font=f_stat_v)
            draw.text((vx + bw - vw - 12, y + 10), val_str, font=f_stat_v, fill=(242, 244, 248, 255))
            vx += bw + 10
        y += 56

    # 9 Core Stats grid (3x3 with mini progress bar)
    stats = parsed.get("stats") or {}
    if stats:
        order = ["STR", "CON", "SIZ", "DEX", "APP", "INT", "POW", "EDU", "LUCK"]
        present = [(k, stats[k]) for k in order if k in stats]
        cols = 3
        cell_w = (RIGHT_W - 20) // cols
        cell_h = 42
        for idx, (k, val) in enumerate(present):
            r = idx // cols
            c = idx % cols
            cx = RIGHT_X + c * (cell_w + 10)
            cy = y + r * (cell_h + 8)
            draw.rounded_rectangle([cx, cy, cx + cell_w, cy + cell_h], radius=8, fill=(34, 39, 51, 255))
            draw.text((cx + 10, cy + 6), k, font=f_small, fill=(150, 160, 180, 255))
            vs = str(val)
            vw = draw.textlength(vs, font=f_sec)
            draw.text((cx + cell_w - vw - 10, cy + 5), vs, font=f_sec, fill=(240, 242, 246, 255))
            # Mini bar
            bar_x = cx + 10
            bar_y = cy + 29
            bar_w = cell_w - 20
            draw.rounded_rectangle([bar_x, bar_y, bar_x + bar_w, bar_y + 6], radius=3, fill=(50, 56, 72, 255))
            fill_w = max(6, int(bar_w * min(1.0, float(val) / 100.0)))
            draw.rounded_rectangle([bar_x, bar_y, bar_x + fill_w, bar_y + 6], radius=3, fill=(*accent, 235))
        rows = (len(present) + cols - 1) // cols
        y += rows * (cell_h + 8) + 8

    # Top Skills pills
    top_skills = parsed.get("topSkills") or []
    if top_skills:
        draw.text((RIGHT_X, y), "核心技能", font=f_small, fill=(146, 156, 176, 255))
        y += 22
        sx, sy = RIGHT_X, y
        for sk in top_skills[:6]:
            txt = f"{sk['name']} {sk['value']}"
            tw = draw.textlength(txt, font=f_small)
            pw = int(tw + 16)
            if sx + pw > W - PAD:
                sx = RIGHT_X
                sy += 30
            draw.rounded_rectangle([sx, sy, sx + pw, sy + 24], radius=12, fill=tint(accent, 0.28))
            draw.text((sx + 8, sy + 3), txt, font=f_small, fill=(238, 244, 242, 255))
            sx += pw + 8

    # Bottom sections: History + Note
    by = top_h
    if history:
        box_h = 38 + len(history[:6]) * 30 + 8
        draw.rounded_rectangle([PAD, by, W - PAD, by + box_h], radius=12, fill=(34, 39, 51, 255))
        draw.text((PAD + 14, by + 10), "跑团履历", font=f_sec, fill=(*accent, 255))
        hy = by + 36
        for h_item in history[:6]:
            line = f"• {h_item.get('module', '')}"
            if h_item.get("date"):
                line += f"  [{h_item['date']}]"
            if h_item.get("summary"):
                line += f"  —  {h_item['summary']}"
            draw.text((PAD + 16, hy), line[:72], font=f_body, fill=(224, 228, 238, 255))
            hy += 30
        by += box_h + 14

    if note_lines:
        box_h = 38 + len(note_lines[:8]) * 24 + 10
        draw.rounded_rectangle([PAD, by, W - PAD, by + box_h], radius=12, fill=(34, 39, 51, 255))
        draw.text((PAD + 14, by + 10), "个人备注", font=f_sec, fill=(*accent, 255))
        ny = by + 36
        for ln in note_lines[:8]:
            draw.text((PAD + 16, ny), ln, font=f_body, fill=(214, 220, 232, 255))
            ny += 24
        by += box_h + 14

    # Footer
    owner_part = f" · {owner_name}" if owner_name else ""
    footer = f"TRPG Card Box{owner_part}  |  {card.get('fileName', '')}"
    draw.text((PAD, H - 34), footer[:85], font=f_small, fill=(116, 124, 144, 255))

    safe_name = re.sub(r'[<>:"/\\|?*]+', "_", title).strip() or "character"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = output_dir / f"{safe_name}_{ts}.png"
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


def export_pl_profile_png(
    profile: dict[str, Any],
    stats: dict[str, Any],
    avatar_file: Path | None,
    output_dir: Path,
) -> Path:
    """Export a PL-Life inspired personal TRPG profile card as PNG."""
    output_dir.mkdir(parents=True, exist_ok=True)
    W = 900
    PAD = 36
    accent = (228, 163, 83)

    f_title = _load_font(32, bold=True)
    f_sub = _load_font(16, bold=False)
    f_sec = _load_font(15, bold=True)
    f_body = _load_font(15, bold=False)
    f_small = _load_font(13, bold=False)

    nickname = str(profile.get("nickname") or "调查员")
    bio = str(profile.get("bio") or "").strip()
    since = str(profile.get("since") or "").strip()
    role_tend = str(profile.get("roleTendency") or "PL为主")
    rip_att = str(profile.get("ripAttitude") or "合理就能接受")
    avoid = str(profile.get("avoidNote") or "").strip()

    rows_data = [
        ("跑团形式", profile.get("formats") or []),
        ("常用平台", profile.get("platforms") or []),
        ("常玩时段", profile.get("schedule") or []),
        ("跑团侧重", profile.get("focus") or []),
    ]

    dummy = Image.new("RGBA", (W, 100))
    dd = ImageDraw.Draw(dummy)
    avoid_lines = _wrap_text(dd, avoid, f_body, W - PAD * 2 - 28) if avoid else []

    H = 220 + len(rows_data) * 52 + (46 + len(avoid_lines[:5]) * 24 if avoid_lines else 0) + 90
    canvas = Image.new("RGBA", (W, H), (19, 22, 28, 255))
    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle([12, 12, W - 12, H - 12], radius=22, fill=(28, 32, 42, 255), outline=(56, 64, 82, 255), width=2)
    draw.rounded_rectangle([14, 14, W - 14, 22], radius=4, fill=(*accent, 235))

    # Avatar (circle)
    av_sz = 96
    av = Image.new("RGBA", (av_sz, av_sz), (42, 48, 62, 255))
    if avatar_file and avatar_file.exists():
        try:
            with Image.open(avatar_file) as im:
                im = im.convert("RGBA")
                side = min(im.width, im.height)
                im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2))
                av = im.resize((av_sz, av_sz), Image.Resampling.LANCZOS)
        except Exception:
            pass
    mask = Image.new("L", (av_sz, av_sz), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, av_sz, av_sz], fill=255)
    canvas.paste(av, (PAD, PAD + 8), mask)
    draw.ellipse([PAD, PAD + 8, PAD + av_sz, PAD + 8 + av_sz], outline=(*accent, 230), width=3)

    # Header info
    tx = PAD + av_sz + 24
    ty = PAD + 10
    draw.text((tx, ty), nickname, font=f_title, fill=(244, 246, 250, 255))
    ty += 44
    meta_line = f"{role_tend}  ·  撕卡态度：{rip_att}"
    if since:
        meta_line += f"  ·  入坑：{since}"
    draw.text((tx, ty), meta_line, font=f_sub, fill=(228, 188, 122, 255))
    ty += 28
    if bio:
        draw.text((tx, ty), bio[:50], font=f_body, fill=(176, 186, 204, 255))

    # Archive stats badge on top right
    stat_txt = f"角色卡 {stats.get('character', 0)}  ·  规则书 {stats.get('rulebook', 0)}"
    sw = draw.textlength(stat_txt, font=f_small)
    draw.rounded_rectangle([W - PAD - sw - 24, PAD + 14, W - PAD, PAD + 44], radius=10, fill=(38, 44, 58, 255), outline=(66, 74, 96, 255))
    draw.text((W - PAD - sw - 12, PAD + 20), stat_txt, font=f_small, fill=(214, 222, 236, 255))

    # Preference rows
    y = PAD + av_sz + 34
    for label, tags in rows_data:
        draw.rounded_rectangle([PAD, y, W - PAD, y + 42], radius=10, fill=(34, 39, 51, 255))
        draw.text((PAD + 14, y + 11), label, font=f_sec, fill=(228, 163, 83, 255))
        px = PAD + 110
        for t in (tags or ["未填写"])[:8]:
            tw = draw.textlength(str(t), font=f_small)
            pw = int(tw + 18)
            if px + pw > W - PAD - 12:
                break
            draw.rounded_rectangle([px, y + 8, px + pw, y + 34], radius=13, fill=(58, 52, 42, 255))
            draw.text((px + 9, y + 12), str(t), font=f_small, fill=(246, 218, 168, 255))
            px += pw + 8
        y += 52

    if avoid_lines:
        box_h = 38 + len(avoid_lines[:5]) * 24 + 8
        draw.rounded_rectangle([PAD, y, W - PAD, y + box_h], radius=12, fill=(34, 39, 51, 255))
        draw.text((PAD + 14, y + 10), "协作偏好 / 雷点补充", font=f_sec, fill=(228, 163, 83, 255))
        ay = y + 36
        for ln in avoid_lines[:5]:
            draw.text((PAD + 16, ay), ln, font=f_body, fill=(218, 224, 236, 255))
            ay += 24

    draw.text((PAD, H - 36), "TRPG Card Box · PL 个人跑团名片", font=f_small, fill=(116, 124, 144, 255))

    safe_name = re.sub(r'[<>:"/\\|?*]+', "_", nickname).strip() or "PL"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = output_dir / f"PL名片_{safe_name}_{ts}.png"
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path
