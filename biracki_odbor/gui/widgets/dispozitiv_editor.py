"""Dispositive (диспозитив) editor for the Решења and Измене tabs.

Cards for the fixed texts around the generated part (members table /
list of changes), then free cards for the points that follow. Text,
codes and storage rules are in config/dispozitiv.py.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from biracki_odbor.config import dispozitiv
from biracki_odbor.config.obrazlozenje import Paragraph, Segment
from biracki_odbor.gui.widgets.obrazlozenje_card import ObrazlozenjeCard

log = logging.getLogger(__name__)


class DispozitivEditor(QWidget):
    changed = Signal()

    def __init__(self, doc: str, slug: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._doc = doc
        self._slug = slug

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        hint = QLabel(self.tr(
            "The text of the decision's points. Codes in braces are filled in"
            " for each polling station. **text** = bold. Saves automatically."
        ))
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self._fixed_layout = QVBoxLayout()
        self._fixed_layout.setSpacing(6)
        root.addLayout(self._fixed_layout)

        if doc == dispozitiv.RESENJE:
            auto = QLabel(self.tr("The members table goes here (filled in automatically)."))
            auto.setObjectName("MutedLabel")
            auto.setWordWrap(True)
            root.addWidget(auto)

        self._free_layout = QVBoxLayout()
        self._free_layout.setSpacing(6)
        root.addLayout(self._free_layout)

        self.lbl_error = QLabel()
        self.lbl_error.setObjectName("WarnLabel")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.hide()
        root.addWidget(self.lbl_error)

        row = QHBoxLayout()
        row.addStretch()
        self.btn_add = QPushButton(self.tr("+ Add paragraph"))
        self.btn_add.clicked.connect(self._on_add)
        row.addWidget(self.btn_add)
        self.btn_reset = QPushButton(self.tr("Reset to default"))
        self.btn_reset.clicked.connect(self._on_reset)
        row.addWidget(self.btn_reset)
        row.addStretch()
        root.addLayout(row)

        self.reload()

    # ── Public ────────────────────────────────────────────────────

    def reload(self) -> None:
        for card in self.cards():
            self._drop(card)
        for p in dispozitiv.load(self._doc, self._slug):
            self._append(p)

    def cards(self) -> list[ObrazlozenjeCard]:
        return [
            w for lay in (self._fixed_layout, self._free_layout)
            for w in (lay.itemAt(i).widget() for i in range(lay.count()))
            if isinstance(w, ObrazlozenjeCard)
        ]

    def activate(self, focused: QWidget | None) -> ObrazlozenjeCard | None:
        """Mark the card that holds the focus; returns it, or None."""
        active = None
        for card in self.cards():
            on = focused is not None and (focused is card or card.isAncestorOf(focused))
            card.set_active(on)
            active = card if on else active
        return active

    # ── Cards ─────────────────────────────────────────────────────

    def _title(self, paragraph_id: str) -> str:
        return {
            "imenovanje": self.tr("Point 1 — text above the members table"),
            "uvod": self.tr("Point 1 — text above the list of changes"),
            "zamena": self.tr("Item: replacement of a member"),
            "ispravka-ime": self.tr("Item: correction of a name"),
            "ispravka-mesto": self.tr("Item: correction of a residence"),
            "ispravka-oba": self.tr("Item: correction of a name and residence"),
            "clan-41": self.tr("President or deputy — Article 41, paragraph 2 (separate decision)"),
        }.get(paragraph_id, self.tr("Point"))

    def _append(self, p: Paragraph) -> None:
        fixed = p.id in dispozitiv.FIXED[self._doc]
        card = ObrazlozenjeCard(
            p,
            on_changed=self._save,
            on_remove=self._remove,
            on_move_up=lambda c: self._move(c, -1),
            on_move_down=lambda c: self._move(c, +1),
            title=self._title(p.id),
            fixed=fixed,
            codes=dispozitiv.codes_for(self._doc, p.id),
        )
        card.editor.textChanged.connect(lambda: self._check(card))
        self._check(card)
        (self._fixed_layout if fixed else self._free_layout).addWidget(card)

    def _check(self, card: ObrazlozenjeCard) -> None:
        p = card.to_paragraph()
        if dispozitiv.is_blank(p):
            card.set_warning(
                self.tr("Empty: the standard text will be used.")
                if p.id in dispozitiv.FIXED[self._doc] else "")
            return
        missing, unknown = dispozitiv.check(self._doc, p)
        lines = []
        if missing:
            lines.append(self.tr("Missing: {codes}. Without it, decisions won't show that data.").format(
                codes=", ".join(f"{{{c}}}" for c in missing)))
        if unknown:
            lines.append(self.tr("Unknown code, will be printed as typed: {codes}.").format(
                codes=", ".join(f"{{{c}}}" for c in unknown)))
        card.set_warning("\n".join(lines))

    def _drop(self, card: ObrazlozenjeCard) -> None:
        for lay in (self._fixed_layout, self._free_layout):
            lay.removeWidget(card)
        card.hide()
        card.deleteLater()

    def _remove(self, card: ObrazlozenjeCard) -> None:
        self._drop(card)
        self._save()

    def _move(self, card: ObrazlozenjeCard, step: int) -> None:
        i = self._free_layout.indexOf(card)
        if 0 <= i + step < self._free_layout.count():
            self._free_layout.removeWidget(card)
            self._free_layout.insertWidget(i + step, card)
            self._save()

    def _on_add(self) -> None:
        taken = {c.paragraph_id for c in self.cards()}
        n = next(i for i in range(1, len(taken) + 2) if f"dodato-{i}" not in taken)
        self._append(Paragraph(id=f"dodato-{n}", segments=[Segment("")]))
        self.cards()[-1].editor.setFocus()

    def _on_reset(self) -> None:
        if QMessageBox.question(
            self, self.tr("Reset to default"),
            self.tr("The dispositive will be replaced with the standard text. Continue?"),
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            dispozitiv.reset(self._doc, self._slug)
        except OSError as e:
            self._show_error(e)
            return
        self.reload()
        self.changed.emit()

    def _save(self) -> None:
        """Writes the file only when the text really differs, so looking
        around doesn't detach the install from the bundled defaults."""
        paragraphs = [p for p in (c.to_paragraph() for c in self.cards())
                      if not dispozitiv.is_blank(p)]
        if paragraphs != dispozitiv.load(self._doc, self._slug):
            try:
                dispozitiv.save(self._doc, self._slug, paragraphs)
            except OSError as e:
                self._show_error(e)
                return
        self.lbl_error.hide()
        self.changed.emit()

    def _show_error(self, e: OSError) -> None:
        log.warning("dispozitiv: save failed: %s", e)
        self.lbl_error.setText(self.tr("Cannot save: {error}").format(error=e))
        self.lbl_error.show()
