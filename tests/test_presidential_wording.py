"""Presidential elections are direct: parties, coalitions and groups of
citizens are «предлагачи кандидата», not «подносиоци изборних листа»
(Закон о избору председника Републике, чл. 12, 17, 31). The decisions
must say so, and a presidential + parliamentary day must name both."""

from __future__ import annotations

import pytest
from docx import Document

from biracki_odbor.config import obrazlozenje, proposer
from biracki_odbor.config.candidacies import CandidaciesRegistry, Entity
from biracki_odbor.config.election import ElectionConfig, ElectionDates, ElectionInfo
from biracki_odbor.core.izmene_docx import IzmenaRecord, build_izmena_document
from biracki_odbor.core.prestanak_docx import generate_prestanak
from tests.test_izmene import _make_election_with_auth, _make_stalni_spec
from tests.test_phase1 import _make_oik
from tests.test_prestanak_docx import _make_spec as _prestanak_spec

PRES = ["presidential"]
PARL = ["parliamentary"]
BOTH = ["presidential", "parliamentary"]


# ── wording helper ────────────────────────────────────────────────

def test_list_only_elections_keep_the_exact_old_wording() -> None:
    ph = proposer.placeholders(PARL)
    assert ph["predlagac"] == "подносилац проглашене изборне листе"
    assert ph["predlagaca_mn_np"] == "подносилаца проглашених изборних листа кандидата за народне посланике"
    assert proposer.placeholders([]) == ph, "no types configured = list wording, as before"


def test_presidential_and_concurrent_wording() -> None:
    assert proposer.placeholders(PRES)["predlagac"] == "предлагач проглашеног кандидата"
    assert proposer.placeholders(PRES)["predlagac_np"] == "предлагач проглашеног кандидата", \
        "the MP suffix belongs to lists only"
    both = proposer.placeholders(BOTH)["predlagac_np"]
    assert both == ("предлагач проглашеног кандидата, односно подносилац проглашене"
                    " изборне листе кандидата за народне посланике")


# ── extended-board reasoning (Решења) ─────────────────────────────

def _reasoning(tmp_path, types) -> str:
    path = tmp_path / "obrazlozenje_prosireni.json"   # seeds the extended-board text
    paras = obrazlozenje.render("Одлука РИК", "Мионица", path=path, election_types=types)
    return "\n".join("".join(t for t, _ in p) for p in paras)


def test_presidential_reasoning_names_candidate_proposers(tmp_path) -> None:
    text = _reasoning(tmp_path, PRES)
    assert "на основу благовремено примљених предлога предлагача проглашених кандидата" in text
    assert "Против овог решења предлагач проглашеног кандидата," in text
    assert "Чланом 8. став 1. Закона о избору председника Републике" in text
    assert "Чланом 31." not in text, "чл. 31 applies only when both elections are held together"


def test_concurrent_reasoning_cites_article_31_and_names_both(tmp_path) -> None:
    text = _reasoning(tmp_path, BOTH)
    assert "Чланом 31. Закона о избору председника Републике" in text
    assert "предлагача проглашених кандидата, односно подносилаца проглашених изборних листа" in text


def test_parliamentary_reasoning_is_unchanged(tmp_path) -> None:
    text = _reasoning(tmp_path, PARL)
    assert "предлога подносилаца проглашених изборних листа кандидата за народне посланике" in text
    assert "Против овог решења подносилац проглашене изборне листе," in text
    assert "председника Републике" not in text


def test_old_saved_reasoning_is_flagged_for_presidential(tmp_path) -> None:
    old = [obrazlozenje.Paragraph("uputstvo-pravno-sredstvo", [obrazlozenje.Segment(
        "Против овог решења подносилац проглашене изборне листе може поднети приговор.")])]
    law_quote = [obrazlozenje.Paragraph("sastav-prosirenog-odbora", [obrazlozenje.Segment(
        "Чланом 39. ... на предлог подносиоца проглашене изборне листе.")])]
    assert obrazlozenje.has_fixed_list_wording(old)
    assert not obrazlozenje.has_fixed_list_wording(law_quote), "quotes of the parliamentary law stay"
    seeded = obrazlozenje.load(force=True, path=tmp_path / "obrazlozenje_prosireni.json")
    assert not obrazlozenje.has_fixed_list_wording(seeded)


def test_preflight_warns_when_saved_reasoning_has_old_wording(tmp_path, monkeypatch) -> None:
    from biracki_odbor import app_paths
    from biracki_odbor.core.workflow import PROSIRENI_SPEC
    from biracki_odbor.validation import preflight
    from biracki_odbor.validation.reports import Codes

    path = tmp_path / "obrazlozenje_prosireni.json"
    obrazlozenje.save([obrazlozenje.Paragraph("zakljucak", [obrazlozenje.Segment(
        "на основу предлога подносилаца проглашених изборних листа")])], path=path)
    monkeypatch.setattr(app_paths, "obrazlozenje_path_for", lambda _spec: path)

    def codes(types):
        ec = ElectionConfig(election=ElectionInfo(types=types))
        report = preflight.preflight_phase3(tmp_path / "x.db", _make_oik(1), ec, spec=PROSIRENI_SPEC)
        return {i.code for i in report.warnings}

    assert Codes.REASONING_LIST_WORDING in codes(PRES)
    assert Codes.REASONING_LIST_WORDING not in codes(PARL)


# ── Измене: «на предлог …» per proposer ───────────────────────────

def _izmena_text(entities, party) -> str:
    ec = _make_election_with_auth()
    ec.election.types = BOTH
    ec.candidacies = CandidaciesRegistry(entities=entities)
    spec = _make_stalni_spec()
    spec.slug = "prosireni"
    spec.records = [IzmenaRecord(old_name="А", function="ЧЛАНА 1", new_name="Б",
                                 new_place="Уб", party=party)]
    doc = build_izmena_document(spec, _make_oik(7), ec)
    return "\n".join(p.text for p in doc.paragraphs) + "\n".join(
        c.text for t in doc.tables for r in t.rows for c in r.cells)


def test_izmena_names_a_presidential_proposer_as_candidate_proposer() -> None:
    e = Entity("ana-presidential", "Група грађана Ана", "group_of_citizens", "presidential", 1)
    text = _izmena_text([e], "ana-presidential")
    assert "на предлог предлагача кандидата ГРУПА ГРАЂАНА АНА" in text
    assert "Изборне листе ГРУПА" not in text


def test_izmena_names_a_party_in_both_elections_as_both() -> None:
    pres = Entity("sp-presidential", "Странка П", "party", "presidential", 1)
    parl = Entity("sp-parliamentary", "Странка П", "party", "parliamentary", 1,
                  linked_to_entity_id="sp-presidential")
    text = _izmena_text([pres, parl], "sp-parliamentary")
    assert "на предлог предлагача кандидата и подносиоца Изборне листе СТРАНКА П" in text


def test_izmena_list_proposer_keeps_the_old_wording() -> None:
    e = Entity("l-parliamentary", "Листа Л", "party", "parliamentary", 1)
    assert "на предлог подносиоца Изборне листе ЛИСТА Л" in _izmena_text([e], "l-parliamentary")


# ── Престанак ─────────────────────────────────────────────────────

@pytest.mark.parametrize("types,expected", [
    (PARL, "именовани и подносилац проглашене изборне листе кандидата за народне посланике"),
    (PRES, "именовани и предлагач проглашеног кандидата"),
])
def test_prestanak_legal_remedy_names_the_right_proposer(tmp_path, types, expected) -> None:
    ec = ElectionConfig(election=ElectionInfo(
        dates=ElectionDates(date_full="25. октобар 2026. године"), types=types))
    ec.document.number_prefix = "013-5-30"
    out = generate_prestanak(_prestanak_spec(), _make_oik(3), ec, tmp_path)
    text = "\n".join(p.text for p in Document(out).paragraphs)
    assert expected in text
    if types == PRES:
        assert "изборне листе" not in text.split("УПУТСТВО О ПРАВНОМ СРЕДСТВУ")[1]


# ── UI ────────────────────────────────────────────────────────────

@pytest.fixture
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRACKI_ODBOR_HOME", str(tmp_path))
    from biracki_odbor import _release_info
    monkeypatch.setattr(_release_info, "GITHUB_REPO", "")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_lists_card_says_candidate_proposers_on_the_presidential_level(_home) -> None:
    from biracki_odbor.gui.app_state import AppState
    from biracki_odbor.gui.tabs.settings_election import ElectionSettingsTab
    tab = ElectionSettingsTab(AppState())
    try:
        tab._type_checks["presidential"].setChecked(True)
        tab._type_checks["parliamentary"].setChecked(True)
        title = lambda: tab._entities_section._title_lbl.text()  # noqa: E731
        header = lambda: tab.entities_table.table.horizontalHeaderItem(0).text()  # noqa: E731

        tab.level_combo.setCurrentIndex(tab.level_combo.findData("presidential"))
        assert (title(), tab.btn_add_entity.text(), header()) == (
            "Candidate proposers", "Add proposer", "Proposer ID")
        tab.level_combo.setCurrentIndex(tab.level_combo.findData("parliamentary"))
        assert (title(), tab.btn_add_entity.text()) == ("Electoral lists", "Add list")
        tab.level_combo.setCurrentIndex(tab.level_combo.findData(""))
        assert title() == "Lists and candidate proposers"
    finally:
        tab.deleteLater()


def test_izmene_warns_when_saved_reasoning_names_only_lists(_home, tmp_path) -> None:
    from biracki_odbor.core.workflow import PROSIRENI_SPEC
    from biracki_odbor.gui.tabs.izmene import IzmenaPanel
    from tests.test_corrections_prosireni_terminology import _make_state

    state = _make_state(tmp_path)
    panel = IzmenaPanel(PROSIRENI_SPEC, state, lambda jmbg: None)
    try:
        state.election.election.types = ["parliamentary"]
        panel._refresh_preview()
        assert panel.lbl_wording.isHidden(), "freshly seeded text uses placeholders"

        state.election.election.types = PRES
        old = obrazlozenje.Paragraph("pravna-pouka", [obrazlozenje.Segment(
            "Против овог решења подносилац проглашене изборне листе може поднети приговор.")])
        panel._cards = lambda: [type("C", (), {"to_paragraph": lambda self: old})()]
        panel._refresh_preview()
        assert not panel.lbl_wording.isHidden()
    finally:
        panel.deleteLater()
