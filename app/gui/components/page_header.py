from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget


HEADER_HEIGHT = 42
HEADER_ACTION_HEIGHT = 36


class PageHeader(QWidget):
    """One-line page header whose title and actions share one visual baseline."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setFixedHeight(HEADER_HEIGHT)
        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(8)
        self.title = QLabel(title)
        self.title.setObjectName("PageTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        self.layout.addWidget(self.title, 0, Qt.AlignmentFlag.AlignBottom)
        self.layout.addStretch(1)

    def add_action(self, widget: QWidget) -> None:
        self._normalize(widget)
        self.layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignBottom)

    @staticmethod
    def _normalize(widget: QWidget) -> None:
        if isinstance(widget, QLabel):
            widget.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        else:
            widget.setFixedHeight(HEADER_ACTION_HEIGHT)
