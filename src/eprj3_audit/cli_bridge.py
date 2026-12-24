"""Cross-platform EasyEDA Pro CLI (lceda-pro / easyeda-pro) detector with graceful offline fallback."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _candidate_paths() -> list[tuple[str, str, Path]]:
    """Return (distribution, edition, candidate_executable_path) across macOS/Windows/Linux."""
    sys_name = platform.system()
    cands: list[tuple[str, str, Path]] = []

    for cmd, ed in (("lceda-pro", "mainland"), ("easyeda-pro", "international")):
        found = shutil.which(cmd)
        if found:
            cands.append((cmd, ed, Path(found)))

    if sys_name == "Darwin":
        mac_apps = [
            ("lceda-pro", "mainland", Path("/Applications/嘉立创EDA专业版.app/Contents/MacOS/lceda-pro")),
            ("lceda-pro", "mainland", Path("/Applications/JLCEDA-Pro.app/Contents/MacOS/lceda-pro")),
            ("easyeda-pro", "international", Path("/Applications/EasyEDA-Pro.app/Contents/MacOS/easyeda-pro")),
            ("lceda-pro", "mainland", Path.home() / "Applications/嘉立创EDA专业版.app/Contents/MacOS/lceda-pro"),
            ("easyeda-pro", "international", Path.home() / "Applications/EasyEDA-Pro.app/Contents/MacOS/easyeda-pro"),
        ]
        cands.extend(mac_apps)
    elif sys_name == "Windows":
        pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        la = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
        win_apps = [
            ("lceda-pro", "mainland", pf / "JLCEDA-Pro" / "lceda-pro.exe"),
            ("lceda-pro", "mainland", la / "Programs" / "JLCEDA-Pro" / "lceda-pro.exe"),
            ("easyeda-pro", "international", pf / "EasyEDA-Pro" / "easyeda-pro.exe"),
            ("easyeda-pro", "international", la / "Programs" / "EasyEDA-Pro" / "easyeda-pro.exe"),
        ]
        cands.extend(win_apps)
    else:
        linux_apps = [
            ("lceda-pro", "mainland", Path("/opt/lceda-pro/lceda-pro")),
            ("easyeda-pro", "international", Path("/opt/easyeda-pro/easyeda-pro")),
        ]
        cands.extend(linux_apps)

    seen: set[str] = set()
    uniq: list[tuple[str, str, Path]] = []
    for dist, ed, p in cands:
        key = str(p)
        if key not in seen:
            seen.add(key)
            uniq.append((dist, ed, p))
    return uniq


def detect_easyeda_cli(probe_doctor: bool = True, timeout_sec: int = 5) -> dict[str, Any]:
    """Probe local EasyEDA Pro CLI installation and optional bridge state; never raises on missing client."""
    installations: list[dict[str, Any]] = []
    for dist, ed, path in _candidate_paths():
        if not path.exists():
            continue
        info: dict[str, Any] = {
            "distribution": dist,
            "edition": ed,
            "executable": str(path),
            "version": None,
            "bridge_connected": False,
        }
        try:
            proc = subprocess.run(
                [str(path), "--help"],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            first_line = (proc.stdout or proc.stderr or "").splitlines()[0:1]
            info["version"] = first_line[0].strip() if first_line else None
        except Exception as exc:
            info["probe_warning"] = str(exc)

        if probe_doctor:
            try:
                dproc = subprocess.run(
                    [str(path), "doctor"],
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
                if dproc.returncode == 0 and dproc.stdout.strip().startswith("{"):
                    parsed = json.loads(dproc.stdout)
                    val = parsed.get("value") if isinstance(parsed, dict) else {}
                    info["bridge_connected"] = bool((val or {}).get("connected", False))
                    info["bridge_version"] = (val or {}).get("bridgeVersion")
            except Exception:
                pass
        installations.append(info)

    if not installations:
        return {
            "cli_available": False,
            "mode": "pure-offline-eprj3",
            "platform": platform.system(),
            "installations": [],
            "message": (
                "未检测到本机安装的嘉立创EDA专业版客户端 (lceda-pro / easyeda-pro v4.1.70+)。"
                "eprj3-audit 已自动启用纯离线模式，可直接解析、体检、Diff 与安全回写 .eprj3 工程文件夹。"
            ),
        }

    primary = installations[0]
    return {
        "cli_available": True,
        "mode": "hybrid-cli-and-offline" if primary.get("bridge_connected") else "cli-installed-offline-ready",
        "platform": platform.system(),
        "selected": primary,
        "installations": installations,
        "message": f"已检测到 {primary['distribution']} ({primary['executable']})。",
    }
