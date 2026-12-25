import json
import re
import urllib.error
import urllib.request
from typing import Any

APP_VERSION = "1.4.1"
GITHUB_REPO = "Expostor/TRPGCardManager"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"


def parse_version_tuple(ver: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    lt = parse_version_tuple(latest)
    ct = parse_version_tuple(current)
    max_len = max(len(lt), len(ct))
    lt_pad = lt + (0,) * (max_len - len(lt))
    ct_pad = ct + (0,) * (max_len - len(ct))
    return lt_pad > ct_pad


def check_for_updates(current_version: str = APP_VERSION, timeout: float = 6.0) -> dict[str, Any]:
    req = urllib.request.Request(
        RELEASES_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"TRPGCardManager/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "currentVersion": current_version,
            "error": f"连接 GitHub 失败（HTTP {exc.code}）",
            "releasesPageUrl": RELEASES_PAGE_URL,
        }
    except Exception as exc:
        return {
            "ok": False,
            "currentVersion": current_version,
            "error": f"暂时无法连接 GitHub（请检查网络）：{exc}",
            "releasesPageUrl": RELEASES_PAGE_URL,
        }

    tag = str(data.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("vV") or tag
    title = str(data.get("name") or tag or "最新版本").strip()
    notes = str(data.get("body") or "").strip()
    html_url = str(data.get("html_url") or RELEASES_PAGE_URL).strip()
    published_at = str(data.get("published_at") or "").strip()

    download_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.endswith(".zip"):
            download_url = str(asset.get("browser_download_url") or "")
            break

    has_update = bool(latest_ver and is_newer_version(latest_ver, current_version))
    return {
        "ok": True,
        "currentVersion": current_version,
        "latestVersion": latest_ver,
        "tagName": tag,
        "title": title,
        "notes": notes,
        "htmlUrl": html_url,
        "downloadUrl": download_url,
        "publishedAt": published_at[:10] if published_at else "",
        "hasUpdate": has_update,
        "releasesPageUrl": RELEASES_PAGE_URL,
    }
