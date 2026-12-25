import io
import re
import socket
import zipfile
from pathlib import Path
from typing import Any

from .log_reader import extract_log_title
from .scanner import detect_kind_and_name, detect_system

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
CARD_EXTS = {".xlsx", ".xls", ".docx", ".doc", ".png", ".jpg", ".jpeg", ".webp"}
RULEBOOK_EXTS = {".pdf", ".epub"}
LOG_EXTS = {".txt", ".md", ".log", ".html", ".htm"}


def get_lan_ips() -> list[str]:
    """Return local LAN IPv4 addresses sorted by preference (192.168 / 10 / 172)."""
    ips: list[str] = []
    # Primary outbound interface IP
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            primary = s.getsockname()[0]
            if primary and not primary.startswith("127.") and not primary.startswith("169.254."):
                ips.append(primary)
    except Exception:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and ip not in ips and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.append(ip)
    except Exception:
        pass

    def _rank(ip: str) -> int:
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("10."):
            return 1
        if ip.startswith("172."):
            parts = ip.split(".")
            if len(parts) == 4 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
                return 2
        if ip.startswith("198.18.") or ip.startswith("198.19."):
            return 9
        return 5

    ips.sort(key=_rank)
    return ips or ["127.0.0.1"]


def _looks_like_log_text(text: str) -> bool:
    if not text:
        return False
    # QQ timestamp or Sealdice dice roll or speaker lines
    if re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}:\d{2}", text):
        return True
    if re.search(r"(?m)^\d{1,2}:\d{2}(:\d{2})?\s+\S+", text):
        return True
    if "_nickname" in text and "_time" in text:
        return True
    dice_hits = len(re.findall(r"(D100|1d100|检定|大成功|大失败|理智检定|SAN\s*Check)", text, re.I))
    if dice_hits >= 2:
        return True
    return False


def classify_upload_file(filename: str, sample_bytes: bytes) -> dict[str, Any]:
    """Smartly classify an uploaded file into cards / rulebooks / logs with preview hints."""
    p = Path(filename)
    ext = p.suffix.lower()
    stem = p.stem
    low = filename.lower()

    system = detect_system(filename)
    kind, auto_title = detect_kind_and_name(filename, stem)

    # 0. Archive packages or explicit module keywords -> modules
    module_kws = ("模组", "剧本", "团本", "秘密团", "秘密ho", "kp用", "守秘人用", "scenario", "module")
    if ext in {".zip", ".rar", ".7z"} or any(kw in low for kw in module_kws):
        return {
            "target": "modules",
            "system": system,
            "hint": f"识别为跑团模组 · {system}",
        }

    # 1. PDF / EPUB -> rulebooks unless clearly a character sheet
    if ext in RULEBOOK_EXTS:
        if any(kw in low for kw in ("人物卡", "角色卡", "空白卡", "白卡", "调查员", "sheet")) or "——" in stem:
            return {
                "target": "cards",
                "system": system,
                "hint": f"识别为人物卡 · {system}",
            }
        return {
            "target": "rulebooks",
            "system": system,
            "hint": f"识别为规则书 · {system}",
        }

    # 2. Spreadsheets -> cards (unless explicitly named rulebook)
    if ext in {".xlsx", ".xls"}:
        label = "模板卡" if kind == "template" else ("角色卡" if kind == "character" else "表格卡")
        return {
            "target": "cards",
            "system": system,
            "hint": f"识别为{label} · {system}",
        }

    # 3. Images -> cards
    if ext in IMAGE_EXTS:
        return {
            "target": "cards",
            "system": system,
            "hint": f"识别为图片卡 · {system}",
        }

    # 4. Text / Log / HTML files -> inspect sample bytes
    if ext in LOG_EXTS:
        text = ""
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                text = sample_bytes.decode(enc)
                break
            except Exception:
                continue
        if _looks_like_log_text(text) or any(kw in low for kw in ("log", "跑团记录", "团录", "战报", "记录")):
            mod, _ = extract_log_title(text[:12000])
            hint = f"识别为跑团 Log · 模组《{mod}》" if mod else "识别为跑团 Log"
            return {"target": "logs", "system": system, "hint": hint}
        return {"target": "cards", "system": system, "hint": f"识别为文档卡 · {system}"}

    # 5. Word .doc (often MHTML QQ log) / .docx
    if ext == ".doc":
        head = sample_bytes[:4096].decode("latin1", errors="ignore").lower()
        if "mime-version" in head or "<html" in head or "_nickname" in head:
            return {"target": "logs", "system": system, "hint": "识别为 MHTML 跑团 Log"}
        if any(kw in low for kw in ("规则", "核心", "拓展", "扩展", "手册", "指南")):
            return {"target": "rulebooks", "system": system, "hint": f"识别为规则书 · {system}"}
        return {"target": "cards", "system": system, "hint": f"识别为文档卡 · {system}"}

    if ext == ".docx":
        # Inspect document.xml snippet to distinguish log vs character card vs rulebook
        if any(kw in low for kw in ("规则", "手册", "指南", "扩展书")):
            return {"target": "rulebooks", "system": system, "hint": f"识别为规则书 · {system}"}
        if any(kw in low for kw in ("log", "跑团记录", "团录", "战报")):
            return {"target": "logs", "system": system, "hint": "识别为跑团 Log"}
        try:
            with zipfile.ZipFile(io.BytesIO(sample_bytes), "r") as z:
                if "word/document.xml" in z.namelist():
                    xml_raw = z.read("word/document.xml")[:40000].decode("utf-8", errors="ignore")
                    plain = re.sub(r"<[^>]+>", " ", xml_raw)
                    if _looks_like_log_text(plain):
                        mod, _ = extract_log_title(plain[:8000])
                        hint = f"识别为跑团 Log · 模组《{mod}》" if mod else "识别为跑团 Log"
                        return {"target": "logs", "system": system, "hint": hint}
        except Exception:
            pass
        return {"target": "cards", "system": system, "hint": f"识别为人物卡 · {system}"}

    return {"target": "cards", "system": system, "hint": f"默认归入人物卡 · {system}"}


# ---------------------------------------------------------------------------
# Zero-dependency QR Code SVG generator (Byte mode, ECC Level L, Version 1-6)
# ---------------------------------------------------------------------------

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_encode(data: list[int], nsym: int) -> list[int]:
    gen = [1]
    for i in range(nsym):
        nxt = [0] * (len(gen) + 1)
        g_factor = _GF_EXP[i]
        for j, coeff in enumerate(gen):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, g_factor)
        gen = nxt
    rem = [0] * nsym
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor != 0:
            for j in range(nsym):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


# (version, size, data_codewords, ec_codewords_per_block, num_blocks, align_centers)
_QR_VERSIONS = [
    (1, 21, 19, 7, 1, []),
    (2, 25, 34, 10, 1, [6, 18]),
    (3, 29, 55, 15, 1, [6, 22]),
    (4, 33, 80, 20, 1, [6, 26]),
    (5, 37, 108, 26, 1, [6, 30]),
    (6, 41, 136, 18, 2, [6, 34]),
]


def _format_bits(mask: int) -> int:
    # ECC L = 01
    data = (0b01 << 3) | mask
    rem = data << 10
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= 0x537 << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def generate_qr_svg(text: str, module_px: int = 6, border: int = 3) -> str:
    """Generate a crisp, standards-compliant QR code SVG for short URLs (<= 134 UTF-8 bytes)."""
    payload = text.encode("utf-8")
    chosen = None
    for spec in _QR_VERSIONS:
        # Byte mode header = 4 + 8 = 12 bits -> max bytes = data_codewords - 2
        if len(payload) <= spec[2] - 2:
            chosen = spec
            break
    if chosen is None:
        payload = payload[:134]
        chosen = _QR_VERSIONS[-1]

    ver, size, data_cw, ec_cw, num_blocks, align = chosen

    # Build bit stream: mode 0100 (byte), length (8 bits), payload, terminator, pad
    bits: list[int] = []
    def _push(val: int, length: int) -> None:
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    _push(0b0100, 4)
    _push(len(payload), 8)
    for b in payload:
        _push(b, 8)
    max_bits = data_cw * 8
    term = min(4, max_bits - len(bits))
    _push(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)
    pad_bytes = [0xEC, 0x11]
    pi = 0
    while len(bits) < max_bits:
        _push(pad_bytes[pi % 2], 8)
        pi += 1

    codewords = [0] * data_cw
    for i in range(data_cw):
        v = 0
        for b in range(8):
            v = (v << 1) | bits[i * 8 + b]
        codewords[i] = v

    # Split into blocks and compute RS ECC
    block_size = data_cw // num_blocks
    data_blocks = [codewords[i * block_size:(i + 1) * block_size] for i in range(num_blocks)]
    ec_blocks = [_rs_encode(blk, ec_cw) for blk in data_blocks]

    interleaved: list[int] = []
    for i in range(block_size):
        for blk in data_blocks:
            interleaved.append(blk[i])
    for i in range(ec_cw):
        for blk in ec_blocks:
            interleaved.append(blk[i])

    stream_bits: list[int] = []
    for cw in interleaved:
        for b in range(7, -1, -1):
            stream_bits.append((cw >> b) & 1)

    # Initialize matrix
    mat: list[list[int | None]] = [[None] * size for _ in range(size)]
    is_func: list[list[bool]] = [[False] * size for _ in range(size)]

    def _set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            is_func[r][c] = True

    def _draw_finder(tr: int, tc: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = tr + dr, tc + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    if dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4):
                        _set_func(r, c, 1)
                    else:
                        _set_func(r, c, 0)
                else:
                    _set_func(r, c, 0)

    _draw_finder(0, 0)
    _draw_finder(0, size - 7)
    _draw_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        _set_func(6, i, 1 - (i % 2))
        _set_func(i, 6, 1 - (i % 2))

    # Alignment patterns
    for r in align:
        for c in align:
            if is_func[r][c]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)) else 0
                    _set_func(r + dr, c + dc, val)

    # Dark module & reserve format info
    _set_func(size - 8, 8, 1)
    for i in range(9):
        if i != 6:
            is_func[8][i] = True
            is_func[i][8] = True
    for i in range(8):
        is_func[8][size - 1 - i] = True
        is_func[size - 1 - i][8] = True

    # Place data bits
    idx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    bit = stream_bits[idx] if idx < len(stream_bits) else 0
                    idx += 1
                    mat[row][c] = bit
        up = not up
        col -= 2

    # Apply mask 0: (r + c) % 2 == 0
    mask_id = 0
    for r in range(size):
        for c in range(size):
            if not is_func[r][c] and (r + c) % 2 == 0:
                mat[r][c] = 1 - (mat[r][c] or 0)

    # Write format info
    fb = _format_bits(mask_id)
    for i in range(6):
        mat[8][i] = (fb >> (14 - i)) & 1
    mat[8][7] = (fb >> 8) & 1
    mat[8][8] = (fb >> 7) & 1
    mat[7][8] = (fb >> 6) & 1
    for i in range(6):
        mat[5 - i][8] = (fb >> (5 - i)) & 1
    for i in range(8):
        mat[8][size - 1 - i] = (fb >> i) & 1
    for i in range(7):
        mat[size - 7 + i][8] = (fb >> (14 - i)) & 1

    # Render crisp SVG
    dim = (size + border * 2) * module_px
    rects: list[str] = []
    for r in range(size):
        for c in range(size):
            if mat[r][c] == 1:
                x = (c + border) * module_px
                y = (r + border) * module_px
                rects.append(f'<rect x="{x}" y="{y}" width="{module_px}" height="{module_px}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#111116">{"".join(rects)}</g></svg>'
    )
