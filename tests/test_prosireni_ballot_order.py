"""Field report 2026-12-14: extended-composition решења printed another
list's name for „СПП" and ignored the ballot order.

Three separate causes, one test group each: the стални party table won the
name lookup; the internal slot number was printed instead of „Редни бр.";
saving the settings dropped the slot numbers, which then re-attributed
already submitted members to other lists."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document

from biracki_odbor.config.candidacies import CandidaciesRegistry, Entity
from biracki_odbor.core import popunjeni_cache
from biracki_odbor.core.izmene_docx import IzmenaRecord, IzmenaSpec, build_izmena_document
from biracki_odbor.core.models import Person
from biracki_odbor.core.phase2_aggregate import aggregate_party_files
from biracki_odbor.core.phase3_docx import generate_documents
from biracki_odbor.core.prosireni_allocation import (
    ballot_numbers, build_prosireni_allocation, canonical_slots,
)
from biracki_odbor.core.workflow import PROSIRENI_SPEC
from tests.test_jmbg import VALID_SAMPLES
from tests.test_phase1 import _make_oik
from tests.test_phase3 import _make_election

WRONG = "Изборна листа - ПАРЛАМЕНТАРНА ЛИСТА (СПП)"


def _entity(eid, name, order, slot=0, level="presidential"):
    return Entity(entity_id=eid, name=name, entity_type="party", level=level,
                  submission_order=order, slot_index=slot)


def _client_election():
    """СПП got slot 1 when the forms were made, but is 3rd on the ballot."""
    ec = _make_election()
    ec.party_full_names = {**ec.party_full_names, "СПП": WRONG}
    ec.candidacies = CandidaciesRegistry(entities=[
        _entity("СПП", "КАНДИДАТ ТРЕЋИ", 3, slot=1),
        _entity("ДРУГИ", "КАНДИДАТ ДРУГИ", 2, slot=2),
        _entity("ПРВИ", "КАНДИДАТ ПРВИ", 1, slot=3),
    ])
    return ec


def _person(slot, party, name, role="Члан", jmbg=0):
    return Person(bm_number=1, function=f"{role} [{slot}]", party=party,
                  first_name=name, last_name="Тест", jmbg=VALID_SAMPLES[jmbg],
                  mesto="Уб", adresa="Адреса", telefon="0641234567")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRACKI_ODBOR_HOME", str(tmp_path / "home"))


def test_decision_uses_candidate_name_and_ballot_order(tmp_path: Path) -> None:
    persons = [
        _person(1, "СПП", "Трећи", jmbg=0), _person(1, "СПП", "ТрећиЗам", "Заменик члана", 1),
        _person(2, "ДРУГИ", "Други", jmbg=2),
    ]
    result = generate_documents(
        persons, _make_oik(1), _client_election(), tmp_path / "out", spec=PROSIRENI_SPEC)
    rows = [[c.text for c in r.cells]
            for t in Document(result.files_written[0]).tables for r in t.rows
            if len(r.cells) == 5]
    assert [r[0] for r in rows] == ["2)", "", "3)", ""]
    assert rows[0][2] == "Други Тест" and "КАНДИДАТ ДРУГИ" in rows[0][4]
    assert rows[2][2] == "Трећи Тест" and "КАНДИДАТ ТРЕЋИ" in rows[2][4]
    assert rows[3][2] == "ТрећиЗам Тест"
    assert not any(WRONG in c for r in rows for c in r)


def test_stalni_name_lookup_still_prefers_the_party_table() -> None:
    ec = _client_election()
    assert ec.party_full_name("СПП") == (WRONG, True)
    assert ec.party_full_name("СПП", slug="prosireni") == ("КАНДИДАТ ТРЕЋИ", True)


def test_izmena_prints_the_same_name_and_number_as_the_decision() -> None:
    spec = IzmenaSpec(bm_number=1, bm_name="А", original_broj="1/2026",
                      original_date="1. децембра 2026. године", slug="prosireni",
                      records=[IzmenaRecord(old_name="Стари", new_name="Нови",
                                            function="ЧЛАН [1]", new_place="Уба", party="СПП")])
    text = "\n".join(p.text for p in build_izmena_document(
        spec, _make_oik(1), _client_election()).paragraphs)
    assert "ЧЛАН [3]" in text and "КАНДИДАТ ТРЕЋИ" in text
    assert "ЧЛАН [1]" not in text and "ПАРЛАМЕНТАРНА" not in text
    assert spec.records[0].function == "ЧЛАН [1]"   # caller's data untouched


def test_ballot_numbers_rank_when_orders_are_not_unique() -> None:
    reg = CandidaciesRegistry(entities=[
        _entity("лок", "Л", 1, level="local"), _entity("б", "Б", 2), _entity("а", "А", 1),
        _entity("без", "Без броја", 0),
    ])
    assert ballot_numbers(reg) == {"а": 1, "б": 2, "без": 3, "лок": 4}
    gap = CandidaciesRegistry(entities=[_entity("x", "X", 2), _entity("y", "Y", 6)])
    assert ballot_numbers(gap) == {"x": 2, "y": 6}


def test_old_forms_stay_with_their_list_after_slots_were_renumbered(
    tmp_path: Path, monkeypatch,
) -> None:
    """The state v0.106 leaves behind: forms say „Члан [1]" for СПП, then a
    settings save wiped the slots and the next run numbers СПП as 3."""
    ec = _client_election()
    for e in ec.candidacies.entities:
        e.slot_index = 0
    ec.election_uuid = "uuid"
    inbox = tmp_path / "in"
    inbox.mkdir()
    cache = popunjeni_cache.load(election_uuid="uuid")
    for slot, party, name, j in ((1, "СПП", "Трећи", 0), (2, "ДРУГИ", "Други", 1), (3, "ПРВИ", "Први", 2)):
        f = inbox / f"{slot}.xlsx"
        f.write_bytes(b"x")
        p = _person(slot, party, name, jmbg=j)
        cache.entries[str(f)] = popunjeni_cache.CacheEntry.from_parsed(
            f, [((1, p.function), p)], [], received_time_iso="2026-12-01T10:00:00",
            import_source="file_picker", party=party, imported_by="")
    popunjeni_cache.save(cache)

    allocs = build_prosireni_allocation(ec.candidacies, [1])
    result = aggregate_party_files(
        inbox, None, tmp_path / "committee.db", _make_oik(1), election=ec,
        spec=PROSIRENI_SPEC, allocations_override=allocs, max_workers=1)

    got = {p.party: (p.first_name, p.function) for p in result.persons if p.is_filled}
    assert got == {"СПП": ("Трећи", "Члан [3]"), "ДРУГИ": ("Други", "Члан [2]"),
                   "ПРВИ": ("Први", "Члан [1]")}


def test_saving_settings_keeps_slot_numbers() -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from biracki_odbor.gui.app_state import AppState
    from biracki_odbor.gui.tabs.settings_election import ElectionSettingsTab
    state = AppState()
    tab = ElectionSettingsTab(state)
    ec = _client_election()
    for e in ec.candidacies.entities:
        e.slot_index = 0
    tab._entity_rows = [e.to_dict() for e in ec.candidacies.entities]
    tab._refresh_entities_view()
    canonical_slots(ec.candidacies)     # Phase 1 runs after the tab loaded
    state._election = ec
    before = {e.entity_id: e.slot_index for e in ec.candidacies.entities}

    # Renaming a list's ID and changing its order keeps its slot too.
    row = dict(tab._visible_entity_rows[0], entity_id="СПП-НОВИ", submission_order=9)
    row.pop("slot_index")
    tab._entity_dialog = lambda *a, **k: row
    tab._edit_entity_row(0)

    after = {e.entity_id: e.slot_index for e in tab._collect_candidacies().entities}
    assert after == {"СПП-НОВИ": before["СПП"], "ДРУГИ": before["ДРУГИ"], "ПРВИ": before["ПРВИ"]}
