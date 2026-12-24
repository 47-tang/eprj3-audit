"""JLCPCB standard stackup catalog and Hammerstad-Jensen / IPC-2141 controlled impedance solver."""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .models import (
    Eprj3Project,
    ImpedanceNetCheck,
    ImpedanceReport,
    LayerId,
    layer_name,
    mil_to_mm,
)


@dataclass(frozen=True)
class StackupSpec:
    name: str
    description: str
    copper_layers: int
    outer_cu_mil: float
    inner_cu_mil: float
    prepreg_mil: float
    prepreg_er: float
    prepreg_loss: float
    core_mil: float
    core_er: float
    core_loss: float
    solder_mask_mil: float
    solder_mask_er: float
    # For 6-layer boards (optional inner prepreg/core)
    inner_prepreg_mil: float = 0.0
    inner_prepreg_er: float = 4.1
    layer_rows: tuple[dict[str, Any], ...] = ()

    @property
    def total_thickness_mil(self) -> float:
        return sum(float(r["thickness_mil"]) for r in self.layer_rows)

    @property
    def total_thickness_mm(self) -> float:
        return mil_to_mm(self.total_thickness_mil)


JLC_STACKUPS: dict[str, StackupSpec] = {
    "JLC04161H-3313": StackupSpec(
        name="JLC04161H-3313",
        description="嘉立创 4 层 1.6mm 标准阻抗叠层 (3313 介质 0.0994mm, Er=4.1, 推荐 USB/高速差分)",
        copper_layers=4,
        outer_cu_mil=1.378,   # 1 oz (35 um)
        inner_cu_mil=0.689,   # 0.5 oz (17.5 um)
        prepreg_mil=3.913,    # 0.0994 mm
        prepreg_er=4.10,
        prepreg_loss=0.02,
        core_mil=49.803,      # 1.265 mm
        core_er=4.60,
        core_loss=0.02,
        solder_mask_mil=0.59,
        solder_mask_er=3.5,
        layer_rows=(
            {"layer_id": 5, "role": "SOLDER_MASK", "name": "Top Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 3},
            {"layer_id": 1, "role": "COPPER", "name": "Top Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 1000},
            {"layer_id": 361, "role": "DIELECTRIC", "name": "Prepreg 3313", "material": "FR4-3313", "thickness_mil": 3.913, "er": 4.10, "loss": 0.02, "z_index": 1001},
            {"layer_id": 15, "role": "COPPER", "name": "Inner1 GND (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 2000},
            {"layer_id": 362, "role": "DIELECTRIC", "name": "Core FR4", "material": "FR4-Core", "thickness_mil": 49.803, "er": 4.60, "loss": 0.02, "z_index": 2001},
            {"layer_id": 16, "role": "COPPER", "name": "Inner2 PWR (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 3000},
            {"layer_id": 363, "role": "DIELECTRIC", "name": "Prepreg 3313", "material": "FR4-3313", "thickness_mil": 3.913, "er": 4.10, "loss": 0.02, "z_index": 3001},
            {"layer_id": 2, "role": "COPPER", "name": "Bottom Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 9000},
            {"layer_id": 6, "role": "SOLDER_MASK", "name": "Bottom Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 10000},
        ),
    ),
    "JLC04161H-7628": StackupSpec(
        name="JLC04161H-7628",
        description="嘉立创 4 层 1.6mm 经济标准叠层 (7628 介质 0.2104mm, Er=4.6)",
        copper_layers=4,
        outer_cu_mil=1.378,
        inner_cu_mil=0.689,
        prepreg_mil=8.283,    # 0.2104 mm
        prepreg_er=4.60,
        prepreg_loss=0.02,
        core_mil=41.929,      # 1.065 mm
        core_er=4.60,
        core_loss=0.02,
        solder_mask_mil=0.59,
        solder_mask_er=3.5,
        layer_rows=(
            {"layer_id": 5, "role": "SOLDER_MASK", "name": "Top Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 3},
            {"layer_id": 1, "role": "COPPER", "name": "Top Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 1000},
            {"layer_id": 361, "role": "DIELECTRIC", "name": "Prepreg 7628", "material": "FR4-7628", "thickness_mil": 8.283, "er": 4.60, "loss": 0.02, "z_index": 1001},
            {"layer_id": 15, "role": "COPPER", "name": "Inner1 GND (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 2000},
            {"layer_id": 362, "role": "DIELECTRIC", "name": "Core FR4", "material": "FR4-Core", "thickness_mil": 41.929, "er": 4.60, "loss": 0.02, "z_index": 2001},
            {"layer_id": 16, "role": "COPPER", "name": "Inner2 PWR (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 3000},
            {"layer_id": 363, "role": "DIELECTRIC", "name": "Prepreg 7628", "material": "FR4-7628", "thickness_mil": 8.283, "er": 4.60, "loss": 0.02, "z_index": 3001},
            {"layer_id": 2, "role": "COPPER", "name": "Bottom Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 9000},
            {"layer_id": 6, "role": "SOLDER_MASK", "name": "Bottom Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 10000},
        ),
    ),
    "JLC04161H-2116": StackupSpec(
        name="JLC04161H-2116",
        description="嘉立创 4 层 1.6mm 中介质阻抗叠层 (2116 介质 0.1164mm, Er=4.16)",
        copper_layers=4,
        outer_cu_mil=1.378,
        inner_cu_mil=0.689,
        prepreg_mil=4.583,
        prepreg_er=4.16,
        prepreg_loss=0.02,
        core_mil=48.46,
        core_er=4.60,
        core_loss=0.02,
        solder_mask_mil=0.59,
        solder_mask_er=3.5,
        layer_rows=(
            {"layer_id": 5, "role": "SOLDER_MASK", "name": "Top Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 3},
            {"layer_id": 1, "role": "COPPER", "name": "Top Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 1000},
            {"layer_id": 361, "role": "DIELECTRIC", "name": "Prepreg 2116", "material": "FR4-2116", "thickness_mil": 4.583, "er": 4.16, "loss": 0.02, "z_index": 1001},
            {"layer_id": 15, "role": "COPPER", "name": "Inner1 GND (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 2000},
            {"layer_id": 362, "role": "DIELECTRIC", "name": "Core FR4", "material": "FR4-Core", "thickness_mil": 48.46, "er": 4.60, "loss": 0.02, "z_index": 2001},
            {"layer_id": 16, "role": "COPPER", "name": "Inner2 PWR (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 3000},
            {"layer_id": 363, "role": "DIELECTRIC", "name": "Prepreg 2116", "material": "FR4-2116", "thickness_mil": 4.583, "er": 4.16, "loss": 0.02, "z_index": 3001},
            {"layer_id": 2, "role": "COPPER", "name": "Bottom Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 9000},
            {"layer_id": 6, "role": "SOLDER_MASK", "name": "Bottom Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 10000},
        ),
    ),
    "JLC06161H-3313": StackupSpec(
        name="JLC06161H-3313",
        description="嘉立创 6 层 1.6mm 高速叠层 (L1-GND-Sig-Sig-PWR-L6, 3313 介质)",
        copper_layers=6,
        outer_cu_mil=1.378,
        inner_cu_mil=0.689,
        prepreg_mil=3.913,
        prepreg_er=4.10,
        prepreg_loss=0.02,
        core_mil=21.65,
        core_er=4.60,
        core_loss=0.02,
        solder_mask_mil=0.59,
        solder_mask_er=3.5,
        inner_prepreg_mil=7.826,
        inner_prepreg_er=4.10,
        layer_rows=(
            {"layer_id": 5, "role": "SOLDER_MASK", "name": "Top Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 3},
            {"layer_id": 1, "role": "COPPER", "name": "Top Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 1000},
            {"layer_id": 361, "role": "DIELECTRIC", "name": "Prepreg 3313", "material": "FR4-3313", "thickness_mil": 3.913, "er": 4.10, "loss": 0.02, "z_index": 1001},
            {"layer_id": 15, "role": "COPPER", "name": "Inner1 GND (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 2000},
            {"layer_id": 362, "role": "DIELECTRIC", "name": "Core1 FR4", "material": "FR4-Core", "thickness_mil": 21.65, "er": 4.60, "loss": 0.02, "z_index": 2001},
            {"layer_id": 16, "role": "COPPER", "name": "Inner2 Sig (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 3000},
            {"layer_id": 363, "role": "DIELECTRIC", "name": "Mid Prepreg 2x3313", "material": "FR4-3313", "thickness_mil": 7.826, "er": 4.10, "loss": 0.02, "z_index": 3001},
            {"layer_id": 17, "role": "COPPER", "name": "Inner3 Sig (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 4000},
            {"layer_id": 364, "role": "DIELECTRIC", "name": "Core2 FR4", "material": "FR4-Core", "thickness_mil": 21.65, "er": 4.60, "loss": 0.02, "z_index": 4001},
            {"layer_id": 18, "role": "COPPER", "name": "Inner4 PWR (0.5oz)", "material": "Copper", "thickness_mil": 0.689, "er": None, "loss": None, "z_index": 5000},
            {"layer_id": 365, "role": "DIELECTRIC", "name": "Prepreg 3313", "material": "FR4-3313", "thickness_mil": 3.913, "er": 4.10, "loss": 0.02, "z_index": 5001},
            {"layer_id": 2, "role": "COPPER", "name": "Bottom Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 9000},
            {"layer_id": 6, "role": "SOLDER_MASK", "name": "Bottom Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 10000},
        ),
    ),
    "JLC02161H": StackupSpec(
        name="JLC02161H",
        description="嘉立创 2 层 1.6mm 标准 FR4 叠层 (1oz 铜厚, 介质 1.51mm, Er=4.5)",
        copper_layers=2,
        outer_cu_mil=1.378,
        inner_cu_mil=0.0,
        prepreg_mil=59.449,
        prepreg_er=4.50,
        prepreg_loss=0.02,
        core_mil=59.449,
        core_er=4.50,
        core_loss=0.02,
        solder_mask_mil=0.59,
        solder_mask_er=3.5,
        layer_rows=(
            {"layer_id": 5, "role": "SOLDER_MASK", "name": "Top Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 3},
            {"layer_id": 1, "role": "COPPER", "name": "Top Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 1000},
            {"layer_id": 361, "role": "DIELECTRIC", "name": "FR4 Core", "material": "FR4", "thickness_mil": 59.449, "er": 4.50, "loss": 0.02, "z_index": 1001},
            {"layer_id": 2, "role": "COPPER", "name": "Bottom Layer (1oz)", "material": "Copper", "thickness_mil": 1.378, "er": None, "loss": None, "z_index": 9000},
            {"layer_id": 6, "role": "SOLDER_MASK", "name": "Bottom Solder Mask", "material": "Green Oil", "thickness_mil": 0.59, "er": 3.5, "loss": 0.02, "z_index": 10000},
        ),
    ),
}


# ---------------- Physical Transmission-Line Impedance Models ---------------- #

def microstrip_z0(
    width_mil: float,
    height_mil: float,
    thickness_mil: float,
    er: float,
    coated: bool = True,
) -> float:
    """Hammerstad-Jensen microstrip characteristic impedance Z0 (Ohms) with solder mask correction."""
    w = max(0.5, width_mil)
    h = max(0.5, height_mil)
    t = max(0.05, thickness_mil)
    u = w / h
    th = t / h

    # Copper thickness effective width correction
    x_coth = math.sqrt(6.517 * u)
    coth_val = 1.0 / math.tanh(x_coth) if x_coth < 20 else 1.0
    du1 = (th / math.pi) * math.log(1.0 + (4.0 * math.e) / (th * coth_val * coth_val))
    dur = 0.5 * (1.0 + 1.0 / math.cosh(math.sqrt(max(0.01, er - 1.0)))) * du1
    ur = max(1e-4, u + dur)

    # Hammerstad-Jensen effective permittivity
    a_u = (
        1.0
        + (1.0 / 49.0) * math.log((ur**4 + (ur / 52.0) ** 2) / (ur**4 + 0.432))
        + (1.0 / 18.7) * math.log(1.0 + (ur / 18.1) ** 3)
    )
    b_er = 0.564 * (((er - 0.9) / (er + 3.0)) ** 0.053)
    e_eff = 0.5 * (er + 1.0) + 0.5 * (er - 1.0) * ((1.0 + 10.0 / ur) ** (-a_u * b_er))

    # Coated microstrip green solder mask dielectric loading (calibrated to JLCPCB Polar Si9000)
    if coated:
        e_eff += 0.19 * math.exp(-0.22 * u)

    f_u = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-((30.666 / ur) ** 0.7528))
    z0_air = (376.730313 / (2.0 * math.pi)) * math.log(f_u / ur + math.sqrt(1.0 + (2.0 / ur) ** 2))
    return z0_air / math.sqrt(e_eff)


def microstrip_zdiff(
    width_mil: float,
    spacing_mil: float,
    height_mil: float,
    thickness_mil: float,
    er: float,
    coated: bool = True,
) -> float:
    """Edge-coupled differential microstrip impedance Zdiff (Ohms)."""
    z0 = microstrip_z0(width_mil, height_mil, thickness_mil, er, coated=coated)
    coupling = 0.48 * math.exp(-0.96 * max(0.5, spacing_mil) / max(0.5, height_mil))
    return 2.0 * z0 * (1.0 - coupling)


def stripline_z0(
    width_mil: float,
    h1_mil: float,
    h2_mil: float,
    thickness_mil: float,
    er: float,
) -> float:
    """IPC-2141 / Cohn symmetric & asymmetric stripline impedance Z0 (Ohms)."""
    w = max(0.5, width_mil)
    t = max(0.05, thickness_mil)
    b = max(1.0, h1_mil + h2_mil + t)
    # Effective symmetric dielectric height using harmonic weighting for mild asymmetry
    h_eff = 2.0 * (h1_mil * h2_mil) / max(0.5, h1_mil + h2_mil)
    b_eff = 2.0 * h_eff + t
    arg = (1.9 * b_eff) / (0.8 * w + t)
    if arg <= 1.05:
        arg = 1.05
    return (60.0 / math.sqrt(max(1.0, er))) * math.log(arg)


def stripline_zdiff(
    width_mil: float,
    spacing_mil: float,
    h1_mil: float,
    h2_mil: float,
    thickness_mil: float,
    er: float,
) -> float:
    """Edge-coupled differential stripline impedance Zdiff (Ohms)."""
    z0 = stripline_z0(width_mil, h1_mil, h2_mil, thickness_mil, er)
    b = max(1.0, h1_mil + h2_mil + thickness_mil)
    coupling = 0.347 * math.exp(-2.9 * max(0.5, spacing_mil) / b)
    return 2.0 * z0 * (1.0 - coupling)


def solve_microstrip_width(
    target_ohm: float,
    height_mil: float,
    thickness_mil: float,
    er: float,
    differential: bool = False,
    spacing_mil: float = 5.0,
    coated: bool = True,
) -> tuple[float, float]:
    """Bisection solver returning (width_mil, achieved_ohm) to < 0.02 Ohm precision."""
    lo, hi = 1.5, 250.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        z = (
            microstrip_zdiff(mid, spacing_mil, height_mil, thickness_mil, er, coated=coated)
            if differential
            else microstrip_z0(mid, height_mil, thickness_mil, er, coated=coated)
        )
        # Wider trace -> lower impedance
        if z > target_ohm:
            lo = mid
        else:
            hi = mid
    w_sol = 0.5 * (lo + hi)
    z_sol = (
        microstrip_zdiff(w_sol, spacing_mil, height_mil, thickness_mil, er, coated=coated)
        if differential
        else microstrip_z0(w_sol, height_mil, thickness_mil, er, coated=coated)
    )
    return w_sol, z_sol


def build_layer_phys_records(stackup_name: str, start_ticket: int) -> list[str]:
    """Build EasyEDA Pro schema-valid LAYER_PHYS log lines for a chosen JLCPCB stackup."""
    if stackup_name not in JLC_STACKUPS:
        raise ValueError(f"未知嘉立创叠层 '{stackup_name}'，可选: {', '.join(JLC_STACKUPS)}")
    spec = JLC_STACKUPS[stackup_name]
    lines: list[str] = []
    tk = start_ticket
    for row in spec.layer_rows:
        outer = {"type": "LAYER_PHYS", "ticket": tk, "id": json.dumps(["LAYER_PHYS", row["layer_id"]], separators=(",", ":"))}
        inner = {
            "material": row["material"],
            "thickness": round(float(row["thickness_mil"]), 3),
            "permittivity": row["er"],
            "lossTangent": row["loss"],
            "isKeepIsland": True,
            "zIndex": int(row["z_index"]),
        }
        lines.append(
            f"{json.dumps(outer, separators=(',', ':'))}||{json.dumps(inner, separators=(',', ':'))}|\n"
        )
        tk += 1
    return lines


def _classify_high_speed_net(net_name: str) -> tuple[str, float] | None:
    """Identify standard high-speed nets by naming convention -> (mode, target_ohm)."""
    n = net_name.upper().strip()
    if not n:
        return None
    if re.search(r"(USB.*(D[PM+-]|P|N)|^D[PM]$|^USB_D[+-]?$)", n):
        return ("DIFF", 90.0)
    if re.search(r"(ETH|MDI|HDMI|MIPI|LVDS|PCIE|SGMII|CAN[HL]|RS485)", n):
        return ("DIFF", 100.0)
    if re.search(r"(^RF|ANT|50R|50OHM|CLK$|SCK$|SCLK$|MCLK$|SWCLK)", n):
        return ("SE", 50.0)
    return None


def analyze_impedance(
    project: Eprj3Project | None,
    stackup_name: str = "auto",
    diff_spacing_mil: float = 5.0,
) -> ImpedanceReport:
    """Compute JLCPCB target trace widths and verify high-speed nets on a PCB."""
    pcb = project.primary_pcb if project else None
    if stackup_name == "auto":
        n_cu = len(pcb.copper_layer_ids) if pcb else 4
        if n_cu >= 6:
            stackup_name = "JLC06161H-3313"
        elif n_cu >= 4:
            stackup_name = "JLC04161H-3313"
        else:
            stackup_name = "JLC02161H"

    if stackup_name not in JLC_STACKUPS:
        raise ValueError(f"未知叠层 '{stackup_name}'，可选: {', '.join(JLC_STACKUPS)}")

    spec = JLC_STACKUPS[stackup_name]

    # Standard target impedance table for outer microstrip layers (Top/Bottom)
    target_defs = [
        ("单端 50 Ω (RF / 时钟 / SPI)", "SE", 50.0, None),
        ("差分 90 Ω (USB 2.0 D+/D-)", "DIFF", 90.0, diff_spacing_mil),
        ("差分 100 Ω (Ethernet / MIPI / HDMI)", "DIFF", 100.0, diff_spacing_mil),
    ]
    targets: list[dict[str, Any]] = []
    solved_widths: dict[tuple[str, float], float] = {}
    for label, mode, z_tgt, sp in target_defs:
        w_mil, z_ach = solve_microstrip_width(
            target_ohm=z_tgt,
            height_mil=spec.prepreg_mil,
            thickness_mil=spec.outer_cu_mil,
            er=spec.prepreg_er,
            differential=(mode == "DIFF"),
            spacing_mil=sp or diff_spacing_mil,
            coated=True,
        )
        solved_widths[(mode, z_tgt)] = w_mil
        targets.append(
            {
                "label": label,
                "mode": mode,
                "target_ohm": z_tgt,
                "spacing_mil": sp,
                "recommended_width_mil": round(w_mil, 2),
                "recommended_width_mm": round(mil_to_mm(w_mil), 3),
                "achieved_ohm": round(z_ach, 2),
                "feasible_on_jlc": w_mil >= 3.5,
            }
        )

    net_checks: list[ImpedanceNetCheck] = []
    if pcb is not None:
        # Group outer-layer tracks by net name
        tracks_by_net_layer: dict[tuple[str, int], list[float]] = defaultdict(list)
        for tr in pcb.tracks:
            if tr.net_name and tr.width > 0 and tr.layer_id in (LayerId.TOP, LayerId.BOTTOM):
                tracks_by_net_layer[(tr.net_name, tr.layer_id)].append(tr.width)

        for (net_name, lid), widths in sorted(tracks_by_net_layer.items()):
            cls = _classify_high_speed_net(net_name)
            if cls is None:
                continue
            mode, z_tgt = cls
            # Dominant width (median)
            sorted_w = sorted(widths)
            actual_w = sorted_w[len(sorted_w) // 2]
            sp = diff_spacing_mil if mode == "DIFF" else None
            calc_z = (
                microstrip_zdiff(actual_w, diff_spacing_mil, spec.prepreg_mil, spec.outer_cu_mil, spec.prepreg_er, coated=True)
                if mode == "DIFF"
                else microstrip_z0(actual_w, spec.prepreg_mil, spec.outer_cu_mil, spec.prepreg_er, coated=True)
            )
            err_pct = ((calc_z - z_tgt) / z_tgt) * 100.0
            abs_err = abs(err_pct)
            status = "PASS" if abs_err <= 10.0 else ("WARN" if abs_err <= 18.0 else "FAIL")
            rec_w = solved_widths.get((mode, z_tgt), actual_w)
            net_checks.append(
                ImpedanceNetCheck(
                    net_name=net_name,
                    mode=mode,
                    layer_name=layer_name(lid),
                    target_ohm=z_tgt,
                    actual_width_mil=round(actual_w, 2),
                    spacing_mil=sp,
                    recommended_width_mil=round(rec_w, 2),
                    calculated_ohm=round(calc_z, 2),
                    error_pct=round(err_pct, 1),
                    status=status,
                )
            )

    layers_out = [
        {
            "layer_id": r["layer_id"],
            "role": r["role"],
            "name": r["name"],
            "material": r["material"],
            "thickness_mil": r["thickness_mil"],
            "thickness_mm": round(mil_to_mm(r["thickness_mil"]), 4),
            "er": r["er"],
        }
        for r in spec.layer_rows
    ]

    return ImpedanceReport(
        stackup_name=spec.name,
        description=spec.description,
        total_thickness_mm=spec.total_thickness_mm,
        layers=layers_out,
        targets=targets,
        net_checks=net_checks,
    )
