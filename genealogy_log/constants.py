"""Shared constants for the genealogy research log."""

SERVER_NAME = "genealogy-research-log"
SERVER_TITLE = "Genealogy Research Log"
SERVER_VERSION = "1.0.0"

SCHEMA_VERSION = 1
DATA_FILENAME = "research-log.json"
EXPORT_FILENAME = "gedcom-lite.json"
EXPORT_FORMAT = "gedcom-lite"
EXPORT_VERSION = "1.0"
DEFAULT_DATA_DIR = "genealogy-data"

DEFAULT_PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)

COLLECTIONS = ("people", "events", "sources", "citations", "questions")
RECORD_TYPE_FILTERS = ("all", *COLLECTIONS)
ID_PREFIXES = {
    "people": "p",
    "events": "e",
    "sources": "s",
    "citations": "c",
    "questions": "q",
}

SEX_VALUES = ("female", "male", "other", "unknown")
EVENT_TYPES = (
    "birth",
    "death",
    "marriage",
    "census",
    "residence",
    "occupation",
    "immigration",
    "military",
    "burial",
    "other",
)
SOURCE_TYPES = (
    "census",
    "vital_record",
    "church_record",
    "newspaper",
    "cemetery",
    "oral_history",
    "book",
    "website",
    "other",
)
TARGET_TYPES = ("person", "event")
TARGET_COLLECTIONS = {"person": "people", "event": "events"}
TARGET_LABELS = {"person": "Person", "event": "Event"}
CONFIDENCE_VALUES = ("high", "medium", "low")
QUESTION_STATUSES = ("open", "in_progress", "answered", "blocked")
PRIORITY_VALUES = ("high", "medium", "low")

PRESUMED_DECEASED_AFTER_YEARS = 110
