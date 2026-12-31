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
MAX_CELLS = 256
TURN_LIMIT = 8.0
TURN_ZERO = 45.0
MAX_SOLIDS = 40
MAX_SIZE_MM = 1000
PART_SAMPLES = 4000
PART_FACE_SAMPLES = 40
PART_FACE_SHARE = 0.9
PART_IOU = 0.98
FACTS_PASS = 0.6
PAGE_LIMIT = 2 * 1024 * 1024
# For an order that is allowed, for its cost stated correctly, and for how close it is to the best one.
KILN_POINTS = (10, 10, 80)
# Nothing is left of the last ones once the best cost is only 60 % of the own one. A question can be stricter (``slope``).
KILN_SLOPE = 2.5
# For a number, for all numbers, for a line, and for all lines. With twelve lines this makes 100.
CENSUS_POINTS = (3, 12, 3, 16)
# For a rule, for the crossings of the best known grid, and off for a mistake. A third of these crossings earns nothing yet, and
# rules only count in a grid with some words.
CROSSWORD_POINTS = (5, 70, 5)
CROSSWORD_WORDS, CROSSWORD_LONG = 10, 7
# For the imbalance of the reference program, and off for every doubling, unless the question says something else (``step``).
SCALES_EQUAL, SCALES_STEP = 0.6, 0.15
SCALES_PASS = 0.6

# A change in semantics also requires a version bump, including for code-only fixes.
_RULES = {
    "exact": {"syntax": "final signed integer list", "credit": "per position"},
    "tangle": {"syntax": "final positive endpoint list", "credit": "per position"},
    "dials": {"syntax": "final decimal list", "inclusive_ticks": 1, "ticks": TICKS},
    "lines": {"words": "NFC, space separated", "credit": "per mechanical rule"},
    "relevance": {"syntax": "single line, ordered ids and integer net", "credit": "per field"},
    "fields": {"syntax": "last answer, one JSON object", "credit": "per field, or per position of an each field"},
    "pieces": {"valid": "turned, inside, disjoint", "credit": "per piece"},
    "chain": {"valid": "links, box, no cube twice", "credit": "cubes before the first mistake"},
    "outlines": {"valid": "count, connected, three outlines", "credit": "per outline until solved"},
    "cubes": {"credit": "intersection over union", "passed": "equal"},
    "turn": {"order": "x, y, z about fixed axes", "limit_degrees": TURN_LIMIT, "zero_degrees": TURN_ZERO},
    "part": {
        "solids": ["box", "cylinder", "prism"], "limit": MAX_SOLIDS, "size_mm": MAX_SIZE_MM, "samples": PART_SAMPLES,
        "face_samples": PART_FACE_SAMPLES, "face_share": PART_FACE_SHARE, "min_iou": PART_IOU,
        "boundary_offset_mm": BOUNDARY_OFFSET_MM, "credit": "features times intersection over union",
    },
    "facts": {"right": 1, "wrong": -1, "unanswered": 0, "passed": FACTS_PASS, "match": "letters and digits of any listed form"},
    "diagnostics": {
        "verdicts": {"share": 0.6, "right": 1, "wrong": -1, "unanswered": 0},
        "reports": {"share": 0.4, "right": 1, "false": -1, "ignored": "functions that were to be judged"},
    },
    "kiln": {"points": KILN_POINTS, "slope": KILN_SLOPE, "credit": "allowed, cost stated, and closeness to the best cost"},
    "census": {"points": CENSUS_POINTS, "credit": "per number that is true of the given text, per line, and for all of them"},
    "crossword": {
        "points": CROSSWORD_POINTS, "words": CROSSWORD_WORDS, "long": CROSSWORD_LONG,
        "credit": "per rule and for the crossings against the best known grid, less per mistake",
    },
    "scales": {
        "worker": "loadings", "equal": SCALES_EQUAL, "step": SCALES_STEP, "passed": SCALES_PASS,
        "credit": "imbalance against the reference program, mean of all cases",
    },
    "project": {"worker": "observations", "match": "equal JSON", "credit": "broken checks repaired, minus working ones broken"},
    "page": {"file": "index.html", "limit": PAGE_LIMIT, "credit": "0 to 100, given by the account"},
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
