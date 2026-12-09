"""Shapes of the API's requests and responses.

Responses are plain dicts at runtime; these TypedDicts describe them for type checkers.
Unknown fields the API adds later stay in the dict and never break parsing.
Money is an integer in the currency's minor unit (`total_minor`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, TypedDict, Union

Slicer = Literal["bambu-studio", "creality-print", "elegoo-slicer", "orca-slicer", "prusa-slicer"]
SliceStatus = Literal["awaiting_model", "queued", "processing", "succeeded", "failed"]
PresetStatus = Literal["validating", "ready", "failed"]
Basis = Literal["gram", "hour", "order", "percent"]


class PresetRef(TypedDict):
    preset_id: str


# A system preset name, or one of your own presets.
PresetSelector = Union[str, PresetRef]


class ModelById(TypedDict):
    id: str


class _ModelByUrlRequired(TypedDict):
    source_url: str


class ModelByUrl(_ModelByUrlRequired, total=False):
    filename: str


class Supports(TypedDict, total=False):
    enabled: bool
    type: str
    build_plate_only: bool


class _SliceParamsRequired(TypedDict):
    slicer: Slicer
    printer: PresetSelector
    process: PresetSelector
    filament: PresetSelector


class SliceParams(_SliceParamsRequired, total=False):
    """Body of `slices.create`. Leave out `model` when you pass a file."""

    engine_release: str
    model_settings: Literal["preset", "model", "both"]
    plate_type: str
    scale: float  # The model's size in percent, 10 to 1000; 100 is as uploaded. Not on creality-print.
    orient: bool  # Let the slicer turn the model to print best. bambu-studio, elegoo-slicer and orca-slicer only.
    supports: Supports
    overrides: Dict[str, str]
    callback_url: str
    metadata: Dict[str, Any]
    model: Union[ModelById, ModelByUrl]


class Problem(TypedDict, total=False):
    type: str
    title: str
    status: int
    code: str
    errors: List[Dict[str, str]]


class Model(TypedDict):
    id: str
    status: Literal["fetching", "uploaded", "failed", "deleted"]
    filename: str
    format: Literal["stl", "3mf"]
    bytes: Optional[int]
    sha256: Optional[str]
    source_url: Optional[str]
    error: Optional[Dict[str, Optional[str]]]
    created_at: str
    expires_at: Optional[str]


class PriceLine(TypedDict):
    name: str
    basis: Basis
    amount: str
    amount_minor: int


class Price(TypedDict):
    currency: str
    total_minor: int
    lines: List[PriceLine]
    minimum_adjustment_minor: int


class SliceModelInfo(TypedDict):
    id: str
    filename: str
    bytes: Optional[int]


class SliceEngine(TypedDict):
    release: str
    slicer: Slicer
    version: str
    profiles: str


class SlicePreset(TypedDict):
    printer: str
    process: str
    filament: str
    plate: Optional[str]


class SupportResult(TypedDict):
    enabled: bool
    type: Optional[str]
    build_plate_only: Optional[bool]
    filament_g: Optional[float]
    print_time_s: Optional[float]


class PlateResult(TypedDict):
    index: int
    print_time_s: float
    model_time_s: Optional[float]
    silent_time_s: Optional[float]
    filament_g: float
    filament_mm: float
    support_filament_g: Optional[float]


class SliceResult(TypedDict):
    print_time_s: int
    model_time_s: Optional[int]
    silent_time_s: Optional[int]
    filament_g: float
    filament_mm: float
    support: SupportResult
    plates: List[PlateResult]
    applied: Dict[str, str]


class CodedError(TypedDict):
    code: str
    message: str


class Slice(TypedDict):
    id: str
    status: SliceStatus
    model: SliceModelInfo
    engine: SliceEngine
    preset: SlicePreset
    overrides: Dict[str, str]
    scale: Optional[float]  # None when sliced as uploaded
    orient: bool
    result: Optional[SliceResult]
    error: Optional[CodedError]
    price: Optional[Price]
    settings_source: Optional[Literal["preset", "model"]]
    paired_slice: Optional[Dict[str, str]]
    metadata: Optional[Dict[str, Any]]
    created_at: str
    finished_at: Optional[str]


class SliceList(TypedDict):
    data: List[Slice]
    next_cursor: Optional[str]


class PresetRelease(TypedDict):
    engine_release: str
    status: PresetStatus
    error: Optional[CodedError]
    validated_at: Optional[str]


class Preset(TypedDict):
    id: str
    slicer: Slicer
    kind: Literal["machine", "process", "filament"]
    name: str
    base: str
    settings: Dict[str, Union[str, List[str]]]
    status: PresetStatus
    releases: List[PresetRelease]
    used_in_pricing: List[str]
    created_at: str


class PresetList(TypedDict):
    data: List[Preset]


class PricingVariation(TypedDict, total=False):
    """A different amount for a line when a slice matches it. The first matching variation wins.

    Preset kinds (filament, machine, process) use slicer and preset or preset_id. "supports" uses value "on" or "off".
    "setting" uses slicer, key (such as sparse_infill_density) and value. "metadata" uses key and value.
    """

    kind: Literal["filament", "machine", "process", "supports", "setting", "metadata"]
    slicer: Slicer
    amount: str
    preset: str
    preset_id: Optional[str]
    preset_status: Optional[PresetStatus]
    key: str
    value: str


class PricingLine(TypedDict):
    name: str
    basis: Basis
    amount: str
    variations: List[PricingVariation]


class PricingRules(TypedDict):
    enabled: bool
    currency: str
    minimum: str
    lines: List[PricingLine]
    updated_at: str


class PricingResponse(TypedDict):
    data: Optional[PricingRules]


class PutPricingRequest(TypedDict):
    enabled: bool
    currency: str
    minimum: str
    lines: List[PricingLine]


class SlicerVersion(TypedDict):
    app_version: str
    presets: str  # "latest", or the preset version this app version stays on
    engine_release: Optional[str]  # the release it resolves to now


class SlicerVersionInput(TypedDict, total=False):
    app_version: str  # required
    presets: str  # "latest" (default) or a preset version


class SlicerSetting(TypedDict):
    slicer: Slicer
    mode: Literal["off", "latest", "pick"]
    engine_releases: List[str]
    default_engine_release: Optional[str]
    versions: List[SlicerVersion]


class SlicerList(TypedDict):
    data: List[SlicerSetting]


class EngineSupports(TypedDict):
    types: List[str]


class Engine(TypedDict):
    id: str
    slicer: Slicer
    version: str
    profiles: str
    status: Literal["active", "deprecated", "retired"]
    supports: EngineSupports
    released_at: Optional[str]
    app_released_at: Optional[str]  # releases sort by it, newest first
    retires_at: Optional[str]
    notes: Optional[str]  # the vendor's change notes


class EngineList(TypedDict):
    data: List[Engine]


class Printer(TypedDict):
    name: str
    vendor: str
    printer_model: Optional[str]
    plate_types: Optional[List[str]]
    default_process: Optional[str]
    default_filament: Optional[str]
    unsupported: Optional[str]


class PrinterList(TypedDict):
    data: List[Printer]


class Process(TypedDict):
    name: str
    vendor: str


class ProcessList(TypedDict):
    data: List[Process]


class Filament(TypedDict):
    name: str
    vendor: str
    plate_types: Optional[List[str]]
    density: Optional[float]


class FilamentList(TypedDict):
    data: List[Filament]


class PlateTypeList(TypedDict):
    data: List[str]


class SliceCompletedData(TypedDict):
    id: str
    result: SliceResult


class WebhookEvent(TypedDict, total=False):
    event_id: str
    event: str
    data: Dict[str, Any]
