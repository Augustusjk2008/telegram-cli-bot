"""Versioned scoring rules for new assessments of frozen inputs."""

from ..contracts import Grader, digest

VERSION = "2.0.0"
TEXT_LIMIT = 64 * 1024
WORKER_LIMIT = 512 * 1024
OBJ_LIMIT = 4 * 1024 * 1024
TICKS = 40
MIN_IOU = 0.96
MIN_FEATURE = 0.93
MAX_BOUNDS_ERROR = 0.01
SAMPLES = 3000
FEATURE_SAMPLES = 300
BOUNDARY_OFFSET_MM = 0.25
MIN_SEGMENTS = 64

# A change in semantics also requires a version bump, including for code-only fixes.
_RULES = {
    "exact": {"syntax": "final signed integer list", "credit": "per position"},
    "tangle": {"syntax": "final positive endpoint list", "credit": "per position"},
    "dials": {"syntax": "final decimal list", "inclusive_ticks": 1, "ticks": TICKS},
    "lines": {"words": "NFC, space separated", "credit": "per mechanical rule"},
    "relevance": {"syntax": "single line, ordered ids and integer net", "credit": "per field"},
    "fields": {"syntax": "last answer, one JSON object", "credit": "per field, or per position of an each field"},
    "exprlang": {"worker": "evaluate", "type": "int or null", "limit": WORKER_LIMIT},
    "ledger": {"worker": "process", "type": "bool array and integer balances", "limit": WORKER_LIMIT},
    "solid": {
        "format": "closed oriented OBJ", "limit": OBJ_LIMIT, "samples": SAMPLES,
        "feature_samples": FEATURE_SAMPLES, "min_iou": MIN_IOU, "min_feature": MIN_FEATURE,
        "max_bounds_error": MAX_BOUNDS_ERROR, "weights": [40, 40, 10, 10],
        "boundary_offset_mm": BOUNDARY_OFFSET_MM, "boundary_fraction": "2/3",
        "minimum_circle_segments": MIN_SEGMENTS,
        "features": ["hole00", "hole01", "hole10", "hole11", "bore", "boss", "pocket", "slot"],
    },
}


def corrected_grader(kind: str) -> Grader:
    definition = {
        "kind": kind, "version": VERSION, "rule": _RULES[kind],
        "violation_credit": 0, "text_limit": TEXT_LIMIT,
    }
    return Grader(kind, VERSION, digest(definition))
