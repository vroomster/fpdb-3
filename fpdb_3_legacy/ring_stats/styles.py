"""styles.py

Fournit les feuilles de style (QSS) dynamiques et les palettes de couleurs
synchronisées avec le ThemeManager de FPDB.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from fpdb_3_legacy.color_contrast import GRAPHIC_MIN, readable_on
from fpdb_3_legacy.ThemeManager import ThemeManager

if TYPE_CHECKING:
    import pyqtgraph as pg


def get_theme_palette() -> dict[str, str]:
    """Récupère la palette de couleurs normalisée du thème actif."""
    return ThemeManager().get_legacy_palette()


def apply_plot_theme(plot: pg.PlotWidget, palette: Mapping[str, str]) -> None:
    """Paint a plot's ground and its left and bottom axes from the theme (#1151).

    Left alone, pyqtgraph draws ticks, labels and lines in a fixed ``#969696``:
    2.69:1 on ``light_blue``. The text takes the graph viewers' foreground
    (``ThemeManager.get_theme_colors``). The line is held to 3:1 because the
    gridlines are drawn from it at a fraction of its alpha: the raw border tone,
    as low as 1.16:1 on this ground, would make them disappear.
    """
    ground = palette.get("sidebar", "#1a202c")
    text = readable_on(palette.get("window_text", "#edf2f7"), ground)
    line = readable_on(palette.get("border", "#4a5568"), ground, GRAPHIC_MIN)
    plot.setBackground(ground)
    for name in ("left", "bottom"):
        axis = plot.getAxis(name)
        # Both setters write the label's colour too: the text pen has to come last.
        axis.setPen(line)
        axis.setTextPen(text)


def get_modern_qss() -> str:
    """Génère la feuille de style QSS globale pour les composants modernes."""
    c = get_theme_palette()

    # Text colors
    text_color = c.get("text", "#edf2f7")
    muted_color = c.get("muted_text", "#a0aec0")

    # Border & backgrounds
    border_color = c.get("border", "#4a5568")
    bg_window = c.get("window", "#2d3748")
    bg_card = c.get("sidebar", "#1a202c")
    bg_base = c.get("base", "#1a202c")

    # Accents
    accent = c.get("accent", "#319795")
    accent_hover = c.get("accent_hover", "#4fd1c5")
    # A pair made to read. White on the accent, 1.23:1 on dark_teal, was only hidden by the
    # application's own rule for the selected rows (#1151).
    selection = c.get("selection", accent)
    selection_text = c.get("selection_text", c.get("highlighted_text", "#101820"))

    # Up/Down (Profit/Loss colors)
    color_up = c.get("graph_up", "#48bb78")
    color_down = c.get("graph_down", "#f56565")

    # Détection dynamique du mode sombre/clair
    dark = True
    try:
        h = bg_window.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        yiq = ((r * 299) + (g * 587) + (b * 114)) / 1000
        dark = yiq < 128
    except (AttributeError, ValueError):
        dark = True

    # Variables translucides pour adapter automatiquement aux fonds
    border_rgba = "rgba(255, 255, 255, 0.08)" if dark else "rgba(0, 0, 0, 0.08)"
    grid_rgba = "rgba(255, 255, 255, 0.06)" if dark else "rgba(0, 0, 0, 0.06)"
    alt_bg_rgba = "rgba(255, 255, 255, 0.02)" if dark else "rgba(0, 0, 0, 0.02)"

    return f"""
    /* Style général des onglets - Flat / Web moderne */
    QTabWidget::panel {{
        border: 0;
        background-color: {bg_window};
    }}
    QTabBar::tab {{
        background-color: transparent;
        color: {muted_color};
        border: none;
        padding: 9px 14px;
        margin-right: 4px;
        font-weight: 600;
        font-size: 13px;
        text-transform: none;
    }}
    QTabBar::tab:selected {{
        color: {accent};
        border-bottom: 2px solid {accent};
    }}
    QTabBar::tab:hover:!selected {{
        color: {text_color};
        border-bottom: 2px solid {border_rgba};
    }}

    /* The dashboard: numbers on the page itself, without boxes around them */
    QScrollArea#dashboard, QWidget#dashboardPage {{
        background-color: {bg_window};
        border: 0;
    }}
    QGraphicsView#profitCurve {{
        border: 0;
    }}
    QFrame#kpiCard {{
        background-color: transparent;
        border: 0;
    }}
    QLabel#kpiTitle {{
        color: {muted_color};
        font-size: 12px;
        font-weight: 400;
    }}
    QLabel#styleBarText {{
        color: {text_color};
        font-size: 13px;
    }}
    QLabel#kpiValue {{
        color: {text_color};
        font-size: 20px;
        font-weight: 600;
    }}
    QLabel#kpiValueGreen {{
        color: {color_up};
        font-size: 20px;
        font-weight: 600;
    }}
    QLabel#kpiValueRed {{
        color: {color_down};
        font-size: 20px;
        font-weight: 600;
    }}

    QFrame#kpiCard[lead="true"] QLabel {{
        font-size: 36px;
    }}
    QFrame#kpiCard[lead="true"] QLabel#kpiTitle {{
        font-size: 12px;
    }}

    /* Tableaux de statistiques modernisés (sans grille verticale) */
    QTableView {{
        background-color: {bg_base};
        gridline-color: transparent; /* Masquer la grille système par défaut */
        selection-background-color: {selection};
        selection-color: {selection_text};
        border: 0;
        font-size: 13px;
        alternate-background-color: {alt_bg_rgba};
    }}
    QTableView::item {{
        padding: 8px 12px;
        border: none;
        border-bottom: 1px solid {grid_rgba}; /* Ligne horizontale uniquement */
    }}
    QTableView::item:selected {{
        background-color: {selection};
        color: {selection_text};
        selection-color: {selection_text}; /* the ink Qt paints, which `color` alone does not set */
    }}
    QHeaderView::section {{
        background-color: {bg_window};
        color: {muted_color};
        padding: 8px 12px;
        border: none;
        border-bottom: 1px solid {border_color};
        font-weight: 600;
        font-size: 12px;
        text-transform: none;
    }}
    QHeaderView::section:hover {{
        color: {text_color};
    }}
    QTableWidget#plainTable {{
        background-color: {bg_window};
    }}
    QTableWidget#plainTable::item {{
        padding: 0 5px;
    }}
    QTableWidget#plainTable QHeaderView::section {{
        padding: 6px 8px;
    }}

    /* Scrollbars */
    QScrollBar:vertical {{
        background-color: {bg_base};
        width: 8px;
        margin: 0px;
    }}
    QScrollBar::handle:vertical {{
        background-color: {border_color};
        min-height: 20px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{
        background-color: {accent};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        border: none;
        background: none;
        height: 0px;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
    }}

    QScrollBar:horizontal {{
        background-color: {bg_base};
        height: 8px;
        margin: 0px;
    }}
    QScrollBar::handle:horizontal {{
        background-color: {border_color};
        min-width: 20px;
        border-radius: 4px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background-color: {accent};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        border: none;
        background: none;
        width: 0px;
    }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: none;
    }}

    /* QGroupBox, QComboBox, QSpinBox */
    QGroupBox {{
        border: 1px solid {border_rgba};
        border-radius: 8px;
        margin-top: 6px;
        padding-top: 10px;
        background-color: {bg_card};
    }}
    QComboBox, QSpinBox {{
        background-color: {bg_base};
        border: 1px solid {border_rgba};
        border-radius: 5px;
        padding: 4px 8px;
        color: {text_color};
        min-height: 24px;
    }}
    QComboBox:hover, QSpinBox:hover {{
        border-color: {accent};
    }}

    /* Splitters */
    QSplitter::handle {{
        background-color: {border_rgba};
    }}
    QSplitter::handle:horizontal {{
        width: 1px;
    }}
    QSplitter::handle:vertical {{
        height: 1px;
    }}

    /* Boutons et éléments interactifs */
    QPushButton {{
        background-color: {bg_card};
        border: 1px solid {border_rgba};
        border-radius: 5px;
        color: {text_color};
        padding: 6px 12px;
        font-weight: bold;
    }}
    QPushButton:hover {{
        background-color: {accent};
        border-color: {accent_hover};
        color: #ffffff;
    }}
    QPushButton:pressed {{
        background-color: {accent_hover};
    }}

    /* Grille de Starting Hands */
    QFrame#handCell {{
        border: 1px solid {grid_rgba};
        border-radius: 2px;
    }}
    QLabel#handCellText {{
        font-size: 10px;
        font-weight: bold;
        color: {text_color};
    }}
    """
