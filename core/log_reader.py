import html
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from .parser import safe_zip_read

DOCX_P = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
DOCX_T = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"

SPEAKER_PALETTE = [
    "#5c9e82", "#e09f3e", "#5b9bd5", "#d45c72",
    "#986ad6", "#47a8bd", "#d87a4a", "#7c9f58",
    "#c96ba8", "#6d88d8", "#b89b44", "#55a897",
]

# 1) QQ / Sealdice raw txt: "诺拉(123456) 2026/10/18 17:21:25" or "诺拉 20:01:02"
RE_HEADER_TS = re.compile(
    r"^(?P<speaker>.+?)(?:\(\d{5,}\)|<\d{5,}>)?\s+"
    r"(?:(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2})\s+)?"
    r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?)\s*$"
)

# 2) Time-first docx/txt: "21:02:26 <岑鹤>: 内容" or "2026-04-21 21:02:26 <岑鹤>: 内容"
RE_TIME_ANGLE = re.compile(
    r"^(?:(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2})\s+)?"
    r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?)\s+"
    r"<(?P<speaker>[^<>]{1,32})>\s*[:：]?\s*(?P<text>.*)$"
)

# 3) Angle-speaker prefix: "<戴恩>: 内容"
RE_ANGLE_ONLY = re.compile(r"^<(?P<speaker>[^<>]{1,32})>\s*[:：]\s*(?P<text>.*)$")

# 4) Bracket-speaker prefix: "【角色名】内容" (skip CQ codes and short symbols like [√])
RE_INLINE_BRACKET = re.compile(r"^【(?P<speaker>[^】]{1,24})】\s*(?P<text>.+)$")

# Generic filenames that should be replaced by extracted module title when available
GENERIC_LOG_RE = re.compile(r"^(?:跑团记录|未命名|新建文本文档|log|trpg)", re.I)

# Patterns to extract module / log name from opening lines (first ~40 lines)
TITLE_PATTERNS = [
    re.compile(r"名为\s*[【「《]([^】」》\n]{1,32})[】」》]"),
    re.compile(r"(?:古书|广播节目|模组|剧本|日志|记录|旅途|故事|团名|任务)\s*(?:就是|为|[：:])?\s*[【「《]([^】」》\n]{1,32})[】」》]"),
    re.compile(r"(?:创建日志|开始记录|开启记录)[^\n]{0,30}[【「《]([^】」》\n]{1,32})[】」》]"),
    re.compile(r"开始记录[：:]\s*([^\n]{2,32})"),
    re.compile(r"[【「]([^】」\n]{2,26})[】」]\s*(?:已经开启|已经开始了|开始计时)"),
]

RE_CQ_IMAGE = re.compile(r"\[(?:CQ:image|图:)[^\]]+\]", re.I)
RE_CQ_OTHER = re.compile(r"\[CQ:(?:reply|at|face|record|file)[^\]]*\]", re.I)


def _clean_display_text(text: str) -> str:
    text = RE_CQ_IMAGE.sub("[图片]", text)
    text = RE_CQ_OTHER.sub("", text)
    return text.strip()

DATE_RE = re.compile(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})")


def _parse_mhtml_doc_rows(raw_text: str) -> list[dict[str, Any]] | None:
    """Parse Sealdice / Paotuan exported MHTML .doc (HTML table or list-item-dynamic)."""
    if "Content-Type: text/html" not in raw_text and "<html" not in raw_text.lower():
        return None
    # Strip quoted-printable soft breaks if any, keep UTF-8 HTML body
    m_body = re.search(r"<body[^>]*>(.*)</body>", raw_text, flags=re.I | re.S)
    body = m_body.group(1) if m_body else raw_text

    entries: list[dict[str, Any]] = []
    # Pattern A: <tr><td class="_nickname"...>SPEAKER</td><td ...>TEXT</td></tr>
    tr_matches = re.findall(r"<tr[^>]*>(.*?)</tr>", body, flags=re.I | re.S)
    if tr_matches:
        for tr in tr_matches:
            tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.I | re.S)
            if len(tds) >= 2:
                spk = html.unescape(re.sub(r"<[^>]+>", "", tds[0])).strip()
                txt_raw = re.sub(r"<br\s*/?>", "\n", tds[-1], flags=re.I)
                txt = html.unescape(re.sub(r"<[^>]+>", "", txt_raw)).strip()
                if txt:
                    entries.append({"speaker": spk, "time": "", "text": txt})
        if entries:
            return entries

    # Pattern B: <div class="list-item-dynamic">...<span class="_time">...</span>...<span class="_nickname">...</span>...
    div_matches = re.findall(r'<div[^>]*class="[^"]*list-item[^"]*"[^>]*>(.*?)</div>', body, flags=re.I | re.S)
    if div_matches:
        for dv in div_matches:
            mt = re.search(r'class="[^"]*_time[^"]*"[^>]*>(.*?)</span>', dv, flags=re.I | re.S)
            mn = re.search(r'class="[^"]*_nickname[^"]*"[^>]*>(.*?)</span>', dv, flags=re.I | re.S)
            ts = html.unescape(re.sub(r"<[^>]+>", "", mt.group(1))).strip() if mt else ""
            spk = html.unescape(re.sub(r"<[^>]+>", "", mn.group(1))).strip().rstrip(":：") if mn else ""
            # Remove time & nickname spans to get message body
            rest = dv
            if mt:
                rest = rest.replace(mt.group(0), "", 1)
            if mn:
                rest = rest.replace(mn.group(0), "", 1)
            rest = re.sub(r"<br\s*/?>", "\n", rest, flags=re.I)
            txt = html.unescape(re.sub(r"<[^>]+>", "", rest)).strip().lstrip(":： ")
            if txt:
                entries.append({"speaker": spk, "time": ts, "text": txt})
        if entries:
            return entries
    return None


def read_log_raw_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        with zipfile.ZipFile(path, "r") as z:
            if "word/document.xml" not in z.namelist():
                return ""
            root = ET.fromstring(safe_zip_read(z, "word/document.xml"))
            paras = []
            for p in root.iter(DOCX_P):
                txt = "".join(t.text or "" for t in p.iter(DOCX_T))
                paras.append(txt)
            return "\n".join(paras)

    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _is_ooc_line(text: str) -> bool:
    s = text.strip()
    if not s:
        return False
    return (s.startswith("(") and s.endswith(")")) or (s.startswith("（") and s.endswith("）")) or s.startswith("//")


def _is_dice_line(speaker: str, text: str) -> bool:
    low_s = speaker.lower()
    if any(k in low_s for k in ("骰", "dice", "bot", "海豹", "shiki", "溯洄", "公骰", "二号机")):
        return True
    s = text.strip()
    return s.startswith((".r", "。r", ".ra", "。ra", ".rc", "。rc", ".sc", "。sc", ".st", "。st"))


def extract_log_title(raw_text: str, entries: list[dict[str, Any]] | None = None) -> tuple[str | None, str | None]:
    """Return (detected_title, detected_date) from opening lines of a TRPG log."""
    head_lines: list[str] = []
    if entries:
        for e in entries[:30]:
            head_lines.append(e.get("text", ""))
            if e.get("time"):
                head_lines.append(e["time"])
    head_text = "\n".join(head_lines) if head_lines else raw_text[:3500]

    detected_title = None
    for pat in TITLE_PATTERNS:
        m = pat.search(head_text)
        if m:
            cand = m.group(1).strip()
            if 1 <= len(cand) <= 32 and cand not in {"未处理", "跑团记录"}:
                detected_title = cand
                break

    m_date = DATE_RE.search(head_text)
    detected_date = m_date.group(1).replace("/", "-") if m_date else None
    return detected_title, detected_date


def is_generic_log_name(stem: str) -> bool:
    return bool(GENERIC_LOG_RE.match(stem.strip()))


def parse_log_entries(raw_text: str) -> dict[str, Any]:
    speaker_colors: dict[str, str] = {}
    speaker_counts: dict[str, int] = {}

    def assign_color(name: str) -> str:
        if name in speaker_colors:
            return speaker_colors[name]
        low = name.lower()
        if any(k in low for k in ("kp", "gm", "dm", "守秘人", "主持人", "旁白")):
            col = "#e4a353"
        elif any(k in low for k in ("骰", "dice", "bot", "海豹", "公骰", "二号机")):
            col = "#8c9bb0"
        else:
            col = SPEAKER_PALETTE[len(speaker_colors) % len(SPEAKER_PALETTE)]
        speaker_colors[name] = col
        return col

    def clean_speaker(name: str) -> str:
        s = name.strip()
        # Blank invisible filler chars (like U+3164 Hangul Filler used by some KPs) -> "KP / 旁白"
        if not s or all(ord(ch) in (0x3164, 0x200B, 0xFEFF, 0x00A0, 0x3000) or ch.isspace() for ch in s):
            return "KP / 旁白"
        return s

    entries: list[dict[str, Any]] = []

    # First check MHTML / HTML structured log (.doc / .html from Sealdice / Paotuan)
    mhtml_rows = _parse_mhtml_doc_rows(raw_text)
    if mhtml_rows is not None:
        for row in mhtml_rows:
            spk = clean_speaker(row["speaker"]) if row.get("speaker") else ""
            txt = _clean_display_text(row["text"])
            if not txt:
                continue
            entries.append({
                "speaker": spk,
                "time": row.get("time", ""),
                "color": assign_color(spk) if spk else "#969fb2",
                "text": txt,
                "isOoc": _is_ooc_line(txt),
                "isDice": _is_dice_line(spk, txt),
            })
            if spk:
                speaker_counts[spk] = speaker_counts.get(spk, 0) + 1
    else:
        lines = raw_text.splitlines()
        cur: dict[str, Any] | None = None

        def flush_cur() -> None:
            nonlocal cur
            if cur and cur["text"].strip():
                txt = _clean_display_text(cur["text"])
                if txt:
                    cur["text"] = txt
                    cur["isOoc"] = _is_ooc_line(txt)
                    cur["isDice"] = _is_dice_line(cur["speaker"], txt)
                    entries.append(cur)
                    if cur["speaker"]:
                        speaker_counts[cur["speaker"]] = speaker_counts.get(cur["speaker"], 0) + 1
            cur = None

        for raw_line in lines:
            line = raw_line.rstrip()
            if not line.strip():
                continue
            stripped = line.strip()

            m_ta = RE_TIME_ANGLE.match(stripped)
            if m_ta:
                flush_cur()
                spk = clean_speaker(m_ta.group("speaker"))
                ts = " ".join(x for x in (m_ta.group("date"), m_ta.group("time")) if x)
                cur = {"speaker": spk, "time": ts, "color": assign_color(spk), "text": m_ta.group("text").strip()}
                continue

            m_ang = RE_ANGLE_ONLY.match(stripped)
            if m_ang:
                flush_cur()
                spk = clean_speaker(m_ang.group("speaker"))
                cur = {"speaker": spk, "time": "", "color": assign_color(spk), "text": m_ang.group("text").strip()}
                continue

            m_ts = RE_HEADER_TS.match(stripped)
            if m_ts:
                flush_cur()
                spk = clean_speaker(m_ts.group("speaker"))
                ts = " ".join(x for x in (m_ts.group("date"), m_ts.group("time")) if x)
                cur = {"speaker": spk, "time": ts, "color": assign_color(spk), "text": ""}
                continue

            m_br = RE_INLINE_BRACKET.match(stripped)
            if m_br and not cur:
                spk = clean_speaker(m_br.group("speaker"))
                txt = m_br.group("text").strip()
                entries.append({
                    "speaker": spk,
                    "time": "",
                    "color": assign_color(spk),
                    "text": txt,
                    "isOoc": _is_ooc_line(txt),
                    "isDice": _is_dice_line(spk, txt),
                })
                speaker_counts[spk] = speaker_counts.get(spk, 0) + 1
                continue

            if cur is not None:
                cur["text"] = (cur["text"] + "\n" + line).strip()
            else:
                entries.append({
                    "speaker": "",
                    "time": "",
                    "color": "#969fb2",
                    "text": stripped,
                    "isOoc": _is_ooc_line(stripped),
                    "isDice": _is_dice_line("", stripped),
                })

        flush_cur()

    detected_title, detected_date = extract_log_title(raw_text, entries)

    speakers = [
        {"name": name, "count": cnt, "color": speaker_colors.get(name, "#969fb2")}
        for name, cnt in sorted(speaker_counts.items(), key=lambda x: (-x[1], x[0]))
    ]
    return {
        "entries": entries[:5000],
        "totalEntries": len(entries),
        "truncated": len(entries) > 5000,
        "speakers": speakers,
        "charCount": len(raw_text),
        "detectedTitle": detected_title,
        "detectedDate": detected_date,
    }


def parse_log_summary_cached(path: Path, cache_key: str, parse_cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Lightweight cached metadata extraction for a log file (title, date, speakers, entry count)."""
    try:
        st = path.stat()
    except OSError:
        return {}
    sig = f"log_v3:{st.st_mtime_ns}:{st.st_size}"
    cached = parse_cache.get(cache_key)
    if cached and cached.get("sig") == sig:
        return cached.get("parsed", {})

    try:
        raw = read_log_raw_text(path)
        parsed = parse_log_entries(raw)
        all_spk = [s["name"] for s in parsed.get("speakers", [])[:30]]
        summary = {
            "logTitle": parsed.get("detectedTitle") or "",
            "logDate": parsed.get("detectedDate") or "",
            "entryCount": parsed.get("totalEntries", 0),
            "charCount": parsed.get("charCount", 0),
            "topSpeakers": all_spk[:6],
            "allSpeakers": all_spk,
        }
    except Exception:
        summary = {}

    parse_cache[cache_key] = {"sig": sig, "parsed": summary, "thumb": None}
    return summary


def export_colored_log_html(
    title: str,
    parsed: dict[str, Any],
    output_dir: Path,
    hide_ooc: bool = False,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for e in parsed.get("entries", []):
        if hide_ooc and e.get("isOoc"):
            continue
        spk = html.escape(e.get("speaker") or "")
        ts = html.escape(e.get("time") or "")
        col = e.get("color") or "#969fb2"
        txt = html.escape(e.get("text") or "").replace("\n", "<br>")
        cls = "entry"
        if e.get("isOoc"):
            cls += " ooc"
        if e.get("isDice"):
            cls += " dice"
        head = f'<div class="head"><span class="spk" style="color:{col}">{spk}</span><span class="ts">{ts}</span></div>' if spk else ""
        rows.append(f'<div class="{cls}">{head}<div class="body">{txt}</div></div>')

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{html.escape(title)} · 跑团记录</title>
<style>
  body {{ margin:0; padding:24px 16px; background:#14171e; color:#e6eaf2; font-family:"Microsoft YaHei UI",system-ui,sans-serif; line-height:1.7; }}
  .wrap {{ max-width:860px; margin:0 auto; background:#1c202a; border:1px solid #2e3444; border-radius:14px; padding:26px 28px; }}
  h1 {{ margin:0 0 6px; font-size:22px; color:#f0be74; }}
  .meta {{ font-size:12.5px; color:#8f99ad; margin-bottom:20px; padding-bottom:12px; border-bottom:1px solid #2e3444; }}
  .entry {{ margin-bottom:12px; padding:8px 12px; border-radius:8px; background:#232836; }}
  .entry.ooc {{ opacity:0.62; font-style:italic; }}
  .entry.dice {{ border-left:3px solid #7f8ea3; background:#1e2330; }}
  .head {{ display:flex; align-items:baseline; gap:10px; margin-bottom:2px; }}
  .spk {{ font-weight:700; font-size:14px; }}
  .ts {{ font-size:11.5px; color:#778196; }}
  .body {{ font-size:14.5px; word-break:break-word; }}
</style>
</head>
<body>
  <div class="wrap">
    <h1>{html.escape(title)}</h1>
    <div class="meta">由 TRPG Card Box 导出 · 共 {len(rows)} 条记录</div>
    {''.join(rows)}
  </div>
</body>
</html>"""

    safe = re.sub(r'[<>:"/\\|?*]+', "_", title).strip() or "trpg_log"
    ts_str = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = output_dir / f"{safe}_染色版_{ts_str}.html"
    out_path.write_text(doc, encoding="utf-8")
    return out_path
