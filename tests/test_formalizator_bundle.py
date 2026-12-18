"""`.obrazac` bundles (formalizator.core.bundle): forms exported on one
machine must work on another, carry nothing personal, and never
overwrite what the receiving operator already has. One file can hold
several forms and export templates."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from formalizator.core import bundle, export_template_catalog, template_catalog
from formalizator.core.models import (
    CalibratedTemplate, CustomFieldDef, ExportColumnDef, ExportTemplateDef, FieldPosition,
)


def _form(home: Path, name: str = "НПРС-3", pdf: bytes = b"%PDF-1.4 form",
          filename: str = "nprs3.pdf") -> CalibratedTemplate:
    catalog = home / "templates"
    catalog.mkdir(parents=True, exist_ok=True)
    background = catalog / filename
    background.write_bytes(pdf)
    t = CalibratedTemplate(
        name=name, background_pdf_path=str(background),
        positions=[FieldPosition("jmbg_1", 0, 339.0, 413.7, width=15.8, align="center"),
                   FieldPosition("overilac", 0, 100.0, 120.0, bold=True)],
        custom_fields=[CustomFieldDef("overilac", "Оверилац", "universal", "Петар Петровић"),
                       CustomFieldDef("napomena", "Напомена")],
        form_id="NPRS-3", year="2026", municipality="Мионица",
    )
    template_catalog.save_template(catalog, t)
    return t


def _export(home: Path, name: str = "НПРС-4") -> ExportTemplateDef:
    source = home / "export_sources" / "nprs4.xlsx"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"xlsx bytes")
    e = ExportTemplateDef(name=name, columns=[ExportColumnDef("Име", ["full_name"], [], 2)],
                          source_file=str(source), header_row=7, sort_column_1="Име")
    export_template_catalog.save_template(home, e)
    return e


def test_exported_form_works_on_another_machine(tmp_path: Path) -> None:
    sender, receiver = tmp_path / "a", tmp_path / "b"
    original, export = _form(sender), _export(sender)
    out = bundle.pack(tmp_path / "x.obrazac", [original], [export])

    result = bundle.install(out, receiver / "templates", receiver)

    assert result.template_names == ["НПРС-3"] and not result.renamed
    got = template_catalog.find_by_name(receiver / "templates", "НПРС-3")
    assert got.positions == original.positions
    assert [(c.key, c.label, c.kind) for c in got.custom_fields] == [
        (c.key, c.label, c.kind) for c in original.custom_fields]
    assert Path(got.background_pdf_path).read_bytes() == b"%PDF-1.4 form"
    assert Path(got.background_pdf_path).parent == receiver / "templates"

    got_export = export_template_catalog.find_by_name(receiver, result.export_names[0])
    assert got_export.columns == export.columns and got_export.header_row == 7
    assert Path(got_export.source_file).read_bytes() == b"xlsx bytes"


def test_several_forms_travel_in_one_file(tmp_path: Path) -> None:
    """Two forms whose backgrounds share a filename must not overwrite
    each other — inside the file or on arrival."""
    sender, receiver = tmp_path / "a", tmp_path / "b"
    first = _form(sender, "НПРС-3", b"%PDF one", "obrazac.pdf")
    second = _form(sender / "other", "Закуп земљишта", b"%PDF two", "obrazac.pdf")
    out = bundle.pack(tmp_path / "x.obrazac", [first, second], [_export(sender)])

    result = bundle.install(out, receiver / "templates", receiver)

    assert result.template_names == ["НПРС-3", "Закуп земљишта"]
    assert result.export_names == ["НПРС-4"]
    pdfs = {t.name: Path(t.background_pdf_path).read_bytes()
            for t in template_catalog.load_catalog(receiver / "templates")}
    assert pdfs == {"НПРС-3": b"%PDF one", "Закуп земљишта": b"%PDF two"}


def test_bundle_carries_nothing_personal(tmp_path: Path) -> None:
    out = bundle.pack(tmp_path / "x.obrazac", [_form(tmp_path)], [_export(tmp_path)])
    with zipfile.ZipFile(out) as zf:
        raw = b"".join(zf.read(n) for n in zf.namelist() if n.endswith(".json")).decode("utf-8")
        form = json.loads(zf.read("forms/1/form.json"))
        exp = json.loads(zf.read("exports/1/export.json"))
    assert "Петар" not in raw and "Мионица" not in raw
    assert str(tmp_path) not in raw and "\\" not in form["background_pdf_path"]
    assert form["background_pdf_path"] == "nprs3.pdf" and exp["source_file"] == "nprs4.xlsx"


def test_operator_is_told_what_gets_removed(tmp_path: Path) -> None:
    removed = bundle.removed_personal(_form(tmp_path))
    assert removed == ["подразумевана вредност поља „Оверилац”: Петар Петровић", "општина: Мионица"]


def test_import_never_overwrites_an_existing_form(tmp_path: Path) -> None:
    home = tmp_path / "home"
    mine = _form(home, pdf=b"%PDF mine")
    out = bundle.pack(tmp_path / "x.obrazac", [_form(tmp_path / "other", pdf=b"%PDF theirs")])

    first = bundle.install(out, home / "templates", home)
    second = bundle.install(out, home / "templates", home)

    assert (first.template_names, second.template_names) == (
        ["НПРС-3 (увезено)"], ["НПРС-3 (увезено 2)"])
    assert first.renamed
    kept = template_catalog.find_by_name(home / "templates", "НПРС-3")
    assert Path(kept.background_pdf_path).read_bytes() == b"%PDF mine"
    assert kept.custom_fields[0].default_value == "Петар Петровић"
    imported = template_catalog.find_by_name(home / "templates", "НПРС-3 (увезено)")
    assert Path(imported.background_pdf_path).read_bytes() == b"%PDF theirs"
    assert Path(imported.background_pdf_path) != Path(mine.background_pdf_path)


def test_nothing_chosen_is_refused(tmp_path: Path) -> None:
    with pytest.raises(bundle.BundleError, match="ниједан"):
        bundle.pack(tmp_path / "x.obrazac")


def _zip(path: Path, members: dict[str, object]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data if isinstance(data, (bytes, str)) else json.dumps(data))
    return path


_META = {"format": 1, "kind": "formalizator-forms"}
_GOOD = {"name": "ok", "background_pdf_path": "ok.pdf"}


@pytest.mark.parametrize("members,message", [
    ({"forms/1/form.json": {}}, "недостаје „bundle.json”"),
    ({"bundle.json": {"format": 1, "kind": "something-else"}}, "није образац"),
    ({"bundle.json": {**_META, "format": 99}}, "новијом верзијом"),
    ({"bundle.json": _META}, "ниједан шаблон"),
    ({"bundle.json": _META, "forms/1/form.json": {"name": "x"}}, "није потпун"),
    ({"bundle.json": _META, "forms/1/form.json": {"name": "x", "background_pdf_path": "../evil.pdf"},
      "forms/evil.pdf": b"x"}, "Неисправно име"),
    # One broken form among good ones: nothing at all is installed.
    ({"bundle.json": _META, "forms/1/form.json": _GOOD, "forms/1/ok.pdf": b"%PDF",
      "forms/2/form.json": {"name": "x", "background_pdf_path": "a.pdf"}}, "недостаје „forms/2/a.pdf”"),
])
def test_broken_or_hostile_bundles_are_refused(tmp_path: Path, members, message) -> None:
    path = _zip(tmp_path / "bad.obrazac", members)
    with pytest.raises(bundle.BundleError, match=message):
        bundle.install(path, tmp_path / "templates", tmp_path)
    assert not (tmp_path / "templates" / "catalog.json").exists()


def test_not_a_zip_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.obrazac"
    path.write_bytes(b"not a zip")
    with pytest.raises(bundle.BundleError, match="није исправан образац"):
        bundle.read(path)


def test_export_fails_clearly_when_the_background_is_gone(tmp_path: Path) -> None:
    t = _form(tmp_path)
    Path(t.background_pdf_path).unlink()
    with pytest.raises(bundle.BundleError, match="Позадински PDF шаблона „НПРС-3”"):
        bundle.pack(tmp_path / "x.obrazac", [t])
    assert not (tmp_path / "x.obrazac").exists()


# ── the export dialog and the setup screen ────────────────────────


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_dialog_ticks_the_form_in_use_and_shows_what_is_stripped(app, tmp_path: Path) -> None:
    from PySide6.QtCore import Qt

    from formalizator.gui.dialogs.export_forms_dialog import ExportFormsDialog

    personal = _form(tmp_path / "a")
    clean = CalibratedTemplate(name="Закуп", background_pdf_path="x.pdf")
    dlg = ExportFormsDialog([personal, clean], [_export(tmp_path)], checked_template="Закуп")
    try:
        assert dlg.chosen() == ([clean], [])
        assert "немају личних" in dlg.lbl_removed.text()

        dlg.list_templates.item(0).setCheckState(Qt.CheckState.Checked)
        assert "„НПРС-3” — подразумевана вредност поља „Оверилац”" in dlg.lbl_removed.text()

        for i in range(2):
            dlg.list_templates.item(i).setCheckState(Qt.CheckState.Unchecked)
        assert not dlg.btn_save.isEnabled(), "an empty file can't be saved"
    finally:
        dlg.deleteLater()


def test_export_several_then_import_through_the_setup_screen(app, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

    from formalizator.gui.dialogs.export_forms_dialog import ExportFormsDialog
    from formalizator.gui.setup_screen import SetupScreen

    sender, receiver = tmp_path / "a", tmp_path / "b"
    _form(sender)
    _form(sender / "x", "Закуп земљишта", filename="zakup.pdf")
    template_catalog.save_template(sender / "templates", template_catalog.find_by_name(
        sender / "x" / "templates", "Закуп земљишта"))
    _export(sender)
    target = tmp_path / "out" / "poslato"   # no suffix: the screen adds it
    target.parent.mkdir()

    def accept_with_everything_ticked(dlg):
        for lst in (dlg.list_templates, dlg.list_exports):
            for i in range(lst.count()):
                lst.item(i).setCheckState(Qt.CheckState.Checked)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ExportFormsDialog, "exec", accept_with_everything_ticked)
    monkeypatch.setattr(QMessageBox, "information", lambda *_a: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: pytest.fail(text))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(target), ""))

    screen = SetupScreen(sender / "templates", sender)
    try:
        assert screen.btn_export_template.isEnabled()
        screen.btn_export_template.click()
    finally:
        screen.deleteLater()
    exported = target.with_suffix(".obrazac")
    assert exported.exists()

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(exported), ""))
    screen = SetupScreen(receiver / "templates", receiver)
    try:
        assert not screen.btn_export_template.isEnabled(), "nothing to export yet"
        screen.btn_import_template.click()
        names = [screen.cb_template.itemText(i) for i in range(screen.cb_template.count())]
        assert {"НПРС-3", "Закуп земљишта"} <= set(names)
        assert screen.selected_template() is not None
        assert screen.cb_export_template.currentData() == "НПРС-4"
        assert screen.btn_continue.isVisibleTo(screen)
    finally:
        screen.deleteLater()
