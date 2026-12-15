from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from genealogy_log import constants
from genealogy_log.store import ResearchStore
from tests.schema_utils import load_schema, validate_document


def _minimal_log(**overrides: Any) -> dict[str, Any]:
    log: dict[str, Any] = {
        "schema_version": 1,
        "people": [],
        "events": [],
        "sources": [],
        "citations": [],
        "questions": [],
    }
    log.update(overrides)
    return log


def _person(**overrides: Any) -> dict[str, Any]:
    person = {
        "id": "p-0001",
        "name": "Elenora Whitfield",
        "sex": "female",
        "aliases": ["Ellen Whitfield"],
        "notes": "",
    }
    person.update(overrides)
    return person


def _source(**overrides: Any) -> dict[str, Any]:
    source = {
        "id": "s-0001",
        "title": "1850 United States Federal Census, Ross County, Ohio",
        "source_type": "census",
        "repository": "FamilySearch",
        "url": "https://www.familysearch.org",
        "accessed": "2026-11-02",
        "notes": "",
    }
    source.update(overrides)
    return source


def _citation(**overrides: Any) -> dict[str, Any]:
    citation = {
        "id": "c-0001",
        "source_id": "s-0001",
        "target_type": "person",
        "target_id": "p-0001",
        "locator": "household 118",
        "quote": "",
        "confidence": "medium",
        "notes": "",
    }
    citation.update(overrides)
    return citation


def test_schemas_are_valid_draft_2020_12() -> None:
    for name in ("research-log.schema.json", "gedcom-lite.schema.json"):
        schema = load_schema(name)
        Draft202012Validator.check_schema(schema)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_research_log_schema_matches_constants() -> None:
    schema = load_schema("research-log.schema.json")
    defs = schema["$defs"]
    assert set(schema["required"]) == {
        "schema_version",
        *constants.COLLECTIONS,
    }
    assert schema["properties"]["schema_version"]["const"] == (
        constants.SCHEMA_VERSION
    )
    assert defs["person"]["properties"]["sex"]["enum"] == list(
        constants.SEX_VALUES
    )
    assert defs["event"]["properties"]["type"]["enum"] == list(
        constants.EVENT_TYPES
    )
    assert defs["source"]["properties"]["source_type"]["enum"] == list(
        constants.SOURCE_TYPES
    )
    assert defs["citation"]["properties"]["target_type"]["enum"] == list(
        constants.TARGET_TYPES
    )
    assert defs["citation"]["properties"]["confidence"]["enum"] == list(
        constants.CONFIDENCE_VALUES
    )
    assert defs["question"]["properties"]["status"]["enum"] == list(
        constants.QUESTION_STATUSES
    )
    assert defs["question"]["properties"]["priority"]["enum"] == list(
        constants.PRIORITY_VALUES
    )


def test_gedcom_lite_schema_matches_constants() -> None:
    schema = load_schema("gedcom-lite.schema.json")
    defs = schema["$defs"]
    assert schema["properties"]["format"]["const"] == constants.EXPORT_FORMAT
    assert schema["properties"]["version"]["const"] == constants.EXPORT_VERSION
    assert set(schema["required"]) == {
        "format",
        "version",
        "generated_by",
        "counts",
        "individuals",
        "events",
        "sources",
        "citations",
        "research_questions",
    }
    assert defs["individual"]["properties"]["sex"]["enum"] == list(
        constants.SEX_VALUES
    )
    assert defs["exported_event"]["properties"]["type"]["enum"] == list(
        constants.EVENT_TYPES
    )
    assert defs["source"]["properties"]["source_type"]["enum"] == list(
        constants.SOURCE_TYPES
    )
    assert defs["citation"]["properties"]["target_type"]["enum"] == list(
        constants.TARGET_TYPES
    )
    assert defs["citation"]["properties"]["confidence"]["enum"] == list(
        constants.CONFIDENCE_VALUES
    )
    assert defs["question"]["properties"]["status"]["enum"] == list(
        constants.QUESTION_STATUSES
    )
    assert defs["question"]["properties"]["priority"]["enum"] == list(
        constants.PRIORITY_VALUES
    )


def test_research_log_schema_accepts_valid_records() -> None:
    log = _minimal_log(people=[_person()], sources=[_source()])
    event = {
        "id": "e-0001",
        "type": "birth",
        "date": "abt 1842",
        "place": "Ross County, Ohio",
        "description": "",
        "person_ids": ["p-0001"],
    }
    citation = _citation()
    question = {
        "id": "q-0001",
        "question": "Who were the parents of Elenora Whitfield?",
        "person_id": "p-0001",
        "status": "open",
        "priority": "high",
        "notes": "",
    }
    log["events"] = [event]
    log["citations"] = [citation]
    log["questions"] = [question]
    validate_document(log, "research-log.schema.json")
    event_citation = _citation(
        id="c-0002", target_type="event", target_id="e-0001"
    )
    log["citations"].append(event_citation)
    validate_document(log, "research-log.schema.json")


def _is_valid(schema_name: str, document: Any) -> bool:
    schema = load_schema(schema_name)
    return Draft202012Validator(schema).is_valid(document)


def test_research_log_schema_rejects_broken_shapes() -> None:
    assert not _is_valid("research-log.schema.json", _minimal_log(extra=1))
    assert not _is_valid(
        "research-log.schema.json", _minimal_log(people=[_person(id="x-1")])
    )
    assert not _is_valid(
        "research-log.schema.json", _minimal_log(people=[_person(sex="girl")])
    )
    assert not _is_valid(
        "research-log.schema.json",
        _minimal_log(people=[_person(aliases=["Ellen", "Ellen"])]),
    )
    assert not _is_valid(
        "research-log.schema.json",
        _minimal_log(sources=[_source(url="ftp://example.org/file")]),
    )
    person_with_event_id = _citation(target_id="e-0001")
    assert not _is_valid(
        "research-log.schema.json",
        _minimal_log(people=[_person()], citations=[person_with_event_id]),
    )
    event_with_person_id = _citation(
        target_type="event", target_id="p-0001"
    )
    assert not _is_valid(
        "research-log.schema.json",
        _minimal_log(people=[_person()], citations=[event_with_person_id]),
    )
    assert _is_valid(
        "research-log.schema.json",
        _minimal_log(people=[_person()], citations=[_citation()]),
    )


def load_log_file(
    store: ResearchStore, filename: str = "research-log.json"
) -> Any:
    return json.loads(
        (store.data_dir / filename).read_text(encoding="utf-8")
    )


def test_schema_files_validate_store_written_files(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path / "schema-store")
    person = store.add_person("Elenora Whitfield", sex="female")
    source = store.add_source(
        "1850 United States Federal Census, Ross County, Ohio",
        source_type="census",
    )
    event = store.add_event("census", "1850", [person["id"]])
    store.add_citation(
        source["id"], "event", event["id"], "p. 214, dwelling 118"
    )
    store.add_question(
        "Who were the parents of Elenora Whitfield?", person_id=person["id"]
    )
    validate_document(load_log_file(store), "research-log.schema.json")
    exported = store.export_gedcom_lite()
    validate_document(exported["document"], "gedcom-lite.schema.json")
    validate_document(
        load_log_file(store, "gedcom-lite.json"), "gedcom-lite.schema.json"
    )
