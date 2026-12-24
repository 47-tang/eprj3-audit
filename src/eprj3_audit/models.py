"""Core domain models, EasyEDA Pro layer definitions, and unit conversions."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import IntEnum
from pathlib import Path
from typing import Any


MIL_PER_MM = 1000.0 / 25.4
MM_PER_MIL = 0.0254


def mil_to_mm(val: float) -> float:
    return val * MM_PER_MIL


def mm_to_mil(val: float) -> float:
    return val * MIL_PER_MM


class LayerId(IntEnum):
    TOP = 1
    BOTTOM = 2
    TOP_SILK = 3
    BOTTOM_SILK = 4
    TOP_SOLDER = 5
    BOTTOM_SOLDER = 6
    TOP_PASTE = 7
    BOTTOM_PASTE = 8
    TOP_ASSEMBLY = 9
    BOTTOM_ASSEMBLY = 10
    OUTLINE = 11
    MULTI = 12
    DOCUMENT = 13
    MECHANICAL = 14
    INNER1 = 15
    INNER2 = 16
    INNER3 = 17
    INNER4 = 18
    INNER5 = 19
    INNER6 = 20
    INNER7 = 21
    INNER8 = 22
    INNER9 = 23
    INNER10 = 24
    INNER11 = 25
    INNER12 = 26
    INNER13 = 27
    INNER14 = 28
    INNER15 = 29
    INNER16 = 30
    HOLE = 47
    COMPONENT_SHAPE = 48
    COMPONENT_MARKING = 49
    PIN_SOLDERING = 50
    PIN_FLOATING = 51
    COMPONENT_MODEL = 52
    SHELL_OUTLINE_3D = 53
    SHELL_TOP_3D = 54
    SHELL_BOTTOM_3D = 55
    DRILL_DRAWING = 56
    RATLINE = 57
    TOP_STIFFENER = 58
    BOTTOM_STIFFENER = 59
    SUBSTRATE1 = 361


COPPER_LAYER_IDS = {LayerId.TOP, LayerId.BOTTOM} | set(range(15, 47))
SILK_LAYER_IDS = {LayerId.TOP_SILK, LayerId.BOTTOM_SILK}

STANDARD_LAYER_IDS = (
    set(range(1, 60))
    | set(range(71, 271))
    | set(range(361, 400))
    | {1001, 1002, 1003, 1004, 1005, 1006, 1007}
)

CANVAS_REQUIRED_DOC_TYPES = {
    "SCH_PAGE",
    "SYMBOL",
    "SIMULATION",
    "PCB",
    "FOOTPRINT",
    "PANEL",
    "PANEL_LIB",
}

CANVAS_FORBIDDEN_DOC_TYPES = {
    "FONT",
    "BLOB",
    "CONFIG",
    "BOARD",
    "DEVICE",
    "SCH",
    "SIMULATION_SCH",
}

LAYER_NAMES = {
    1: "Top Layer",
    2: "Bottom Layer",
    3: "Top Silkscreen",
    4: "Bottom Silkscreen",
    5: "Top Solder Mask",
    6: "Bottom Solder Mask",
    7: "Top Paste",
    8: "Bottom Paste",
    9: "Top Assembly",
    10: "Bottom Assembly",
    11: "Board Outline",
    12: "Multi-Layer",
    13: "Document",
    14: "Mechanical",
    47: "Hole",
    361: "Substrate1",
}
for _i in range(1, 33):
    LAYER_NAMES[14 + _i] = f"Inner{_i}"


def layer_name(layer_id: int) -> str:
    return LAYER_NAMES.get(layer_id, f"Layer {layer_id}")


@dataclass
class RawRecord:
    line_no: int
    record_index: int
    outer_type: str
    atom_id: str
    ticket: int
    inner_raw: str
    inner: Any
    deleted: bool = False
    parse_error: str | None = None


@dataclass
class AtomRecord:
    atom_id: str
    atom_type: str
    ticket: int
    client: str
    data: Any
    deleted: bool
    line_no: int
    record_index: int


@dataclass
class DocSegment:
    index: int
    doc_type: str
    uuid: str
    client: str
    update_time: int | None
    version: str | None
    head_ticket: int
    start_line: int
    deleted: bool = False
    max_ticket: int = 0
    raw_records: list[RawRecord] = field(default_factory=list)
    atoms: dict[str, AtomRecord] = field(default_factory=dict)

    @property
    def live_atoms(self) -> dict[str, AtomRecord]:
        return {k: v for k, v in self.atoms.items() if not v.deleted}


@dataclass
class SourceFile:
    path: Path
    byte_size: int
    has_bom: bool = False
    has_crlf: bool = False
    nul_padding_bytes: int = 0
    raw_newline_count: int = 0
    total_records: int = 0
    segments: list[DocSegment] = field(default_factory=list)
    file_errors: list[tuple[str, str, int]] = field(default_factory=list)


@dataclass
class ProjectIndex:
    name: str
    path: Path | None = None
    content: str = ""
    format_kind: str = "folder"
    boards: dict[str, Any] = field(default_factory=dict)
    schematics: dict[str, Any] = field(default_factory=dict)
    sheets: dict[str, Any] = field(default_factory=dict)
    pcbs: dict[str, Any] = field(default_factory=dict)
    panels: dict[str, Any] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)


@dataclass
class DeviceInfo:
    uuid: str
    title: str
    supplier_part: str = ""
    manufacturer: str = ""
    manufacturer_part: str = ""
    lcsc_part_name: str = ""
    supplier_footprint: str = ""
    tags: list[str] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class PadGeometry:
    atom_id: str
    comp_id: str
    designator: str
    pad_num: str
    layer_id: int
    x: float
    y: float
    width: float
    height: float
    angle: float
    pad_shape: str
    hole_width: float = 0.0
    hole_height: float = 0.0
    hole_type: str = "ROUND"
    plated: bool = True
    net_name: str = ""


@dataclass
class ComponentRecord:
    atom_id: str
    source_kind: str  # "PCB" or "SCH"
    designator: str
    unique_id: str
    x: float
    y: float
    angle: float
    layer_id: int
    device_uuid: str = ""
    device_name: str = ""
    footprint_uuid: str = ""
    footprint_name: str = ""
    symbol_uuid: str = ""
    supplier_part: str = ""
    manufacturer: str = ""
    manufacturer_part: str = ""
    add_into_bom: bool = True
    convert_to_pcb: bool = True
    sheet_name: str = ""
    dnp_variants: list[str] = field(default_factory=list)
    attrs: dict[str, str] = field(default_factory=dict)


@dataclass
class TrackSegment:
    atom_id: str
    layer_id: int
    net_name: str
    start_x: float
    start_y: float
    end_x: float
    end_y: float
    width: float
    locked: bool = False
    is_arc: bool = False
    arc_angle: float = 0.0

    @property
    def length_mil(self) -> float:
        dx = self.end_x - self.start_x
        dy = self.end_y - self.start_y
        return (dx * dx + dy * dy) ** 0.5


@dataclass
class ViaRecord:
    atom_id: str
    net_name: str
    x: float
    y: float
    hole_diameter: float
    via_diameter: float
    via_type: str = "NORMAL"
    locked: bool = False

    @property
    def annular_ring_mil(self) -> float:
        return (self.via_diameter - self.hole_diameter) / 2.0


@dataclass
class PourRecord:
    atom_id: str
    name: str
    layer_id: int
    net_name: str
    width: float
    keep_island: bool
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class SilkText:
    atom_id: str
    kind: str  # "STRING" or "ATTR"
    layer_id: int
    x: float
    y: float
    text: str
    font_size: float
    stroke_width: float
    parent_id: str = ""
    angle: float = 0.0


@dataclass
class StackupLayer:
    layer_id: int
    name: str
    material: str | None
    thickness_mil: float
    permittivity: float | None
    loss_tangent: float | None
    z_index: int


@dataclass
class BoardOutline:
    atom_id: str
    points: list[tuple[float, float]]
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    corner_radius: float = 0.0
    closed: bool = True

    @property
    def width_mil(self) -> float:
        return self.xmax - self.xmin

    @property
    def height_mil(self) -> float:
        return self.ymax - self.ymin

    @property
    def width_mm(self) -> float:
        return mil_to_mm(self.width_mil)

    @property
    def height_mm(self) -> float:
        return mil_to_mm(self.height_mil)

    @property
    def area_cm2(self) -> float:
        return (self.width_mm * self.height_mm) / 100.0


@dataclass
class PcbData:
    name: str
    source_path: Path
    doc_uuid: str
    max_ticket: int
    raw_record_count: int
    live_atom_count: int
    unit: str = "mil"
    active_layers: dict[int, dict[str, Any]] = field(default_factory=dict)
    copper_layer_ids: list[int] = field(default_factory=list)
    stackup: list[StackupLayer] = field(default_factory=list)
    outline: BoardOutline | None = None
    components: list[ComponentRecord] = field(default_factory=list)
    pads: list[PadGeometry] = field(default_factory=list)
    tracks: list[TrackSegment] = field(default_factory=list)
    vias: list[ViaRecord] = field(default_factory=list)
    pours: list[PourRecord] = field(default_factory=list)
    silk_texts: list[SilkText] = field(default_factory=list)
    nets: dict[str, dict[str, Any]] = field(default_factory=dict)
    pad_nets: dict[tuple[str, str, str], str] = field(default_factory=dict)
    rules: dict[str, Any] = field(default_factory=dict)
    panelized: bool = False


@dataclass
class SchSheetData:
    name: str
    schematic_name: str
    source_path: Path
    doc_uuid: str
    raw_record_count: int
    live_atom_count: int
    components: list[ComponentRecord] = field(default_factory=list)
    wire_nets: set[str] = field(default_factory=set)
    wire_count: int = 0


@dataclass
class Eprj3Project:
    root_path: Path
    name: str
    index: ProjectIndex | None = None
    source_files: list[SourceFile] = field(default_factory=list)
    devices: dict[str, DeviceInfo] = field(default_factory=dict)
    footprints: dict[str, dict[str, Any]] = field(default_factory=dict)
    symbols: dict[str, dict[str, Any]] = field(default_factory=dict)
    sheets: list[SchSheetData] = field(default_factory=list)
    pcbs: list[PcbData] = field(default_factory=list)
    variants: dict[str, dict[str, Any]] = field(default_factory=dict)
    sch_rules: list[dict[str, Any]] = field(default_factory=list)

    @property
    def primary_pcb(self) -> PcbData | None:
        return self.pcbs[0] if self.pcbs else None


@dataclass
class Finding:
    rule_id: str
    severity: str  # "error", "warning", "info"
    category: str  # "FORMAT", "DFM", "ERC", "BOM", "STACKUP", "IMPEDANCE"
    title: str
    message: str
    file: str = ""
    atom_id: str = ""
    layer_id: int | None = None
    location_mil: tuple[float, float] | None = None
    actual: str = ""
    limit: str = ""
    cost_impact: str = ""
    fixable: bool = False
    fix_hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.location_mil is not None:
            d["location_mm"] = [
                round(mil_to_mm(self.location_mil[0]), 3),
                round(mil_to_mm(self.location_mil[1]), 3),
            ]
        return d


@dataclass
class AuditReport:
    project_name: str
    project_path: str
    profile_name: str
    score: int
    cost_tier: str
    cost_triggers: list[str]
    summary: dict[str, Any]
    findings: list[Finding] = field(default_factory=list)
    bom: list[dict[str, Any]] = field(default_factory=list)
    parse_ms: float = 0.0
    audit_ms: float = 0.0

    def count_by_severity(self) -> dict[str, int]:
        counts = {"error": 0, "warning": 0, "info": 0}
        for f in self.findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_name": self.project_name,
            "project_path": self.project_path,
            "profile_name": self.profile_name,
            "score": self.score,
            "cost_tier": self.cost_tier,
            "cost_triggers": self.cost_triggers,
            "severity_counts": self.count_by_severity(),
            "summary": self.summary,
            "parse_ms": round(self.parse_ms, 2),
            "audit_ms": round(self.audit_ms, 2),
            "bom": self.bom,
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass
class ImpedanceNetCheck:
    net_name: str
    mode: str  # "SE" or "DIFF"
    layer_name: str
    target_ohm: float
    actual_width_mil: float
    spacing_mil: float | None
    recommended_width_mil: float
    calculated_ohm: float
    error_pct: float
    status: str  # "PASS", "WARN", "FAIL"


@dataclass
class ImpedanceReport:
    stackup_name: str
    description: str
    total_thickness_mm: float
    layers: list[dict[str, Any]]
    targets: list[dict[str, Any]]
    net_checks: list[ImpedanceNetCheck] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stackup_name": self.stackup_name,
            "description": self.description,
            "total_thickness_mm": round(self.total_thickness_mm, 3),
            "layers": self.layers,
            "targets": self.targets,
            "net_checks": [asdict(n) for n in self.net_checks],
        }


@dataclass
class FixAction:
    rule_id: str
    atom_id: str
    atom_type: str
    description: str
    before: str
    after: str
    ticket: int


@dataclass
class FixReport:
    source_path: str
    output_path: str
    dry_run: bool
    profile_name: str
    actions: list[FixAction]
    before_counts: dict[str, int]
    after_counts: dict[str, int]
    before_score: int
    after_score: int
    post_format_errors: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "output_path": self.output_path,
            "dry_run": self.dry_run,
            "profile_name": self.profile_name,
            "action_count": len(self.actions),
            "before_counts": self.before_counts,
            "after_counts": self.after_counts,
            "before_score": self.before_score,
            "after_score": self.after_score,
            "post_format_errors": self.post_format_errors,
            "actions": [asdict(a) for a in self.actions],
        }


@dataclass
class DiffResult:
    rev_a_name: str
    rev_b_name: str
    raw_line_diff_estimate: int
    semantic_change_count: int
    components_added: list[dict[str, Any]] = field(default_factory=list)
    components_removed: list[dict[str, Any]] = field(default_factory=list)
    components_moved: list[dict[str, Any]] = field(default_factory=list)
    components_changed: list[dict[str, Any]] = field(default_factory=list)
    bom_changes: list[dict[str, Any]] = field(default_factory=list)
    nets_added: list[str] = field(default_factory=list)
    nets_removed: list[str] = field(default_factory=list)
    pad_net_changes: list[dict[str, Any]] = field(default_factory=list)
    net_routing_deltas: list[dict[str, Any]] = field(default_factory=list)
    outline_change: dict[str, Any] | None = None
    stackup_change: dict[str, Any] | None = None
    pour_delta: int = 0
    via_delta: int = 0
    track_delta: int = 0
    dfm_regressions: list[dict[str, Any]] = field(default_factory=list)
    dfm_resolved: list[dict[str, Any]] = field(default_factory=list)
    dfm_unchanged_count: int = 0
    score_a: int = 100
    score_b: int = 100

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
