"""Choose which forms go into one `.obrazac` file (core.bundle).

Two tick lists — calibrated templates and export templates, the two
separate catalogs the app keeps — with the one in use on the setup
screen already ticked, so the common case of sending a single form is
just "Сачувај". Below them, what will be stripped before the file is
written, updated as the ticks change: the operator sees what leaves
the machine before it does.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget,
)

from formalizator.core import bundle
from formalizator.core.models import CalibratedTemplate, ExportTemplateDef


class ExportFormsDialog(QDialog):
    def __init__(
        self,
        templates: list[CalibratedTemplate],
        export_templates: list[ExportTemplateDef],
        *,
        checked_template: str = "",
        checked_export: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._templates = templates
        self._exports = export_templates
        self.setWindowTitle("Извоз шаблона")
        self.setMinimumSize(520, 460)

        root = QVBoxLayout(self)
        hint = QLabel(
            "Означите шаблоне које шаљете. Сви означени иду у један .obrazac"
            " фајл, који се на другом рачунару увози двоструким кликом."
        )
        hint.setWordWrap(True)
        root.addWidget(hint)

        root.addWidget(QLabel("Шаблони изјава:"))
        self.list_templates = self._tick_list([t.name for t in templates], checked_template)
        root.addWidget(self.list_templates, stretch=2)

        root.addWidget(QLabel("Извозни шаблони (Excel):"))
        self.list_exports = self._tick_list([e.name for e in export_templates], checked_export)
        root.addWidget(self.list_exports, stretch=1)

        self.lbl_removed = QLabel()
        self.lbl_removed.setWordWrap(True)
        self.lbl_removed.setStyleSheet("color:#666;")
        root.addWidget(self.lbl_removed)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.btn_save = self.buttons.addButton("Сачувај…", QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        for lst in (self.list_templates, self.list_exports):
            lst.itemChanged.connect(self._refresh)
        self._refresh()

    def _tick_list(self, names: list[str], checked: str) -> QListWidget:
        lst = QListWidget()
        for name in names:
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if name == checked else Qt.CheckState.Unchecked)
            lst.addItem(item)
        return lst

    @staticmethod
    def _checked(lst: QListWidget, items: list) -> list:
        return [items[i] for i in range(lst.count())
                if lst.item(i).checkState() == Qt.CheckState.Checked]

    def chosen(self) -> tuple[list[CalibratedTemplate], list[ExportTemplateDef]]:
        return (self._checked(self.list_templates, self._templates),
                self._checked(self.list_exports, self._exports))

    def _refresh(self) -> None:
        templates, exports = self.chosen()
        self.btn_save.setEnabled(bool(templates or exports))
        removed = [f"„{t.name}” — {r}" for t in templates for r in bundle.removed_personal(t)]
        self.lbl_removed.setText(
            "Пре чувања се уклања:\n" + "\n".join(f"• {r}" for r in removed) if removed
            else "Означени шаблони немају личних података за уклањање."
        )
