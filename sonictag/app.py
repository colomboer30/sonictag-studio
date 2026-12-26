"""Interface gráfica do SonicTag Studio (PyQt6, pt-BR).

Tema claro e escuro (identidade "vinil âmbar"), seguindo o sistema por
padrão, com ícones vetoriais sólidos desenhados no próprio app — sem
depender de fonte de emoji.
"""
from __future__ import annotations

import os
import shutil
import signal
import sys
import time
from copy import deepcopy
from pathlib import Path

from PyQt6.QtCore import (
    QEvent, QPointF, QProcess, QRectF, QSettings, QSize, Qt, QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QSpinBox, QDoubleSpinBox,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from . import core, quality
from .settings import AppSettings, load_settings, save_settings
from .core import (
    ADVANCED_FIELDS, BASIC_FIELDS, FIELD_LABELS, FIELDS, MULTI_FIELDS,
    PROJECT_FIELDS, Track,
)

COLUMNS = [
    ("arquivo", "Arquivo"), ("title", "Título"), ("artist", "Artista"),
    ("album", "Álbum"), ("year", "Ano"), ("track", "Faixa"),
    ("genre", "Gênero"), ("duracao", "Duração"), ("formato", "Formato"),
]
EDITABLE = {"title", "artist", "album", "year", "track", "genre"}

# ------------------------------------------------------------------ tema
# Identidade "vinil âmbar": um único destaque âmbar/dourado — a cor do
# selo do disco e do ícone — sobre fundo quente, escuro (carvão quase
# ameixa) ou claro (papel quente). Um destaque só, usado com parcimônia
# (seleção, botão de tocar, foco, progresso), para a tela continuar
# calma e o olho saber onde olhar. As duas paletas compartilham o mesmo
# QSS gerado a partir dos tokens abaixo; trocar de tema é só trocar a
# paleta e redesenhar os ícones nas cores dela.
THEMES = {
    "escuro": {
        "bg": "#17141d", "toolbar": "#1e1a26", "surface": "#1c1824",
        "surface_alt": "#211c2c", "input": "#12101a", "cover_bg": "#100e16",
        "header": "#262031", "header_hover": "#2e2740",
        "header_text": "#cbbfa8", "border": "#322b40",
        "border_soft": "#2a2436", "input_border": "#3a3249",
        "input_hover_border": "#55466e", "button": "#2b2438",
        "button_hover": "#372e49", "button_border": "#453a5c",
        "hover": "#2b2438", "hover_border": "#3d3350",
        "text": "#f2eee7", "text_soft": "#e9e3d8", "muted": "#a79fb0",
        "faint": "#6f6879", "accent": "#e8a83e", "accent_hover": "#ffc766",
        "accent_pressed": "#c98a26", "accent_soft": "#ffd88a",
        "pressed_bg": "#3a2c17", "pressed_border": "#8a5f22",
        "selection": "#8a5a1e", "selection_hover": "#9c6824",
        "on_selection": "#fff7e8", "play_bg": "#e8a83e",
        "play_hover": "#ffc766", "play_text": "#241703",
        "slider_handle": "#ffd88a", "slider_handle_hover": "#ffe3a8",
        "scrollbar": "#453a5c", "icon": "#d8d0c2",
        "icon_accent": "#e8a83e", "icon_disabled": "#6f6879",
    },
    "claro": {
        "bg": "#faf5ec", "toolbar": "#f3ead9", "surface": "#fffdf7",
        "surface_alt": "#f6efdf", "input": "#ffffff", "cover_bg": "#f6efdf",
        "header": "#f0e4cb", "header_hover": "#e9d9b8",
        "header_text": "#7a5514", "border": "#ddd0ba",
        "border_soft": "#e7dcc6", "input_border": "#d8c8ab",
        "input_hover_border": "#bfa678", "button": "#f3ead9",
        "button_hover": "#eee1c8", "button_border": "#d8c39c",
        "hover": "#eee1c8", "hover_border": "#d8c39c",
        "text": "#2d2317", "text_soft": "#40331f", "muted": "#77664e",
        "faint": "#a8977d", "accent": "#b97a1e", "accent_hover": "#e8a83e",
        "accent_pressed": "#96600f", "accent_soft": "#8a5a1e",
        "pressed_bg": "#f6e3bd", "pressed_border": "#c98a26",
        "selection": "#b97a1e", "selection_hover": "#a66a12",
        "on_selection": "#fffaf0", "play_bg": "#e8a83e",
        "play_hover": "#f2b84e", "play_text": "#241703",
        "slider_handle": "#b97a1e", "slider_handle_hover": "#96600f",
        "scrollbar": "#cbb489", "icon": "#5c4c35",
        "icon_accent": "#b97a1e", "icon_disabled": "#b3a284",
    },
}


def build_stylesheet(p: dict) -> str:
    """QSS do app a partir de uma paleta de THEMES."""
    return f"""
* {{ font-size: 13px; }}
QMainWindow, QDialog {{ background: {p["bg"]}; color: {p["text"]}; }}
QWidget {{ color: {p["text"]}; }}
QLabel {{ background: transparent; }}
QLabel:disabled {{ color: {p["faint"]}; }}

/* ---- barra de ferramentas ---- */
QToolBar {{ background: {p["toolbar"]}; border: none;
  border-bottom: 1px solid {p["border"]}; spacing: 2px; padding: 6px 8px; }}
QToolBar::separator {{ background: {p["border"]}; width: 1px; margin: 6px 4px; }}
QToolButton {{ background: transparent; border: 1px solid transparent;
  border-radius: 8px; padding: 6px 7px; color: {p["text_soft"]}; }}
QToolButton:hover {{ background: {p["hover"]};
  border-color: {p["hover_border"]}; color: {p["accent_soft"]}; }}
QToolButton:pressed, QToolButton:checked {{ background: {p["pressed_bg"]};
  border-color: {p["pressed_border"]}; color: {p["accent_soft"]}; }}
QToolButton:disabled {{ color: {p["faint"]}; background: transparent;
  border-color: transparent; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* ---- tabela de faixas ---- */
QTableWidget {{ background: {p["surface"]};
  alternate-background-color: {p["surface_alt"]};
  border: 1px solid {p["border"]}; border-radius: 10px;
  gridline-color: {p["border_soft"]};
  selection-background-color: {p["selection"]};
  selection-color: {p["on_selection"]}; outline: none; }}
QTableWidget::item {{ padding: 4px 8px; border: none; }}
QTableWidget::item:hover {{ background: {p["hover"]}; }}
QTableWidget::item:selected {{ background: {p["selection"]};
  color: {p["on_selection"]}; }}
QTableWidget::item:selected:hover {{ background: {p["selection_hover"]}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {p["header"]};
  color: {p["header_text"]}; font-weight: bold; padding: 8px; border: none;
  border-bottom: 2px solid {p["pressed_border"]};
  border-right: 1px solid {p["border"]}; }}
QHeaderView::section:hover {{ background: {p["header_hover"]};
  color: {p["accent_soft"]}; }}
QTableCornerButton::section {{ background: {p["header"]}; border: none; }}

/* ---- campos e listas ---- */
QLineEdit, QPlainTextEdit, QComboBox, QListWidget, QSpinBox,
QDoubleSpinBox {{
  background: {p["input"]}; border: 1px solid {p["input_border"]};
  border-radius: 8px; padding: 6px 9px; color: {p["text"]};
  selection-background-color: {p["selection"]};
  selection-color: {p["on_selection"]}; }}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover {{
  border-color: {p["input_hover_border"]}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
  border: 1px solid {p["accent"]}; }}
QLineEdit:disabled, QPlainTextEdit:disabled {{ color: {p["faint"]};
  background: {p["surface_alt"]}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p["surface_alt"]};
  border: 1px solid {p["input_border"]}; border-radius: 8px; padding: 4px;
  selection-background-color: {p["selection"]};
  selection-color: {p["on_selection"]}; outline: none; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget::item:hover {{ background: {p["hover"]}; }}
QListWidget::item:selected {{ background: {p["selection"]};
  color: {p["on_selection"]}; }}

/* ---- botões ---- */
QPushButton {{ background: {p["button"]};
  border: 1px solid {p["button_border"]}; border-radius: 8px;
  padding: 7px 14px; color: {p["text"]}; }}
QPushButton:hover {{ background: {p["button_hover"]};
  border-color: {p["accent"]}; color: {p["accent_soft"]}; }}
QPushButton:pressed {{ background: {p["pressed_bg"]};
  border-color: {p["pressed_border"]}; }}
QPushButton:disabled {{ background: {p["surface_alt"]};
  border-color: {p["border"]}; color: {p["faint"]}; }}
QPushButton:focus {{ border: 1px solid {p["accent"]}; outline: none; }}

/* ---- editor de tags e capa ---- */
QGroupBox {{ background: {p["surface"]}; border: 1px solid {p["border"]};
  border-radius: 12px; margin-top: 14px; padding: 14px 12px 12px 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px;
  color: {p["accent"]}; font-weight: bold; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QLabel#selectionLabel {{ color: {p["accent_soft"]}; font-weight: bold; }}
QLabel#coverLabel {{ background: {p["cover_bg"]};
  border: 1px solid {p["input_border"]}; border-radius: 10px;
  padding: 8px; color: {p["muted"]}; }}
QLabel#coverInfo {{ color: {p["muted"]}; font-size: 12px; }}
QTabWidget::pane {{ border: 1px solid {p["border"]}; border-radius: 10px;
  background: {p["surface"]}; top: -1px; }}
QTabBar::tab {{ background: {p["surface_alt"]}; color: {p["muted"]};
  border: 1px solid {p["border"]}; border-bottom: none;
  border-top-left-radius: 8px; border-top-right-radius: 8px;
  padding: 6px 14px; margin-right: 3px; }}
QTabBar::tab:selected {{ background: {p["surface"]};
  color: {p["accent_soft"]}; font-weight: bold; }}
QTabBar::tab:hover {{ color: {p["accent_soft"]}; }}
QToolButton#starButton {{ background: transparent; border: none;
  padding: 2px; }}
QToolButton#starButton:hover {{ background: {p["hover"]};
  border-radius: 6px; }}
QLabel#hintLabel {{ color: {p["muted"]}; font-size: 12px; }}

/* ---- player ---- */
QWidget#playerBar {{ background: {p["toolbar"]};
  border: 1px solid {p["border"]}; border-radius: 12px; }}
QPushButton#playButton {{ background: {p["play_bg"]};
  border: 1px solid {p["play_bg"]}; border-radius: 19px;
  color: {p["play_text"]}; padding: 6px 0; }}
QPushButton#playButton:hover {{ background: {p["play_hover"]};
  border-color: {p["play_hover"]}; }}
QPushButton#playButton:pressed {{ background: {p["accent_pressed"]}; }}
QPushButton#skipButton {{ background: transparent;
  border: 1px solid transparent; border-radius: 19px;
  color: {p["text_soft"]}; padding: 6px 0; }}
QPushButton#skipButton:hover {{ background: {p["hover"]};
  border-color: {p["hover_border"]}; color: {p["accent_soft"]}; }}
QLabel#nowPlaying {{ color: {p["text"]}; font-weight: bold; }}
QLabel#timeLabel {{ color: {p["muted"]}; }}
QSlider::groove:horizontal {{ background: {p["border"]}; height: 6px;
  border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {p["accent"]};
  border-radius: 3px; }}
QSlider::add-page:horizontal {{ background: {p["border"]};
  border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {p["slider_handle"]};
  width: 16px; height: 16px; margin: -5px 0; border-radius: 8px;
  border: 2px solid {p["pressed_border"]}; }}
QSlider::handle:horizontal:hover {{ background: {p["slider_handle_hover"]}; }}

/* ---- menus, diálogos e avisos ---- */
QMenu {{ background: {p["surface_alt"]};
  border: 1px solid {p["input_border"]}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 28px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p["selection"]};
  color: {p["on_selection"]}; }}
QMenu::separator {{ background: {p["border"]}; height: 1px;
  margin: 6px 8px; }}
QToolTip {{ background: {p["header"]}; color: {p["text"]};
  border: 1px solid {p["pressed_border"]}; border-radius: 6px;
  padding: 5px 8px; }}
QMessageBox, QInputDialog {{ background: {p["toolbar"]}; }}
QDialogButtonBox QPushButton {{ min-width: 96px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px;
  border: 1px solid {p["input_hover_border"]}; background: {p["input"]}; }}
QCheckBox::indicator:hover {{ border-color: {p["accent"]}; }}
QCheckBox::indicator:checked {{ background: {p["accent"]};
  border-color: {p["accent"]}; }}

/* ---- progresso, status e rolagem ---- */
QProgressBar {{ background: {p["input"]};
  border: 1px solid {p["input_border"]}; border-radius: 8px;
  text-align: center; color: {p["text"]}; height: 18px; }}
QProgressBar::chunk {{ background: {p["accent"]}; border-radius: 7px; }}
QStatusBar {{ background: {p["bg"]}; color: {p["muted"]};
  border-top: 1px solid {p["border_soft"]}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {p["muted"]}; }}
QComboBox#themeCombo {{ padding: 3px 8px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p["scrollbar"]};
  border-radius: 6px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {p["pressed_border"]}; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p["scrollbar"]};
  border-radius: 6px; min-width: 36px; }}
QScrollBar::handle:horizontal:hover {{ background: {p["pressed_border"]}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QSplitter::handle:hover {{ background: {p["border"]}; border-radius: 5px; }}
"""


DARK_STYLE = build_stylesheet(THEMES["escuro"])
LIGHT_STYLE = build_stylesheet(THEMES["claro"])


def system_theme_name() -> str:
    """Tema do sistema: "claro" ou "escuro".

    Primeiro tenta QStyleHints.colorScheme (Qt 6.5+; no Zorin/GNOME ele
    reflete o tema claro/escuro do sistema quando a plataforma informa).
    Se vier Unknown, cai para a luminância da cor de fundo da paleta do
    sistema. A opção manual no app garante o resultado de qualquer jeito.
    """
    app = QApplication.instance()
    if app is not None:
        hints = app.styleHints()
        color_scheme = getattr(hints, "colorScheme", None)
        if callable(color_scheme):
            scheme = color_scheme()
            if scheme == Qt.ColorScheme.Dark:
                return "escuro"
            if scheme == Qt.ColorScheme.Light:
                return "claro"
        window = app.palette().window().color()
        return "escuro" if window.lightness() < 128 else "claro"
    return "escuro"


# ------------------------------------------------------------------ ícones
# Ícones sólidos e minimalistas desenhados em código (QPainter), numa
# grade de 48x48. Nada de emoji: a cor é parâmetro, então o mesmo ícone
# acompanha o tema — discreto no estado normal, âmbar no hover/ativo e
# apagado quando desabilitado (modos do QIcon).
def _draw_icon(painter: QPainter, name: str, color: QColor):
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(color)
    pen = QPen(color)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    def stroke(width):
        pen.setWidthF(width)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def solid():
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)

    def punch():
        # Fura a forma (transparente), mostrando o fundo do botão.
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Clear)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Qt.GlobalColor.black)

    def unpunch():
        painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_SourceOver)
        solid()

    if name == "pasta":
        solid()
        painter.drawRoundedRect(QRectF(5, 11, 18, 10), 3, 3)   # aba
        painter.drawRoundedRect(QRectF(5, 17, 38, 21), 4, 4)   # corpo
    elif name == "salvar":  # disquete
        solid()
        path = QPainterPath()
        path.moveTo(9, 6)
        path.lineTo(33, 6)
        path.lineTo(40, 13)
        path.lineTo(40, 39)
        path.quadTo(40, 42, 37, 42)
        path.lineTo(11, 42)
        path.quadTo(8, 42, 8, 39)
        path.lineTo(8, 9)
        path.quadTo(8, 6, 9, 6)
        painter.drawPath(path)
        punch()
        painter.drawRect(QRectF(16, 6, 16, 11))    # janela superior
        painter.drawRoundedRect(QRectF(15, 29, 18, 13), 2, 2)  # etiqueta
        unpunch()
        painter.drawRect(QRectF(27, 8, 4, 6))
    elif name in ("desfazer", "refazer"):
        if name == "refazer":
            painter.translate(48, 0)
            painter.scale(-1, 1)
        stroke(5.5)
        painter.drawArc(QRectF(11, 11, 28, 28), 35 * 16, 275 * 16)
        solid()
        painter.drawPolygon(QPolygonF([
            QPointF(4, 8), QPointF(20, 7), QPointF(13, 22)]))
    elif name == "etiqueta":  # tag
        solid()
        painter.drawPolygon(QPolygonF([
            QPointF(9, 9), QPointF(25, 9), QPointF(40, 24),
            QPointF(24, 40), QPointF(9, 25)]))
        punch()
        painter.drawEllipse(QPointF(16, 16), 3.4, 3.4)
        unpunch()
    elif name == "lapis":
        painter.translate(24, 24)
        painter.rotate(45)
        solid()
        painter.drawRoundedRect(QRectF(-5, -19, 10, 27), 2, 2)
        painter.drawPolygon(QPolygonF([
            QPointF(-5, 8), QPointF(5, 8), QPointF(0, 19)]))
        punch()
        painter.drawRect(QRectF(-5, -14, 10, 3))
        unpunch()
    elif name == "numerar":  # lista 1, 2, 3
        solid()
        font = QFont()
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(color)
        for i, y in enumerate((17, 29, 41), 1):
            painter.drawText(QRectF(4, y - 12, 12, 14),
                             Qt.AlignmentFlag.AlignCenter, str(i))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(19, y - 6, 24, 4.5), 2.2, 2.2)
            painter.setPen(color)
    elif name == "ajustes":  # controles deslizantes
        stroke(4.5)
        for y, knob_x in ((14, 31), (24, 17), (34, 27)):
            painter.drawLine(QPointF(8, y), QPointF(40, y))
            solid()
            painter.drawEllipse(QPointF(knob_x, y), 5, 5)
            stroke(4.5)
    elif name == "globo":
        stroke(4)
        painter.drawEllipse(QRectF(8, 8, 32, 32))
        painter.drawEllipse(QRectF(17.5, 8, 13, 32))
        painter.drawLine(QPointF(8.5, 24), QPointF(39.5, 24))
    elif name == "exportar":  # seta para a bandeja
        solid()
        painter.drawRoundedRect(QRectF(21, 6, 6, 15), 2, 2)
        painter.drawPolygon(QPolygonF([
            QPointF(13, 19), QPointF(35, 19), QPointF(24, 31)]))
        stroke(5)
        path = QPainterPath()
        path.moveTo(9, 33)
        path.lineTo(9, 41)
        path.quadTo(9, 43, 12, 43)
        path.lineTo(36, 43)
        path.quadTo(39, 43, 39, 41)
        path.lineTo(39, 33)
        painter.drawPath(path)
    elif name in ("subir", "descer"):
        stroke(6)
        if name == "subir":
            points = [QPointF(11, 31), QPointF(24, 17), QPointF(37, 31)]
        else:
            points = [QPointF(11, 17), QPointF(24, 31), QPointF(37, 17)]
        painter.drawPolyline(QPolygonF(points))
    elif name == "tocar":
        solid()
        painter.drawPolygon(QPolygonF([
            QPointF(17, 11), QPointF(17, 37), QPointF(38, 24)]))
    elif name == "pausar":
        solid()
        painter.drawRoundedRect(QRectF(14, 11, 7.5, 26), 2.5, 2.5)
        painter.drawRoundedRect(QRectF(26.5, 11, 7.5, 26), 2.5, 2.5)
    elif name in ("anterior", "proxima"):
        if name == "proxima":
            painter.translate(48, 0)
            painter.scale(-1, 1)
        solid()
        painter.drawRoundedRect(QRectF(9, 12, 5.5, 24), 2, 2)
        painter.drawPolygon(QPolygonF([
            QPointF(39, 12), QPointF(39, 36), QPointF(19, 24)]))
    elif name == "mais":
        stroke(6)
        painter.drawLine(QPointF(24, 11), QPointF(24, 37))
        painter.drawLine(QPointF(11, 24), QPointF(37, 24))
    elif name == "lixeira":
        solid()
        painter.drawRoundedRect(QRectF(9, 13, 30, 5), 2, 2)   # tampa
        painter.drawRoundedRect(QRectF(19, 7, 10, 5), 2, 2)   # alça
        path = QPainterPath()                                  # corpo
        path.moveTo(13, 21)
        path.lineTo(35, 21)
        path.lineTo(33, 40)
        path.quadTo(32.8, 42, 30, 42)
        path.lineTo(18, 42)
        path.quadTo(15.2, 42, 15, 40)
        path.closeSubpath()
        painter.drawPath(path)
        punch()
        painter.drawRoundedRect(QRectF(19.5, 26, 3.5, 11), 1.7, 1.7)
        painter.drawRoundedRect(QRectF(25, 26, 3.5, 11), 1.7, 1.7)
        unpunch()
    elif name == "expandir":
        stroke(5)
        for x0, y0, dx, dy in ((18, 8, -1, 1), (30, 8, 1, 1),
                               (18, 40, -1, -1), (30, 40, 1, -1)):
            painter.drawPolyline(QPolygonF([
                QPointF(x0, y0 + 10 * dy), QPointF(x0, y0),
                QPointF(x0 + 10 * dx, y0)]))
    elif name == "engrenagem":
        import math
        solid()
        for angle in range(0, 360, 45):
            painter.save()
            painter.translate(24, 24)
            painter.rotate(angle)
            painter.drawRoundedRect(QRectF(-3.5, -20, 7, 10), 2, 2)
            painter.restore()
        painter.drawEllipse(QPointF(24, 24), 13, 13)
        punch()
        painter.drawEllipse(QPointF(24, 24), 5.5, 5.5)
        unpunch()
    elif name == "escudo":
        solid()
        path = QPainterPath()
        path.moveTo(24, 5)
        path.lineTo(39, 10)
        path.lineTo(39, 23)
        path.quadTo(39, 36, 24, 43)
        path.quadTo(9, 36, 9, 23)
        path.lineTo(9, 10)
        path.closeSubpath()
        painter.drawPath(path)
        punch()
        pen.setWidthF(5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(QPolygonF([
            QPointF(16, 24), QPointF(22, 30), QPointF(33, 17)]))
        unpunch()
    elif name == "confere":
        stroke(6)
        painter.drawPolyline(QPolygonF([
            QPointF(9, 25), QPointF(20, 36), QPointF(39, 13)]))
    elif name == "sol":
        solid()
        painter.drawEllipse(QPointF(24, 24), 8.5, 8.5)
        stroke(4.5)
        for angle in range(0, 360, 45):
            painter.save()
            painter.translate(24, 24)
            painter.rotate(angle)
            painter.drawLine(QPointF(0, -14), QPointF(0, -19))
            painter.restore()
    elif name == "lua":
        solid()
        path = QPainterPath()
        path.addEllipse(QRectF(9, 7, 30, 34))
        hole = QPainterPath()
        hole.addEllipse(QRectF(20, 4, 28, 34))
        painter.drawPath(path.subtracted(hole))
    elif name == "automatico":  # metade sol, metade lua
        solid()
        path = QPainterPath()
        path.moveTo(24, 8)
        path.arcTo(QRectF(8, 8, 32, 32), 90, 180)
        path.closeSubpath()
        painter.drawPath(path)
        stroke(4)
        painter.drawEllipse(QRectF(8, 8, 32, 32))
    elif name in ("estrela", "estrela-vazia"):
        import math
        points = []
        for i in range(10):
            radius = 17 if i % 2 == 0 else 7.5
            angle = -math.pi / 2 + i * math.pi / 5
            points.append(QPointF(24 + radius * math.cos(angle),
                                  24 + radius * math.sin(angle)))
        if name == "estrela":
            solid()
            painter.drawPolygon(QPolygonF(points))
        else:
            stroke(3.5)
            painter.drawPolygon(QPolygonF(points))
    else:  # desconhecido: ponto sólido, nunca quebra a interface
        solid()
        painter.drawEllipse(QPointF(24, 24), 7, 7)


def _icon_pixmap(name: str, color_hex: str, size: int = 48) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.scale(size / 48, size / 48)
    _draw_icon(painter, name, QColor(color_hex))
    painter.end()
    return pixmap


def make_icon(name: str, palette: dict, on_accent: bool = False) -> QIcon:
    """QIcon do desenho `name` nas cores da paleta.

    Normal: cor discreta do tema. Hover/ativo/selecionado: âmbar.
    Desabilitado: apagado. `on_accent` é para o botão de tocar, cujo
    fundo já é âmbar: o desenho vai na cor escura do selo.
    """
    if on_accent:
        normal = active = palette["play_text"]
    else:
        normal, active = palette["icon"], palette["icon_accent"]
    icon = QIcon()
    for mode, color in ((QIcon.Mode.Normal, normal),
                        (QIcon.Mode.Active, active),
                        (QIcon.Mode.Selected, active),
                        (QIcon.Mode.Disabled, palette["icon_disabled"])):
        for size in (24, 48):
            icon.addPixmap(_icon_pixmap(name, color, size), mode)
    return icon


class LoadWorker(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list, list)  # tracks, erros

    def __init__(self, folder: Path, recursive: bool):
        super().__init__()
        self.folder = folder
        self.recursive = recursive

    def run(self):
        paths = list(core.scan_folder(self.folder, self.recursive))
        tracks, errors = [], []
        for i, path in enumerate(paths, 1):
            try:
                tracks.append(core.read_track(path))
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")
            if i % 10 == 0 or i == len(paths):
                self.progress.emit(i, len(paths))
        self.done.emit(tracks, errors)


class SearchWorker(QThread):
    done = pyqtSignal(list, str)

    def __init__(self, artist, title, album, prefer_release=False):
        super().__init__()
        self.args = (artist, title, album)
        self.prefer_release = prefer_release

    def run(self):
        try:
            self.done.emit(core.search_musicbrainz(
                *self.args, prefer_release=self.prefer_release), "")
        except Exception:
            # Rede fora do ar, MusicBrainz indisponível etc.: aviso
            # amigável, nunca exceção na cara do usuário.
            self.done.emit([], "Não consegui falar com o MusicBrainz "
                               "agora. Confira sua conexão com a internet "
                               "e tente de novo em instantes.")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SonicTag Studio")
        self.tracks: list[Track] = []
        self.undo_stack: list = []
        self.redo_stack: list = []
        self.settings_store = QSettings("SonicTag", "SonicTag Studio")
        self.app_settings = load_settings(self.settings_store)
        self.id3_version = self.app_settings.id3_versao
        self._loading = False
        self._worker = None
        # Reprodução em processo externo isolado (ffplay/mpv/vlc), nunca
        # QtMultimedia dentro do app: em 20/12/2026 o backend interno
        # travou o computador inteiro do usuário. Ver _play_track.
        self._proc: QProcess | None = None
        self._proc_generation = 0
        self._paused = False
        self._play_offset_ms = 0
        self._play_started_at = 0.0
        self._duration_ms = 0
        self._proc_stderr = ""
        self.current_playing: Track | None = None
        # Tema: preferência salva (automatico/claro/escuro). No automático,
        # segue o tema do sistema e muda junto se ele mudar.
        preference = self.app_settings.tema
        self.theme_preference = (preference if preference in
                                 ("automatico", "claro", "escuro")
                                 else "automatico")
        self.theme_name = (system_theme_name()
                           if self.theme_preference == "automatico"
                           else self.theme_preference)
        self.palette = THEMES[self.theme_name]
        self._icon_targets: list = []  # [alvo, nome do ícone, sobre âmbar]
        self._playing = False
        self._build_ui()
        self._apply_project_tab_visibility()
        self._build_player()
        self._build_theme_selector()
        self.apply_theme(self.theme_preference, save=False)
        app = QApplication.instance()
        hints = app.styleHints() if app is not None else None
        if hints is not None and hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(
                lambda _scheme: self._on_system_theme_changed())
        # Dimensionar DEPOIS de montar a interface: antes, o tamanho mínimo
        # imposto pelos widgets (editor de tags alto) sobrescrevia o resize
        # e a janela nascia maior que a tela, atrás da barra de tarefas.
        self._fit_to_screen()
        self.statusBar().showMessage(
            "Abra uma pasta de músicas para começar (Ctrl+O).")

    # ------------------------------------------------------------ tema
    def _register_icon(self, target, name: str, on_accent: bool = False,
                       size: int = 20):
        """Liga um ícone desenhado a uma ação/botão, na cor do tema."""
        entry = [target, name, on_accent]
        self._icon_targets.append(entry)
        target.setIcon(make_icon(name, self.palette, on_accent))
        if isinstance(target, QPushButton):
            target.setIconSize(QSize(size, size))
            target.installEventFilter(self)  # ícone âmbar no hover
        return entry

    def _refresh_icons(self):
        for target, name, on_accent in self._icon_targets:
            target.setIcon(make_icon(name, self.palette, on_accent))
        combo = getattr(self, "theme_combo", None)
        if combo is not None:
            for index, icon_name in enumerate(
                    ("automatico", "sol", "lua")):
                combo.setItemIcon(index, make_icon(icon_name, self.palette))

    def apply_theme(self, preference: str, save: bool = True):
        """Aplica claro/escuro, ou o do sistema se for "automatico"."""
        if preference not in ("automatico", "claro", "escuro"):
            preference = "automatico"
        self.theme_preference = preference
        self.theme_name = (system_theme_name() if preference == "automatico"
                           else preference)
        self.palette = THEMES[self.theme_name]
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(self.palette))
        self._refresh_icons()
        self._refresh_star_icons()
        combo = getattr(self, "theme_combo", None)
        if combo is not None:
            index = ("automatico", "claro", "escuro").index(preference)
            if combo.currentIndex() != index:
                combo.blockSignals(True)
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
        if save:
            self.app_settings.tema = preference
            save_settings(self.settings_store, self.app_settings)

    def _on_system_theme_changed(self):
        if self.theme_preference == "automatico":
            self.apply_theme("automatico", save=False)

    def _build_theme_selector(self):
        """Seletor de tema na barra de status, sempre visível."""
        label = QLabel("Tema:")
        self.theme_combo = QComboBox()
        self.theme_combo.setObjectName("themeCombo")
        self.theme_combo.addItems(["Automático", "Claro", "Escuro"])
        self.theme_combo.setToolTip(
            "Automático acompanha o tema do sistema; "
            "Claro/Escuro forçam o tema do SonicTag")
        self.theme_combo.currentIndexChanged.connect(
            lambda index: self.apply_theme(
                ("automatico", "claro", "escuro")[index]))
        status = self.statusBar()
        status.addPermanentWidget(label)
        status.addPermanentWidget(self.theme_combo)

    def _set_play_icon(self, playing: bool):
        self._playing = playing
        name = "pausar" if playing else "tocar"
        for entry in self._icon_targets:
            if entry[0] is self.play_btn:
                entry[1] = name
        self.play_btn.setIcon(make_icon(name, self.palette, on_accent=True))

    def eventFilter(self, watched, event):
        # QPushButton não troca o modo do ícone no hover sozinho (só a
        # toolbar faz isso, com autoRaise): aqui o ícone vira âmbar ao
        # passar o mouse e volta ao sair, acompanhando o tema.
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave):
            for target, name, on_accent in self._icon_targets:
                if target is watched and not on_accent:
                    if event.type() == QEvent.Type.Enter and target.isEnabled():
                        palette = dict(self.palette)
                        palette["icon"] = palette["icon_accent"]
                        target.setIcon(make_icon(name, palette))
                    else:
                        target.setIcon(make_icon(name, self.palette))
        return super().eventFilter(watched, event)

    def _fit_to_screen(self):
        """Janela inicial modesta, sempre dentro da área útil da tela.

        Padrão: no máximo 1100x700 e no máximo 88% da área útil (que já
        exclui a barra de tarefas). Se houver tamanho/posição salvos da
        sessão anterior, eles são reaproveitados apenas após serem
        limitados (clamp) à área útil atual.
        """
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1000, 640)
            return
        geo = screen.availableGeometry()
        self.setMaximumSize(geo.width(), geo.height())
        width = min(1100, int(geo.width() * 0.88))
        height = min(700, int(geo.height() * 0.88))
        x = geo.x() + (geo.width() - width) // 2
        y = geo.y() + (geo.height() - height) // 2
        settings = QSettings("SonicTag", "SonicTag Studio")
        saved_w = settings.value("janela/largura", type=int)
        saved_h = settings.value("janela/altura", type=int)
        saved_x = settings.value("janela/x", type=int)
        saved_y = settings.value("janela/y", type=int)
        if saved_w and saved_h:
            width = max(640, min(saved_w, geo.width()))
            height = max(480, min(saved_h, geo.height()))
            if saved_x is not None and saved_y is not None:
                x = max(geo.x(), min(saved_x, geo.x() + geo.width() - width))
                y = max(geo.y(), min(saved_y, geo.y() + geo.height() - height))
        self.resize(width, height)
        self.move(x, y)

    def _adapt_toolbar(self):
        """Barra adaptativa: se não couber, botões secundários viram
        só ícone (nesta ordem) até caber — nenhum botão some para o
        overflow » do Qt. Qualidade mantém o rótulo até o fim."""
        toolbar = getattr(self, "toolbar", None)
        if toolbar is None:
            return
        collapsible = [
            getattr(self, name, None) for name in (
                "musicbrainz_action", "tools_action", "rename_action",
                "settings_action", "open_action")]
        collapsible = [a for a in collapsible if a is not None]
        for action in collapsible:
            button = toolbar.widgetForAction(action)
            if button is not None:
                button.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for action in collapsible:
            if toolbar.sizeHint().width() <= self.width():
                break
            button = toolbar.widgetForAction(action)
            if button is not None:
                button.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonIconOnly)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adapt_toolbar()

    # ------------------------------------------------------------ interface
    def _build_ui(self):
        # Barra enxuta de propósito (correção de 26/12/2026): a versão
        # anterior pedia ~1726px e o Qt escondia Qualidade/Configurações
        # no overflow » mesmo com a janela maximizada. Agora só os
        # essenciais ficam visíveis (cabe em 900px); o secundário mora
        # no menu Ferramentas. Qualidade e Configurações ficam no fim
        # da barra, sempre à vista.
        toolbar = QToolBar("Principal")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(20, 20))
        toolbar.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(toolbar)
        self.toolbar = toolbar

        def make_action(label, slot, shortcut=None, tip="", icon=None):
            action = QAction(label, self)
            if icon:
                self._register_icon(action, icon)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            if tip:
                action.setToolTip(tip)
            action.triggered.connect(slot)
            return action

        def add_action(label, slot, shortcut=None, tip="", icon=None,
                       icon_only=False):
            action = make_action(label, slot, shortcut, tip, icon)
            toolbar.addAction(action)
            if icon_only:
                button = toolbar.widgetForAction(action)
                if button is not None:
                    button.setToolButtonStyle(
                        Qt.ToolButtonStyle.ToolButtonIconOnly)
            return action

        self.open_action = add_action(
            "Abrir", self.open_folder, "Ctrl+O",
            "Abrir pasta de músicas (Ctrl+O)", icon="pasta")
        self.save_action = add_action(
            "Salvar", self.save_all, "Ctrl+S",
            "Salva as alterações nos arquivos (Ctrl+S)", icon="salvar")
        toolbar.addSeparator()
        self.undo_action = add_action(
            "Desfazer", self.undo, "Ctrl+Z", "Desfazer (Ctrl+Z)",
            icon="desfazer", icon_only=True)
        self.redo_action = add_action(
            "Refazer", self.redo, "Ctrl+Y", "Refazer (Ctrl+Y)",
            icon="refazer", icon_only=True)
        toolbar.addSeparator()
        self.rename_action = add_action(
            "Renomear", self.rename_batch,
            tip="Renomear arquivos a partir das tags, com prévia",
            icon="lapis")
        # Menu Ferramentas: tudo que é secundário, sem roubar largura
        # dos botões essenciais.
        tools_menu = QMenu("Ferramentas", self)
        self._register_icon(tools_menu.menuAction(), "ajustes")
        tools_menu.addAction(make_action(
            "Tags do nome do arquivo", self.generate_from_filename,
            tip="Gerar tags a partir do nome do arquivo", icon="etiqueta"))
        tools_menu.addAction(make_action(
            "Auto-numerar faixas", self.auto_number,
            tip="Numerar as faixas 1..N na ordem da tabela",
            icon="numerar"))
        tools_menu.addSeparator()
        util_menu = tools_menu.addMenu("Utilitários de texto")
        for label, mode in [("MAIÚSCULAS", "maiusculas"),
                            ("minúsculas", "minusculas"),
                            ("Título De Cada Palavra", "titulo"),
                            ("Frase normal", "frase")]:
            act = util_menu.addAction(f"Caixa: {label}")
            act.triggered.connect(lambda _=False, m=mode: self.apply_case(m))
        util_menu.addSeparator()
        util_menu.addAction("Localizar e substituir…").triggered.connect(
            self.find_replace)
        util_menu.addAction("Corrigir acentos quebrados (mojibake)").triggered.connect(
            self.fix_mojibake_all)
        export_menu = tools_menu.addMenu("Exportar")
        export_menu.addAction("Playlist .m3u8…").triggered.connect(
            lambda: self.export("m3u8"))
        export_menu.addAction("Planilha CSV…").triggered.connect(
            lambda: self.export("csv"))
        tools_menu.addSeparator()
        id3_menu = tools_menu.addMenu("Versão ID3 ao salvar MP3")
        self.id3_actions = []
        for index, label in enumerate(
                ("v2.3 (compatível)", "v2.4 (valores múltiplos)")):
            act = id3_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked((index == 1) == (self.id3_version == 4))
            act.triggered.connect(
                lambda _=False, i=index: self._id3_version_changed(i))
            self.id3_actions.append(act)
        toolbar.addAction(tools_menu.menuAction())
        self.tools_action = tools_menu.menuAction()
        self.musicbrainz_action = add_action(
            "MusicBrainz", self.musicbrainz_search,
            tip="Buscar tags e capa na internet", icon="globo")
        toolbar.addSeparator()
        self.quality_action = add_action(
            "Qualidade", self.verify_quality, "Ctrl+Shift+Q",
            "Testador de mídia: conferir origem/qualidade das faixas "
            "selecionadas (ou de todas): falso FLAC/320, clipping, "
            "silêncio, tags com propaganda e duplicatas (Ctrl+Shift+Q)",
            icon="escudo")
        self.settings_action = add_action(
            "Config.", self.open_settings, "Ctrl+,",
            "Configurações: tema, ID3, pasta inicial, player e "
            "verificador (Ctrl+,)", icon="engrenagem")

        # tabela
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([label for _, label in COLUMNS])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(36)
        self.table.setMinimumSize(0, 0)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Expanding)
        for col, width in enumerate([230, 220, 180, 180, 60, 60, 110, 70, 70]):
            self.table.setColumnWidth(col, width)
        self.table.itemSelectionChanged.connect(self._sync_editor)
        self.table.itemChanged.connect(self._cell_edited)
        self.table.cellDoubleClicked.connect(self._play_row)
        QShortcut(QKeySequence("Ctrl+A"), self.table,
                  activated=self.table.selectAll)
        QShortcut(QKeySequence("F2"), self.table,
                  activated=self.rename_single_file)

        move_box = QVBoxLayout()
        up_btn = self.up_btn = QPushButton("Subir")
        down_btn = self.down_btn = QPushButton("Descer")
        self._register_icon(up_btn, "subir", size=16)
        self._register_icon(down_btn, "descer", size=16)
        up_btn.clicked.connect(lambda: self.move_rows(-1))
        down_btn.clicked.connect(lambda: self.move_rows(1))
        move_box.addWidget(up_btn)
        move_box.addWidget(down_btn)
        move_box.addStretch()
        table_box = QHBoxLayout()
        table_box.setContentsMargins(0, 0, 0, 0)
        table_box.setSpacing(8)
        table_box.addWidget(self.table, 1)
        table_box.addLayout(move_box)
        table_widget = QWidget()
        table_widget.setLayout(table_box)

        # Editor dentro de área de rolagem: sem isso, a altura mínima dele
        # (formulário + letra + capa) passava de 900px e forçava a janela
        # para fora da tela. Rolando, a janela pode encolher à vontade.
        editor_scroll = QScrollArea()
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setWidget(self._build_editor())
        editor_scroll.setMinimumWidth(250)
        editor_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table_widget.setMinimumWidth(220)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(table_widget)
        splitter.addWidget(editor_scroll)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([720, 340])
        splitter.setChildrenCollapsible(False)

        self.progress = QProgressBar()
        self.progress.setVisible(False)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(12, 12, 12, 10)
        layout.setSpacing(10)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.progress)
        self.player_bar = QWidget()  # preenchido em _build_player
        layout.addWidget(self.player_bar)
        self.setCentralWidget(central)
        for button in self.findChildren(QToolButton):
            button.setAutoRaise(True)
        self._update_actions()

    # Dicas de preenchimento exibidas dentro dos campos.
    _FIELD_HINTS = {
        "original_date": "AAAA-MM-DD",
        "bpm": "ex.: 128",
        "isrc": "ex.: BRXXX2600001",
        "musical_key": "ex.: 8A ou Am",
        "language": "ex.: por",
        "replaygain_track_gain": "ex.: -7.50 dB",
        "replaygain_album_gain": "ex.: -8.25 dB",
        "replaygain_track_peak": "ex.: 0.987654",
        "replaygain_album_peak": "ex.: 0.999000",
        "coletanea_codigo": "ex.: [AL26.1] A Forja",
        "coletanea_periodo": "ex.: 2026-T1",
        "oscar_medalhas": "ex.: Melhor Música — Prêmio Legítimo 2026; Top 20",
    }

    def _make_field_edit(self, name: str) -> QLineEdit:
        edit = QLineEdit()
        hint = self._FIELD_HINTS.get(name, "")
        if name in MULTI_FIELDS:
            hint = "Vários: separe com ;"
        edit.setProperty("hint", hint)
        edit.setPlaceholderText(hint)
        edit.editingFinished.connect(
            lambda n=name: self._editor_field_changed(n))
        self.field_edits[name] = edit
        return edit

    def _field_form(self, names) -> QFormLayout:
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        for name in names:
            form.addRow(FIELD_LABELS[name] + ":", self._make_field_edit(name))
        return form

    def _build_editor(self) -> QWidget:
        """Editor em abas: Básico, Avançado e Ano Letivo.

        Básico é o de sempre (mais as estrelas); Avançado traz os campos
        do mapeamento Picard/Rufin; Ano Letivo, os campos customizados
        das coletâneas e do Prêmio Legítimo. A capa fica fora das abas,
        sempre visível.
        """
        box = QGroupBox("Editor de tags")
        layout = QVBoxLayout(box)
        layout.setSpacing(10)
        self.selection_label = QLabel("Nenhuma faixa selecionada")
        self.selection_label.setObjectName("selectionLabel")
        self.selection_label.setWordWrap(True)
        layout.addWidget(self.selection_label)

        self.field_edits: dict[str, QLineEdit] = {}
        self.editor_tabs = QTabWidget()

        # ---- aba Básico
        basic = QWidget()
        basic_layout = QVBoxLayout(basic)
        basic_layout.setSpacing(10)
        basic_names = [n for n in BASIC_FIELDS
                       if n not in ("lyrics", "rating")]
        basic_layout.addLayout(self._build_rating_row())
        basic_layout.addLayout(self._field_form(basic_names))
        basic_layout.addWidget(QLabel("Letra:"))
        self.lyrics_edit = QPlainTextEdit()
        self.lyrics_edit.setMaximumHeight(70)
        self.lyrics_edit.setMinimumHeight(36)
        basic_layout.addWidget(self.lyrics_edit)
        apply_lyrics = QPushButton("Aplicar letra à seleção")
        self._register_icon(apply_lyrics, "confere", size=16)
        apply_lyrics.clicked.connect(self._apply_lyrics)
        basic_layout.addWidget(apply_lyrics)
        basic_layout.addStretch()
        self.editor_tabs.addTab(basic, "Básico")

        # ---- aba Avançado
        advanced = QWidget()
        advanced_layout = QVBoxLayout(advanced)
        advanced_layout.setSpacing(10)
        advanced_names = [n for n in ADVANCED_FIELDS
                          if n != "synced_lyrics"]
        advanced_layout.addLayout(self._field_form(advanced_names))
        advanced_layout.addWidget(QLabel("Letra sincronizada (LRC):"))
        self.synced_lyrics_edit = QPlainTextEdit()
        self.synced_lyrics_edit.setMaximumHeight(70)
        self.synced_lyrics_edit.setMinimumHeight(36)
        self.synced_lyrics_edit.setPlaceholderText(
            "[00:12.50] verso sincronizado")
        advanced_layout.addWidget(self.synced_lyrics_edit)
        apply_synced = QPushButton("Aplicar letra sincronizada à seleção")
        self._register_icon(apply_synced, "confere", size=16)
        apply_synced.clicked.connect(self._apply_synced_lyrics)
        advanced_layout.addWidget(apply_synced)
        advanced_layout.addStretch()
        self.editor_tabs.addTab(advanced, "Avançado")

        # ---- aba Ano Letivo
        project = QWidget()
        project_layout = QVBoxLayout(project)
        project_layout.setSpacing(10)
        hint = QLabel(
            "Estes são campos do Ano Letivo, o projeto pessoal do "
            "criador do SonicTag: coletâneas trimestrais montadas desde "
            "2007 (código AL), com o Prêmio Legítimo de fim de ano para "
            "as músicas 5 estrelas. São opcionais, "
            "ficam gravados dentro do arquivo e não atrapalham nenhum "
            "outro programa. Se você só quer um editor de tags comum, "
            "pode ocultar esta aba em Configurações. A avaliação em "
            "estrelas fica na aba Básico e é lida pelo Rufin.")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        project_layout.addWidget(hint)
        project_layout.addLayout(self._field_form(PROJECT_FIELDS))
        project_layout.addStretch()
        self.editor_tabs.addTab(project, "Ano Letivo")

        layout.addWidget(self.editor_tabs)

        cover_group = QGroupBox("Capa do álbum")
        cover_layout = QVBoxLayout(cover_group)
        self.cover_label = QLabel("Sem capa")
        self.cover_label.setObjectName("coverLabel")
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setMinimumHeight(110)
        self.cover_label.setMinimumWidth(110)
        cover_layout.addWidget(self.cover_label)
        self.cover_info_label = QLabel("")
        self.cover_info_label.setObjectName("coverInfo")
        self.cover_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover_layout.addWidget(self.cover_info_label)
        # Grade 2x2 em vez de 4 botões lado a lado (que exigiam ~410px).
        buttons = QGridLayout()
        for i, (label, slot, icon_name) in enumerate(
                [("Adicionar…", self.cover_add, "mais"),
                 ("Extrair…", self.cover_extract, "exportar"),
                 ("Remover", self.cover_remove, "lixeira"),
                 ("Redimensionar…", self.cover_resize, "expandir")]):
            btn = QPushButton(label)
            self._register_icon(btn, icon_name, size=16)
            btn.clicked.connect(slot)
            buttons.addWidget(btn, i // 2, i % 2)
        cover_layout.addLayout(buttons)
        layout.addWidget(cover_group)
        layout.addStretch()
        return box

    # ------------------------------------------------------------ estrelas
    def _build_rating_row(self) -> QHBoxLayout:
        """Seletor de 0–5 estrelas desenhadas (sem emoji).

        Clicar numa estrela define a avaliação; clicar de novo na mesma
        limpa. Gravada como FMPS_RATING + POPM, igual ao Rufin.
        """
        row = QHBoxLayout()
        row.setSpacing(2)
        row.addWidget(QLabel("Avaliação:"))
        self.star_buttons: list[QToolButton] = []
        self._rating_value = 0
        self._rating_several = False
        for stars in range(1, 6):
            button = QToolButton()
            button.setObjectName("starButton")
            button.setToolTip(f"{stars} estrela(s) — clique de novo para limpar")
            button.setIconSize(QSize(22, 22))
            button.clicked.connect(
                lambda _checked=False, n=stars: self._rating_clicked(n))
            self.star_buttons.append(button)
            row.addWidget(button)
        self.rating_label = QLabel("sem avaliação")
        self.rating_label.setObjectName("hintLabel")
        row.addWidget(self.rating_label)
        row.addStretch()
        self._refresh_star_icons()
        return row

    def _refresh_star_icons(self):
        if not hasattr(self, "star_buttons"):
            return
        for index, button in enumerate(self.star_buttons, 1):
            filled = index <= self._rating_value and not self._rating_several
            palette = dict(self.palette)
            if filled:
                palette["icon"] = palette["icon_accent"]
                icon = make_icon("estrela", palette)
            else:
                palette["icon"] = palette["faint"]
                icon = make_icon("estrela-vazia", palette)
            button.setIcon(icon)
        if self._rating_several:
            self.rating_label.setText("<vários>")
        elif self._rating_value:
            self.rating_label.setText(f"{self._rating_value} de 5")
        else:
            self.rating_label.setText("sem avaliação")

    def _rating_clicked(self, stars: int):
        selected = self.selected_tracks()
        if not selected:
            return
        # Clicar na estrela atual limpa a avaliação.
        new_value = "" if (not self._rating_several
                           and self._rating_value == stars) else str(stars)
        if all(t.tags["rating"] == new_value for t in selected):
            return
        self.push_undo()
        for track in selected:
            track.set_tag("rating", new_value)
        self._refresh_table()

    def _build_player(self):
        """Monta só a barra do player.

        A reprodução roda num PROCESSO EXTERNO isolado (ffplay, mpv ou
        vlc, o que existir na máquina), nunca no QtMultimedia dentro do
        app: no primeiro teste real (20/12/2026, Dell Latitude 5400 com
        Zorin OS) o backend interno travou o computador inteiro e foi
        preciso reiniciar. Com processo separado, se o backend de áudio
        travar, quem trava é só ele — o app mata o processo e continua.
        """
        self.player_bar.setObjectName("playerBar")
        layout = QHBoxLayout(self.player_bar)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(10)
        self.prev_btn = QPushButton()
        self.play_btn = QPushButton()
        self.next_btn = QPushButton()
        self.prev_btn.setToolTip("Faixa anterior")
        self.play_btn.setToolTip("Tocar ou pausar")
        self.next_btn.setToolTip("Próxima faixa")
        self._register_icon(self.prev_btn, "anterior", size=20)
        self._register_icon(self.play_btn, "tocar", on_accent=True, size=22)
        self._register_icon(self.next_btn, "proxima", size=20)
        self.play_btn.setObjectName("playButton")
        self.prev_btn.setObjectName("skipButton")
        self.next_btn.setObjectName("skipButton")
        self.prev_btn.clicked.connect(lambda: self._play_relative(-1))
        self.play_btn.clicked.connect(self._toggle_play)
        self.next_btn.clicked.connect(lambda: self._play_relative(1))
        self.now_playing_label = QLabel("Nada tocando — dê duplo clique numa faixa")
        self.now_playing_label.setObjectName("nowPlaying")
        self.now_playing_label.setMinimumWidth(0)
        self.now_playing_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setMinimumWidth(70)
        self.position_slider.sliderReleased.connect(
            lambda: self._seek(self.position_slider.value()))
        self.time_label = QLabel("0:00 / 0:00")
        self.time_label.setObjectName("timeLabel")
        for widget in (self.prev_btn, self.play_btn, self.next_btn):
            widget.setFixedSize(40, 38)
            layout.addWidget(widget)
        layout.addWidget(self.now_playing_label, 2)
        layout.addWidget(self.position_slider, 3)
        layout.addWidget(self.time_label)
        self._position_timer = QTimer(self)
        self._position_timer.setInterval(500)
        self._position_timer.timeout.connect(self._update_position)

    # Players externos aceitos, em ordem de preferência. Cada um recebe
    # (caminho, segundos_iniciais) e devolve a lista de argumentos.
    _EXTERNAL_PLAYERS = (
        ("ffplay", lambda path, start: [
            "-nodisp", "-autoexit", "-loglevel", "error",
            "-ss", f"{start:.1f}", path]),
        ("mpv", lambda path, start: [
            "--no-video", "--really-quiet", f"--start={start:.1f}", path]),
        ("cvlc", lambda path, start: [
            "--play-and-exit", f"--start-time={start:.1f}", path]),
        ("vlc", lambda path, start: [
            "-I", "dummy", "--play-and-exit",
            f"--start-time={start:.1f}", path]),
    )

    def _find_external_player(self):
        override = os.environ.get("SONICTAG_PLAYER", "").strip()
        if not override and self.app_settings.player != "automatico":
            override = self.app_settings.player
        candidates = self._EXTERNAL_PLAYERS
        if override:
            candidates = tuple(c for c in candidates if c[0] == override) \
                or candidates
        for name, make_args in candidates:
            program = shutil.which(name)
            if program:
                return program, make_args
        return None, None

    def _player_error(self, message: str):
        self._set_play_icon(False)
        self.now_playing_label.setText("Não foi possível tocar")
        self.statusBar().showMessage(message, 15000)

    def _stop_process(self):
        """Mata o processo de reprodução, se houver, sem bloquear a UI."""
        self._proc_generation += 1  # invalida callbacks do processo antigo
        proc, self._proc = self._proc, None
        self._paused = False
        self._position_timer.stop()
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            try:
                proc.kill()  # SIGKILL: funciona mesmo se ele estiver travado
            except Exception:
                pass

    # ------------------------------------------------------------ dados
    def visual_tracks(self) -> list[Track]:
        """Faixas na ordem visual atual da tabela."""
        order = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None:
                order.append(self.tracks[item.data(Qt.ItemDataRole.UserRole)])
        return order

    def selected_tracks(self) -> list[Track]:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        result = []
        for row in rows:
            item = self.table.item(row, 0)
            if item is not None:
                result.append(self.tracks[item.data(Qt.ItemDataRole.UserRole)])
        return result

    def _refresh_table(self, keep_selection=True):
        selected_ids = {id(t) for t in self.selected_tracks()} if keep_selection else set()
        visual = self.visual_tracks() if self.table.rowCount() else list(self.tracks)
        if len(visual) != len(self.tracks):
            visual = list(self.tracks)
        self._loading = True
        sorting = (self.table.isSortingEnabled()
                   and self.table.horizontalHeader().sortIndicatorSection() >= 0)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(visual))
        for row, track in enumerate(visual):
            values = {
                "arquivo": ("● " if track.dirty else "") + track.path.name,
                "duracao": track.duration_str(),
                "formato": track.fmt,
                **{f: track.tags[f] for f in EDITABLE},
            }
            for col, (key, _label) in enumerate(COLUMNS):
                item = QTableWidgetItem(values.get(key, ""))
                if key == "arquivo":
                    item.setData(Qt.ItemDataRole.UserRole, self.tracks.index(track))
                if key not in EDITABLE:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if key in ("year", "track", "duracao", "formato"):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)
            if id(track) in selected_ids:
                self.table.selectRow(row)
        self.table.setSortingEnabled(sorting)
        self._loading = False
        self._update_actions()
        self._sync_editor()

    def _update_actions(self):
        dirty = sum(1 for t in self.tracks if t.dirty)
        self.save_action.setEnabled(dirty > 0)
        self.undo_action.setEnabled(bool(self.undo_stack))
        self.redo_action.setEnabled(bool(self.redo_stack))
        total = len(self.tracks)
        if total:
            self.statusBar().showMessage(
                f"{total} faixa(s) carregada(s)"
                + (f" · {dirty} com alterações não salvas" if dirty else " · tudo salvo"))

    def push_undo(self):
        self.undo_stack.append([t.snapshot() for t in self.tracks])
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self._update_actions()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append([t.snapshot() for t in self.tracks])
        state = self.undo_stack.pop()
        for track, snap in zip(self.tracks, state):
            track.restore(snap)
        self._refresh_table()

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append([t.snapshot() for t in self.tracks])
        state = self.redo_stack.pop()
        for track, snap in zip(self.tracks, state):
            track.restore(snap)
        self._refresh_table()

    # ------------------------------------------------------------ abrir/salvar
    def _initial_folder(self) -> str:
        settings = self.app_settings
        for candidate in (settings.pasta_inicial,
                          settings.ultima_pasta
                          if settings.lembrar_ultima_pasta else ""):
            if candidate and Path(candidate).is_dir():
                return candidate
        return ""

    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Abrir pasta de músicas", self._initial_folder())
        if not folder:
            return
        if any(t.dirty for t in self.tracks):
            answer = QMessageBox.question(
                self, "Alterações não salvas",
                "Há alterações não salvas. Abrir outra pasta e descartá-las?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self.app_settings.lembrar_ultima_pasta:
            self.app_settings.ultima_pasta = folder
            save_settings(self.settings_store, self.app_settings)
        self.statusBar().showMessage(f"Carregando {folder}…")
        self.progress.setVisible(True)
        self._worker = LoadWorker(Path(folder), recursive=True)
        self._worker.progress.connect(
            lambda done, total: (self.progress.setMaximum(total),
                                 self.progress.setValue(done)))
        self._worker.done.connect(self._folder_loaded)
        self._worker.start()

    def _folder_loaded(self, tracks, errors):
        self.progress.setVisible(False)
        self.tracks = tracks
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.table.setRowCount(0)
        self._refresh_table(keep_selection=False)
        if errors:
            QMessageBox.warning(
                self, "Alguns arquivos não abriram",
                "Estes arquivos foram ignorados:\n\n" + "\n".join(errors[:15]))
        if not tracks:
            QMessageBox.information(
                self, "Nenhuma música encontrada",
                "Não achei arquivos de áudio nessa pasta (nem nas subpastas).")

    def save_all(self):
        dirty = [t for t in self.tracks if t.dirty]
        if not dirty:
            return
        errors = []
        for track in dirty:
            try:
                core.save_track(track, self.id3_version)
            except core.SaveError as exc:
                errors.append(str(exc))
        self._refresh_table()
        if errors:
            QMessageBox.warning(self, "Erros ao salvar", "\n\n".join(errors))
        else:
            self.statusBar().showMessage(f"{len(dirty)} arquivo(s) salvo(s).")

    # ------------------------------------------------------------ edição
    def _cell_edited(self, item: QTableWidgetItem):
        if self._loading:
            return
        key = COLUMNS[item.column()][0]
        if key not in EDITABLE:
            return
        row_item = self.table.item(item.row(), 0)
        track = self.tracks[row_item.data(Qt.ItemDataRole.UserRole)]
        if track.tags[key] == item.text():
            return
        self.push_undo()
        track.set_tag(key, item.text())
        self._refresh_table()

    def _sync_editor(self):
        selected = self.selected_tracks()
        if not selected:
            self.selection_label.setText("Nenhuma faixa selecionada")
            for edit in self.field_edits.values():
                edit.setText("")
                edit.setPlaceholderText(edit.property("hint") or "")
            self.lyrics_edit.setPlainText("")
            self.synced_lyrics_edit.setPlainText("")
            self._rating_value = 0
            self._rating_several = False
            self._refresh_star_icons()
            self._show_cover(None)
            return
        self.selection_label.setText(
            f"{len(selected)} faixa(s) selecionada(s)"
            if len(selected) > 1 else selected[0].path.name)
        for name, edit in self.field_edits.items():
            values = {t.tags[name] for t in selected}
            if len(values) == 1:
                edit.setText(values.pop())
                edit.setPlaceholderText(edit.property("hint") or "")
            else:
                edit.setText("")
                edit.setPlaceholderText("<vários>")
        for name, widget in (("lyrics", self.lyrics_edit),
                             ("synced_lyrics", self.synced_lyrics_edit)):
            values = {t.tags[name] for t in selected}
            widget.setPlainText(values.pop() if len(values) == 1 else "")
            widget.setPlaceholderText(
                "" if len(values) <= 1 else "<vários>")
        ratings = {t.tags["rating"] for t in selected}
        self._rating_several = len(ratings) > 1
        self._rating_value = (core._parse_stars(ratings.pop())
                              if len(ratings) == 1 else 0)
        self._refresh_star_icons()
        covers = {t.cover for t in selected}
        self._show_cover(selected[0] if len(covers) == 1 else None,
                         several=len(covers) > 1)

    def _editor_field_changed(self, name: str):
        selected = self.selected_tracks()
        if not selected:
            return
        value = self.field_edits[name].text()
        if all(t.tags[name] == value for t in selected):
            return
        if value == "" and self.field_edits[name].placeholderText() == "<vários>":
            return  # não apagar valores diferentes sem querer
        self.push_undo()
        for track in selected:
            track.set_tag(name, value)
        self._refresh_table()

    def _apply_lyrics(self):
        self._apply_text_field("lyrics", self.lyrics_edit)

    def _apply_synced_lyrics(self):
        self._apply_text_field("synced_lyrics", self.synced_lyrics_edit)

    def _apply_text_field(self, name: str, widget):
        selected = self.selected_tracks()
        if not selected:
            return
        value = widget.toPlainText()
        if all(t.tags[name] == value for t in selected):
            return
        self.push_undo()
        for track in selected:
            track.set_tag(name, value)
        self._refresh_table()

    def move_rows(self, delta: int):
        visual = self.visual_tracks()
        selected = self.selected_tracks()
        if not selected:
            return
        indices = sorted(visual.index(t) for t in selected)
        if delta < 0 and indices[0] == 0:
            return
        if delta > 0 and indices[-1] == len(visual) - 1:
            return
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSortIndicator(
            -1, Qt.SortOrder.AscendingOrder)
        order = list(visual)
        for i in (indices if delta < 0 else reversed(indices)):
            order[i], order[i + delta] = order[i + delta], order[i]
        self.tracks = order
        self.table.setRowCount(0)
        self._refresh_table()
        # mantém a seleção nas faixas movidas
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if self.tracks[item.data(Qt.ItemDataRole.UserRole)] in selected:
                self.table.selectRow(row)

    def auto_number(self):
        selected = self.selected_tracks()
        targets = selected if len(selected) > 1 else self.visual_tracks()
        if not targets:
            return
        self.push_undo()
        for i, track in enumerate(targets, 1):
            track.set_tag("track", str(i))
        self._refresh_table()
        self.statusBar().showMessage(
            f"{len(targets)} faixa(s) numerada(s) de 1 a {len(targets)}. "
            "Clique em Salvar para gravar.")

    def rename_single_file(self):
        selected = self.selected_tracks()
        if len(selected) != 1:
            QMessageBox.information(self, "Renomear arquivo",
                                    "Selecione uma única faixa para renomear (F2).")
            return
        track = selected[0]
        new_name, ok = QInputDialog.getText(
            self, "Renomear arquivo", "Novo nome do arquivo:",
            text=track.path.name)
        if not ok or not new_name.strip() or new_name == track.path.name:
            return
        new_name = core.sanitize_filename(Path(new_name).stem) + track.path.suffix
        target = track.path.parent / new_name
        if target.exists():
            QMessageBox.warning(self, "Já existe",
                                f"Já existe um arquivo chamado {new_name}.")
            return
        try:
            track.path.rename(target)
        except OSError as exc:
            QMessageBox.warning(self, "Erro ao renomear", str(exc))
            return
        track.path = target
        self._refresh_table()

    # ------------------------------------------------------------ capa
    def _show_cover(self, track: Track | None, several: bool = False):
        if several:
            self.cover_label.setText("<capas diferentes>")
            self.cover_label.setPixmap(QPixmap())
            self.cover_info_label.setText("")
            return
        if track is None or not track.cover:
            self.cover_label.setText("Sem capa")
            self.cover_label.setPixmap(QPixmap())
            self.cover_info_label.setText("")
            return
        pixmap = QPixmap()
        pixmap.loadFromData(track.cover)
        self.cover_label.setPixmap(pixmap.scaled(
            180, 180, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))
        self.cover_info_label.setText(core.cover_info(track.cover))

    def cover_add(self):
        selected = self.selected_tracks()
        if not selected:
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, "Escolher imagem da capa", "",
            "Imagens (*.jpg *.jpeg *.png)")
        if not filename:
            return
        data = Path(filename).read_bytes()
        mime = "image/png" if filename.lower().endswith(".png") else "image/jpeg"
        self.push_undo()
        for track in selected:
            track.cover = data
            track.cover_mime = mime
            track.refresh_dirty()
        self._refresh_table()

    def cover_extract(self):
        selected = self.selected_tracks()
        if not selected or not selected[0].cover:
            QMessageBox.information(self, "Extrair capa",
                                    "A faixa selecionada não tem capa.")
            return
        ext = ".png" if selected[0].cover_mime == "image/png" else ".jpg"
        filename, _ = QFileDialog.getSaveFileName(
            self, "Salvar capa como", f"capa{ext}", f"Imagem (*{ext})")
        if filename:
            Path(filename).write_bytes(selected[0].cover)
            self.statusBar().showMessage(f"Capa salva em {filename}")

    def cover_remove(self):
        selected = self.selected_tracks()
        if not selected:
            return
        self.push_undo()
        for track in selected:
            track.cover = None
            track.refresh_dirty()
        self._refresh_table()

    def cover_resize(self):
        selected = [t for t in self.selected_tracks() if t.cover]
        if not selected:
            QMessageBox.information(self, "Redimensionar capa",
                                    "Selecione faixas que tenham capa.")
            return
        size, ok = QInputDialog.getInt(
            self, "Redimensionar capa",
            "Tamanho máximo (largura/altura, em pixels):", 600, 100, 3000)
        if not ok:
            return
        self.push_undo()
        for track in selected:
            try:
                track.cover, track.cover_mime = core.resize_cover(
                    track.cover, size)
            except Exception as exc:
                QMessageBox.warning(self, "Erro na imagem",
                                    f"{track.path.name}: {exc}")
            track.refresh_dirty()
        self._refresh_table()

    # ------------------------------------------------------------ máscaras
    def _targets_or_all(self):
        selected = self.selected_tracks()
        return selected if selected else self.visual_tracks()

    def generate_from_filename(self):
        targets = self._targets_or_all()
        if not targets:
            return
        dialog = MaskDialog(
            self, "Gerar tags a partir do nome do arquivo",
            "%track% - %artist% - %title%",
            "Máscara (ex.: %artist% - %title%). Campos: %title% %artist% "
            "%album% %album_artist% %year% %track% %disc% %genre% %composer%")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        mask = dialog.mask()
        self.push_undo()
        matched = 0
        for track in targets:
            tags = core.tags_from_filename(track.path.name, mask)
            if tags:
                matched += 1
                for name, value in tags.items():
                    track.set_tag(name, value)
        self._refresh_table()
        QMessageBox.information(
            self, "Tags geradas",
            f"{matched} de {len(targets)} arquivo(s) combinaram com a máscara. "
            "Confira e clique em Salvar.")

    def rename_batch(self):
        targets = self._targets_or_all()
        if not targets:
            return
        dialog = MaskDialog(
            self, "Renomear arquivos a partir das tags",
            "%track% - %artist% - %title%",
            "Máscara do novo nome (a extensão é mantida):")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        plan = core.plan_renames(targets, dialog.mask())
        preview = RenamePreviewDialog(self, plan)
        if preview.exec() != QDialog.DialogCode.Accepted:
            return
        done, errors = core.apply_renames(plan)
        self._refresh_table()
        message = f"{done} arquivo(s) renomeado(s)."
        skipped = [p for p in plan if p[2]]
        if skipped:
            message += f"\n{len(skipped)} pulado(s) por colisão ou nome igual."
        if errors:
            message += "\nErros:\n" + "\n".join(errors)
        QMessageBox.information(self, "Renomeação concluída", message)

    # ------------------------------------------------------------ utilitários
    def apply_case(self, mode: str):
        targets = self._targets_or_all()
        if not targets:
            return
        self.push_undo()
        for track in targets:
            for name in ("title", "artist", "album", "album_artist",
                         "genre", "composer"):
                track.set_tag(name, core.transform_case(track.tags[name], mode))
        self._refresh_table()

    def find_replace(self):
        targets = self._targets_or_all()
        if not targets:
            return
        dialog = FindReplaceDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        find, replace_text, fields = dialog.values()
        if not find:
            return
        self.push_undo()
        changed = 0
        for track in targets:
            for name in fields:
                if find in track.tags[name]:
                    track.set_tag(name, track.tags[name].replace(find, replace_text))
                    changed += 1
        self._refresh_table()
        self.statusBar().showMessage(f"{changed} campo(s) alterado(s).")

    def fix_mojibake_all(self):
        targets = self._targets_or_all()
        if not targets:
            return
        self.push_undo()
        changed = 0
        for track in targets:
            for name in FIELDS:
                fixed = core.fix_mojibake(track.tags[name])
                if fixed != track.tags[name]:
                    track.set_tag(name, fixed)
                    changed += 1
        self._refresh_table()
        QMessageBox.information(
            self, "Acentos corrigidos",
            f"{changed} campo(s) corrigido(s)." if changed
            else "Nenhum texto com acento quebrado foi encontrado.")

    # ------------------------------------------------------------ MusicBrainz
    def musicbrainz_search(self):
        selected = self.selected_tracks()
        if not selected:
            QMessageBox.information(
                self, "MusicBrainz",
                "Selecione as faixas (de um mesmo álbum) para buscar.")
            return
        first = selected[0]
        dialog = MusicBrainzDialog(
            self, first.tags["artist"], first.tags["title"],
            first.tags["album"], prefer_release=len(selected) > 1)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        result = dialog.chosen()
        if not result:
            return
        cover = None
        if dialog.want_cover() and result.get("release_id"):
            try:
                cover = core.fetch_cover_art(result["release_id"])
            except Exception:
                cover = None
        self.push_undo()
        for track in selected:
            for name in ("artist", "album", "year"):
                if result.get(name):
                    track.set_tag(name, result[name])
            if result.get("release_id"):
                track.set_tag("mb_release_id", result["release_id"])
            if cover:
                track.cover, track.cover_mime = cover
                track.refresh_dirty()
        if len(selected) == 1:
            if result.get("title"):
                selected[0].set_tag("title", result["title"])
            if result.get("track"):
                selected[0].set_tag("track", result["track"])
            if result.get("recording_id"):
                selected[0].set_tag("mb_recording_id",
                                    result["recording_id"])
        elif result.get("tracks"):
            # Álbum inteiro: casa cada faixa selecionada com a lista do
            # MusicBrainz pelo número já presente na tag; sem número,
            # segue a ordem da seleção.
            by_number = {t["number"]: t for t in result["tracks"]}
            ordered = result["tracks"]
            for index, track in enumerate(selected):
                match = by_number.get(track.tags["track"].strip())
                if match is None and index < len(ordered):
                    match = ordered[index]
                if match:
                    if match.get("title"):
                        track.set_tag("title", match["title"])
                    if match.get("number"):
                        track.set_tag("track", match["number"])
        self._refresh_table()
        self.statusBar().showMessage(
            "Tags do MusicBrainz aplicadas à seleção. Confira e salve.")

    # ------------------------------------------------------------ exportar
    def export(self, kind: str):
        tracks = self.visual_tracks()
        if not tracks:
            return
        if kind == "m3u8":
            filename, _ = QFileDialog.getSaveFileName(
                self, "Exportar playlist", "playlist.m3u8", "Playlist (*.m3u8)")
            if filename:
                core.export_m3u8(tracks, Path(filename))
        else:
            filename, _ = QFileDialog.getSaveFileName(
                self, "Exportar CSV", "musicas.csv", "CSV (*.csv)")
            if filename:
                core.export_csv(tracks, Path(filename))
        if filename:
            self.statusBar().showMessage(f"Exportado para {filename}")

    # ------------------------------------------------------------ player
    def _play_row(self, row: int, _col: int):
        item = self.table.item(row, 0)
        if item is None:
            return
        track = self.tracks[item.data(Qt.ItemDataRole.UserRole)]
        self._play_track(track)

    def _play_track(self, track: Track, start_ms: int = 0):
        """Toca a faixa num processo externo isolado, sem bloquear a UI.

        Se o backend de áudio travar, trava só o processo filho: o app
        continua respondendo e o próximo play (ou fechar o app) mata o
        processo. Erros viram aviso amigável em pt-BR.
        """
        if not track.path.exists():
            self._player_error(
                f"O arquivo não foi encontrado: {track.path.name}. "
                "Ele pode ter sido movido ou renomeado fora do app.")
            return
        program, make_args = self._find_external_player()
        if program is None:
            self._player_error(
                "Nenhum tocador externo encontrado (ffplay, mpv ou vlc). "
                "Instale um deles para ouvir as faixas — no Zorin/Ubuntu: "
                "sudo apt install ffmpeg — e tente de novo. "
                "Editar tags funciona sem isso.")
            return
        self._stop_process()
        self.current_playing = track
        self._duration_ms = int(track.duration * 1000)
        self._play_offset_ms = start_ms
        self._proc_stderr = ""
        generation = self._proc_generation
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(
            lambda: self._collect_proc_output(proc, generation))
        proc.finished.connect(
            lambda code, status: self._on_proc_finished(
                generation, code, status))
        proc.errorOccurred.connect(
            lambda error: self._on_proc_error(generation, error))
        self._proc = proc
        try:
            proc.start(program, make_args(str(track.path), start_ms / 1000))
        except Exception as exc:
            self._proc = None
            self._player_error(
                f"Não consegui iniciar o tocador ({exc}). "
                "O restante do app continua funcionando.")
            return
        self._play_started_at = time.monotonic()
        self._paused = False
        self._set_play_icon(True)
        self.position_slider.setMaximum(max(self._duration_ms, 0))
        self.position_slider.setValue(start_ms)
        self._position_timer.start()
        title = track.tags["title"] or track.path.stem
        artist = track.tags["artist"]
        self.now_playing_label.setText(
            f"{artist} — {title}" if artist else title)

    def _collect_proc_output(self, proc, generation):
        if generation != self._proc_generation:
            return
        try:
            data = bytes(proc.readAllStandardOutput()).decode(
                "utf-8", "replace")
        except Exception:
            return
        self._proc_stderr = (self._proc_stderr + data)[-2000:]

    def _on_proc_error(self, generation, _error):
        if generation != self._proc_generation:
            return
        self._stop_process()
        self._player_error(
            "O tocador externo falhou ao iniciar. Confira se o ffplay "
            "(pacote ffmpeg), mpv ou vlc está instalado — veja o README.")

    def _on_proc_finished(self, generation, _code, _status):
        if generation != self._proc_generation:
            return  # processo antigo, substituído de propósito
        elapsed_ms = self._current_position_ms()
        stderr = self._proc_stderr.lower()
        self._proc = None
        self._position_timer.stop()
        self._set_play_icon(False)
        failed = any(marker in stderr for marker in (
            "invalid data", "failed to open", "error", "no such"))
        too_short = (self._duration_ms > 3000
                     and elapsed_ms < self._duration_ms - 2500)
        if failed or too_short:
            self._player_error(
                "Não consegui tocar esta faixa: arquivo danificado, "
                "formato não reconhecido ou problema no áudio do "
                "sistema. Se acontecer com todas, veja a solução de "
                "problemas no README.")
            return
        # Terminou normalmente: avança para a próxima, se houver.
        visual = self.visual_tracks()
        if self.current_playing in visual:
            index = visual.index(self.current_playing)
            if index + 1 < len(visual):
                self._play_track(visual[index + 1])
                return
        self.current_playing = None
        self.now_playing_label.setText(
            "Nada tocando — dê duplo clique numa faixa")
        self.position_slider.setValue(0)
        self.time_label.setText("0:00 / 0:00")

    def _current_position_ms(self) -> int:
        if self._paused or self._proc is None:
            return self._play_offset_ms
        return self._play_offset_ms + int(
            (time.monotonic() - self._play_started_at) * 1000)

    def _update_position(self):
        position = self._current_position_ms()
        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(
                min(position, max(self._duration_ms, position)))
        fmt = lambda ms: f"{ms // 60000}:{(ms // 1000) % 60:02d}"
        self.time_label.setText(
            f"{fmt(position)} / {fmt(self._duration_ms)}")

    def _seek(self, pos_ms: int):
        if self.current_playing is not None and self._proc is not None:
            self._play_track(self.current_playing, start_ms=max(pos_ms, 0))

    def _toggle_play(self):
        if self._proc is None:
            visual = self.visual_tracks()
            if self.current_playing is not None:
                self._play_track(self.current_playing)
            elif visual:
                self._play_track(visual[0])
            return
        pid = int(self._proc.processId())
        try:
            if self._paused:
                os.kill(pid, signal.SIGCONT)
                self._play_started_at = time.monotonic()
                self._paused = False
                self._set_play_icon(True)
            else:
                self._play_offset_ms = self._current_position_ms()
                os.kill(pid, signal.SIGSTOP)
                self._paused = True
                self._set_play_icon(False)
        except (ProcessLookupError, PermissionError, OSError):
            self._stop_process()
            self._player_error("O tocador externo parou de responder.")

    def _play_relative(self, delta: int):
        visual = self.visual_tracks()
        if not visual:
            return
        if self.current_playing in visual:
            index = visual.index(self.current_playing) + delta
            index = max(0, min(index, len(visual) - 1))
        else:
            index = 0
        self._play_track(visual[index])

    # ------------------------------------------------------------ configurações
    def _sync_id3_actions(self):
        for index, act in enumerate(getattr(self, "id3_actions", [])):
            act.blockSignals(True)
            act.setChecked((index == 1) == (self.id3_version == 4))
            act.blockSignals(False)

    def _id3_version_changed(self, index: int):
        self.id3_version = 4 if index == 1 else 3
        self.app_settings.id3_versao = self.id3_version
        save_settings(self.settings_store, self.app_settings)
        self._sync_id3_actions()

    def open_settings(self):
        dialog = SettingsDialog(self, self.app_settings)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.app_settings = dialog.values()
        save_settings(self.settings_store, self.app_settings)
        # Aplica de verdade, na hora:
        self.apply_theme(self.app_settings.tema, save=False)
        self.id3_version = self.app_settings.id3_versao
        self._sync_id3_actions()
        self._apply_project_tab_visibility()
        self.statusBar().showMessage("Configurações salvas e aplicadas.")

    def _apply_project_tab_visibility(self):
        """Mostra/oculta a aba Ano Letivo conforme as Configurações."""
        show = self.app_settings.mostrar_aba_projeto
        for index in range(self.editor_tabs.count()):
            if self.editor_tabs.tabText(index) == "Ano Letivo":
                self.editor_tabs.setTabVisible(index, show)
                if not show and self.editor_tabs.currentIndex() == index:
                    self.editor_tabs.setCurrentIndex(0)
                break

    # ------------------------------------------------------------ verificador
    def verify_quality(self):
        targets = self.selected_tracks() or self.visual_tracks()
        if not targets:
            QMessageBox.information(
                self, "Verificar qualidade",
                "Abra uma pasta de músicas primeiro. Depois selecione as "
                "faixas que quer conferir (sem seleção, confiro todas).")
            return
        options = quality.QualityOptions.from_settings(self.app_settings)
        self.quality_action.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setMaximum(len(targets))
        self.progress.setValue(0)
        self.statusBar().showMessage(
            f"Verificando a qualidade de {len(targets)} faixa(s)…")
        self._quality_worker = QualityWorker(targets, options)
        self._quality_worker.progress.connect(
            lambda done, _total: self.progress.setValue(done))
        self._quality_worker.done.connect(self._quality_done)
        self._quality_worker.start()

    def _quality_done(self, reports):
        self.progress.setVisible(False)
        self.quality_action.setEnabled(True)
        counts = {v: sum(1 for r in reports if r.verdict == v)
                  for v in ("aprovado", "suspeito", "reprovado")}
        self.statusBar().showMessage(
            f"Verificação pronta: {counts['aprovado']} aprovada(s), "
            f"{counts['suspeito']} suspeita(s), "
            f"{counts['reprovado']} reprovada(s).")
        QualityReportDialog(self, reports).exec()

    # ------------------------------------------------------------ fechar
    def closeEvent(self, event):
        dirty = sum(1 for t in self.tracks if t.dirty)
        if dirty:
            answer = QMessageBox.question(
                self, "Alterações não salvas",
                f"Há {dirty} arquivo(s) com alterações não salvas.\n"
                "Salvar antes de fechar?",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.StandardButton.Save:
                self.save_all()
                if any(t.dirty for t in self.tracks):
                    event.ignore()
                    return
        self._stop_process()
        if not self.isMaximized() and not self.isFullScreen():
            settings = QSettings("SonicTag", "SonicTag Studio")
            settings.setValue("janela/largura", self.width())
            settings.setValue("janela/altura", self.height())
            settings.setValue("janela/x", self.x())
            settings.setValue("janela/y", self.y())
        event.accept()


class QualityWorker(QThread):
    """Análise de qualidade fora da thread da interface: decodificar e
    analisar espectro leva ~0,5 s por faixa e não pode travar a tela."""
    progress = pyqtSignal(int, int)
    done = pyqtSignal(list)

    def __init__(self, tracks, options):
        super().__init__()
        self.tracks = list(tracks)
        self.options = options

    def run(self):
        by_path = {str(t.path): t for t in self.tracks}
        reports = quality.analyze_many(
            [t.path for t in self.tracks], self.options,
            tracks_by_path=by_path,
            progress=lambda done, total: self.progress.emit(done, total))
        self.done.emit(reports)


_VERDICT_STYLE = {
    "aprovado": ("APROVADO", "#2e7d32", "#e8f5e9"),
    "suspeito": ("SUSPEITO", "#b26a00", "#fff3e0"),
    "reprovado": ("REPROVADO", "#b71c1c", "#ffebee"),
}


def fit_dialog_to_screen(dialog, parent, width, height):
    """Tamanho do diálogo limitado à área útil da tela (sem barra de
    tarefas), centrado no pai. Correção de 26/12/2026: Configurações
    abria maior que a área útil e cortava conteúdo/botões."""
    screen = None
    if parent is not None:
        handle = parent.windowHandle()
        if handle is not None:
            screen = handle.screen()
    if screen is None:
        screen = QApplication.primaryScreen()
    if screen is None:
        dialog.resize(width, height)
        return
    geo = screen.availableGeometry()
    width = max(360, min(width, int(geo.width() * 0.94)))
    height = max(320, min(height, int(geo.height() * 0.94)))
    dialog.resize(width, height)
    if parent is not None and parent.isVisible():
        center = parent.frameGeometry().center()
        x = center.x() - width // 2
        y = center.y() - height // 2
    else:
        x = geo.x() + (geo.width() - width) // 2
        y = geo.y() + (geo.height() - height) // 2
    x = max(geo.x(), min(x, geo.x() + geo.width() - width))
    y = max(geo.y(), min(y, geo.y() + geo.height() - height))
    dialog.move(x, y)


class QualityReportDialog(QDialog):
    """Relatório do verificador: selo colorido por faixa e detalhes."""

    def __init__(self, parent, reports):
        super().__init__(parent)
        self.setWindowTitle("Verificação de qualidade — testador de mídia")
        self.setMinimumSize(560, 380)
        fit_dialog_to_screen(self, parent, 980, 560)
        self.reports = reports
        layout = QVBoxLayout(self)
        counts = {v: sum(1 for r in reports if r.verdict == v)
                  for v in ("aprovado", "suspeito", "reprovado")}
        intro = QLabel(
            f"{len(reports)} faixa(s): {counts['aprovado']} aprovada(s), "
            f"{counts['suspeito']} suspeita(s), "
            f"{counts['reprovado']} reprovada(s). "
            "Clique numa linha para ver os detalhes. O selo é uma "
            "estimativa pela assinatura do áudio — quem decide é você.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.table = QTableWidget(len(reports), 7)
        self.table.setHorizontalHeaderLabels(
            ["Arquivo", "Selo", "Formato", "Bitrate", "Corte",
             "Origem provável", "Observação"])
        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        for row, report in enumerate(reports):
            label, fg, bg = _VERDICT_STYLE[report.verdict]
            cells = [
                report.path.name, label, report.fmt or "?",
                f"{report.bitrate_kbps} kbps" if report.bitrate_kbps else "—",
                (f"~{report.cutoff_hz / 1000:.1f} kHz"
                 if report.cutoff_hz else "—"),
                report.estimated_origin or "—", report.summary,
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 1:
                    item.setBackground(QColor(bg))
                    item.setForeground(QColor(fg))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)
        for col, width in enumerate([172, 108, 80, 88, 94, 168, 220]):
            self.table.setColumnWidth(col, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._show_detail)
        layout.addWidget(self.table, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(150)
        layout.addWidget(self.detail)
        buttons = QHBoxLayout()
        copy_btn = QPushButton("Copiar relatório")
        palette = getattr(parent, "palette", THEMES["escuro"])
        copy_btn.setIcon(make_icon("etiqueta", palette))
        copy_btn.setIconSize(QSize(16, 16))
        copy_btn.clicked.connect(self._copy_report)
        buttons.addWidget(copy_btn)
        buttons.addStretch()
        close_btn = QPushButton("Fechar")
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)
        if reports:
            self.table.selectRow(0)

    def _show_detail(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.reports):
            self.detail.setPlainText(self.reports[row].detail_text())

    def _copy_report(self):
        text = "\n\n".join(r.detail_text() for r in self.reports)
        QApplication.clipboard().setText(text)


class SettingsDialog(QDialog):
    """Configurações do app: tema, ID3, pasta, player, verificador, sobre."""

    def __init__(self, parent, settings: AppSettings):
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.setMinimumSize(420, 400)
        fit_dialog_to_screen(self, parent, 580, 680)
        self._settings = AppSettings.from_dict(settings.to_dict())
        palette = getattr(parent, "palette", THEMES["escuro"])
        outer = QVBoxLayout(self)
        # Conteúdo rolável + botões fixos embaixo: em tela pequena ou
        # com fonte maior, nada fica cortado e Salvar/Cancelar estão
        # sempre visíveis (correção de 26/12/2026).
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        self.scroll_area = scroll

        def shrink_combo(combo):
            # Combo não pode impor a largura do item mais longo à
            # janela (era o que estourava os 560px).
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.
                AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(16)
            return combo

        geral = QGroupBox("Geral")
        form = QFormLayout(geral)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.theme_combo = shrink_combo(QComboBox())
        self.theme_combo.addItems(["Automático (sistema)", "Claro", "Escuro"])
        for index, icon_name in enumerate(("automatico", "sol", "lua")):
            self.theme_combo.setItemIcon(index, make_icon(icon_name, palette))
        self.theme_combo.setCurrentIndex(
            ("automatico", "claro", "escuro").index(self._settings.tema))
        form.addRow("Tema:", self.theme_combo)
        self.id3_combo = shrink_combo(QComboBox())
        self.id3_combo.addItems(
            ["v2.3 (compatível com aparelhos antigos)",
             "v2.4 (valores múltiplos, igual ao Rufin)"])
        self.id3_combo.setCurrentIndex(
            1 if self._settings.id3_versao == 4 else 0)
        form.addRow("Versão ID3 ao salvar MP3:", self.id3_combo)
        self.player_combo = shrink_combo(QComboBox())
        self.player_combo.addItems(
            ["Automático (ffplay, mpv ou VLC)", "ffplay", "mpv", "VLC"])
        self.player_combo.setCurrentIndex(
            ("automatico", "ffplay", "mpv", "vlc").index(
                self._settings.player))
        form.addRow("Player externo:", self.player_combo)
        self.language_combo = shrink_combo(QComboBox())
        self.language_combo.addItems(["Português (Brasil)"])
        self.language_combo.setEnabled(False)
        self.language_combo.setToolTip(
            "Por enquanto o SonicTag fala só português.")
        form.addRow("Idioma:", self.language_combo)
        self.project_check = QCheckBox("Mostrar a aba Ano Letivo")
        self.project_check.setChecked(self._settings.mostrar_aba_projeto)
        self.project_check.setToolTip(
            "Campos do Ano Letivo, projeto pessoal do criador do "
            "SonicTag, opcionais "
            "e gravados no arquivo. Desligue se só quer um editor de "
            "tags comum — nada é apagado dos arquivos.")
        form.addRow("", self.project_check)
        project_hint = QLabel(
            "Coletâneas e Prêmio Legítimo: campos do projeto pessoal "
            "do criador, opcionais e gravados no arquivo.")
        project_hint.setWordWrap(True)
        project_hint.setObjectName("hintLabel")
        form.addRow("", project_hint)
        layout.addWidget(geral)

        pastas = QGroupBox("Pastas")
        pastas_layout = QVBoxLayout(pastas)
        row = QHBoxLayout()
        self.folder_edit = QLineEdit(self._settings.pasta_inicial)
        self.folder_edit.setPlaceholderText(
            "Pasta inicial ao abrir (vazio = última usada)")
        browse = QPushButton("Escolher…")
        browse.setIcon(make_icon("pasta", palette))
        browse.setIconSize(QSize(16, 16))
        browse.clicked.connect(self._browse_folder)
        row.addWidget(self.folder_edit, 1)
        row.addWidget(browse)
        pastas_layout.addLayout(row)
        self.remember_check = QCheckBox(
            "Lembrar a última pasta aberta")
        self.remember_check.setChecked(self._settings.lembrar_ultima_pasta)
        pastas_layout.addWidget(self.remember_check)
        layout.addWidget(pastas)

        verificador = QGroupBox("Verificador de qualidade")
        vform = QFormLayout(verificador)
        vform.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.rigor_combo = shrink_combo(QComboBox())
        self.rigor_combo.addItems(
            ["Rigoroso (só origem completa passa)",
             "Equilibrado (recomendado)",
             "Tolerante (só reprova o escancarado)"])
        self.rigor_combo.setCurrentIndex(
            ("rigoroso", "equilibrado", "tolerante").index(
                self._settings.verificador_rigor))
        vform.addRow("Rigor:", self.rigor_combo)
        self.silence_spin = QDoubleSpinBox()
        self.silence_spin.setRange(0.5, 30.0)
        self.silence_spin.setSingleStep(0.5)
        self.silence_spin.setSuffix(" s")
        self.silence_spin.setValue(self._settings.verificador_silencio_max_s)
        vform.addRow("Silêncio nas pontas acima de:", self.silence_spin)
        self.cover_spin = QSpinBox()
        self.cover_spin.setRange(0, 3000)
        self.cover_spin.setSingleStep(50)
        self.cover_spin.setSuffix(" px")
        self.cover_spin.setValue(self._settings.verificador_capa_min_px)
        vform.addRow("Capa menor que (0 = não conferir):", self.cover_spin)
        layout.addWidget(verificador)

        from . import __version__
        sobre = QGroupBox("Sobre")
        sobre_layout = QVBoxLayout(sobre)
        sobre_label = QLabel(
            f"SonicTag Studio {__version__} — editor de tags de música "
            "para Linux, inspirado no TagScanner.")
        sobre_label.setWordWrap(True)
        sobre_layout.addWidget(sobre_label)
        link = QLabel(
            '<a href="https://github.com/colomboer30/sonictag-studio">'
            "github.com/colomboer30/sonictag-studio</a>")
        link.setOpenExternalLinks(True)
        sobre_layout.addWidget(link)
        layout.addWidget(sobre)
        layout.addStretch()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        buttons.button(
            QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.buttons = buttons
        outer.addWidget(buttons)

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Pasta inicial", self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    def values(self) -> AppSettings:
        settings = self._settings
        settings.tema = ("automatico", "claro", "escuro")[
            self.theme_combo.currentIndex()]
        settings.id3_versao = 4 if self.id3_combo.currentIndex() == 1 else 3
        settings.player = ("automatico", "ffplay", "mpv", "vlc")[
            self.player_combo.currentIndex()]
        settings.mostrar_aba_projeto = self.project_check.isChecked()
        settings.pasta_inicial = self.folder_edit.text().strip()
        settings.lembrar_ultima_pasta = self.remember_check.isChecked()
        settings.verificador_rigor = (
            "rigoroso", "equilibrado", "tolerante")[
                self.rigor_combo.currentIndex()]
        settings.verificador_silencio_max_s = self.silence_spin.value()
        settings.verificador_capa_min_px = self.cover_spin.value()
        return settings.normalized()


class MaskDialog(QDialog):
    PRESETS = [
        "%track% - %artist% - %title%",
        "%artist% - %title%",
        "%track%. %title%",
        "%artist% - %album% - %track% - %title%",
        "%title%",
    ]

    def __init__(self, parent, title, default, hint):
        super().__init__(parent)
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(hint))
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.addItems(self.PRESETS)
        self.combo.setCurrentText(default)
        layout.addWidget(self.combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def mask(self) -> str:
        return self.combo.currentText().strip()


class RenamePreviewDialog(QDialog):
    def __init__(self, parent, plan):
        super().__init__(parent)
        self.setWindowTitle("Prévia da renomeação")
        self.resize(760, 420)
        layout = QVBoxLayout(self)
        ok_count = sum(1 for _t, _n, problem in plan if not problem)
        layout.addWidget(QLabel(
            f"{ok_count} arquivo(s) serão renomeados. "
            "Os marcados com problema serão pulados."))
        table = QTableWidget(len(plan), 3)
        table.setHorizontalHeaderLabels(["Nome atual", "Novo nome", "Situação"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for row, (track, new_name, problem) in enumerate(plan):
            table.setItem(row, 0, QTableWidgetItem(track.path.name))
            table.setItem(row, 1, QTableWidgetItem(new_name))
            table.setItem(row, 2, QTableWidgetItem(problem or "ok"))
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(0, 280)
        table.setColumnWidth(1, 280)
        layout.addWidget(table)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Renomear")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class FindReplaceDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Localizar e substituir")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.find_edit = QLineEdit()
        self.replace_edit = QLineEdit()
        form.addRow("Localizar:", self.find_edit)
        form.addRow("Substituir por:", self.replace_edit)
        layout.addLayout(form)
        layout.addWidget(QLabel("Aplicar nos campos:"))
        self.checks = {}
        for name in ("title", "artist", "album", "album_artist",
                     "genre", "composer", "comment"):
            check = QCheckBox(FIELD_LABELS[name])
            check.setChecked(name in ("title", "artist", "album"))
            self.checks[name] = check
            layout.addWidget(check)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        fields = [name for name, check in self.checks.items() if check.isChecked()]
        return self.find_edit.text(), self.replace_edit.text(), fields


class MusicBrainzDialog(QDialog):
    def __init__(self, parent, artist, title, album, prefer_release=False):
        super().__init__(parent)
        self.setWindowTitle("Buscar no MusicBrainz")
        self.resize(720, 460)
        self.results = []
        self._worker = None
        self.prefer_release = prefer_release
        layout = QVBoxLayout(self)
        hint = QLabel(
            "Você pode corrigir os termos abaixo antes de buscar. "
            + ("Como várias faixas estão selecionadas, a busca prioriza "
               "o álbum inteiro." if prefer_release else
               "A busca tenta do mais exato ao mais relaxado."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form = QFormLayout()
        self.artist_edit = QLineEdit(artist)
        self.title_edit = QLineEdit(title)
        self.album_edit = QLineEdit(album)
        form.addRow("Artista:", self.artist_edit)
        form.addRow("Título:", self.title_edit)
        form.addRow("Álbum:", self.album_edit)
        layout.addLayout(form)
        self.search_btn = QPushButton("Buscar")
        palette = getattr(parent, "palette", THEMES["escuro"])
        self.search_btn.setIcon(make_icon("globo", palette))
        self.search_btn.setIconSize(QSize(18, 18))
        self.search_btn.clicked.connect(self._search)
        layout.addWidget(self.search_btn)
        self.status = QLabel("Confira o resultado antes de aplicar.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Título", "Artista", "Álbum", "Ano", "Faixa"])
        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.cover_check = QCheckBox(
            "Baixar também a capa (Cover Art Archive)")
        self.cover_check.setChecked(True)
        layout.addWidget(self.cover_check)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Aplicar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _search(self):
        self.search_btn.setEnabled(False)
        self.status.setText("Buscando… (se a busca exata não achar, "
                            "tento versões mais relaxadas)")
        self._worker = SearchWorker(self.artist_edit.text().strip(),
                                    self.title_edit.text().strip(),
                                    self.album_edit.text().strip(),
                                    prefer_release=self.prefer_release)
        self._worker.done.connect(self._results)
        self._worker.start()

    def _results(self, results, error):
        self.search_btn.setEnabled(True)
        self.results = results
        self.table.setRowCount(0)
        if error:
            self.status.setText(error)
            return
        if not results:
            self.status.setText(
                "Nenhuma informação encontrada no MusicBrainz. Isso é "
                "comum em lançamentos recentes: o álbum pode ainda não "
                "estar cadastrado lá. Confira a grafia do artista e do "
                "álbum nos campos acima, tente apagar o título e buscar "
                "só por artista + álbum, ou busque só pelo artista.")
            return
        self.status.setText(f"{len(results)} resultado(s). Selecione um:")
        self.table.setRowCount(len(results))
        for row, result in enumerate(results):
            if result.get("kind") == "release":
                count = result.get("track_count") or len(
                    result.get("tracks") or [])
                cells = ["(álbum inteiro)", result.get("artist", ""),
                         result.get("album", ""), result.get("year", ""),
                         f"{count} faixas" if count else ""]
            else:
                cells = [result.get(key, "") for key in
                         ("title", "artist", "album", "year", "track")]
            for col, text in enumerate(cells):
                self.table.setItem(row, col, QTableWidgetItem(text))
        self.table.selectRow(0)

    def chosen(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.results):
            return self.results[row]
        return None

    def want_cover(self) -> bool:
        return self.cover_check.isChecked()


def main(argv=None):
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("SonicTag Studio")
    # O tema (claro/escuro/automático) é aplicado pela janela principal,
    # que também redesenha os ícones nas cores dele.
    for icone in (Path(__file__).resolve().parent.parent / "sonictag.svg",
                  Path("/usr/share/icons/hicolor/scalable/apps/"
                       "sonictag-studio.svg")):
        if icone.exists():
            app.setWindowIcon(QIcon(str(icone)))
            break
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
