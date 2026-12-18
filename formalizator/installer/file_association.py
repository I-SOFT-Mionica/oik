"""Double-clicking a `.obrazac` file opens Formalizator and imports it.

Forms travel by e-mail as plain data files (core.bundle) rather than as
self-extracting executables: mail servers block .exe attachments,
SmartScreen and antivirus flag unsigned ones, and users should never
learn to run programs that arrive by mail. Registering the file type
gives the same one-double-click experience without any of that.

Per user (HKCU\\Software\\Classes), so no administrator rights, the
same as the rest of the Formalizator install. The app receives the file
as `Formalizator.exe --import <path>` and asks before importing.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

IMPORT_FLAG = "--import"
EXTENSION = ".obrazac"
PROG_ID = "Formalizator.Obrazac"
_CLASSES = r"Software\Classes"


def import_path_from_argv(argv: list[str]) -> Path | None:
    """The bundle Formalizator was asked to open: `--import <path>` from
    the file association, or a bare `.obrazac` path (a file dropped onto
    the exe)."""
    args = argv[1:]
    if len(args) >= 2 and args[0] == IMPORT_FLAG:
        return Path(args[1])
    if len(args) == 1 and args[0].lower().endswith(EXTENSION):
        return Path(args[0])
    return None


def register(exe: Path | str, *, classes: str = _CLASSES) -> bool:
    """Associate `.obrazac` with `exe`. Returns False off Windows or on
    a registry error (logged; an install without the association still
    works through the „Увези…" button)."""
    if os.name != "nt":
        return False
    import winreg

    exe = str(exe)
    values = {
        EXTENSION: PROG_ID,
        PROG_ID: "Образац за Formalizator",
        rf"{PROG_ID}\DefaultIcon": f"{exe},0",
        rf"{PROG_ID}\shell\open\command": f'"{exe}" {IMPORT_FLAG} "%1"',
    }
    try:
        for sub, value in values.items():
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"{classes}\{sub}",
                                    0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, value)
    except OSError as exc:
        log.warning("could not register %s: %s", EXTENSION, exc)
        return False
    _notify_shell()
    return True


def unregister(*, classes: str = _CLASSES) -> None:
    """Remove the association — `.obrazac` only if it still points at
    Formalizator, so another program that took it over keeps it."""
    if os.name != "nt":
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{classes}\{EXTENSION}") as key:
            ours = winreg.QueryValueEx(key, "")[0] == PROG_ID
    except OSError:
        ours = False
    if ours:
        _delete_tree(winreg, rf"{classes}\{EXTENSION}")
    _delete_tree(winreg, rf"{classes}\{PROG_ID}")
    _notify_shell()


def _delete_tree(winreg, path: str) -> None:
    """winreg.DeleteKey refuses keys that still have subkeys."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            children = []
            while True:
                try:
                    children.append(winreg.EnumKey(key, len(children)))
                except OSError:
                    break
        for child in children:
            _delete_tree(winreg, rf"{path}\{child}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass
    except OSError as exc:  # pragma: no cover — permissions edge case
        log.warning("could not remove %s: %s", path, exc)


def _notify_shell() -> None:
    """Tell Explorer the associations changed, so the icon shows at once
    instead of after a sign-out."""
    try:
        import ctypes

        SHCNE_ASSOCCHANGED, SHCNF_IDLIST = 0x08000000, 0
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:  # noqa: BLE001 — cosmetic only
        pass
