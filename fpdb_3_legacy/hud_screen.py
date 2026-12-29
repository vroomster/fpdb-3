"""The HUD's own screen: start and stop it, see what it is doing, and reach its settings.

The HUD process itself is run by ``GuiAutoImport``, whose hands it shows; this
screen only holds the controls.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from fpdb_3_legacy.i18n import N_
from fpdb_3_legacy.i18n import gettext as _

#: The settings offered: the label and the main window's method that opens them.
HUD_SETTINGS = (
    (N_("HUD Preferences"), "dia_hud_preferences"),
    (N_("HUD Options"), "dia_hud_options"),
    (N_("Manage HUD Sites"), "dia_manage_hud_sites"),
)


class HudScreen(QWidget):
    """The HUD's switch, its status and the way to its settings."""

    def __init__(self, main_window: Any = None) -> None:
        super().__init__()
        self.setWindowTitle(_("HUD"))
        self.setStyleSheet("QGroupBox { font-weight: bold; margin-top: 10px; }")
        layout = QVBoxLayout(self)

        self.start_button = QCheckBox(_("Start HUD"))
        self.start_button.setToolTip(_("Show or hide the HUD without stopping Auto Import"))
        layout.addWidget(self.start_button)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setProperty("class", "caption")
        layout.addWidget(self.status_label)
        self.problem_label = QLabel()
        self.problem_label.setWordWrap(True)
        self.problem_label.hide()
        layout.addWidget(self.problem_label)

        if main_window is not None:
            settings = QGroupBox(_("Settings"))
            row = QHBoxLayout(settings)
            for label, handler in HUD_SETTINGS:
                button = QPushButton(_(label))
                button.clicked.connect(lambda _checked=False, name=handler: getattr(main_window, name)(None))
                row.addWidget(button)
            row.addStretch(1)
            layout.addSpacing(12)
            layout.addWidget(settings)
        layout.addStretch(1)

    def show_problem(self, text: str) -> None:
        """Say what went wrong with the HUD; nothing when it is empty."""
        self.problem_label.setText(text)
        self.problem_label.setVisible(bool(text))
