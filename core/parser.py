import hashlib
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from PIL import Image

XLSX_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
DOCX_T = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def safe_zip_read(z: zipfile.ZipFile, filename: str) -> bytes:
    """Read a member from a ZipFile, tolerating Bad CRC-32 left by some WPS/Word versions."""
    try:
        return z.read(filename)
    except zipfile.BadZipFile:
        with z.open(filename, "r") as fp:
            fp._update_crc = lambda newdata: None  # type: ignore[attr-defined]
            return fp.read()


def _make_thumb(raw_bytes: bytes, thumb_path: Path, max_size: int = 480) -> bool:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.width < 48 or img.height < 48:
                return False
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, (26, 29, 36))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            thumb_path.parent.mkdir(parents=True, exist_ok=True)
            img.save(thumb_path, format="WEBP", quality=84)
            return True
    except Exception:
        return False


def _pick_best_media(z: zipfile.ZipFile, prefix: str) -> bytes | None:
    candidates: list[tuple[int, str]] = []
    for info in z.infolist():
        name_lower = info.filename.lower()
        if prefix in name_lower and any(name_lower.endswith(ext) for ext in IMAGE_EXTS):
            if info.file_size >= 3000:
                candidates.append((info.file_size, info.filename))
    if not candidates:
        return None
    # Prefer the largest image (usually the character portrait, not tiny icons)
    candidates.sort(reverse=True)
    for _, fname in candidates[:5]:
        try:
            data = safe_zip_read(z, fname)
            with Image.open(io.BytesIO(data)) as img:
                if img.width >= 80 and img.height >= 80:
                    return data
        except Exception:
            continue
    return None


def _parse_xlsx_cells(z: zipfile.ZipFile, sheet_path: str, ss: list[str], targets: set[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    if sheet_path not in z.namelist():
        return result
    root = ET.fromstring(z.read(sheet_path))
    for c in root.findall(".//m:c", XLSX_NS):
        ref = c.attrib.get("r", "")
        if ref not in targets:
            continue
        t = c.attrib.get("t", "")
        v = c.find("m:v", XLSX_NS)
        is_el = c.find("m:is", XLSX_NS)
        val = ""
        if t == "s" and v is not None and v.text is not None:
            idx = int(v.text)
            val = ss[idx] if 0 <= idx < len(ss) else ""
        elif t == "inlineStr" and is_el is not None:
            val = "".join(x.text or "" for x in is_el.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
        elif v is not None and v.text is not None:
            val = v.text
        val = val.strip()
        if val and val != "0":
            result[ref] = val
    return result


def parse_xlsx(path: Path, thumb_dir: Path, cache_key: str) -> dict[str, Any]:
    info: dict[str, Any] = {"parsed": {}, "thumb": None}
    try:
        with zipfile.ZipFile(path, "r") as z:
            names = z.namelist()

            # 1. Extract portrait image if present
            thumb_name = f"{cache_key}.webp"
            thumb_path = thumb_dir / thumb_name
            if thumb_path.exists():
                info["thumb"] = thumb_name
            else:
                img_bytes = _pick_best_media(z, "/media/")
                if img_bytes and _make_thumb(img_bytes, thumb_path):
                    info["thumb"] = thumb_name

            # 2. Load shared strings
            ss: list[str] = []
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in sroot.findall("m:si", XLSX_NS):
                    ss.append("".join(t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))

            # 3. Find sheets
            if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
                return info
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            rid_map = {r.attrib.get("Id", ""): r.attrib.get("Target", "") for r in rels}

            sheet_targets: dict[str, str] = {}
            for s in wb.findall(".//m:sheet", XLSX_NS):
                sname = s.attrib.get("name", "")
                rid = s.attrib.get(REL_NS, "")
                tgt = rid_map.get(rid, "")
                if tgt:
                    sheet_targets[sname] = "xl/" + tgt.lstrip("/") if not tgt.startswith("xl/") else tgt

            # CY23 / standard COC7 sheet layout ("人物卡" sheet)
            if "人物卡" in sheet_targets:
                cells = _parse_xlsx_cells(
                    z,
                    sheet_targets["人物卡"],
                    ss,
                    {
                        "E3", "M4", "E5", "E6", "M6", "E7", "M7",
                        "U3", "AA3", "AG3", "U5", "AA5", "AG5", "U7", "AA7", "AG7",
                        "E10", "N10", "W10", "AF10",
                    },
                )
                parsed: dict[str, Any] = {}
                if cells.get("E3"):
                    parsed["name"] = cells["E3"]
                if cells.get("E5"):
                    parsed["occupation"] = cells["E5"]
                if cells.get("M4"):
                    parsed["era"] = cells["M4"]
                if cells.get("E6"):
                    parsed["age"] = cells["E6"]
                if cells.get("M6"):
                    parsed["gender"] = cells["M6"]

                stats_map = {
                    "STR": "U3", "DEX": "AA3", "POW": "AG3",
                    "CON": "U5", "APP": "AA5", "EDU": "AG5",
                    "SIZ": "U7", "INT": "AA7", "LUCK": "AG7",
                }
                stats = {}
                for k, ref in stats_map.items():
                    raw = cells.get(ref, "")
                    try:
                        val = int(float(raw))
                        if 1 <= val <= 150:
                            stats[k] = val
                    except Exception:
                        pass
                if stats:
                    parsed["stats"] = stats

                vitals = {}
                for k, ref in (("HP", "E10"), ("SAN", "N10"), ("MP", "W10"), ("MOV", "AF10")):
                    raw = cells.get(ref, "")
                    try:
                        vitals[k] = int(float(raw))
                    except Exception:
                        pass
                if vitals:
                    parsed["vitals"] = vitals

                # Parse top COC skills from "人物卡" rows 16..55 (left col F/J/R, right col AB/AF/AN)
                try:
                    sroot = ET.fromstring(z.read(sheet_targets["人物卡"]))
                    skills: list[tuple[int, str]] = []
                    for row in sroot.findall(".//m:row", XLSX_NS):
                        rnum = int(row.attrib.get("r", "0"))
                        if not (16 <= rnum <= 55):
                            continue
                        row_vals: dict[str, str] = {}
                        for c in row.findall("m:c", XLSX_NS):
                            ref = c.attrib.get("r", "")
                            col = "".join(ch for ch in ref if ch.isalpha())
                            if col not in {"F", "H", "J", "R", "AB", "AD", "AF", "AN"}:
                                continue
                            t = c.attrib.get("t", "")
                            v = c.find("m:v", XLSX_NS)
                            val = ""
                            if t == "s" and v is not None and v.text is not None:
                                idx = int(v.text)
                                val = ss[idx] if 0 <= idx < len(ss) else ""
                            elif v is not None and v.text is not None:
                                val = v.text
                            if val.strip():
                                row_vals[col] = val.strip()
                        for ncol, subcol, initcol, totcol in (("F", "H", "J", "R"), ("AB", "AD", "AF", "AN")):
                            sname = row_vals.get(ncol, "")
                            if not sname or sname in ("0", "技能名称"):
                                continue
                            sub = row_vals.get(subcol, "")
                            if sub and sub != "0":
                                sname = f"{sname}({sub})"
                            try:
                                init_v = int(float(row_vals.get(initcol, "0")))
                                tot_v = int(float(row_vals.get(totcol, "0")))
                                if tot_v > init_v and tot_v >= 35 and tot_v <= 100:
                                    skills.append((tot_v, sname))
                            except Exception:
                                pass
                    if skills:
                        skills.sort(key=lambda x: (-x[0], x[1]))
                        parsed["topSkills"] = [{"name": n, "value": v} for v, n in skills[:6]]
                        parsed["allSkills"] = [{"name": n, "value": v} for v, n in skills]
                except Exception:
                    pass

                # 1) Prefer official .st command from "简化卡 骰娘导入" sheet (B40 universal / B46 named)
                simple_sheet = None
                for sname, stgt in sheet_targets.items():
                    if "简化卡" in sname or "骰娘" in sname:
                        simple_sheet = stgt
                        break
                if simple_sheet:
                    st_cells = _parse_xlsx_cells(z, simple_sheet, ss, {"B40", "B46", "B52"})
                    if st_cells.get("B40") and ".st" in st_cells["B40"].lower():
                        parsed["stCommand"] = st_cells["B40"]
                    elif st_cells.get("B46") and ".st" in st_cells["B46"].lower():
                        parsed["stCommand"] = st_cells["B46"]
                    elif st_cells.get("B52") and ".st" in st_cells["B52"].lower():
                        parsed["stCommand"] = st_cells["B52"]
                    if st_cells.get("B46") and ".st" in st_cells["B46"].lower():
                        parsed["stNamedCommand"] = st_cells["B46"]

                # 2) Fallback: build .st from parsed stats/skills if no 简化卡 sheet present
                if not parsed.get("stCommand") and parsed.get("stats"):
                    st_parts: list[str] = []
                    stat_cn = [
                        ("STR", "力量"), ("CON", "体质"), ("SIZ", "体型"),
                        ("DEX", "敏捷"), ("APP", "外貌"), ("INT", "智力"),
                        ("POW", "意志"), ("EDU", "教育"), ("LUCK", "幸运"),
                    ]
                    for k, cn in stat_cn:
                        if k in parsed["stats"]:
                            st_parts.append(f"{cn}{parsed['stats'][k]}")
                    for k, label in (("HP", "hp"), ("SAN", "san"), ("MP", "mp")):
                        if parsed.get("vitals") and k in parsed["vitals"]:
                            st_parts.append(f"{label}{parsed['vitals'][k]}")
                    for sk in parsed.get("allSkills", []):
                        raw_n = sk["name"]
                        m_paren = re.search(r"[（(]([^）)]+)[）)]", raw_n)
                        clean_n = m_paren.group(1).strip() if m_paren else raw_n
                        clean_n = re.sub(r"[：:\s①②③④⑤]", "", clean_n)
                        if clean_n:
                            st_parts.append(f"{clean_n}{sk['value']}")
                    if st_parts:
                        parsed["stCommand"] = ".st " + "".join(st_parts)

                info["parsed"] = parsed
    except Exception:
        pass
    return info


def parse_docx(path: Path, thumb_dir: Path, cache_key: str) -> dict[str, Any]:
    info: dict[str, Any] = {"parsed": {}, "thumb": None}
    try:
        with zipfile.ZipFile(path, "r") as z:
            thumb_name = f"{cache_key}.webp"
            thumb_path = thumb_dir / thumb_name
            if thumb_path.exists():
                info["thumb"] = thumb_name
            else:
                img_bytes = _pick_best_media(z, "word/media/")
                if img_bytes and _make_thumb(img_bytes, thumb_path):
                    info["thumb"] = thumb_name

            if "word/document.xml" in z.namelist():
                root = ET.fromstring(z.read("word/document.xml"))
                paras: list[str] = []
                for p in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
                    txt = "".join(t.text or "" for t in p.iter(DOCX_T)).strip()
                    if txt:
                        paras.append(txt)
                    if len(paras) >= 40:
                        break
                joined = "\n".join(paras)
                parsed: dict[str, Any] = {}
                if "从者" in joined[:120]:
                    parsed["role"] = "从者"
                elif "御主" in joined[:120]:
                    parsed["role"] = "御主"
                for field, patterns in (
                    ("name", [r"(?:真名|姓名|名称)\s*[：:]\s*([^\n|]+)", r"姓名\s+([^\n]+)"]),
                    ("gender", [r"性别\s*[：:]\s*([^\n|]+)"]),
                    ("alignment", [r"阵营\s*[：:]\s*([^\n|]+)"]),
                    ("className", [r"职阶\s*[：:]\s*([^\n|]+)"]),
                ):
                    for pat in patterns:
                        m = re.search(pat, joined)
                        if m:
                            val = m.group(1).strip()
                            if val and len(val) <= 32 and not val.startswith("("):
                                parsed[field] = val
                                break
                info["parsed"] = parsed
    except Exception:
        pass
    return info


def parse_file_cached(path: Path, rel_key: str, thumb_dir: Path, parse_cache: dict[str, dict[str, Any]]) -> dict[str, Any]:
    try:
        st = path.stat()
    except OSError:
        return {"parsed": {}, "thumb": None}

    sig = f"v5:{st.st_mtime_ns}:{st.st_size}"
    cached = parse_cache.get(rel_key)
    if cached and cached.get("sig") == sig:
        thumb = cached.get("thumb")
        if thumb and not (thumb_dir / thumb).exists():
            thumb = None
        else:
            return {"parsed": cached.get("parsed", {}), "thumb": thumb}

    ext = path.suffix.lower()
    cache_key = hashlib.md5(f"{rel_key}|{sig}".encode("utf-8")).hexdigest()[:16]

    if ext == ".xlsx":
        res = parse_xlsx(path, thumb_dir, cache_key)
    elif ext == ".docx":
        res = parse_docx(path, thumb_dir, cache_key)
    elif ext in IMAGE_EXTS:
        thumb_name = f"{cache_key}.webp"
        thumb_path = thumb_dir / thumb_name
        if not thumb_path.exists():
            try:
                _make_thumb(path.read_bytes(), thumb_path)
            except Exception:
                pass
        res = {"parsed": {}, "thumb": thumb_name if thumb_path.exists() else None}
    else:
        res = {"parsed": {}, "thumb": None}

    parse_cache[rel_key] = {
        "sig": sig,
        "parsed": res.get("parsed", {}),
        "thumb": res.get("thumb"),
    }
    return res
