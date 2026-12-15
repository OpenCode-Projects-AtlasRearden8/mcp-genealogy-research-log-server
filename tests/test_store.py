from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from genealogy_log.constants import (
    PRESUMED_DECEASED_AFTER_YEARS,
    SCHEMA_VERSION,
)
from genealogy_log.errors import NotFoundError, StorageError, ValidationError
from genealogy_log.store import ResearchStore
from tests.schema_utils import validate_document


@pytest.fixture
def store(tmp_path: Path) -> ResearchStore:
    return ResearchStore(tmp_path / "research")


def load_log(store: ResearchStore) -> dict[str, Any]:
    return json.loads(store.log_path.read_text(encoding="utf-8"))


def add_elenora(store: ResearchStore) -> dict[str, Any]:
    return store.add_person(
        "Elenora Whitfield",
        sex="female",
        aliases=["Ellen Whitfield"],
        notes="Synthetic sample person.",
    )


def test_missing_log_is_empty_until_first_write(store: ResearchStore) -> None:
    assert not store.log_path.exists()
    report = store.list_gaps(current_year=2026)
    assert report["summary"] == {
        "people": 0,
        "events": 0,
        "sources": 0,
        "citations": 0,
        "questions": 0,
        "open_questions": 0,
        "gap_count": 0,
    }
    assert report["gaps"] == []
    assert report["open_questions"] == []
    assert report["reference_year"] == 2026
    assert report["presumed_deceased_after_years"] == (
        PRESUMED_DECEASED_AFTER_YEARS
    )
    assert not store.log_path.exists()


def test_add_person_defaults_persistence_and_schema(
    store: ResearchStore,
) -> None:
    person = store.add_person("Elenora Whitfield")
    assert person == {
        "id": "p-0001",
        "name": "Elenora Whitfield",
        "sex": "unknown",
        "aliases": [],
        "notes": "",
    }
    assert store.log_path.is_file()
    stored = load_log(store)
    validate_document(stored, "research-log.schema.json")
    assert stored["schema_version"] == SCHEMA_VERSION
    assert stored["people"] == [person]

    reopened = ResearchStore(store.data_dir)
    second = reopened.add_person("Samuel Whitfield")
    assert second["id"] == "p-0002"
    assert len(load_log(reopened)["people"]) == 2


def test_add_person_normalizes_text_and_aliases(store: ResearchStore) -> None:
    person = store.add_person(
        "  Elenora Whitfield  ",
        sex="female",
        aliases=["Ellen", " Ellen ", "Whitfield, Elenora", "Ellen"],
        notes="  First note line.\nSecond line.  ",
    )
    assert person["name"] == "Elenora Whitfield"
    assert person["aliases"] == ["Ellen", "Whitfield, Elenora"]
    assert person["notes"] == "First note line.\nSecond line."
    validate_document(load_log(store), "research-log.schema.json")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": ""},
        {"name": "   "},
        {"name": None},
        {"name": 42},
        {"name": "x" * 201},
        {"name": "Valid Name", "sex": "girl"},
        {"name": "Valid Name", "sex": 1},
        {"name": "Valid Name", "aliases": "Ellen"},
        {"name": "Valid Name", "aliases": [""]},
        {"name": "Valid Name", "aliases": ["x" * 201]},
        {"name": "Valid Name", "aliases": [f"Alias {i}" for i in range(21)]},
        {"name": "Valid Name", "notes": 5},
        {"name": "Valid Name", "notes": "x" * 20001},
    ],
)
def test_add_person_validation_errors(
    store: ResearchStore, kwargs: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        store.add_person(**kwargs)
    assert not store.log_path.exists()


def test_ids_increment_independently_per_collection(
    store: ResearchStore,
) -> None:
    first = store.add_person("Elenora Whitfield")
    second = store.add_person("Samuel Whitfield")
    source = store.add_source("1850 United States Federal Census")
    event = store.add_event(
        "marriage", "12 Jun 1862", [first["id"], second["id"]]
    )
    citation = store.add_citation(
        source["id"], "event", event["id"], "entry 22"
    )
    question = store.add_question("Who were the parents of Elenora?")
    second_question = store.add_question("Where was Samuel born?")
    assert first["id"] == "p-0001"
    assert second["id"] == "p-0002"
    assert source["id"] == "s-0001"
    assert event["id"] == "e-0001"
    assert citation["id"] == "c-0001"
    assert question["id"] == "q-0001"
    assert second_question["id"] == "q-0002"
    validate_document(load_log(store), "research-log.schema.json")


def test_add_event_links_people_and_normalizes_fields(
    store: ResearchStore,
) -> None:
    elenora = store.add_person("Elenora Whitfield")
    samuel = store.add_person("Samuel Whitfield")
    event = store.add_event(
        "marriage",
        "  12 Jun 1862 ",
        [elenora["id"], samuel["id"], elenora["id"]],
        place="  Ross County, Ohio ",
        description="  Marriage return, book C.  ",
    )
    assert event == {
        "id": "e-0001",
        "type": "marriage",
        "date": "12 Jun 1862",
        "place": "Ross County, Ohio",
        "description": "Marriage return, book C.",
        "person_ids": ["p-0001", "p-0002"],
    }
    validate_document(load_log(store), "research-log.schema.json")


@pytest.mark.parametrize(
    ("event_type", "date_text", "person_ids", "place"),
    [
        ("baptism", "1850", ["p-0001"], ""),
        ("", "1850", ["p-0001"], ""),
        ("birth", "", ["p-0001"], ""),
        ("birth", "   ", ["p-0001"], ""),
        ("birth", "1850", [], ""),
        ("birth", "1850", "p-0001", ""),
        ("birth", "1850", [7], ""),
        ("birth", "1850", ["p-0001"], "x" * 301),
    ],
)
def test_add_event_validation_errors(
    store: ResearchStore,
    event_type: Any,
    date_text: Any,
    person_ids: Any,
    place: str,
) -> None:
    store.add_person("Elenora Whitfield")
    with pytest.raises(ValidationError):
        store.add_event(event_type, date_text, person_ids, place=place)
    assert len(load_log(store)["events"]) == 0


def test_add_event_rejects_unknown_person(store: ResearchStore) -> None:
    store.add_person("Elenora Whitfield")
    with pytest.raises(NotFoundError) as excinfo:
        store.add_event("birth", "abt 1842", ["p-0001", "p-9999"])
    message = str(excinfo.value)
    assert "p-9999" in message
    assert "add_person" in message
    assert load_log(store)["events"] == []


def test_add_source_defaults_and_validation(store: ResearchStore) -> None:
    source = store.add_source(
        "  1850 United States Federal Census, Ross County, Ohio  ",
        source_type="census",
        repository="  FamilySearch ",
        url="https://www.familysearch.org",
        accessed=" 2026-11-02 ",
        notes="  Household 118. ",
    )
    assert source == {
        "id": "s-0001",
        "title": "1850 United States Federal Census, Ross County, Ohio",
        "source_type": "census",
        "repository": "FamilySearch",
        "url": "https://www.familysearch.org",
        "accessed": "2026-11-02",
        "notes": "Household 118.",
    }
    minimal = store.add_source("Whitfield family Bible")
    assert minimal["source_type"] == "other"
    assert minimal["url"] == ""
    validate_document(load_log(store), "research-log.schema.json")

    invalid_calls = [
        {"title": ""},
        {"title": "Valid", "source_type": "scrapbook"},
        {"title": "Valid", "url": "ftp://example.org/record"},
        {"title": "Valid", "url": "javascript:alert(1)"},
        {"title": "Valid", "url": "https://exa mple.org/record"},
        {"title": "Valid", "url": "www.example.org/record"},
        {"title": "Valid", "url": "https://"},
        {"title": "Valid", "repository": 3},
    ]
    for kwargs in invalid_calls:
        with pytest.raises(ValidationError):
            store.add_source(**kwargs)
    assert len(load_log(store)["sources"]) == 2


def test_add_citation_links_people_and_events(store: ResearchStore) -> None:
    person = store.add_person("Elenora Whitfield")
    event = store.add_event("census", "1850", [person["id"]])
    source = store.add_source("1850 census", source_type="census")

    person_citation = store.add_citation(
        source["id"],
        "person",
        person["id"],
        "p. 3",
        confidence="high",
    )
    event_citation = store.add_citation(
        source["id"],
        "event",
        event["id"],
        "p. 214, dwelling 118, family 121",
        quote="Ellen Whitfield, age 8, born Ohio",
        confidence="medium",
        notes="Synthetic sample quote.",
    )
    assert person_citation == {
        "id": "c-0001",
        "source_id": "s-0001",
        "target_type": "person",
        "target_id": "p-0001",
        "locator": "p. 3",
        "quote": "",
        "confidence": "high",
        "notes": "",
    }
    assert event_citation["id"] == "c-0002"
    assert event_citation["target_id"] == "e-0001"
    assert event_citation["confidence"] == "medium"
    validate_document(load_log(store), "research-log.schema.json")


def test_add_citation_validation_errors(store: ResearchStore) -> None:
    person = store.add_person("Elenora Whitfield")
    event = store.add_event("birth", "abt 1842", [person["id"]])
    source = store.add_source("1850 census")

    with pytest.raises(NotFoundError, match="Source 's-9999' was not found"):
        store.add_citation("s-9999", "person", person["id"], "p. 1")
    with pytest.raises(NotFoundError, match="Person 'e-0001'"):
        store.add_citation(source["id"], "person", event["id"], "p. 1")
    with pytest.raises(NotFoundError, match="Event 'p-0001'"):
        store.add_citation(source["id"], "event", person["id"], "p. 1")
    with pytest.raises(NotFoundError, match="Person 'p-9999'"):
        store.add_citation(source["id"], "person", "p-9999", "p. 1")
    with pytest.raises(ValidationError):
        store.add_citation(source["id"], "family", person["id"], "p. 1")
    with pytest.raises(ValidationError):
        store.add_citation(source["id"], "person", person["id"], "")
    with pytest.raises(ValidationError):
        store.add_citation(
            source["id"], "person", person["id"], "p. 1", confidence="certain"
        )
    with pytest.raises(ValidationError):
        store.add_citation(source["id"], "person", person["id"], "x" * 501)
    assert load_log(store)["citations"] == []


def test_add_question_and_update(store: ResearchStore) -> None:
    person = store.add_person("Elenora Whitfield")
    question = store.add_question(
        "Who were the parents of Elenora Whitfield?",
        person_id=person["id"],
        priority="high",
        notes="  Check the 1850 household. ",
    )
    assert question == {
        "id": "q-0001",
        "question": "Who were the parents of Elenora Whitfield?",
        "person_id": "p-0001",
        "status": "open",
        "priority": "high",
        "notes": "Check the 1850 household.",
    }
    general = store.add_question(
        "Where was Samuel Whitfield born?", person_id=""
    )
    assert general["person_id"] is None
    assert general["priority"] == "medium"
    assert general["status"] == "open"

    updated = store.update_question(
        question["id"],
        status="in_progress",
        notes="Ordered the marriage register film.",
    )
    assert updated["status"] == "in_progress"
    assert updated["priority"] == "high"
    assert updated["notes"] == "Ordered the marriage register film."
    answered = store.update_question(general["id"], status="answered")
    assert answered["status"] == "answered"
    cleared = store.update_question(general["id"], notes="")
    assert cleared["notes"] == ""
    validate_document(load_log(store), "research-log.schema.json")

    with pytest.raises(NotFoundError, match="q-9999"):
        store.update_question("q-9999", status="answered")
    with pytest.raises(ValidationError):
        store.update_question(question["id"])
    with pytest.raises(ValidationError):
        store.update_question(question["id"], status="done")
    with pytest.raises(ValidationError):
        store.update_question(question["id"], priority="urgent")
    with pytest.raises(ValidationError):
        store.update_question(question["id"], notes=7)
    with pytest.raises(NotFoundError, match="p-9999"):
        store.add_question("Unlinked question?", person_id="p-9999")
    with pytest.raises(ValidationError):
        store.add_question("   ")
    with pytest.raises(ValidationError):
        store.add_question("Valid question?", person_id=5)
    with pytest.raises(ValidationError):
        store.add_question("Valid question?", priority="urgent")
    with pytest.raises(ValidationError):
        store.add_question("Valid question?", status="done")


def test_list_gaps_reports_unsourced_person_and_unused_source(
    store: ResearchStore,
) -> None:
    person = store.add_person("Uncited Person")
    source = store.add_source("Unused Book", source_type="book")
    report = store.list_gaps(current_year=2026)
    assert [
        (gap["target_type"], gap["target_id"], gap["kind"])
        for gap in report["gaps"]
    ] == [
        ("person", person["id"], "missing_birth"),
        ("person", person["id"], "no_events"),
        ("person", person["id"], "unsourced_person"),
        ("source", source["id"], "uncited_source"),
    ]
    assert report["summary"]["gap_count"] == 4
    assert report["summary"]["open_questions"] == 0
    for gap in report["gaps"]:
        assert gap["label"]
        assert gap["message"]
        assert gap["suggested_action"]
        assert set(gap) == {
            "kind",
            "target_type",
            "target_id",
            "label",
            "message",
            "suggested_action",
        }


def test_list_gaps_counts_event_citations_for_people(
    store: ResearchStore,
) -> None:
    person = store.add_person("Elenora Whitfield")
    source = store.add_source("1850 census", source_type="census")
    birth = store.add_event("birth", "abt 1842", [person["id"]])
    census = store.add_event("census", "1850", [person["id"]])
    store.add_citation(
        source["id"], "event", census["id"], "p. 214, dwelling 118"
    )
    report = store.list_gaps(current_year=2026)
    assert [
        (gap["target_type"], gap["target_id"], gap["kind"])
        for gap in report["gaps"]
    ] == [
        ("person", person["id"], "missing_death"),
        ("event", birth["id"], "unsourced_event"),
    ]
    assert report["summary"] == {
        "people": 1,
        "events": 2,
        "sources": 1,
        "citations": 1,
        "questions": 0,
        "open_questions": 0,
        "gap_count": 2,
    }
    death_gap_message = report["gaps"][0]["message"]
    assert "1842" in death_gap_message
    assert "110" in death_gap_message
    assert "2026" in death_gap_message


def test_list_gaps_missing_death_uses_110_year_threshold(
    store: ResearchStore,
) -> None:
    at_threshold = store.add_person("At Threshold")
    below_threshold = store.add_person("Below Threshold")
    has_death = store.add_person("Has Death Event")
    unknown_birth = store.add_person("Unknown Birth Year")
    store.add_event("birth", "1916", [at_threshold["id"]])
    store.add_event("birth", "1917", [below_threshold["id"]])
    store.add_event("birth", "1850", [has_death["id"]])
    store.add_event("death", "1900", [has_death["id"]])
    store.add_event("birth", "date unknown", [unknown_birth["id"]])

    report_2026 = store.list_gaps(current_year=2026)
    flagged_2026 = [
        gap["target_id"]
        for gap in report_2026["gaps"]
        if gap["kind"] == "missing_death"
    ]
    assert flagged_2026 == [at_threshold["id"]]

    report_2027 = store.list_gaps(current_year=2027)
    flagged_2027 = [
        gap["target_id"]
        for gap in report_2027["gaps"]
        if gap["kind"] == "missing_death"
    ]
    assert flagged_2027 == [at_threshold["id"], below_threshold["id"]]
    missing_birth_ids = [
        gap["target_id"]
        for gap in report_2026["gaps"]
        if gap["kind"] == "missing_birth"
    ]
    assert missing_birth_ids == []


def test_list_gaps_open_questions_sorted_by_priority(
    store: ResearchStore,
) -> None:
    blocked = store.add_question(
        "Did Samuel serve in the Civil War?", status="blocked", priority="low"
    )
    open_question = store.add_question("Who were the parents of Elenora?")
    in_progress = store.add_question(
        "When did the Whitfields move to Indiana?",
        status="in_progress",
        priority="high",
    )
    answered_question = store.add_question("Where was Samuel born?")
    store.update_question(answered_question["id"], status="answered")
    report = store.list_gaps(current_year=2026)
    assert [item["id"] for item in report["open_questions"]] == [
        in_progress["id"],
        open_question["id"],
        blocked["id"],
    ]
    assert report["summary"]["questions"] == 4
    assert report["summary"]["open_questions"] == 3
    assert report["summary"]["gap_count"] == 0


def test_search_log_empty_does_not_create_file(store: ResearchStore) -> None:
    result = store.search_log()
    assert result == {
        "query": "",
        "record_type": "all",
        "total": 0,
        "counts": {
            "people": 0,
            "events": 0,
            "sources": 0,
            "citations": 0,
            "questions": 0,
        },
        "records": {
            "people": [],
            "events": [],
            "sources": [],
            "citations": [],
            "questions": [],
        },
    }
    assert not store.log_path.exists()


def add_search_fixture(store: ResearchStore) -> dict[str, Any]:
    elenora = store.add_person(
        "Elenora Whitfield",
        sex="female",
        aliases=["Ellen Whitfield"],
        notes="Family Bible says born in Ohio.",
    )
    samuel = store.add_person(
        "Samuel Whitfield",
        sex="male",
        notes="Moved to Indiana after marriage.",
    )
    census_source = store.add_source(
        "1850 United States Federal Census, Ross County, Ohio",
        source_type="census",
        repository="FamilySearch",
    )
    birth = store.add_event(
        "birth",
        "abt 1842",
        [elenora["id"]],
        place="Ross County, Ohio",
    )
    census = store.add_event(
        "census",
        "1850",
        [elenora["id"], samuel["id"]],
        place="Ross County, Ohio",
        description="Listed as Ellen, age 8.",
    )
    citation = store.add_citation(
        census_source["id"],
        "event",
        census["id"],
        "p. 214, dwelling 118",
        quote="Ellen Whitfield, age 8, born Ohio",
    )
    parents = store.add_question(
        "Who were the parents of Elenora Whitfield?",
        person_id=elenora["id"],
        priority="high",
    )
    indiana = store.add_question(
        "When did Samuel move to Indiana?",
        person_id=samuel["id"],
    )
    return {
        "people": [elenora, samuel],
        "events": [birth, census],
        "sources": [census_source],
        "citations": [citation],
        "questions": [parents, indiana],
    }


def test_search_log_matches_fields_and_linked_records(
    store: ResearchStore,
) -> None:
    fixture = add_search_fixture(store)
    result = store.search_log(query="whitfield")
    assert result["query"] == "whitfield"
    assert result["record_type"] == "all"
    assert result["counts"] == {
        "people": 2,
        "events": 2,
        "sources": 0,
        "citations": 1,
        "questions": 2,
    }
    assert result["total"] == 7
    assert result["records"]["people"] == fixture["people"]
    assert result["records"]["events"] == fixture["events"]
    assert result["records"]["sources"] == []
    assert result["records"]["citations"] == fixture["citations"]
    assert result["records"]["questions"] == fixture["questions"]

    spaced = store.search_log(query="  WHITFIELD  ")
    assert spaced["query"] == "WHITFIELD"
    assert spaced["counts"] == result["counts"]

    ross_county = store.search_log(query="ross county")
    assert ross_county["counts"] == {
        "people": 0,
        "events": 2,
        "sources": 1,
        "citations": 1,
        "questions": 0,
    }
    assert ross_county["total"] == 4

    indiana = store.search_log(query="indiana")
    assert indiana["counts"] == {
        "people": 1,
        "events": 0,
        "sources": 0,
        "citations": 0,
        "questions": 1,
    }
    assert indiana["records"]["people"] == [fixture["people"][1]]
    assert indiana["records"]["questions"] == [fixture["questions"][1]]


def test_search_log_filters_by_record_type(store: ResearchStore) -> None:
    fixture = add_search_fixture(store)
    sources_only = store.search_log(query="familysearch", record_type="sources")
    assert sources_only["record_type"] == "sources"
    assert sources_only["counts"] == {"sources": 1}
    assert sources_only["total"] == 1
    assert list(sources_only["records"]) == ["sources"]
    assert sources_only["records"]["sources"] == fixture["sources"]

    questions_only = store.search_log(
        query="parents", record_type="questions"
    )
    assert questions_only["counts"] == {"questions": 1}
    assert questions_only["records"] == {
        "questions": [fixture["questions"][0]]
    }

    everything = store.search_log(query="", record_type="people")
    assert everything["record_type"] == "people"
    assert everything["counts"] == {"people": 2}
    assert everything["total"] == 2
    assert list(everything["records"]) == ["people"]

    no_match = store.search_log(query="nobody-xyz")
    assert no_match["total"] == 0
    assert no_match["counts"] == {
        "people": 0,
        "events": 0,
        "sources": 0,
        "citations": 0,
        "questions": 0,
    }
    assert all(records == [] for records in no_match["records"].values())


def test_search_log_returns_copies_and_accepts_defaults(
    store: ResearchStore,
) -> None:
    add_search_fixture(store)
    before = load_log(store)
    result = store.search_log(query=None, record_type=None)
    assert result["query"] == ""
    assert result["record_type"] == "all"
    assert result["total"] == 8
    result["records"]["people"][0]["name"] = "Changed In Memory"
    assert load_log(store) == before


def test_search_log_validation_errors(store: ResearchStore) -> None:
    with pytest.raises(ValidationError):
        store.search_log(query="x" * 201)
    with pytest.raises(ValidationError):
        store.search_log(query=42)
    with pytest.raises(ValidationError):
        store.search_log(record_type="families")
    with pytest.raises(ValidationError):
        store.search_log(record_type=7)
    assert not store.log_path.exists()


@pytest.mark.parametrize("year", [0, -1, 10000, "2026", 2026.0, True])
def test_list_gaps_rejects_invalid_reference_year(
    store: ResearchStore, year: Any
) -> None:
    with pytest.raises(ValidationError):
        store.list_gaps(current_year=year)


def test_export_gedcom_lite_full_document(store: ResearchStore) -> None:
    elenora = store.add_person(
        "Elenora Whitfield", sex="female", aliases=["Ellen Whitfield"]
    )
    samuel = store.add_person("Samuel Whitfield", sex="male")
    census_source = store.add_source(
        "1850 United States Federal Census, Ross County, Ohio",
        source_type="census",
        repository="FamilySearch",
        url="https://www.familysearch.org",
        accessed="2026-11-02",
    )
    death_source = store.add_source(
        "Ohio Death Certificates, 1908-1953", source_type="vital_record"
    )
    birth = store.add_event(
        "birth",
        "abt 1842",
        [elenora["id"]],
        place="Ross County, Ohio",
    )
    census = store.add_event(
        "census",
        "1850",
        [elenora["id"], samuel["id"]],
        place="Ross County, Ohio",
        description="Listed as Ellen Whitfield, age 8.",
    )
    death = store.add_event(
        "death", "1902", [elenora["id"]], place="Ross County, Ohio"
    )
    person_citation = store.add_citation(
        census_source["id"], "person", elenora["id"], "household 118"
    )
    event_citation = store.add_citation(
        death_source["id"],
        "event",
        death["id"],
        "certificate 214",
        confidence="high",
    )
    question = store.add_question(
        "Who were the parents of Elenora Whitfield?",
        person_id=elenora["id"],
        priority="high",
    )

    result = store.export_gedcom_lite()
    export_file = Path(result["path"])
    assert export_file == store.export_path
    assert export_file.is_file()
    document = result["document"]
    on_disk = json.loads(export_file.read_text(encoding="utf-8"))
    assert on_disk == document
    assert document["format"] == "gedcom-lite"
    assert document["version"] == "1.0"
    assert document["generated_by"] == {
        "name": "genealogy-research-log",
        "version": "1.0.0",
    }
    assert result["counts"] == {
        "individuals": 2,
        "events": 3,
        "sources": 2,
        "citations": 2,
        "research_questions": 1,
    }
    assert document["counts"] == result["counts"]

    individuals = {person["id"]: person for person in document["individuals"]}
    first = individuals[elenora["id"]]
    assert first["name"] == "Elenora Whitfield"
    assert first["sex"] == "female"
    assert first["aliases"] == ["Ellen Whitfield"]
    assert first["birth"] == {
        "date": "abt 1842",
        "place": "Ross County, Ohio",
    }
    assert first["death"] == {"date": "1902", "place": "Ross County, Ohio"}
    assert first["event_ids"] == [birth["id"], census["id"], death["id"]]
    assert first["citation_ids"] == [person_citation["id"]]
    second = individuals[samuel["id"]]
    assert second["birth"] is None
    assert second["death"] is None
    assert second["event_ids"] == [census["id"]]
    assert second["citation_ids"] == []

    events = {event["id"]: event for event in document["events"]}
    assert events[birth["id"]]["citation_ids"] == []
    assert events[census["id"]]["citation_ids"] == []
    assert events[death["id"]]["citation_ids"] == [event_citation["id"]]
    assert document["sources"] == [census_source, death_source]
    assert len(document["citations"]) == 2
    assert document["research_questions"] == [question]
    validate_document(document, "gedcom-lite.schema.json")
    validate_document(load_log(store), "research-log.schema.json")


def test_export_empty_log_is_valid(store: ResearchStore) -> None:
    result = store.export_gedcom_lite()
    assert result["counts"] == {
        "individuals": 0,
        "events": 0,
        "sources": 0,
        "citations": 0,
        "research_questions": 0,
    }
    document = result["document"]
    assert document["individuals"] == []
    assert document["events"] == []
    assert document["sources"] == []
    assert document["citations"] == []
    assert document["research_questions"] == []
    validate_document(document, "gedcom-lite.schema.json")
    assert not store.log_path.exists()


def test_export_does_not_mutate_research_log(store: ResearchStore) -> None:
    person = store.add_person("Elenora Whitfield")
    store.add_question("Who were her parents?", person_id=person["id"])
    before = load_log(store)
    store.export_gedcom_lite()
    assert load_log(store) == before


def test_manual_edit_roundtrip_and_id_continuation(
    store: ResearchStore,
) -> None:
    store.add_person("Elenora Whitfield")
    data = load_log(store)
    data["people"][0]["notes"] = "Edited directly in research-log.json."
    store.log_path.write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf-8"
    )
    reopened = ResearchStore(store.data_dir)
    exported = reopened.export_gedcom_lite()
    assert exported["document"]["individuals"][0]["notes"] == (
        "Edited directly in research-log.json."
    )
    second = reopened.add_person("Samuel Whitfield")
    assert second["id"] == "p-0002"


def _valid_log() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "people": [],
        "events": [],
        "sources": [],
        "citations": [],
        "questions": [],
    }


def test_corrupt_log_files_raise_storage_error(tmp_path: Path) -> None:
    data_dir = tmp_path / "corrupt"
    data_dir.mkdir()
    log_path = data_dir / "research-log.json"
    store = ResearchStore(data_dir)

    log_path.write_text("{not json", encoding="utf-8")
    with pytest.raises(StorageError, match="not valid JSON"):
        store.list_gaps()

    cases: list[tuple[Any, str]] = []
    wrong_version = _valid_log()
    wrong_version["schema_version"] = 2
    cases.append((wrong_version, "schema_version"))
    missing_collection = _valid_log()
    del missing_collection["events"]
    cases.append((missing_collection, "'events' must be a JSON array"))
    bad_person = _valid_log()
    bad_person["people"] = ["not a record"]
    cases.append((bad_person, "must be a JSON object"))
    missing_notes = _valid_log()
    missing_notes["people"] = [
        {"id": "p-0001", "name": "Elenora", "sex": "female", "aliases": []}
    ]
    cases.append((missing_notes, "notes must be a string"))
    bad_aliases = _valid_log()
    bad_aliases["people"] = [
        {
            "id": "p-0001",
            "name": "Elenora",
            "sex": "female",
            "aliases": "Ellen",
            "notes": "",
        }
    ]
    cases.append((bad_aliases, "aliases must be an array"))
    bad_events = _valid_log()
    bad_events["events"] = [
        {
            "id": "e-0001",
            "type": "birth",
            "date": "1842",
            "place": "",
            "description": "",
            "person_ids": "p-0001",
        }
    ]
    cases.append((bad_events, "person_ids must be an array"))
    bad_question = _valid_log()
    bad_question["questions"] = [
        {
            "id": "q-0001",
            "question": "Who?",
            "person_id": 7,
            "status": "open",
            "priority": "medium",
            "notes": "",
        }
    ]
    cases.append((bad_question, "person_id must be a string or null"))

    for payload, expected_message in cases:
        log_path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(StorageError, match=expected_message):
            store.list_gaps()

    log_path.write_text("[]", encoding="utf-8")
    with pytest.raises(StorageError, match="top level"):
        store.export_gedcom_lite()


@pytest.mark.parametrize("bad_dir", ["", "   ", None, 123])
def test_invalid_data_dir_is_rejected(bad_dir: Any) -> None:
    with pytest.raises(ValidationError):
        ResearchStore(bad_dir)


def test_writes_are_atomic_and_leave_no_temp_files(
    store: ResearchStore,
) -> None:
    store.add_person("Elenora Whitfield")
    assert sorted(path.name for path in store.data_dir.iterdir()) == [
        "research-log.json"
    ]
    store.add_source("1850 census")
    store.export_gedcom_lite()
    assert sorted(path.name for path in store.data_dir.iterdir()) == [
        "gedcom-lite.json",
        "research-log.json",
    ]
