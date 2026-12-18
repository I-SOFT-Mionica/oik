"""`.obrazac` form bundles: one or more calibrated forms in a single file.

A bundle is a zip holding everything another machine needs to use the
forms in it: each calibrated template with its background PDF, and any
cumulative-export templates with the official spreadsheet each one
re-opens. The two are separate lists because the app keeps them
separate — an export template isn't owned by one form, a session pairs
them — so a bundle mirrors that and an export shared by several forms
is stored once. Layout:

    bundle.json                       format, kind, and what is inside
    forms/<n>/form.json + <background>.pdf
    exports/<n>/export.json + <source>.xlsx

Nothing in it is machine-specific: files are referenced by bare name
inside their own numbered folder. The signed I-SOFT catalogue file is a
different type (`.iskat`, docs/form-catalogue.md); this one is what any
user exports.

Exporting strips anything personal before the file exists — a custom
field's default value can hold a certifier's name, and the
municipality says where the form was used — so a bundle can be sent on
without the operator having to know what to scrub. `removed_personal`
lists what was dropped so the UI can show it first.

Importing validates the whole file before writing anything, and never
overwrites: a name already in use gets an "(увезено)" suffix, and a
file of the same name but different content gets a numbered filename.
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path, PureWindowsPath

from formalizator.core import export_template_catalog, template_catalog
from formalizator.core.models import CalibratedTemplate, ExportTemplateDef

SUFFIX = ".obrazac"
FORMAT = 1
_KIND = "formalizator-forms"
_META, _FORM, _EXPORT = "bundle.json", "form.json", "export.json"
# Real forms are a background PDF of ~100 KB and a small spreadsheet;
# anything near this is not a form, and refusing it early keeps a
# malicious zip from filling the disk on extract.
_MAX_MEMBER_BYTES = 50 * 1024 * 1024
_IMPORTED = "увезено"


class BundleError(ValueError):
    """The bundle can't be written or read. The message is shown to
    the operator as-is."""


@dataclass(frozen=True)
class Bundle:
    # Paths inside are bare names; `files` maps "<folder>/<name>" -> bytes.
    templates: list[CalibratedTemplate]
    export_templates: list[ExportTemplateDef]
    files: dict[str, bytes]
    meta: dict
    template_folders: list[str] = field(default_factory=list)   # parallel to templates
    export_folders: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class InstallResult:
    template_names: list[str] = field(default_factory=list)
    export_names: list[str] = field(default_factory=list)
    renamed: bool = False                 # at least one name was already taken


# ── stripping ─────────────────────────────────────────────────────


def _bare(path: str) -> str:
    # PureWindowsPath splits on both separators, so this is right for
    # paths saved on Windows whatever platform reads them.
    return PureWindowsPath(path).name if path else ""


def strip_personal(template: CalibratedTemplate) -> CalibratedTemplate:
    return replace(
        template,
        background_pdf_path=_bare(template.background_pdf_path),
        custom_fields=[replace(c, default_value="") for c in template.custom_fields],
        municipality="",
    )


def strip_export(export: ExportTemplateDef) -> ExportTemplateDef:
    return replace(export, source_file=_bare(export.source_file))


def removed_personal(template: CalibratedTemplate) -> list[str]:
    """What `strip_personal` drops, phrased for the operator."""
    removed = [
        f"подразумевана вредност поља „{c.label}”: {c.default_value}"
        for c in template.custom_fields if c.default_value
    ]
    if template.municipality:
        removed.append(f"општина: {template.municipality}")
    return removed


# ── writing ───────────────────────────────────────────────────────


def _read_asset(path: str, what: str) -> bytes:
    p = Path(path)
    if not path or not p.is_file():
        raise BundleError(f"{what} није пронађен: {path or '(није задат)'}")
    return p.read_bytes()


def pack(
    out_path: Path | str,
    templates: list[CalibratedTemplate] = (),
    export_templates: list[ExportTemplateDef] = (),
) -> Path:
    """Write the given forms and export templates to one bundle at
    `out_path`, stripped of personal data."""
    if not templates and not export_templates:
        raise BundleError("Није изабран ниједан шаблон за извоз.")
    out_path = Path(out_path)
    members: dict[str, str | bytes] = {}

    for n, t in enumerate(templates, 1):
        folder, stripped = f"forms/{n}", strip_personal(t)
        members[f"{folder}/{_FORM}"] = _dumps(template_catalog.template_to_dict(stripped))
        members[f"{folder}/{stripped.background_pdf_path}"] = _read_asset(
            t.background_pdf_path, f"Позадински PDF шаблона „{t.name}”")

    for n, e in enumerate(export_templates, 1):
        folder, stripped = f"exports/{n}", strip_export(e)
        members[f"{folder}/{_EXPORT}"] = _dumps(export_template_catalog.template_to_dict(stripped))
        if e.source_file:
            members[f"{folder}/{stripped.source_file}"] = _read_asset(
                e.source_file, f"Excel табела извоза „{e.name}”")

    meta = {
        "format": FORMAT, "kind": _KIND,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "forms": [{"name": t.name, "form_id": t.form_id, "year": t.year} for t in templates],
        "exports": [e.name for e in export_templates],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(_META, _dumps(meta))
        for name, data in members.items():
            zf.writestr(name, data)
    os.replace(tmp, out_path)
    return out_path


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


# ── reading ───────────────────────────────────────────────────────


def read(path: Path | str) -> Bundle:
    """Parse and validate a whole bundle. Raises BundleError."""
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BundleError(f"Фајл није исправан образац ({exc}).") from exc
    with zf:
        members = {i.filename: i for i in zf.infolist() if not i.is_dir()}

        def member(name: str) -> bytes:
            info = members.get(name)
            if info is None:
                raise BundleError(f"У обрасцу недостаје „{name}”.")
            if info.file_size > _MAX_MEMBER_BYTES:
                raise BundleError(f"„{name}” је превелик за образац.")
            return zf.read(info)

        def json_member(name: str) -> dict:
            raw = member(name)   # outside the try: BundleError is a ValueError
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise BundleError(f"„{name}” није исправан JSON.") from exc
            if not isinstance(data, dict):
                raise BundleError(f"„{name}” није исправан.")
            return data

        def asset(folder: str, name: str) -> tuple[str, bytes]:
            # Only a plain name inside its own folder — never a path
            # that could point anywhere else.
            if not name or _bare(name) != name or name in (_FORM, _EXPORT) or name.startswith("."):
                raise BundleError(f"Неисправно име фајла у обрасцу: {name!r}")
            key = f"{folder}/{name}"
            return key, member(key)

        meta = json_member(_META)
        if meta.get("kind") != _KIND:
            raise BundleError("Фајл није образац Formalizator-а.")
        if meta.get("format") != FORMAT:
            raise BundleError(
                "Образац је направљен новијом верзијом програма — ажурирајте Formalizator.")

        def folders(prefix: str, index: str) -> list[str]:
            return sorted(
                {n.rsplit("/", 1)[0] for n in members if n.startswith(prefix) and n.endswith("/" + index)},
                key=lambda f: int(f.rsplit("/", 1)[1]) if f.rsplit("/", 1)[1].isdigit() else 0,
            )

        templates, exports, files = [], [], {}
        template_dirs, export_dirs = folders("forms/", _FORM), folders("exports/", _EXPORT)
        try:
            for folder in template_dirs:
                t = template_catalog.template_from_dict(json_member(f"{folder}/{_FORM}"))
                key, data = asset(folder, t.background_pdf_path)
                templates.append(t)
                files[key] = data
            for folder in export_dirs:
                e = export_template_catalog.template_from_dict(json_member(f"{folder}/{_EXPORT}"))
                if e.source_file:
                    key, data = asset(folder, e.source_file)
                    files[key] = data
                exports.append(e)
        except (KeyError, TypeError) as exc:
            raise BundleError(f"Опис шаблона у обрасцу није потпун ({exc}).") from exc
        if not templates and not exports:
            raise BundleError("Образац не садржи ниједан шаблон.")
    return Bundle(templates=templates, export_templates=exports, files=files, meta=meta,
                  template_folders=template_dirs, export_folders=export_dirs)


def describe(b: Bundle) -> list[str]:
    """One line per item, for asking the operator before import."""
    return ([f"шаблон „{t.name}”" for t in b.templates]
            + [f"извозни шаблон „{e.name}”" for e in b.export_templates])


# ── installing ────────────────────────────────────────────────────


def _free_name(name: str, taken: set[str]) -> str:
    if name not in taken:
        return name
    candidate, n = f"{name} ({_IMPORTED})", 2
    while candidate in taken:
        candidate, n = f"{name} ({_IMPORTED} {n})", n + 1
    return candidate


def _place(directory: Path, name: str, data: bytes) -> Path:
    """Write `data` as `name` in `directory`, reusing an identical
    existing file and numbering around a different one."""
    directory.mkdir(parents=True, exist_ok=True)
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, n = directory / name, 2
    while candidate.exists():
        if candidate.read_bytes() == data:
            return candidate
        candidate, n = directory / f"{stem} ({n}){suffix}", n + 1
    candidate.write_bytes(data)
    return candidate


def safe_filename(name: str) -> str:
    """A form name made usable as a Windows filename."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "obrazac"


def install(path: Path | str, catalog_dir: Path | str, home_dir: Path | str) -> InstallResult:
    """Install every form in a bundle as the operator's own local forms.
    The whole file is validated first, so a broken bundle writes nothing."""
    b = read(path)
    catalog_dir, home_dir = Path(catalog_dir), Path(home_dir)
    template_names, export_names, renamed = [], [], False

    taken = {t.name for t in template_catalog.load_catalog(catalog_dir)}
    for folder, t in zip(b.template_folders, b.templates):
        name = _free_name(t.name, taken)
        taken.add(name)
        renamed = renamed or name != t.name
        background = _place(catalog_dir, t.background_pdf_path,
                            b.files[f"{folder}/{t.background_pdf_path}"])
        template_catalog.save_template(
            catalog_dir, replace(t, name=name, background_pdf_path=str(background)))
        template_names.append(name)

    taken = {e.name for e in export_template_catalog.load_catalog(home_dir)}
    for folder, e in zip(b.export_folders, b.export_templates):
        name = _free_name(e.name, taken)
        taken.add(name)
        renamed = renamed or name != e.name
        source = (str(_place(home_dir / "export_sources", e.source_file,
                             b.files[f"{folder}/{e.source_file}"]))
                  if e.source_file else "")
        export_template_catalog.save_template(home_dir, replace(e, name=name, source_file=source))
        export_names.append(name)

    return InstallResult(template_names=template_names, export_names=export_names, renamed=renamed)
