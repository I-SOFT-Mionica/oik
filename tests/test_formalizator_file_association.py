"""Double-clicking a `.obrazac` imports it: the installer registers the
file type, the uninstaller removes it, and the app asks before
importing a file that arrived from outside."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from formalizator.installer import file_association as fa

# Never the real HKCU\Software\Classes: a test run must not take over
# (or remove) the developer's own .obrazac association.
_TEST_CLASSES = r"Software\FormalizatorTests\Classes"
windows_only = pytest.mark.skipif(os.name != "nt", reason="registry is Windows-only")


@pytest.fixture
def classes():
    yield _TEST_CLASSES
    if os.name == "nt":
        import winreg
        fa._delete_tree(winreg, r"Software\FormalizatorTests")  # noqa: SLF001


def _default(path: str) -> str | None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, "")[0]
    except FileNotFoundError:
        return None


@pytest.mark.parametrize("argv,expected", [
    (["F.exe", "--import", r"C:\x\НПРС-3.obrazac"], Path(r"C:\x\НПРС-3.obrazac")),
    (["F.exe", r"C:\x\forma.OBRAZAC"], Path(r"C:\x\forma.OBRAZAC")),
    (["F.exe"], None),
    (["F.exe", "--convert-docx", "a", "b"], None),
    (["F.exe", r"C:\x\notes.txt"], None),
])
def test_the_app_finds_the_file_it_was_asked_to_open(argv, expected) -> None:
    assert fa.import_path_from_argv(argv) == expected


@windows_only
def test_double_click_runs_formalizator_with_the_file(classes) -> None:
    exe = Path(r"C:\Formalizator\Formalizator.exe")
    assert fa.register(exe, classes=classes)

    assert _default(rf"{classes}\.obrazac") == fa.PROG_ID
    command = _default(rf"{classes}\{fa.PROG_ID}\shell\open\command")
    assert command == f'"{exe}" --import "%1"'
    # What Windows substitutes for %1 must come back out as the file.
    argv = ["x", *command.replace('"', "").split(" ")[1:]]
    argv[-1] = r"C:\mail\form.obrazac"
    assert fa.import_path_from_argv(argv) == Path(r"C:\mail\form.obrazac")


@windows_only
def test_uninstall_removes_the_association(classes) -> None:
    fa.register(r"C:\F\Formalizator.exe", classes=classes)
    fa.unregister(classes=classes)
    assert _default(rf"{classes}\.obrazac") is None
    assert _default(rf"{classes}\{fa.PROG_ID}\shell\open\command") is None


@windows_only
def test_uninstall_leaves_obrazac_to_a_program_that_took_it_over(classes) -> None:
    import winreg
    fa.register(r"C:\F\Formalizator.exe", classes=classes)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"{classes}\.obrazac") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "SomethingElse.File")

    fa.unregister(classes=classes)

    assert _default(rf"{classes}\.obrazac") == "SomethingElse.File"


def test_installer_registers_only_when_the_app_is_there(tmp_path: Path, monkeypatch) -> None:
    from formalizator.installer import scaffold
    monkeypatch.setattr(scaffold, "_register_in_windows_apps", lambda *_a: None)
    calls: list[Path] = []
    monkeypatch.setattr(fa, "register", lambda exe, **_k: calls.append(Path(exe)) or True)

    scaffold.perform_scaffold(tmp_path / "empty")
    assert calls == []

    exe = tmp_path / "built.exe"
    exe.write_bytes(b"MZ")
    scaffold.perform_scaffold(tmp_path / "inst", exe_source=exe)
    assert calls == [tmp_path / "inst" / scaffold.APP_EXE_NAME]


def test_uninstall_removes_the_file_type(tmp_path: Path, monkeypatch) -> None:
    from formalizator.installer import uninstall
    monkeypatch.setattr(uninstall, "unregister_from_windows_apps", lambda: None)
    # perform_uninstall also wipes ~/Formalizator and the temp previews;
    # this test is about the registry only, so keep it off real data.
    monkeypatch.setattr(uninstall, "data_locations", lambda _b: [])
    monkeypatch.setattr(uninstall, "remove_temp_previews", lambda r=None: r)
    called: list[bool] = []
    monkeypatch.setattr(fa, "unregister", lambda **_k: called.append(True))

    uninstall.perform_uninstall(tmp_path / "inst", remove_shortcut=False)

    assert called == [True]


# ── the app side: confirm, then import ───────────────────────────


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _bundle(tmp_path: Path) -> Path:
    from formalizator.core import bundle
    from formalizator.core.models import CalibratedTemplate, FieldPosition
    pdf = tmp_path / "src" / "f.pdf"
    pdf.parent.mkdir()
    pdf.write_bytes(b"%PDF")
    t = CalibratedTemplate(name="НПРС-3", background_pdf_path=str(pdf),
                           positions=[FieldPosition("full_name", 0, 1.0, 1.0)])
    return bundle.pack(tmp_path / "mail" / "НПРС-3.obrazac", [t])


@pytest.mark.parametrize("answer", ["Yes", "No"])
def test_opened_file_is_imported_only_after_the_operator_agrees(app, tmp_path, monkeypatch, answer) -> None:
    from PySide6.QtWidgets import QMessageBox

    from formalizator.core import template_catalog
    from formalizator.gui.setup_screen import SetupScreen

    path = _bundle(tmp_path)
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question", lambda _p, _t, text, *_a: asked.append(text)
                        or getattr(QMessageBox.StandardButton, answer))
    monkeypatch.setattr(QMessageBox, "information", lambda *_a: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: pytest.fail(text))

    home = tmp_path / "home"
    screen = SetupScreen(home / "templates", home)
    try:
        screen.import_bundle(path, ask=True)
        installed = [t.name for t in template_catalog.load_catalog(home / "templates")]
        if answer == "Yes":
            assert installed == ["НПРС-3"] and screen.selected_template().name == "НПРС-3"
        else:
            assert installed == []
        assert "„НПРС-3”" in asked[0], "the operator is told which form it is"
    finally:
        screen.deleteLater()


def test_a_broken_attachment_explains_itself(app, tmp_path, monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from formalizator.gui.setup_screen import SetupScreen

    bad = tmp_path / "x.obrazac"
    bad.write_bytes(b"not a zip")
    warned: list[str] = []
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: pytest.fail("asked about a broken file"))
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text: warned.append(text))

    screen = SetupScreen(tmp_path / "templates", tmp_path)
    try:
        screen.import_bundle(bad, ask=True)
    finally:
        screen.deleteLater()
    assert warned and "није исправан образац" in warned[0]
