"""User-editable dispositive (диспозитив) of решења and решења о измени.

Same idea as config/obrazlozenje.py (paragraph cards, `**bold**`, {codes})
with two differences:

- Part of the dispositive is generated per polling station: the members
  table, or one line per change. The texts around it are *fixed*
  paragraphs (FIXED): they can be reworded, but not removed or moved.
  Everything after them (points 2, 3, …) is an ordinary list.
- Nothing is written to HOME until the operator edits something, so an
  install that never touched the text keeps getting corrected defaults.

Pure functions; the generators and their on-screen previews both render
through `segments()`, so they can't drift apart.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path

from biracki_odbor.config.obrazlozenje import (
    Paragraph, _from_json, parse_markdown_paragraph, render_paragraph_markdown,
)

log = logging.getLogger(__name__)

RESENJE = "resenje"
IZMENA = "izmena"
_VERSION = 1

# Fixed paragraph id -> codes a legally usable sentence can't do without.
FIXED: dict[str, dict[str, frozenset[str]]] = {
    RESENJE: {"imenovanje": frozenset({"broj_bm"})},
    IZMENA: {
        "uvod": frozenset({"broj_bm", "broj_resenja"}),
        "zamena": frozenset({"staro_ime", "funkcija", "novo_ime"}),
        "ispravka-ime": frozenset({"staro_ime", "novo_ime"}),
        "ispravka-mesto": frozenset({"novo_ime", "staro_mesto", "mesto"}),
        "ispravka-oba": frozenset({"staro_ime", "novo_ime", "staro_mesto", "mesto"}),
        "clan-41": frozenset({"broj_bm", "broj_resenja", "staro_ime", "funkcija", "novo_ime"}),
    },
}

_GENERAL = ("sastav", "broj_bm", "u_jedinici", "opstina", "sprovodjenje", "izbori", "datum_izbora")
_REFERENCE = ("broj_resenja", "datum_resenja")
_CHANGE = ("funkcija", "staro_ime", "novo_ime", "mesto", "staro_mesto", "predlog")

_CODE_RE = re.compile(r"\{(\w+)\}")


def codes_for(doc: str, paragraph_id: str) -> tuple[str, ...]:
    """Codes that get a value in this paragraph."""
    if doc == RESENJE:
        return _GENERAL
    if paragraph_id == "clan-41":
        return _GENERAL + _REFERENCE + _CHANGE
    if paragraph_id in FIXED[IZMENA] and paragraph_id != "uvod":
        return ("rb", *_CHANGE, *_GENERAL, *_REFERENCE)
    return _GENERAL + _REFERENCE


# ── Storage ───────────────────────────────────────────────────────


def _path(doc: str, slug: str) -> Path:
    from biracki_odbor import app_paths
    return app_paths.dispozitiv_path_for(doc, slug)


@lru_cache(maxsize=1)
def _bundled() -> dict:
    raw = resources.files("biracki_odbor.resources").joinpath("dispozitiv_defaults.json")
    return json.loads(raw.read_text(encoding="utf-8"))


def defaults(doc: str, slug: str) -> list[Paragraph]:
    return [
        Paragraph(id=e["id"], segments=parse_markdown_paragraph(
            e.get(f"text_{slug}", e["text"])))
        for e in _bundled()[doc]
        # чл. 41. ст. 2. concerns the председник; the extended
        # composition has none.
        if not (slug == "prosireni" and e["id"] == "clan-41")
    ]


def is_blank(p: Paragraph) -> bool:
    return not any(s.text.strip() for s in p.segments)


def load(doc: str, slug: str) -> list[Paragraph]:
    """Fixed paragraphs first, in their own order, then the rest. A fixed
    paragraph that is missing or blank in the file gets its default."""
    base = defaults(doc, slug)
    path = _path(doc, slug)
    if not path.exists():
        return base
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("version") != _VERSION:
            raise ValueError(f"version {raw.get('version')!r}")
        saved = _from_json(raw)
    except (OSError, ValueError, AttributeError) as e:
        log.warning("dispozitiv: %s unreadable (%s) — using the defaults", path, e)
        return base
    by_id = {p.id: p for p in saved if not is_blank(p)}
    fixed = [by_id.get(p.id, p) for p in base if p.id in FIXED[doc]]
    for p in fixed:
        p.optional = False
    return fixed + [p for p in saved if p.id not in FIXED[doc] and not is_blank(p)]


def save(doc: str, slug: str, paragraphs: list[Paragraph]) -> None:
    path = _path(doc, slug)
    data = {
        "version": _VERSION,
        "paragraphs": [
            {"id": p.id, "optional": p.optional,
             "segments": [{"text": s.text, "bold": s.bold} for s in p.segments]}
            for p in paragraphs if not is_blank(p)
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def reset(doc: str, slug: str) -> None:
    _path(doc, slug).unlink(missing_ok=True)


# ── Rendering ─────────────────────────────────────────────────────


def fixed(paragraphs: list[Paragraph], paragraph_id: str) -> Paragraph:
    return next(p for p in paragraphs if p.id == paragraph_id)


def closing(doc: str, paragraphs: list[Paragraph]) -> list[Paragraph]:
    """The points after the generated part (2, 3, …), hidden ones left out."""
    return [p for p in paragraphs if p.id not in FIXED[doc] and not p.optional]


def segments(p: Paragraph, values: dict[str, object]) -> list[tuple[str, bool]]:
    """(text, bold) runs with the codes filled in. A code without a value
    here is printed as typed, and doesn't affect the others."""
    return [
        (_CODE_RE.sub(lambda m: str(values.get(m.group(1), m.group(0))), s.text), s.bold)
        for s in p.segments
    ]


def check(doc: str, p: Paragraph) -> tuple[list[str], list[str]]:
    """(missing, unknown) codes of one paragraph, for the editor's warning."""
    used = set(_CODE_RE.findall(render_paragraph_markdown(p.segments)))
    known = set(codes_for(doc, p.id))
    return sorted(FIXED[doc].get(p.id, frozenset()) - used), sorted(used - known)


def general_values(
    *, composition: str, bm_number: object, municipality, terms, election,
) -> dict[str, object]:
    """Values for the codes every paragraph of both documents can use."""
    expanded = election.election.expanded_types(municipality.name, terms.local_assembly)
    return {
        "sastav": composition,
        "broj_bm": bm_number,
        "u_jedinici": terms.in_unit,
        "opstina": municipality.name,
        # Same rule as the title: "координирано" only for several elections.
        "sprovodjenje": "координирано спровођење" if len(expanded) > 1 else "спровођење",
        "izbori": " и ".join(lower for lower, _ in expanded),
        "datum_izbora": election.election.dates.date_full,
    }
