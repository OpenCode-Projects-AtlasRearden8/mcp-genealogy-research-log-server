"""Plain-file storage and validation for the genealogy research log."""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .constants import (
    COLLECTIONS,
    CONFIDENCE_VALUES,
    DATA_FILENAME,
    EVENT_TYPES,
    EXPORT_FILENAME,
    EXPORT_FORMAT,
    EXPORT_VERSION,
    ID_PREFIXES,
    PRESUMED_DECEASED_AFTER_YEARS,
    PRIORITY_VALUES,
    QUESTION_STATUSES,
    RECORD_TYPE_FILTERS,
    SCHEMA_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    SEX_VALUES,
    SOURCE_TYPES,
    TARGET_COLLECTIONS,
    TARGET_LABELS,
    TARGET_TYPES,
)
from .errors import NotFoundError, StorageError, ValidationError

_YEAR_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")
_PRIORITY_RANK = {
    value: index for index, value in enumerate(PRIORITY_VALUES)
}
_MAX_TEXT = 20000
_MAX_NOTES = 20000
_MAX_NAME = 200
_MAX_DATE = 120
_MAX_PLACE = 300
_MAX_TITLE = 300
_MAX_REPOSITORY = 300
_MAX_URL = 2000
_MAX_ACCESSED = 100
_MAX_LOCATOR = 500
_MAX_QUOTE = 5000
_MAX_QUESTION = 500
_MAX_ID = 40
_MAX_ALIASES = 20

_REQUIRED_STRING_FIELDS = {
    "people": ("id", "name", "sex", "notes"),
    "events": ("id", "type", "date", "place", "description"),
    "sources": (
        "id",
        "title",
        "source_type",
        "repository",
        "url",
        "accessed",
        "notes",
    ),
    "citations": (
        "id",
        "source_id",
        "target_type",
        "target_id",
        "locator",
        "quote",
        "confidence",
        "notes",
    ),
    "questions": ("id", "question", "status", "priority", "notes"),
}
_REQUIRED_LIST_FIELDS = {
    "people": ("aliases",),
    "events": ("person_ids",),
}


def _clean_text(
    value: Any,
    field: str,
    *,
    required: bool = False,
    max_length: int = _MAX_TEXT,
    default: str = "",
) -> str:
    if value is None:
        value = default
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string.")
    cleaned = value.strip()
    if required and not cleaned:
        raise ValidationError(f"'{field}' is required and cannot be empty.")
    if len(cleaned) > max_length:
        raise ValidationError(
            f"'{field}' must be at most {max_length} characters."
        )
    return cleaned


def _clean_enum(
    value: Any,
    field: str,
    allowed: tuple[str, ...],
    default: str | None,
) -> str:
    if value is None:
        if default is None:
            raise ValidationError(
                f"'{field}' is required and must be one of: {', '.join(allowed)}."
            )
        value = default
    if not isinstance(value, str):
        raise ValidationError(
            f"'{field}' must be one of: {', '.join(allowed)}."
        )
    cleaned = value.strip()
    if cleaned not in allowed:
        preview = cleaned if len(cleaned) <= 60 else f"{cleaned[:57]}..."
        raise ValidationError(
            f"'{field}' must be one of: {', '.join(allowed)}; got {preview!r}."
        )
    return cleaned


def _clean_aliases(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError("'aliases' must be a list of strings.")
    cleaned: list[str] = []
    for index, alias in enumerate(value):
        text = _clean_text(
            alias,
            f"aliases[{index}]",
            required=True,
            max_length=_MAX_NAME,
        )
        if text not in cleaned:
            cleaned.append(text)
    if len(cleaned) > _MAX_ALIASES:
        raise ValidationError(
            f"'aliases' can contain at most {_MAX_ALIASES} entries."
        )
    return cleaned


def _clean_person_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ValidationError(
            "'person_ids' must be a non-empty list of person ids."
        )
    if not value:
        raise ValidationError(
            "'person_ids' must contain at least one person id."
        )
    cleaned: list[str] = []
    for index, person_id in enumerate(value):
        text = _clean_text(
            person_id,
            f"person_ids[{index}]",
            required=True,
            max_length=_MAX_ID,
        )
        if text not in cleaned:
            cleaned.append(text)
    return cleaned


def _clean_url(value: Any) -> str:
    url = _clean_text(value, "url", max_length=_MAX_URL)
    if not url:
        return ""
    if any(character.isspace() for character in url):
        raise ValidationError("'url' must not contain whitespace.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValidationError(
            "'url' must be an http:// or https:// URL, or left empty. "
            "URLs are stored as metadata and are never fetched."
        )
    return url


def _first_year(text: str) -> int | None:
    match = _YEAR_RE.search(text)
    if not match:
        return None
    year = int(match.group(1))
    if 1 <= year <= 9999:
        return year
    return None


def _person_search_terms(
    person_id: Any, people_by_id: dict[str, dict[str, Any]]
) -> list[str]:
    if not isinstance(person_id, str):
        return []
    person = people_by_id.get(person_id)
    if person is None:
        return []
    return [person["id"], person["name"], *person["aliases"]]


def _record_search_text(
    record_type: str,
    record: dict[str, Any],
    people_by_id: dict[str, dict[str, Any]],
    sources_by_id: dict[str, dict[str, Any]],
    events_by_id: dict[str, dict[str, Any]],
) -> str:
    if record_type == "people":
        parts = [
            record["id"],
            record["name"],
            record["sex"],
            record["notes"],
            *record["aliases"],
        ]
    elif record_type == "events":
        parts = [
            record["id"],
            record["type"],
            record["date"],
            record["place"],
            record["description"],
            *record["person_ids"],
        ]
        for person_id in record["person_ids"]:
            parts.extend(_person_search_terms(person_id, people_by_id))
    elif record_type == "sources":
        parts = [
            record["id"],
            record["title"],
            record["source_type"],
            record["repository"],
            record["url"],
            record["accessed"],
            record["notes"],
        ]
    elif record_type == "citations":
        parts = [
            record["id"],
            record["source_id"],
            record["target_type"],
            record["target_id"],
            record["locator"],
            record["quote"],
            record["confidence"],
            record["notes"],
        ]
        source = sources_by_id.get(record["source_id"])
        if source is not None:
            parts.append(source["title"])
        if record["target_type"] == "person":
            parts.extend(
                _person_search_terms(record["target_id"], people_by_id)
            )
        elif record["target_type"] == "event":
            event = events_by_id.get(record["target_id"])
            if event is not None:
                parts.extend(
                    [
                        event["type"],
                        event["date"],
                        event["place"],
                        event["description"],
                    ]
                )
                for person_id in event["person_ids"]:
                    parts.extend(
                        _person_search_terms(person_id, people_by_id)
                    )
    else:
        parts = [
            record["id"],
            record["question"],
            record["status"],
            record["priority"],
            record["notes"],
        ]
        parts.extend(
            _person_search_terms(record["person_id"], people_by_id)
        )
    return "\n".join(parts).casefold()


def _first_event_fact(
    events: list[dict[str, Any]], event_type: str
) -> dict[str, str] | None:
    for event in events:
        if event["type"] == event_type:
            return {"date": event["date"], "place": event["place"]}
    return None


def _gap(
    kind: str,
    target_type: str,
    target_id: str,
    label: str,
    message: str,
    suggested_action: str,
) -> dict[str, str]:
    return {
        "kind": kind,
        "target_type": target_type,
        "target_id": target_id,
        "label": label,
        "message": message,
        "suggested_action": suggested_action,
    }


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


class ResearchStore:
    """Reads and writes one research-log.json file plus a derived export."""

    def __init__(self, data_dir: str | os.PathLike[str]):
        if not isinstance(data_dir, (str, os.PathLike)):
            raise ValidationError("'data_dir' must be a filesystem path.")
        raw_path = os.fspath(data_dir)
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValidationError("'data_dir' cannot be empty.")
        self.data_dir = Path(raw_path).expanduser().resolve()
        self.log_path = self.data_dir / DATA_FILENAME
        self.export_path = self.data_dir / EXPORT_FILENAME

    @staticmethod
    def _empty_log() -> dict[str, Any]:
        log: dict[str, Any] = {"schema_version": SCHEMA_VERSION}
        for collection in COLLECTIONS:
            log[collection] = []
        return log

    def _invalid(self, detail: str) -> StorageError:
        return StorageError(
            f"{self.log_path} is not a valid genealogy research log: {detail}"
        )

    def _check_log_structure(self, data: Any) -> None:
        if not isinstance(data, dict):
            raise self._invalid("the top level must be a JSON object.")
        version = data.get("schema_version")
        if type(version) is not int or version != SCHEMA_VERSION:
            raise self._invalid(
                f"'schema_version' must be {SCHEMA_VERSION}."
            )
        for collection in COLLECTIONS:
            items = data.get(collection)
            if not isinstance(items, list):
                raise self._invalid(
                    f"'{collection}' must be a JSON array."
                )
            for index, item in enumerate(items):
                where = f"{collection}[{index}]"
                if not isinstance(item, dict):
                    raise self._invalid(f"{where} must be a JSON object.")
                for field in _REQUIRED_STRING_FIELDS[collection]:
                    if not isinstance(item.get(field), str):
                        raise self._invalid(
                            f"{where}.{field} must be a string."
                        )
                if not item["id"]:
                    raise self._invalid(f"{where}.id cannot be empty.")
                for field in _REQUIRED_LIST_FIELDS.get(collection, ()):
                    value = item.get(field)
                    if not isinstance(value, list) or not all(
                        isinstance(entry, str) for entry in value
                    ):
                        raise self._invalid(
                            f"{where}.{field} must be an array of strings."
                        )
                if collection == "questions":
                    if "person_id" not in item:
                        raise self._invalid(
                            f"{where}.person_id must be a string or null."
                        )
                    person_id = item.get("person_id")
                    if person_id is not None and not isinstance(
                        person_id, str
                    ):
                        raise self._invalid(
                            f"{where}.person_id must be a string or null."
                        )

    def _load(self) -> dict[str, Any]:
        if not self.log_path.exists():
            return self._empty_log()
        try:
            with self.log_path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except json.JSONDecodeError as exc:
            raise StorageError(
                f"{self.log_path} is not valid JSON: {exc.msg} "
                f"(line {exc.lineno}, column {exc.colno})."
            ) from exc
        except OSError as exc:
            raise StorageError(
                f"Could not read {self.log_path}: {exc}"
            ) from exc
        self._check_log_structure(data)
        return data

    def _save(self, log: dict[str, Any]) -> None:
        try:
            _atomic_write_json(self.log_path, log)
        except OSError as exc:
            raise StorageError(
                f"Could not write {self.log_path}: {exc}"
            ) from exc

    @staticmethod
    def _next_id(items: list[dict[str, Any]], prefix: str) -> str:
        pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
        highest = 0
        for item in items:
            identifier = item.get("id")
            if not isinstance(identifier, str):
                continue
            match = pattern.match(identifier)
            if match:
                highest = max(highest, int(match.group(1)))
        return f"{prefix}-{highest + 1:04d}"

    def _require_record(
        self,
        log: dict[str, Any],
        collection: str,
        record_id: Any,
        field: str,
        label: str,
    ) -> dict[str, Any]:
        cleaned = _clean_text(
            record_id, field, required=True, max_length=_MAX_ID
        )
        for item in log[collection]:
            if item["id"] == cleaned:
                return item
        raise NotFoundError(f"{label} '{cleaned}' was not found.")

    def add_person(
        self,
        name: Any,
        sex: Any = "unknown",
        aliases: Any = None,
        notes: Any = "",
    ) -> dict[str, Any]:
        log = self._load()
        person = {
            "id": self._next_id(log["people"], ID_PREFIXES["people"]),
            "name": _clean_text(
                name, "name", required=True, max_length=_MAX_NAME
            ),
            "sex": _clean_enum(sex, "sex", SEX_VALUES, "unknown"),
            "aliases": _clean_aliases(aliases),
            "notes": _clean_text(notes, "notes", max_length=_MAX_NOTES),
        }
        log["people"].append(person)
        self._save(log)
        return copy.deepcopy(person)

    def add_event(
        self,
        event_type: Any,
        date_text: Any,
        person_ids: Any,
        place: Any = "",
        description: Any = "",
    ) -> dict[str, Any]:
        log = self._load()
        cleaned_type = _clean_enum(
            event_type, "type", EVENT_TYPES, None
        )
        cleaned_date = _clean_text(
            date_text, "date", required=True, max_length=_MAX_DATE
        )
        cleaned_people = _clean_person_ids(person_ids)
        known_people = {person["id"] for person in log["people"]}
        missing = [
            person_id
            for person_id in cleaned_people
            if person_id not in known_people
        ]
        if missing:
            raise NotFoundError(
                "Unknown person id(s): "
                + ", ".join(missing)
                + ". Add each person with add_person first."
            )
        event = {
            "id": self._next_id(log["events"], ID_PREFIXES["events"]),
            "type": cleaned_type,
            "date": cleaned_date,
            "place": _clean_text(place, "place", max_length=_MAX_PLACE),
            "description": _clean_text(
                description, "description", max_length=_MAX_TEXT
            ),
            "person_ids": cleaned_people,
        }
        log["events"].append(event)
        self._save(log)
        return copy.deepcopy(event)

    def add_source(
        self,
        title: Any,
        source_type: Any = "other",
        repository: Any = "",
        url: Any = "",
        accessed: Any = "",
        notes: Any = "",
    ) -> dict[str, Any]:
        log = self._load()
        source = {
            "id": self._next_id(log["sources"], ID_PREFIXES["sources"]),
            "title": _clean_text(
                title, "title", required=True, max_length=_MAX_TITLE
            ),
            "source_type": _clean_enum(
                source_type, "source_type", SOURCE_TYPES, "other"
            ),
            "repository": _clean_text(
                repository, "repository", max_length=_MAX_REPOSITORY
            ),
            "url": _clean_url(url),
            "accessed": _clean_text(
                accessed, "accessed", max_length=_MAX_ACCESSED
            ),
            "notes": _clean_text(notes, "notes", max_length=_MAX_NOTES),
        }
        log["sources"].append(source)
        self._save(log)
        return copy.deepcopy(source)

    def add_citation(
        self,
        source_id: Any,
        target_type: Any,
        target_id: Any,
        locator: Any,
        quote: Any = "",
        confidence: Any = "medium",
        notes: Any = "",
    ) -> dict[str, Any]:
        log = self._load()
        source = self._require_record(
            log, "sources", source_id, "source_id", "Source"
        )
        cleaned_target_type = _clean_enum(
            target_type, "target_type", TARGET_TYPES, None
        )
        target = self._require_record(
            log,
            TARGET_COLLECTIONS[cleaned_target_type],
            target_id,
            "target_id",
            TARGET_LABELS[cleaned_target_type],
        )
        citation = {
            "id": self._next_id(log["citations"], ID_PREFIXES["citations"]),
            "source_id": source["id"],
            "target_type": cleaned_target_type,
            "target_id": target["id"],
            "locator": _clean_text(
                locator, "locator", required=True, max_length=_MAX_LOCATOR
            ),
            "quote": _clean_text(quote, "quote", max_length=_MAX_QUOTE),
            "confidence": _clean_enum(
                confidence, "confidence", CONFIDENCE_VALUES, "medium"
            ),
            "notes": _clean_text(notes, "notes", max_length=_MAX_NOTES),
        }
        log["citations"].append(citation)
        self._save(log)
        return copy.deepcopy(citation)

    def add_question(
        self,
        question: Any,
        person_id: Any = None,
        priority: Any = "medium",
        status: Any = "open",
        notes: Any = "",
    ) -> dict[str, Any]:
        log = self._load()
        linked_person: str | None = None
        if person_id is not None:
            if not isinstance(person_id, str):
                raise ValidationError(
                    "'person_id' must be a person id string or null."
                )
            if person_id.strip():
                linked_person = self._require_record(
                    log, "people", person_id, "person_id", "Person"
                )["id"]
        record = {
            "id": self._next_id(log["questions"], ID_PREFIXES["questions"]),
            "question": _clean_text(
                question,
                "question",
                required=True,
                max_length=_MAX_QUESTION,
            ),
            "person_id": linked_person,
            "status": _clean_enum(status, "status", QUESTION_STATUSES, "open"),
            "priority": _clean_enum(
                priority, "priority", PRIORITY_VALUES, "medium"
            ),
            "notes": _clean_text(notes, "notes", max_length=_MAX_NOTES),
        }
        log["questions"].append(record)
        self._save(log)
        return copy.deepcopy(record)

    def update_question(
        self,
        question_id: Any,
        status: Any = None,
        priority: Any = None,
        notes: Any = None,
    ) -> dict[str, Any]:
        log = self._load()
        record = self._require_record(
            log, "questions", question_id, "question_id", "Research question"
        )
        updates: dict[str, str] = {}
        if status is not None:
            updates["status"] = _clean_enum(
                status, "status", QUESTION_STATUSES, None
            )
        if priority is not None:
            updates["priority"] = _clean_enum(
                priority, "priority", PRIORITY_VALUES, None
            )
        if notes is not None:
            updates["notes"] = _clean_text(
                notes, "notes", max_length=_MAX_NOTES
            )
        if not updates:
            raise ValidationError(
                "At least one of 'status', 'priority', or 'notes' must be provided."
            )
        record.update(updates)
        self._save(log)
        return copy.deepcopy(record)

    def search_log(
        self, query: Any = "", record_type: Any = "all"
    ) -> dict[str, Any]:
        log = self._load()
        cleaned_query = _clean_text(query, "query", max_length=200)
        needle = cleaned_query.casefold()
        selected = _clean_enum(
            record_type, "record_type", RECORD_TYPE_FILTERS, "all"
        )
        collections = COLLECTIONS if selected == "all" else (selected,)
        people_by_id = {person["id"]: person for person in log["people"]}
        sources_by_id = {source["id"]: source for source in log["sources"]}
        events_by_id = {event["id"]: event for event in log["events"]}
        counts: dict[str, int] = {}
        matches: dict[str, list[dict[str, Any]]] = {}
        for collection in collections:
            matched = [
                copy.deepcopy(record)
                for record in log[collection]
                if needle
                in _record_search_text(
                    collection,
                    record,
                    people_by_id,
                    sources_by_id,
                    events_by_id,
                )
            ]
            counts[collection] = len(matched)
            matches[collection] = matched
        return {
            "query": cleaned_query,
            "record_type": selected,
            "total": sum(counts.values()),
            "counts": counts,
            "records": matches,
        }

    def list_gaps(self, current_year: int | None = None) -> dict[str, Any]:
        if current_year is None:
            current_year = date.today().year
        if type(current_year) is not int or not 1 <= current_year <= 9999:
            raise ValidationError(
                "'current_year' must be an integer between 1 and 9999."
            )
        log = self._load()

        citations_by_target: dict[tuple[str, str], list[dict[str, Any]]] = {}
        citations_by_source: dict[str, list[dict[str, Any]]] = {}
        for citation in log["citations"]:
            citations_by_target.setdefault(
                (citation["target_type"], citation["target_id"]), []
            ).append(citation)
            citations_by_source.setdefault(citation["source_id"], []).append(
                citation
            )

        events_by_person: dict[str, list[dict[str, Any]]] = {}
        for event in log["events"]:
            for person_id in event["person_ids"]:
                events_by_person.setdefault(person_id, []).append(event)

        gaps: list[dict[str, str]] = []

        for person in log["people"]:
            person_id = person["id"]
            person_events = events_by_person.get(person_id, [])
            has_citation = bool(
                citations_by_target.get(("person", person_id))
            ) or any(
                citations_by_target.get(("event", event["id"]))
                for event in person_events
            )
            if not has_citation:
                gaps.append(
                    _gap(
                        "unsourced_person",
                        "person",
                        person_id,
                        person["name"],
                        "No citation supports this person directly or through their events.",
                        "Add a source with add_source, then cite the person or one of their events with add_citation.",
                    )
                )
            if not person_events:
                gaps.append(
                    _gap(
                        "no_events",
                        "person",
                        person_id,
                        person["name"],
                        "No events are recorded for this person.",
                        "Add at least a birth, census, marriage, or death event with add_event.",
                    )
                )
            birth_events = [
                event for event in person_events if event["type"] == "birth"
            ]
            if not birth_events:
                gaps.append(
                    _gap(
                        "missing_birth",
                        "person",
                        person_id,
                        person["name"],
                        "No birth event is recorded for this person.",
                        "Search for a birth or baptism record and add it with add_event, or track the search with add_question.",
                    )
                )
            else:
                birth_years = [
                    year
                    for year in (
                        _first_year(event["date"]) for event in birth_events
                    )
                    if year is not None
                ]
                death_events = [
                    event
                    for event in person_events
                    if event["type"] == "death"
                ]
                if (
                    birth_years
                    and not death_events
                    and current_year - min(birth_years)
                    >= PRESUMED_DECEASED_AFTER_YEARS
                ):
                    birth_year = min(birth_years)
                    gaps.append(
                        _gap(
                            "missing_death",
                            "person",
                            person_id,
                            person["name"],
                            f"Birth year {birth_year} is at least {PRESUMED_DECEASED_AFTER_YEARS} years before {current_year}, so this person is presumed deceased, but no death event is recorded.",
                            "Add a death or burial event if found, or explain in the person's notes why the death record is unavailable.",
                        )
                    )

        for event in log["events"]:
            if citations_by_target.get(("event", event["id"])):
                continue
            gaps.append(
                _gap(
                    "unsourced_event",
                    "event",
                    event["id"],
                    f"{event['type']} event on {event['date']}",
                    "This event has no citation.",
                    "Add a source with add_source, then cite this event with add_citation.",
                )
            )

        for source in log["sources"]:
            if citations_by_source.get(source["id"]):
                continue
            gaps.append(
                _gap(
                    "uncited_source",
                    "source",
                    source["id"],
                    source["title"],
                    "No citation uses this source.",
                    "Attach it to a person or event with add_citation, or record in its notes that it is background reading.",
                )
            )

        target_order = {"person": 0, "event": 1, "source": 2}
        gaps.sort(
            key=lambda gap: (
                target_order[gap["target_type"]],
                gap["target_id"],
                gap["kind"],
            )
        )
        open_questions = [
            copy.deepcopy(question)
            for question in log["questions"]
            if question["status"] != "answered"
        ]
        open_questions.sort(
            key=lambda question: (
                _PRIORITY_RANK.get(
                    question["priority"], len(PRIORITY_VALUES)
                ),
                question["id"],
            )
        )
        summary = {
            "people": len(log["people"]),
            "events": len(log["events"]),
            "sources": len(log["sources"]),
            "citations": len(log["citations"]),
            "questions": len(log["questions"]),
            "open_questions": len(open_questions),
            "gap_count": len(gaps),
        }
        return {
            "summary": summary,
            "reference_year": current_year,
            "presumed_deceased_after_years": PRESUMED_DECEASED_AFTER_YEARS,
            "gaps": gaps,
            "open_questions": open_questions,
        }

    def export_gedcom_lite(self) -> dict[str, Any]:
        log = self._load()

        citations_by_target: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for citation in log["citations"]:
            citations_by_target.setdefault(
                (citation["target_type"], citation["target_id"]), []
            ).append(citation)

        events_by_person: dict[str, list[dict[str, Any]]] = {}
        for event in log["events"]:
            for person_id in event["person_ids"]:
                events_by_person.setdefault(person_id, []).append(event)

        individuals: list[dict[str, Any]] = []
        for person in log["people"]:
            person_events = events_by_person.get(person["id"], [])
            individuals.append(
                {
                    "id": person["id"],
                    "name": person["name"],
                    "sex": person["sex"],
                    "aliases": list(person["aliases"]),
                    "birth": _first_event_fact(person_events, "birth"),
                    "death": _first_event_fact(person_events, "death"),
                    "event_ids": [event["id"] for event in person_events],
                    "citation_ids": [
                        citation["id"]
                        for citation in citations_by_target.get(
                            ("person", person["id"]), []
                        )
                    ],
                    "notes": person["notes"],
                }
            )

        events = [
            {
                "id": event["id"],
                "type": event["type"],
                "date": event["date"],
                "place": event["place"],
                "description": event["description"],
                "person_ids": list(event["person_ids"]),
                "citation_ids": [
                    citation["id"]
                    for citation in citations_by_target.get(
                        ("event", event["id"]), []
                    )
                ],
            }
            for event in log["events"]
        ]

        sources = copy.deepcopy(log["sources"])
        citations = copy.deepcopy(log["citations"])
        questions = copy.deepcopy(log["questions"])
        counts = {
            "individuals": len(individuals),
            "events": len(events),
            "sources": len(sources),
            "citations": len(citations),
            "research_questions": len(questions),
        }
        document = {
            "format": EXPORT_FORMAT,
            "version": EXPORT_VERSION,
            "generated_by": {
                "name": SERVER_NAME,
                "version": SERVER_VERSION,
            },
            "counts": counts,
            "individuals": individuals,
            "events": events,
            "sources": sources,
            "citations": citations,
            "research_questions": questions,
        }
        try:
            _atomic_write_json(self.export_path, document)
        except OSError as exc:
            raise StorageError(
                f"Could not write {self.export_path}: {exc}"
            ) from exc
        return {
            "path": str(self.export_path),
            "counts": counts,
            "document": document,
        }
