"""Editable dispositive (диспозитив) of решења and решења о измени."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document

from biracki_odbor import app_paths
from biracki_odbor.config import dispozitiv as d
from biracki_odbor.config.obrazlozenje import Paragraph, parse_markdown_paragraph
from biracki_odbor.core.izmene_docx import IzmenaRecord, IzmenaSpec, build_izmena_document
from biracki_odbor.core.phase3_docx import generate_documents
from biracki_odbor.core.workflow import PROSIRENI_SPEC, STALNI_SPEC
from biracki_odbor.validation.reports import Codes
from tests.test_phase1 import _make_oik
from tests.test_phase3 import _make_election, _make_persons, _make_prosireni_persons


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRACKI_ODBOR_HOME", str(tmp_path / "home"))


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _p(pid: str, text: str, optional: bool = False) -> Paragraph:
    return Paragraph(id=pid, segments=parse_markdown_paragraph(text), optional=optional)


def _body(path_or_doc) -> list[str]:
    doc = path_or_doc if not isinstance(path_or_doc, Path) else Document(path_or_doc)
    return [p.text for p in doc.paragraphs]


def _izmena(slug="stalni", **rec) -> list[str]:
    spec = IzmenaSpec(bm_number=7, original_broj="5/2026", original_date="1. маја 2026. године",
                      slug=slug, records=[IzmenaRecord(
                          **{"old_name": "Стари Члан", "function": "ЧЛАНА 1", "new_name": "Нови Члан",
                             "new_place": "Уба", "party": "СНС", **rec})])
    return _body(build_izmena_document(spec, _make_oik(7), _make_election()))


# ── Documents ─────────────────────────────────────────────────────


def test_edited_text_is_printed_for_every_polling_station(tmp_path: Path) -> None:
    d.save(d.RESENJE, "stalni", [
        _p("imenovanje", "1. За бирачко место **{broj_bm}** ({sastav}) именују се:"),
        _p("dodato-1", "2. Чланови се позивају на обуку."),
        _p("skriveno", "Ово се не штампа.", optional=True),
        _p("tacka-3", "3. Ступа на снагу одмах."),
    ])
    files = generate_documents(
        _make_persons(), _make_oik(2), _make_election(), tmp_path / "out").files_written
    for n, f in enumerate(sorted(files), start=1):
        text = _body(f)
        assert f"1. За бирачко место {n} (сталном саставу) именују се:" in text
        i = text.index("2. Чланови се позивају на обуку.")
        assert text[i + 1] == "3. Ступа на снагу одмах."
        assert not any("не штампа" in t or "Ово решење објављује се" in t for t in text)
        bold = next(p for p in Document(f).paragraphs if p.text.startswith("1. За"))
        assert [r.text for r in bold.runs if r.bold] == [str(n)]


def test_each_workflow_and_document_has_its_own_text(tmp_path: Path) -> None:
    d.save(d.RESENJE, "prosireni", [_p("imenovanje", "ПРОШИРЕНИ {broj_bm}")])
    ec, oik = _make_election(), _make_oik(1)
    pro = generate_documents(_make_prosireni_persons(), oik, ec, tmp_path / "p", spec=PROSIRENI_SPEC)
    st = generate_documents(
        [p for p in _make_persons() if p.bm_number == 1], oik, ec, tmp_path / "s", spec=STALNI_SPEC)
    assert "ПРОШИРЕНИ 1" in _body(pro.files_written[0])
    assert not any("ПРОШИРЕНИ 1" in t for t in _body(st.files_written[0]))
    assert not any("ПРОШИРЕНИ" == t[:9] for t in _izmena("prosireni"))


def test_izmena_items_use_the_edited_wording() -> None:
    ps = {p.id: p for p in d.defaults(d.IZMENA, "stalni")}
    ps["zamena"] = _p("zamena", "{rb}. разрешава се {staro_ime}, именује се {novo_ime} ({mesto})")
    ps["tacka-2"] = _p("tacka-2", "2. Објавити на сајту општине {opstina}.")
    d.save(d.IZMENA, "stalni", list(ps.values()))
    text = _izmena()
    assert "1. разрешава се Стари Члан, именује се Нови Члан (Уба)" in text
    assert f"2. Објавити на сајту општине {_make_oik(1).municipality.name}." in text
    # A data correction keeps its own wording.
    assert any("исправља се податак о имену" in t for t in _izmena(is_correction=True, old_place="Уба"))


def test_unknown_code_is_printed_as_typed_and_spoils_nothing_else() -> None:
    assert d.segments(_p("x", "{broj_bm} и {nepoznat} и {"), {"broj_bm": 4}) == [
        ("4 и {nepoznat} и {", False)]


# ── Storage ───────────────────────────────────────────────────────


def test_blank_or_lost_fixed_text_falls_back_to_the_default() -> None:
    d.save(d.IZMENA, "stalni", [_p("tacka-2", "2. Моја."), _p("zamena", "  ")])
    loaded = d.load(d.IZMENA, "stalni")
    assert [p.id for p in loaded] == [*d.FIXED[d.IZMENA], "tacka-2"]
    assert d.fixed(loaded, "zamena") == d.fixed(d.defaults(d.IZMENA, "stalni"), "zamena")


def test_damaged_file_uses_the_defaults() -> None:
    path = app_paths.dispozitiv_path_for(d.RESENJE, "stalni")
    path.parent.mkdir(parents=True, exist_ok=True)
    for content in ("{not json", "[]", '{"version": 99}'):
        path.write_text(content, encoding="utf-8")
        assert d.load(d.RESENJE, "stalni") == d.defaults(d.RESENJE, "stalni")


def test_files_are_in_the_backup_and_removed_by_the_uninstaller() -> None:
    from biracki_odbor.core.backup import DEFAULT_INCLUDE
    uninstall = Path("biracki_odbor/installer/uninstall.py").read_text(encoding="utf-8")
    for doc in d.FIXED:
        for slug in ("stalni", "prosireni"):
            name = app_paths.dispozitiv_path_for(doc, slug).name
            assert name in DEFAULT_INCLUDE and name in uninstall


def test_default_texts_have_no_missing_or_unknown_codes() -> None:
    for doc in d.FIXED:
        for p in d.defaults(doc, "stalni"):
            assert d.check(doc, p) == ([], []), p.id


def test_preflight_warns_when_the_polling_station_number_is_gone() -> None:
    from biracki_odbor.validation.preflight import preflight_phase3
    args = (app_paths.master_path_for(STALNI_SPEC), _make_oik(1), _make_election())

    def codes():
        return {i.code for i in preflight_phase3(*args, spec=STALNI_SPEC).issues}

    assert Codes.DISPOSITIVE_CODE_MISSING not in codes()
    d.save(d.RESENJE, "stalni", [_p("imenovanje", "1. За бирачко место број 1 именују се:")])
    assert Codes.DISPOSITIVE_CODE_MISSING in codes()


# ── Editor ────────────────────────────────────────────────────────


def _editor(doc=d.RESENJE):
    from biracki_odbor.gui.widgets.dispozitiv_editor import DispozitivEditor
    return DispozitivEditor(doc, "stalni")


def _card(editor, pid):
    return next(c for c in editor.cards() if c.paragraph_id == pid)


def test_editing_saves_warns_and_resets(app, monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox
    path = app_paths.dispozitiv_path_for(d.RESENJE, "stalni")
    ed = _editor()
    ed._save()
    assert not path.exists()   # nothing changed, nothing written

    card = _card(ed, "imenovanje")
    assert card.lbl_warning.isHidden()
    card.editor.setPlainText("1. Именују се у {opstna}:")
    assert "{broj_bm}" in card.lbl_warning.text() and "{opstna}" in card.lbl_warning.text()
    ed._save()
    assert d.fixed(d.load(d.RESENJE, "stalni"), "imenovanje").segments[0].text.startswith("1. Именују")

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    ed._on_reset()
    assert not path.exists()
    assert "{broj_bm}" in _card(ed, "imenovanje").editor.toPlainText()


def test_points_can_be_added_moved_and_removed_but_point_1_stays(app) -> None:
    ed = _editor()
    ed._on_add()
    _card(ed, "dodato-1").editor.setPlainText("4. Ново.")
    ed._move(_card(ed, "dodato-1"), -1)
    ed._move(_card(ed, "tacka-2"), -1)   # already first: stays after point 1
    ed._remove(_card(ed, "tacka-3"))
    assert [p.id for p in d.load(d.RESENJE, "stalni")] == ["imenovanje", "tacka-2", "dodato-1"]


@pytest.mark.parametrize("slug", ["stalni", "prosireni"])
def test_resenje_preview_follows_the_editor(app, slug) -> None:
    from biracki_odbor.gui.app_state import AppState
    from biracki_odbor.gui.tabs.phase3 import Phase3Tab
    state = AppState()
    state._oik, state._election = _make_oik(1), _make_election()
    tab = Phase3Tab(state, spec=PROSIRENI_SPEC if slug == "prosireni" else STALNI_SPEC)
    try:
        assert "именују се:" in tab._preview.to_plain_text()
        _card(tab.dispozitiv, "imenovanje").editor.setPlainText("1. Место <{broj_bm}> одређује се:")
        tab.dispozitiv._save()
        assert "1. Место <1> одређује се:" in tab._preview.to_plain_text()
        tab._on_focus_changed(None, _card(tab.dispozitiv, "tacka-2").editor)
    finally:
        tab.deleteLater()


@pytest.mark.parametrize("slug", ["stalni", "prosireni"])
def test_izmena_preview_follows_the_editor(app, slug) -> None:
    from biracki_odbor.gui.app_state import AppState
    from biracki_odbor.gui.tabs.izmene import IzmenaPanel
    state = AppState()
    state._oik, state._election = _make_oik(3), _make_election()
    panel = IzmenaPanel(PROSIRENI_SPEC if slug == "prosireni" else STALNI_SPEC, state, lambda j: None)
    try:
        panel._selected_bm = 3
        panel._selected_records = [IzmenaRecord(
            old_name="Стари", function="ЧЛАНА 1", new_name="Нови", new_place="Уба", party="СНС")]
        _card(panel.dispozitiv, "zamena").editor.setPlainText("{rb}) место {staro_ime} долази {novo_ime}")
        panel.dispozitiv._save()
        text = panel._preview.to_plain_text()
        assert "1) место Стари долази Нови" in text
        assert "бирачко место број 3." in text
        panel._on_focus_changed(None, _card(panel.dispozitiv, "zamena").editor)
    finally:
        panel.deleteLater()


def test_document_parts_are_foldable_sections(app) -> None:
    from biracki_odbor.gui.app_state import AppState
    from biracki_odbor.gui.tabs.izmene import IzmenaPanel
    from biracki_odbor.gui.tabs.phase3 import Phase3Tab
    state = AppState()
    state._oik, state._election = _make_oik(1), _make_election()
    tab, panel = Phase3Tab(state), IzmenaPanel(STALNI_SPEC, state, lambda j: None)
    try:
        for w, legal in ((tab, tab.ed_legal), (panel, panel.ed_legal_basis)):
            assert w.sec_preamble.isAncestorOf(legal)
            assert w.sec_dispositive.isAncestorOf(w.dispozitiv)
            assert w.sec_rationale.isAncestorOf(w._cards_host)
            assert w.sec_preamble.is_expanded()
            assert not w.sec_dispositive.is_expanded() and not w.sec_rationale.is_expanded()
            w.sec_dispositive.toggle()
            assert not w.dispozitiv.isHidden() and w.sec_dispositive.is_expanded()
    finally:
        tab.deleteLater()
        panel.deleteLater()


def test_open_sections_fit_the_editing_pane(app) -> None:
    """Both panes used to be wider than their space, so the right edge of
    every field was cut off with no way to scroll to it."""
    from biracki_odbor.gui.app_state import AppState
    from biracki_odbor.gui.tabs.izmene import IzmenaPanel
    from biracki_odbor.gui.tabs.phase3 import Phase3Tab
    from PySide6.QtCore import Qt
    state = AppState()
    state._oik, state._election = _make_oik(1), _make_election()
    for w in (Phase3Tab(state), IzmenaPanel(STALNI_SPEC, state, lambda j: None)):
        policy = w._left_scroll.horizontalScrollBarPolicy()
        assert policy == Qt.ScrollBarPolicy.ScrollBarAsNeeded
        w.deleteLater()


@pytest.mark.parametrize("rec", [{}, {"is_chairman_lapse": True}])
def test_izmena_is_published_and_takes_effect_like_the_resenje(rec) -> None:
    text = _izmena(**rec)
    i = text.index("2. Ово решење објављује се на веб-презентацији Републичке изборне комисије.")
    assert text[i + 1] == "3. Ово решење ступа на снагу даном објављивања."


@pytest.mark.parametrize("types,expected", [
    (["presidential"], "за спровођење избора"),
    (["presidential", "local"], "за координирано спровођење избора"),
])
def test_coordinated_only_when_several_elections_are_held(tmp_path, types, expected) -> None:
    ec = _make_election()
    ec.election.types = types
    f = generate_documents(_make_persons(), _make_oik(2), ec, tmp_path / "o").files_written[0]
    assert expected in next(t for t in _body(f) if t.startswith("1. У бирачки одбор"))


def test_extended_izmena_names_no_president() -> None:
    point = next(t for t in _izmena("prosireni") if t.startswith("1. Мења се"))
    assert "Решење о именовању чланова и заменика чланова бирачког одбора у проширеном саставу" in point
    assert "председника" not in point
    assert "председника и чланова" in next(t for t in _izmena() if t.startswith("1. Мења се"))


@pytest.mark.parametrize("slug", ["stalni", "prosireni"])
@pytest.mark.parametrize("doc", [d.RESENJE, d.IZMENA])
def test_reset_brings_back_the_text_shipped_with_this_version(app, monkeypatch, doc, slug) -> None:
    import json
    from importlib import resources
    from PySide6.QtWidgets import QMessageBox
    from biracki_odbor.gui.widgets.dispozitiv_editor import DispozitivEditor
    shipped = {
        e["id"]: e.get(f"text_{slug}", e["text"]) for e in json.loads(
            resources.files("biracki_odbor.resources").joinpath("dispozitiv_defaults.json")
            .read_text(encoding="utf-8"))[doc]
        if not (slug == "prosireni" and e["id"] == "clan-41")
    }
    d.save(doc, slug, [_p(i, f"Стара верзија {i}") for i in shipped])
    ed = DispozitivEditor(doc, slug)
    assert all(c.editor.toPlainText().startswith("Стара верзија") for c in ed.cards())
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    ed.btn_reset.click()
    assert {c.paragraph_id: c.editor.toPlainText() for c in ed.cards()} == shipped
    assert d.load(doc, slug) == d.defaults(doc, slug)
