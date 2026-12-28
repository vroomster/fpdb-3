"""The filters of a report as one row above its results.

Each everyday criterion is a field showing its value ("Stakes  $0.05/$0.10"). Clicking it
opens its list right there, and the report reloads once the choice is made: when an item
of a one-choice list is picked, and when a list of several closes. There is nothing to
apply. The whole filter panel, with the criteria the row has no room for, opens from
"More filters".

The controls stay the ones :class:`Filters` builds. The panel that used to be the sidebar
lives in a popup here, so presets, the hero cascade, a rebuild after an import and every
query read the same widgets they always did.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from fpdb_3_legacy import date_presets as dp
from fpdb_3_legacy.i18n import gettext as _

if TYPE_CHECKING:
    from fpdb_3_legacy.active_filter_bar import ActiveFilterBar
    from fpdb_3_legacy.Filters import Filters

__all__ = ["FilterField", "FilterFields", "PanelPopup"]

PANEL_WIDTH = 400
#: Set on a button of the panel to the choice made in the window it opens.
CHOICE_PROPERTY = "filterChoice"


class FilterField(QToolButton):
    """One criterion: its name in the quiet ink, its value in the ordinary one."""

    def __init__(self, criterion: str, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("filterField")
        self.criterion = criterion
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._name = QLabel(name)
        self._name.setObjectName("filterFieldName")
        self._value = QLabel("")
        self._value.setObjectName("filterFieldValue")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 6, 11, 6)
        layout.setSpacing(7)
        for label in (self._name, self._value):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            layout.addWidget(label)

    def sizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        layout = self.layout()
        return layout.sizeHint() if layout is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        return self.sizeHint()

    @property
    def value(self) -> str:
        return self._value.text()

    def set_value(self, text: str, tooltip: str = "") -> None:
        if text != self._value.text():
            self._value.setText(text)
            self.updateGeometry()
        self.setToolTip(tooltip or text)
        self.setAccessibleName(f"{self._name.text()}: {text}")


class PanelPopup(QFrame):
    """The filter panel in a popup, whole or cut down to one criterion."""

    closed = Signal()

    def __init__(self, panel: QWidget, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("filterPanelPopup")
        self._panel = panel
        self._hidden: list[QWidget] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.addWidget(panel)
        panel.show()

    def open_at(self, anchor: QWidget, *, hide: list[QWidget], height: int | None = None) -> None:
        """Open under ``anchor`` without the widgets of ``hide``, inside the screen."""
        self._show_all()
        for widget in hide:
            if not widget.isHidden():
                widget.hide()
                self._hidden.append(widget)
        corner = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        screen = QGuiApplication.screenAt(corner) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        width = max(PANEL_WIDTH, self._panel.minimumSizeHint().width() + 2)
        wanted = height if height is not None else area.height()
        size = QSize(width, min(wanted, max(area.bottom() - corner.y() - 12, 200)))
        self.resize(size)
        self.move(min(corner.x(), area.right() - size.width()), corner.y())
        self.show()

    def _show_all(self) -> None:
        for widget in self._hidden:
            if shiboken6.isValid(widget):  # an import with the popup open builds the controls again
                widget.show()
        self._hidden = []

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802  # pylint: disable=invalid-name  # Qt override
        super().hideEvent(event)
        self._show_all()
        self.closed.emit()


class FilterFields(QObject):
    """The row's fields: they read the filters' controls, and open them for editing."""

    def __init__(
        self,
        filters: Filters,
        bar: ActiveFilterBar,
        panel: QWidget,
        content: QWidget,
        footer: QWidget,
        apply: Callable[[], None],
    ) -> None:
        super().__init__(bar)
        self._filters = filters
        self._content = content  # what the panel scrolls: the filters, or a report's wrapper around them
        self._footer = footer
        self._apply = apply
        self._before: tuple[Any, ...] | None = None
        self.popup = PanelPopup(panel, bar)
        self.popup.closed.connect(self._edited)
        self.fields: dict[str, FilterField] = {}
        for criterion, name in self._criteria():
            field = FilterField(criterion, name)
            field.clicked.connect(lambda _checked=False, f=field: self.open(f))
            self.fields[criterion] = field
        self.more_button = QToolButton()
        self.more_button.setObjectName("filterMore")
        self.more_button.setText(_("More filters"))
        self.more_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_button.clicked.connect(lambda _checked=False: self.open_panel())
        self.refresh_button = QToolButton()
        self.refresh_button.setObjectName("refreshButton")
        self.refresh_button.setText(_("Refresh"))
        self.refresh_button.setToolTip(_("Read the hands again. Changing a filter does this by itself."))
        self.refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_button.clicked.connect(lambda _checked=False: self._apply())
        self.update_values()

    def _criteria(self) -> list[tuple[str, str]]:
        """The fields this report has controls for, in the order they are read."""
        filters = self._filters
        offered = {
            "hero": filters.heroList is not None,
            "sites": bool(filters.display.get("Sites", False)),
            "games": bool(filters.display.get("Games", False)),
            "stakes": bool(filters.display.get("Limits", False)),
            "buyin": bool(filters.display.get("TourneyBuyin", False)),
            "period": getattr(filters, "date_preset", None) is not None,
        }
        names = {
            "hero": _("Player"),
            "sites": _("Site"),
            "games": _("Game"),
            "stakes": _("Stakes"),
            "buyin": _("Buy-in"),
            "period": _("Dates"),
        }
        return [(criterion, name) for criterion, name in names.items() if offered[criterion]]

    # -- values ---------------------------------------------------------------

    def update_values(self) -> None:
        """Show what the controls hold now."""
        for criterion, field in self.fields.items():
            if criterion == "hero":
                combo = self._filters.heroList
                field.set_value(combo.currentText() if combo is not None else "")
            elif criterion == "period":
                field.set_value(self._period_text())
            else:
                field.set_value(*self._selection_text(criterion))

    def _period_text(self) -> str:
        selector = self._filters.date_preset
        if selector.currentData() != dp.CUSTOM:
            return selector.currentText()
        edits = (self._filters.start_date, self._filters.end_date)
        return " – ".join(edit.date().toString("d MMM yyyy") for edit in edits)

    def _selection_text(self, criterion: str) -> tuple[str, str]:
        """The value of a criterion with several choices, and the whole list of them."""
        for candidate, _title, boxes, through_row in self._filters._chip_groups():  # noqa: SLF001
            if candidate != criterion:
                continue
            keys = self._filters._offered_boxes(boxes, through_row=through_row)  # noqa: SLF001
            chosen = [boxes[key].text() for key in keys if boxes[key].isChecked()]
            if len(chosen) == len(keys) and len(keys) != 1:
                return _("All"), ""
            if not chosen:
                return _("None"), ""
            if len(chosen) == 1:
                return chosen[0], ""
            return _("{n} selected").format(n=len(chosen)), "\n".join(chosen)
        return "", ""

    # -- editing --------------------------------------------------------------

    def open(self, field: FilterField) -> None:
        """Open the list of ``field`` under it."""
        filters = self._filters
        self._before = self._fingerprint()
        if field.criterion == "hero":
            self._open_menu(field, filters.heroList)
            return
        if field.criterion == "period":
            self._open_menu(field, filters.date_preset, then=self._period_picked)
            return
        for candidate, _title, boxes, _through_row in filters._chip_groups():  # noqa: SLF001
            mirror = (
                next((m for m in filters.mirrors if m.boxes is boxes), None) if candidate == field.criterion else None
            )
            if mirror is not None:
                mirror.select.show_popup(field)
                mirror.select.popupClosed.connect(self._edited, Qt.ConnectionType.SingleShotConnection)
                return
        self._open_row(field)

    def _open_menu(self, field: FilterField, combo: QComboBox, then: Callable[[], bool] | None = None) -> None:
        """A one-choice list: picking an item is the whole edit."""
        menu = QMenu(field)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for index in range(combo.count()):
            action = menu.addAction(combo.itemIcon(index), combo.itemText(index).replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(index == combo.currentIndex())
            action.setData(index)

        def picked(action) -> None:
            combo.setCurrentIndex(action.data())
            if then is None or then():
                self._edited()

        menu.triggered.connect(picked)
        menu.popup(field.mapToGlobal(QPoint(0, field.height() + 4)))

    def _period_picked(self) -> bool:
        """A named period is complete; a custom one still needs its two dates."""
        if self._filters.date_preset.currentData() != dp.CUSTOM:
            return True
        QTimer.singleShot(0, self, lambda: self._open_row(self.fields["period"]))
        return False

    def _open_row(self, field: FilterField) -> None:
        """The panel cut down to one criterion."""
        if self._before is None:
            self._before = self._fingerprint()
        row = self._filters.criterion_rows.get(field.criterion)
        if row is None:
            self.open_panel()
            return
        hide = [self._footer, *self._children(self._filters, keep=row)]
        if self._content is not self._filters:
            hide += self._children(self._content, keep=self._filters)
        self.popup.open_at(field, hide=hide, height=row.sizeHint().height() + 40)

    def open_panel(self) -> None:
        """The whole panel. Its load button is not needed: closing it applies the edits."""
        if self._before is None:
            self._before = self._fingerprint()
        button = self._filters.load_button()
        self.popup.open_at(self.more_button, hide=[] if button is None else [button])

    @staticmethod
    def _children(widget: QWidget, *, keep: QWidget) -> list[QWidget]:
        layout = widget.layout()
        if layout is None:
            return []
        found = (layout.itemAt(index).widget() for index in range(layout.count()))
        return [child for child in found if child is not None and child is not keep]

    def _edited(self) -> None:
        """An edit is over: load it, if it changed anything."""
        before, self._before = self._before, None
        self.update_values()
        if before is not None and before != self._fingerprint():
            # Once the popup has left the screen: a load may open a window of its own.
            QTimer.singleShot(0, self, self._apply)

    def edited_in_a_window(self) -> None:
        """A choice was made in a window opened from the panel: load it, as closing the panel does."""
        if self._before is None:  # the window took the popup's place, which then closed
            QTimer.singleShot(0, self, self._apply)

    def _fingerprint(self) -> tuple[Any, ...]:
        """Every value set in the panel, whoever put the control there."""
        values: list[Any] = []
        for kind, read in (
            (QCheckBox, QCheckBox.isChecked),
            (QRadioButton, QRadioButton.isChecked),
            (QComboBox, QComboBox.currentIndex),
            (QSpinBox, QSpinBox.value),
            (QDateEdit, lambda edit: edit.date().toJulianDay()),
        ):
            values.extend(read(control) for control in self._content.findChildren(kind))
        values.extend(
            edit.text()
            for edit in self._content.findChildren(QLineEdit)
            if not isinstance(edit.parent(), (QSpinBox, QDateEdit, QComboBox)) and edit.objectName() != "optionSearch"
        )
        # What a button's own window sets, where the button says it.
        values.extend(button.property(CHOICE_PROPERTY) for button in self._content.findChildren(QPushButton))
        return tuple(values)
