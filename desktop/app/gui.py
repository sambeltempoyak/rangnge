"""Rangnge main window - an Obsidian-style workspace for transcribing recordings.

Rangnge is Laboya (West Sumba) for "to hear" (Kamus Budaya Hodana, 2025, p. 120)."""
from __future__ import annotations

import json
import sys
import time
import traceback
from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (QDir, QEvent, QObject, QRectF, QSettings, QSortFilterProxyModel, Qt, QThread,
                            QTimer, QUrl, Signal, Slot)
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter,
                           QPainterPath, QPen, QPixmap, QSyntaxHighlighter, QTextCharFormat,
                           QTextCursor, QTextFormat)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QFileDialog, QFileSystemModel, QFormLayout,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSlider, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTextEdit, QToolButton,
                               QTreeView, QVBoxLayout, QWidget)

from core import (APP_NAME, APP_VERSION, AUDIO_EXTS, CPU_REPOS, DEVICE_CHOICES, LANG_CHOICES,
                  MODEL_CHOICES, MODEL_FILES, SPEAKER_COLOURS, SR, Cancelled, ModelDownloadError, Project,
                  Transcriber, Vault, apply_glossary, apply_glossary_line, app_data_dir, build_markdown,
                  checkpoint_file, decode, fmt_ts, has_transcript, line_prefix_end,
                  line_speaker, list_audio, migrate_old_models, models_dir, now_iso, parse_ts, read_json,
                  rename_speakers, set_line_speaker, sidecar_path, threads_for, transcript_path,
                  valid_model_dir, write_in_place, write_json, write_safe, TS_RE, SPEAKER_RE, _vocab_prompt)
import cloud
import transcript
from exports import docx
from speakers import (STRONG, SpeakerFinder, VoiceLibrary, label_lines, relabel_markdown, suggest,
                      voices_summary)
from monitor import SystemMonitor
from player import AudioEngine

# ------------------------------------------------------------------ themes (Sokola palette)
# Sokola green #465A0C, logo black #342C2A, star orange #DB8806, sun #DFB044, off-white #E8E5D4,
# stem green #B3D56E, batik green #475B28, batik brown #785E44. Gradients, never flat; no red.
LIGHT = {
    "bg": "#F5F3EA", "side": "#ECE9DB", "card": "#FCFBF6", "top": "#2F3D08", "top2": "#465A0C",
    "top_text": "#F5F3EA", "top_border": "rgba(245,243,234,0.28)", "text": "#342C2A", "muted": "#6E6455",
    "faint": "#9A9080", "accent": "#465A0C", "accent2": "#6B8A1E", "accent_hover": "#56701A",
    "on_accent": "#FCFBF6", "border": "#D3CDB8", "select": "#DCE6C0", "hover": "#E4E0CD",
    "line": "#F4E7C2", "ts": "#465A0C", "chip_bg": "#E9DFC4", "chip_fg": "#342C2A", "input": "#FCFBF6",
    "dot": "#465A0C", "dot_empty": "#B9B19A", "chart1": "#465A0C", "chart2": "#B9B19A", "grid": "#E4E0CD",
    "star": "#DB8806", "panel": "rgba(252,251,246,0.72)",
}
DARK = {
    "bg": "#1F1B19", "side": "#26211F", "card": "#2B2523", "top": "#171412", "top2": "#2F3D08",
    "top_text": "#E8E5D4", "top_border": "rgba(232,229,212,0.22)", "text": "#EDE9DC", "muted": "#B5AC9A",
    "faint": "#857B6C", "accent": "#5C7414", "accent2": "#8DAF3C", "accent_hover": "#6E8A1C",
    "on_accent": "#F6F4EF", "border": "#463C36", "select": "#3D4A1A", "hover": "#332C29",
    "line": "#3E3424", "ts": "#B3D56E", "chip_bg": "#3D4A1A", "chip_fg": "#EDE9DC", "input": "#241F1D",
    "dot": "#B3D56E", "dot_empty": "#5E554C", "chart1": "#B3D56E", "chart2": "#6E6455", "grid": "#332C29",
    "star": "#E89D32", "panel": "rgba(43,37,35,0.78)",
}
T = dict(LIGHT)


def qss() -> str:
    return f"""
* {{ font-family: "Nunito Sans", "Segoe UI", sans-serif; font-size: 10pt; color: {T['text']}; }}
QMainWindow, QWidget#center, QStackedWidget, QDialog, QMessageBox {{ background: {T['bg']}; }}
QWidget#sidebar, QWidget#rightbar, QWidget#tabpage, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {T['side']}; }}
QWidget#topbar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T['top']}, stop:0.7 {T['top2']}, stop:1 {T['accent2']}); }}
QWidget#banner {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T['line']}, stop:1 {T['panel']}); border: 1px solid {T['border']}; border-radius: 10px; }}
QWidget#enginebar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T['panel']}, stop:1 {T['side']}); border-bottom: 1px solid {T['border']}; }}
QWidget#topbar QPushButton:checked {{ background: rgba(245,243,234,0.22); border-color: rgba(245,243,234,0.6); font-weight: 700; }}
QTreeWidget::item {{ padding: 5px 2px; }}
QWidget#card {{ background: {T['panel']}; border: 1px solid {T['border']}; border-radius: 12px; }}
QWidget#topbar QLabel {{ color: {T['top_text']}; }}
QLabel#vaultName {{ color: {T['top_text']}; font-size: 11pt; font-weight: 600; }}
QLabel#docTitle {{ font-size: 16pt; font-weight: 600; }}
QLabel#hint, QLabel#muted {{ color: {T['muted']}; }}
QLabel#section {{ font-weight: 600; }}
QLabel#welcomeTitle {{ font-family: "Averia Libre", Georgia, serif; font-size: 30pt; font-weight: 700; color: {T['ts']}; }}
QLabel#docTitle {{ font-family: "Averia Libre", Georgia, serif; }}
QPushButton {{ background: {T['input']}; border: 1px solid {T['border']}; border-radius: 9px; padding: 5px 12px; }}
QPushButton:hover {{ background: {T['select']}; }}
QPushButton:disabled {{ color: {T['border']}; border-color: {T['side']}; }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T['accent']}, stop:1 {T['accent2']}); color: {T['on_accent']}; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: {T['accent_hover']}; }}
QPushButton#star {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #DB8806, stop:1 #DFB044); color: #342C2A; border: none; font-weight: 600; }}
QPushButton#primary:disabled {{ background: {T['border']}; color: {T['side']}; }}
QWidget#topbar QPushButton {{ background: transparent; color: {T['top_text']}; border: 1px solid {T['top_border']}; }}
QWidget#topbar QPushButton:hover {{ background: rgba(245,243,234,0.14); }}
QWidget#topbar QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #DB8806, stop:1 #DFB044); color: #342C2A; border: none; }}
QWidget#topbar QPushButton#primary:hover {{ background: #DFB044; }}
QWidget#topbar QPushButton:disabled {{ color: #7d8486; border-color: {T['top_border']}; }}
QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px 8px; font-size: 11pt; }}
QToolButton:hover {{ background: {T['select']}; }}
QTreeView {{ background: {T['side']}; border: none; padding: 4px; outline: 0; }}
QTreeView::item {{ padding: 4px 2px; border-radius: 4px; }}
QTreeView::item:hover {{ background: {T['hover']}; }}
QTreeView::item:selected {{ background: {T['select']}; color: {T['text']}; }}
QLineEdit, QComboBox {{ background: {T['input']}; border: 1px solid {T['border']}; border-radius: 6px; padding: 4px 8px; }}
QComboBox QAbstractItemView {{ background: {T['input']}; selection-background-color: {T['select']}; selection-color: {T['text']}; }}
QPlainTextEdit#editor {{ background: {T['bg']}; border: none; font-size: 11.5pt;
    selection-background-color: {T['select']}; selection-color: {T['text']}; padding: 8px 28px; }}
QPlainTextEdit, QTextEdit {{ background: {T['input']}; border: 1px solid {T['border']}; border-radius: 6px; }}
QPushButton#paneltab {{ background: transparent; border: none; border-radius: 6px; padding: 5px 4px; color: {T['muted']}; font-size: 9pt; }}
QPushButton#paneltab:hover {{ background: {T['hover']}; }}
QPushButton#paneltab:checked {{ background: {T['bg']}; color: {T['text']}; font-weight: 600; }}
QTabWidget::pane {{ border: none; background: {T['side']}; }}
QTabBar::tab {{ background: transparent; padding: 6px 7px; border: none; color: {T['muted']}; font-size: 9pt; }}
QTabBar::tab:selected {{ color: {T['text']}; border-bottom: 2px solid {T['ts']}; font-weight: 600; }}
QTableWidget {{ background: {T['input']}; border: 1px solid {T['border']}; border-radius: 6px; gridline-color: {T['side']}; }}
QTableWidget::item:selected {{ background: {T['select']}; color: {T['text']}; }}
QListWidget {{ background: {T['input']}; border: 1px solid {T['border']}; border-radius: 6px; outline: 0; }}
QListWidget::item {{ padding: 3px 2px; }}
QListWidget::item:selected {{ background: {T['select']}; color: {T['text']}; }}
QListWidget::indicator {{ width: 14px; height: 14px; border: 1px solid {T['border']}; border-radius: 3px; background: {T['input']}; }}
QListWidget::indicator:checked {{ background: {T['ts']}; border-color: {T['ts']}; }}
QPushButton#hintuse {{ background: transparent; border: none; color: {T['muted']}; font-size: 9pt; text-align: left; padding: 2px 4px; }}
QPushButton#hintuse:hover {{ background: {T['select']}; color: {T['text']}; }}
QHeaderView::section {{ background: {T['side']}; border: none; padding: 4px; font-weight: 600; }}
QWidget#playerbar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T['panel']}, stop:1 {T['side']}); border: 1px solid {T['border']}; border-radius: 12px; }}
QSlider::groove:horizontal {{ height: 4px; background: {T['border']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {T['ts']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 12px; margin: -5px 0; border-radius: 6px; background: {T['ts']}; }}
QProgressBar {{ background: {T['side']}; border: none; border-radius: 4px; height: 8px; }}
QProgressBar::chunk {{ background: {T['ts']}; border-radius: 4px; }}
QStatusBar {{ background: {T['side']}; }}
QStatusBar QLabel {{ color: {T['text']}; }}
QSplitter::handle {{ background: {T['side']}; }}
QMenu {{ background: {T['input']}; border: 1px solid {T['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {T['select']}; }}
QMenu::item:disabled {{ color: {T['faint']}; }}
QMenu::separator {{ height: 1px; background: {T['side']}; margin: 4px 6px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {T['border']}; border-radius: 3px; background: {T['input']}; }}
QCheckBox::indicator:checked {{ background: {T['ts']}; border-color: {T['ts']}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {T['border']}; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
"""


def resource(name: str) -> str:
    base = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)
    return str(Path(base) / "assets" / name)


def tech_log(text: str):
    """Technical details go to a log file instead of cluttering the Activity panel."""
    try:
        with open(app_data_dir() / "rangnge.log", "a", encoding="utf-8") as fh:
            fh.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S}\n{text.rstrip()}\n")
    except Exception:
        pass


def dot_icon(filled: bool) -> QIcon:
    pm = QPixmap(16, 16)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if filled:
        p.setBrush(QColor(T["dot"]))
        p.setPen(Qt.NoPen)
    else:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(T["dot_empty"]), 1.6))
    p.drawEllipse(4, 4, 8, 8)
    p.end()
    return QIcon(pm)


def label(text, name="hint", wrap=True):
    lab = QLabel(text, objectName=name)
    lab.setWordWrap(wrap)
    return lab


# ======================================================================== file tree
class AudioFsModel(QFileSystemModel):
    def __init__(self):
        super().__init__()
        self.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot)
        pats = []
        for e in AUDIO_EXTS:
            pats += ["*" + e, "*" + e.upper()]
        self.setNameFilters(pats)
        self.setNameFilterDisables(False)
        self.refresh_icons()

    def refresh_icons(self):
        self.done_icon = dot_icon(True)
        self.todo_icon = dot_icon(False)

    def data(self, index, role=Qt.DisplayRole):
        if index.column() == 0 and role in (Qt.DecorationRole, Qt.ToolTipRole):
            fi = self.fileInfo(index)
            if fi.isFile():
                done = has_transcript(Path(fi.filePath()))
                if role == Qt.DecorationRole:
                    return self.done_icon if done else self.todo_icon
                return f"{fi.fileName()}\n{'Transcribed' if done else 'Not transcribed yet'}"
        return super().data(index, role)


class TreeFilter(QSortFilterProxyModel):
    """Hides .rangnge and other dot-folders; filters file names by search text."""

    def __init__(self):
        super().__init__()
        self.text = ""

    def set_text(self, t: str):
        self.text = t.lower().strip()
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        m = self.sourceModel()
        idx = m.index(row, 0, parent)
        name = m.fileName(idx)
        if name.startswith("."):
            return False
        if self.text and not m.isDir(idx):
            return self.text in name.lower()
        return True


# ======================================================================== editor
class TranscriptHighlighter(QSyntaxHighlighter):
    """Dims the front matter, colours timestamps, shows speakers as coloured chips (like Obsidian)
    and gives doubtful lines (Whisper was unsure) a soft star-orange wave underline."""

    def __init__(self, doc):
        super().__init__(doc)
        self.colour_fn = lambda name: T["chip_bg"]
        self.doubt: set[int] = set()        # start seconds of lines worth a second listen
        self.show_doubt = True

    def highlightBlock(self, text):
        prev = self.previousBlockState()
        n = self.currentBlock().blockNumber()
        if (n == 0 and text.strip() == "---") or prev == 1:
            f = QTextCharFormat()
            f.setForeground(QColor(T["faint"]))
            f.setFontPointSize(9)
            self.setFormat(0, len(text), f)
            self.setCurrentBlockState(0 if (n > 0 and text.strip() == "---") else 1)
            return
        self.setCurrentBlockState(0)
        if text.startswith("#"):
            f = QTextCharFormat()
            f.setFontPointSize(15)
            f.setFontWeight(QFont.DemiBold)
            f.setFontFamilies(["Averia Libre", "Georgia"])
            self.setFormat(0, len(text), f)
            return
        m = TS_RE.match(text)
        if m:
            f = QTextCharFormat()
            f.setForeground(QColor(T["ts"]))
            f.setFontWeight(QFont.DemiBold)
            self.setFormat(0, m.end(), f)
            body_start = m.end()
            sm = SPEAKER_RE.match(text, m.end())
            if sm:
                body_start = sm.end()
                col = QColor(self.colour_fn(sm.group(1)))
                bg = QColor(col)
                bg.setAlpha(150 if self.parent_dark() else 70)
                hide = QTextCharFormat()
                hide.setForeground(QColor(0, 0, 0, 0))
                hide.setFontPointSize(1)
                c = QTextCharFormat()
                c.setBackground(bg)
                c.setForeground(QColor(T["chip_fg"]))
                c.setFontWeight(QFont.DemiBold)
                self.setFormat(sm.start(), sm.end() - sm.start(), c)
                self.setFormat(sm.start(), 2, hide)                      # leading **
                star = text.find(":**", sm.start())
                if star >= 0:
                    self.setFormat(star + 1, 2, hide)                     # trailing **
            ts = parse_ts(text)
            if self.show_doubt and ts is not None and int(ts) in self.doubt and body_start < len(text):
                d = QTextCharFormat()
                d.setUnderlineStyle(QTextCharFormat.WaveUnderline)
                d.setUnderlineColor(QColor(T["star"]))
                d.setToolTip("Whisper was unsure here: worth a second listen")
                self.setFormat(body_start, len(text) - body_start, d)

    @staticmethod
    def parent_dark():
        return T.get("bg") == DARK["bg"]


class TranscriptEditor(QPlainTextEdit):
    seekRequested = Signal(float)
    addCorrection = Signal(str)
    addVocab = Signal(str)
    newSpeaker = Signal()
    hearAgain = Signal()
    copyQuote = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("editor")
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self._marks: list[tuple[float, int]] = []
        self.hl = TranscriptHighlighter(self.document())
        self.speakers_fn = lambda: []
        self.now_fn = lambda: None          # current playback time, if this file is playing
        self.textChanged.connect(self._reindex)

    # -- index of timestamps -------------------------------------------
    def _reindex(self):
        marks = []
        b = self.document().firstBlock()
        while b.isValid():
            t = parse_ts(b.text())
            if t is not None:
                marks.append((t, b.blockNumber()))
            b = b.next()
        self._marks = marks

    def highlight_time(self, sec: float | None, follow: bool):
        sels = []
        if sec is not None:
            block_no = None
            for t, n in self._marks:
                if t <= sec + 0.25:
                    block_no = n
                else:
                    break
            if block_no is not None:
                block = self.document().findBlockByNumber(block_no)
                sel = QTextEdit.ExtraSelection()
                sel.format.setBackground(QColor(T["line"]))
                sel.format.setProperty(QTextFormat.FullWidthSelection, True)
                cur = QTextCursor(block)
                sel.cursor = cur
                sels.append(sel)
                if follow and not self.hasFocus():
                    self.setTextCursor(cur)
                    self.centerCursor()
        self.setExtraSelections(sels)

    def _next_ts(self, block):
        b = block.next()
        while b.isValid():
            t = parse_ts(b.text())
            if t is not None:
                return t
            b = b.next()
        return None

    def _prev_ts(self, block):
        b = block
        while b.isValid():
            t = parse_ts(b.text())
            if t is not None:
                return t
            b = b.previous()
        return 0.0

    def selected_span(self) -> tuple[float, float | None] | None:
        """From the first selected line to the start of the line after the last one."""
        cur, doc = self.textCursor(), self.document()
        first, last = doc.findBlock(cur.selectionStart()), doc.findBlock(cur.selectionEnd())
        while first.isValid() and parse_ts(first.text()) is None and first != doc.firstBlock():
            first = first.previous()
        a, b = parse_ts(first.text()), self._next_ts(last)
        while b is not None and a is not None and b <= a:        # several lines in one second
            last = last.next()
            b = self._next_ts(last)
        return (a, b) if a is not None else None

    def next_doubt(self) -> float | None:
        """Move to the next line the machine was unsure about (round again at the end)."""
        marks = [(t, n) for t, n in self._marks if int(t) in self.hl.doubt]
        if not marks:
            return None
        here = self.textCursor().blockNumber()
        t, n = next((m for m in marks if m[1] > here), marks[0])
        self.setTextCursor(QTextCursor(self.document().findBlockByNumber(n)))
        self.centerCursor()
        return t

    def word_for_action(self) -> str:
        cur = self.textCursor()
        if cur.hasSelection():
            return cur.selectedText().replace(" ", " ").strip()
        text = cur.block().text()
        if cur.positionInBlock() < line_prefix_end(text):
            return ""
        c = QTextCursor(cur)
        c.select(QTextCursor.WordUnderCursor)
        return c.selectedText().strip(" .,;:!?\"'()[]*")

    # -- editing actions ------------------------------------------------
    def split_here(self):
        if self.isReadOnly():
            return
        cur = self.textCursor()
        block = cur.block()
        text = block.text()
        t = parse_ts(text)
        if t is None:
            cur.insertText("\n")
            return
        start = line_prefix_end(text)
        col = max(cur.positionInBlock(), start)
        left, right = text[:col].rstrip(), text[col:].strip()
        if not right:
            self.add_line_below()
            return
        nxt = self._next_ts(block)
        body = max(1, len(text) - start)
        end_t = nxt if (nxt is not None and nxt > t) else t + max(2.0, body / 14)
        now = self.now_fn()
        if now is not None and t <= now <= end_t:
            new_t = now
        else:
            new_t = t + (col - start) / body * (end_t - t)
        c = QTextCursor(block)
        c.beginEditBlock()
        c.movePosition(QTextCursor.StartOfBlock)
        c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        c.insertText(f"{left}\n[{fmt_ts(new_t)}] {right}")
        c.endEditBlock()
        nb = block.next()
        c = QTextCursor(nb)
        c.setPosition(nb.position() + line_prefix_end(nb.text()))
        self.setTextCursor(c)

    def add_line_below(self):
        if self.isReadOnly():
            return
        block = self.textCursor().block()
        t = self._prev_ts(block)
        now = self.now_fn()
        new_t = now if (now is not None and now >= t) else t
        c = QTextCursor(block)
        c.movePosition(QTextCursor.EndOfBlock)
        c.insertText(f"\n[{fmt_ts(new_t)}] ")
        self.setTextCursor(c)

    def assign_speaker(self, name: str | None):
        if self.isReadOnly():
            return
        cur = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cur.selectionStart())
        last = doc.findBlock(cur.selectionEnd())
        keep = cur.position() - cur.block().position()
        keep_block = cur.block().blockNumber()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        b = first
        while b.isValid():
            text = b.text()
            if parse_ts(text) is not None:
                new = set_line_speaker(text, name)
                if new != text:
                    edit.setPosition(b.position())
                    edit.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                    edit.insertText(new)
            if b == last:
                break
            b = b.next()
        edit.endEditBlock()
        kb = doc.findBlockByNumber(keep_block)
        c = QTextCursor(kb)
        c.setPosition(kb.position() + min(max(keep, line_prefix_end(kb.text())), len(kb.text())))
        self.setTextCursor(c)

    # -- mouse / keys ---------------------------------------------------
    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        if e.modifiers() & Qt.ControlModifier and e.button() == Qt.LeftButton:
            t = parse_ts(self.cursorForPosition(e.position().toPoint()).block().text())
            if t is not None:
                self.seekRequested.emit(t)

    def keyPressEvent(self, e):
        k, mods = e.key(), e.modifiers()
        if k in (Qt.Key_Return, Qt.Key_Enter) and mods & Qt.ControlModifier:
            self.add_line_below() if mods & Qt.ShiftModifier else self.split_here()
            return
        if k == Qt.Key_G and mods == Qt.ControlModifier:
            w = self.word_for_action()
            if w:
                self.addCorrection.emit(w)
            return
        super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        if not self.textCursor().hasSelection():
            self.setTextCursor(self.cursorForPosition(e.pos()))
        cur = self.textCursor()
        line = cur.block().text()
        t = parse_ts(line)
        word = self.word_for_action()
        short = (word[:26] + "…") if len(word) > 26 else word
        ro = self.isReadOnly()
        menu = QMenu(self)
        if t is not None:
            menu.addAction(f"▶   Play from {fmt_ts(t)}", lambda: self.seekRequested.emit(t))
            sp = menu.addMenu("●   Speaker")
            sp.setEnabled(not ro)
            names = self.speakers_fn()
            for i, name in enumerate(names):
                a = sp.addAction(name + (f"\tAlt+{i + 1}" if i < 9 else ""))
                a.triggered.connect(lambda _=False, n=name: self.assign_speaker(n))
            if names:
                sp.addSeparator()
            sp.addAction("New speaker…", self.newSpeaker.emit)
            rm = sp.addAction("Remove speaker\tAlt+0", lambda: self.assign_speaker(None))
            rm.setEnabled(line_speaker(line) is not None)
            a = menu.addAction("✂   Split line here\tCtrl+Enter", self.split_here)
            a.setEnabled(not ro)
            a = menu.addAction("↵   New line below for another voice\tCtrl+Shift+Enter", self.add_line_below)
            a.setEnabled(not ro)
            menu.addSeparator()
        if t is not None:
            a = menu.addAction("↻   Hear these lines again…" if cur.hasSelection() else "↻   Hear this line again…", self.hearAgain.emit)
            a.setEnabled(not ro)
            a = menu.addAction("❝   Copy as a quote", self.copyQuote.emit)
            menu.addSeparator()
        a = menu.addAction(f"✎   Always correct “{short}”…\tCtrl+G" if word
                           else "✎   Always correct… (click on a word)")
        a.setEnabled(bool(word))
        a.triggered.connect(lambda: self.addCorrection.emit(word))
        a = menu.addAction(f"＋  Add “{short}” to vocabulary" if word else "＋  Add to vocabulary")
        a.setEnabled(bool(word))
        a.triggered.connect(lambda: self.addVocab.emit(word))
        menu.addSeparator()
        std = self.createStandardContextMenu()
        for a in std.actions():
            menu.addAction(a)
        menu.exec(e.globalPos())
        std.deleteLater()


class CorrectionDialog(QDialog):
    def __init__(self, parent, heard: str):
        super().__init__(parent)
        self.setWindowTitle("Teach a correction")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.addWidget(label("Every new transcript in this folder will be corrected automatically."))
        form = QFormLayout()
        self.heard = QLineEdit(heard)
        self.correct = QLineEdit(heard)
        form.addRow("Heard as:", self.heard)
        form.addRow("Correct to:", self.correct)
        v.addLayout(form)
        self.now = QCheckBox("Also fix it everywhere in this transcript now")
        self.now.setChecked(True)
        v.addWidget(self.now)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.correct.setFocus()
        self.correct.selectAll()


class VoicesDialog(QDialog):
    """Name the voices found in one recording. Suggestions come from the voice library, if on."""

    def __init__(self, parent, voices: dict, names: list[str], library_on: bool, play):
        super().__init__(parent)
        self.setWindowTitle("Who is speaking?")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.addWidget(label("Listen to each voice, then choose who it is. A voice stays anonymous until you name it: "
                          "use a real name only if the person agreed, or type a code such as P01."))
        from PySide6.QtWidgets import QGridLayout
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.rows = {}
        for r, (lab_, info) in enumerate(voices.items()):
            secs = info.get("seconds", 0)
            grid.addWidget(QLabel(f"<b>{lab_}</b><br><span style='color:{T['muted']}'>speaks "
                                  f"{fmt_ts(secs)[3:]}</span>"), 2 * r, 0)
            b = QToolButton(text="▶ listen")
            smp = info.get("sample") or [0, 0]
            b.clicked.connect(lambda _=False, t=smp[0]: play(t))
            grid.addWidget(b, 2 * r, 1)
            cb = QComboBox()
            cb.setEditable(True)
            cb.setMinimumWidth(210)
            cb.addItem("— not sure yet —", "")
            for n in names:
                cb.addItem(n, n)
            sug = info.get("suggestion")
            cur = info.get("confirmed") or ""
            hint = ""
            if sug and not cur:                 # a suggestion is only a suggestion: nothing is chosen for you
                hint = (f"sounds like {sug[0]} ({sug[1] * 100:.0f}%)" if sug[2] == "strong"
                        else f"might be {sug[0]} ({sug[1] * 100:.0f}%)")
            if cur:
                i = cb.findData(cur)
                if i < 0:
                    cb.addItem(cur, cur)
                    i = cb.count() - 1
                cb.setCurrentIndex(i)
            grid.addWidget(cb, 2 * r, 2)
            rem = QCheckBox("remember voice")
            rem.setEnabled(library_on and bool(info.get("print")))
            rem.setChecked(library_on and bool(info.get("print")))
            rem.setToolTip("Adds this voiceprint to the folder's voice library" if library_on else
                           "Turn on the voice library in the Speakers tab first")
            grid.addWidget(rem, 2 * r, 3)
            if hint:
                h = QPushButton(f"{hint} · use this name", objectName="hintuse")
                h.setAutoDefault(False)
                h.clicked.connect(lambda _=False, c=cb, n=sug[0]: c.setEditText(n))
                grid.addWidget(h, 2 * r + 1, 2, 1, 2)
            self.rows[lab_] = (cb, rem)
        v.addLayout(grid)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def result_map(self) -> dict[str, tuple[str, bool]]:
        out = {}
        for lab_, (cb, rem) in self.rows.items():
            name = transcript.clean_name(cb.currentText())
            if name and name != "— not sure yet —":
                out[lab_] = (name, rem.isChecked())
        return out


class FindBox(QDialog):
    """Find and replace in what people said: never in timestamps, names of speakers or the front matter."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.ed = win, win.editor
        self.setWindowTitle("Find and replace")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        f = QFormLayout()
        self.find, self.rep = QLineEdit(), QLineEdit()
        f.addRow("Find:", self.find)
        f.addRow("Replace with:", self.rep)
        v.addLayout(f)
        row = QHBoxLayout()
        self.word, self.case = QCheckBox("Whole words"), QCheckBox("Same capitals")
        self.word.setChecked(True)
        self.info = label("", "muted", wrap=False)
        for w in (self.word, self.case):
            row.addWidget(w)
            w.toggled.connect(self.count)
        row.addStretch(1)
        row.addWidget(self.info)
        v.addLayout(row)
        self.find.textChanged.connect(self.count)
        row = QHBoxLayout()
        for text, fn in (("Next", self.next), ("Replace", self.replace), ("Replace all", self.replace_all)):
            b = QPushButton(text, objectName="primary" if text == "Next" else "")
            b.setDefault(text == "Next")
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)

    def pattern(self):
        return transcript.finder(self.find.text(), self.word.isChecked(), self.case.isChecked()) if self.find.text() else None

    def hits(self):
        """(position in the document, length) of every match."""
        pat, out, b, front = self.pattern(), [], self.ed.document().firstBlock(), False
        while pat and b.isValid():
            text = b.text()
            if b.blockNumber() == 0 and text.strip() == "---":
                front = True
            elif front:
                front = text.strip() != "---"
            elif not text.startswith("# "):
                out += [(b.position() + m.start(), m.end() - m.start()) for m in pat.finditer(text, line_prefix_end(text)) if m.end() > m.start()]
            b = b.next()
        return out

    def count(self, *_):
        self.info.setText(f"{len(self.hits())} found" if self.find.text() else "")

    def next(self):
        hits, cur = self.hits(), self.ed.textCursor()
        if hits:
            self.select(next((h for h in hits if h[0] >= cur.selectionEnd()), hits[0]))

    def select(self, hit):
        c = self.ed.textCursor()
        c.setPosition(hit[0])
        c.setPosition(hit[0] + hit[1], QTextCursor.KeepAnchor)
        self.ed.setTextCursor(c)
        self.ed.centerCursor()

    def _new(self, old):
        from core import _keep_case
        return self.rep.text() if self.case.isChecked() else _keep_case(old, self.rep.text())

    def replace(self):
        c = self.ed.textCursor()
        if not self.ed.isReadOnly() and (c.selectionStart(), c.selectionEnd() - c.selectionStart()) in self.hits():
            c.insertText(self._new(c.selectedText()))
        self.next()
        self.count()

    def replace_all(self):
        hits = self.hits()
        if self.ed.isReadOnly() or not hits:
            return
        c = QTextCursor(self.ed.document())
        c.beginEditBlock()                          # one Ctrl+Z puts everything back
        for at, n in reversed(hits):
            c.setPosition(at)
            c.setPosition(at + n, QTextCursor.KeepAnchor)
            c.insertText(self._new(c.selectedText()))
        c.endEditBlock()
        self.info.setText(f"{len(hits)} replaced")


class AnonymousDialog(QDialog):
    """A copy without names: codes for people, and a last look at words that could still give someone away."""

    def __init__(self, win, doc, profiles, stem):
        super().__init__(win)
        self.win, self.doc, self.profiles, self.stem = win, doc, profiles, stem
        self.setWindowTitle("Anonymous copy")
        self.resize(660, 600)
        v = QVBoxLayout(self)
        v.addWidget(label("Speakers and people in your list are already replaced by codes. Below are other words that look like "
                          "names: tick the ones that should disappear too. Read the text once more yourself before you share it."))
        self.words = QListWidget()
        self.words.setMaximumHeight(150)
        for c in transcript.anonymous(doc, profiles).check:
            self.add(c["word"], f"   ({c['n']}×)")
        self.words.itemChanged.connect(self.draw)
        v.addWidget(self.words)
        row = QHBoxLayout()
        self.more = QLineEdit(placeholderText="Another word to hide")
        self.more.returnPressed.connect(self.hide_word)
        b = QPushButton("Hide")
        b.setAutoDefault(False)
        b.clicked.connect(self.hide_word)
        row.addWidget(self.more, 1)
        row.addWidget(b)
        v.addLayout(row)
        self.view = QPlainTextEdit(readOnly=True)
        v.addWidget(self.view, 1)
        self.key = QCheckBox("Also save the key (which code is whom). Keep it apart from the text.")
        v.addWidget(self.key)
        row = QHBoxLayout()
        row.addStretch(1)
        for text, ext in (("Cancel", None), ("Save as .txt", "txt"), ("Save as Word", "docx")):
            b = QPushButton(text, objectName="primary" if ext == "docx" else "")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, e=ext: self.save(e) if e else self.reject())
            row.addWidget(b)
        v.addLayout(row)
        self.draw()

    def add(self, word, note="", on=False):
        it = QListWidgetItem(word + note)
        it.setData(Qt.UserRole, word)
        it.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.words.addItem(it)

    def hide_word(self):
        if self.more.text().strip():
            self.add(self.more.text().strip(), on=True)
            self.more.clear()
            self.draw()

    def draw(self, *_):
        hide = [it.data(Qt.UserRole) for it in map(self.words.item, range(self.words.count())) if it.checkState() == Qt.Checked]
        self.out = transcript.anonymous(self.doc, self.profiles, hide)
        self.view.setPlainText(self.out.text)

    def save(self, ext):
        o, stem = self.out, transcript.safe_stem(self.stem, self.out.codes)
        data = docx(o.title if o.title and stem == self.stem else "Anonymous transcript", o.paras) if ext == "docx" else o.text.encode("utf-8")
        f = self.win.save_export(stem + " (anonymous)", ext, data)
        if f and self.key.isChecked():
            self.win.save_export(stem + " (key)", "csv", ("\ufeff" + o.key).encode("utf-8"))
        if f:
            self.accept()


# ======================================================================== charts
class PanelTabs(QWidget):
    """Tabs as a 3-per-row button grid, so six panels fit a narrow side bar."""

    def __init__(self, per_row=3):
        super().__init__()
        from PySide6.QtWidgets import QButtonGroup, QGridLayout
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.grid = QGridLayout()
        self.grid.setSpacing(4)
        v.addLayout(self.grid)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.group.idClicked.connect(self.setCurrentIndex)
        self.per_row = per_row

    def addTab(self, widget, title):
        i = self.stack.addWidget(widget)
        b = QPushButton(title, objectName="paneltab")
        b.setCheckable(True)
        self.group.addButton(b, i)
        self.grid.addWidget(b, i // self.per_row, i % self.per_row)
        if i == 0:
            b.setChecked(True)
        return i

    def setCurrentIndex(self, i):
        self.stack.setCurrentIndex(i)
        self.group.button(i).setChecked(True)


class SparkChart(QWidget):
    def __init__(self, title: str):
        super().__init__()
        self.title = title
        self.a = deque(maxlen=90)       # this app
        self.b = deque(maxlen=90)       # whole computer
        self.text = "—"
        self.setMinimumHeight(92)

    def push(self, app_v, all_v, text):
        self.a.append(app_v)
        self.b.append(all_v)
        self.text = text
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T["bg"]))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(T["muted"]))
        f = p.font()
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.drawText(r.adjusted(10, 6, -10, 0), Qt.AlignLeft | Qt.AlignTop, self.title)
        p.setPen(QColor(T["text"]))
        f.setBold(True)
        p.setFont(f)
        p.drawText(r.adjusted(10, 6, -10, 0), Qt.AlignRight | Qt.AlignTop, self.text)
        plot = r.adjusted(10, 26, -10, -8)
        p.setPen(QPen(QColor(T["grid"]), 1, Qt.DashLine))
        p.drawLine(plot.left(), plot.center().y(), plot.right(), plot.center().y())

        def path(vals, close):
            pts = list(vals)
            if len(pts) < 2:
                return None
            step = plot.width() / (self.a.maxlen - 1)
            x0 = plot.right() - step * (len(pts) - 1)
            pp = QPainterPath()
            for i, v in enumerate(pts):
                x = x0 + i * step
                y = plot.bottom() - plot.height() * max(0, min(100, v or 0)) / 100
                pp.moveTo(x, y) if i == 0 else pp.lineTo(x, y)
            if close:
                pp.lineTo(plot.right(), plot.bottom())
                pp.lineTo(x0, plot.bottom())
                pp.closeSubpath()
            return pp

        pb = path(self.b, False)
        if pb:
            p.setPen(QPen(QColor(T["chart2"]), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawPath(pb)
        pa = path(self.a, True)
        if pa:
            fill = QColor(T["chart1"])
            fill.setAlpha(60)
            p.setPen(QPen(QColor(T["chart1"]), 1.8))
            p.setBrush(fill)
            p.drawPath(pa)
        p.end()


# ======================================================================== worker
class Trouble(Exception):
    """Something the person should hear about, in plain words. `kind` says what."""

    def __init__(self, kind, text):
        super().__init__(text)
        self.kind = kind


class Worker(QObject):
    progress = Signal(str, float, str, float)   # audio path, fraction (-1 busy), latest line, audio secs
    done = Signal(str, str, int, int)           # audio, transcript, corrections applied, voices to confirm
    failed = Signal(str, str)                   # audio, message ("cancelled" if cancelled)
    log = Signal(str)
    passage = Signal(str, dict)                 # audio, {"span": (a, b), "segments": […]}

    def __init__(self):
        super().__init__()
        self.cancel = False
        self.engine = Transcriber(self.log.emit)
        self.finder = SpeakerFinder(self.log.emit)

    @Slot(str, dict)
    def job(self, audio: str, opts: dict):
        self.cancel = False
        path = Path(audio)

        def progress(f, line, secs):
            self.progress.emit(audio, f, line, secs)

        try:
            project = Project(Path(opts["vault"]))
            vocab = list(dict.fromkeys(project.load_vocab() + project.load_speakers()))
            self.progress.emit(audio, -1, "", 0)
            try:
                samples = decode(path)
            except MemoryError:
                raise
            except Exception as e:
                tech_log(traceback.format_exc())
                raise Trouble("unreadable", f"The sound in {path.name} could not be read. The file may be damaged or incomplete.") from e
            if opts.get("span"):
                return self._passage(audio, samples, opts, vocab, progress)
            ck = checkpoint_file(path, opts)
            resume = (read_json(ck, {}) or {}).get("segments", [])
            prev = ((read_json(sidecar_path(path), {}) or {}).get("result")) or {}
            relabel = bool(opts.get("relabel_only")) and has_transcript(path)
            if relabel:
                segs, meta = prev.get("segments") or [], dict(prev.get("meta") or {"duration": len(samples) / SR})
                self.log.emit(f"Keeping the words of {path.name}; finding the speakers again.")
            elif opts.get("engine") == "openai":
                segs, meta = cloud.openai_transcribe(
                    samples, cloud.get_key("openai"), opts["language"], _vocab_prompt(opts["language"], [v for v in project.load_vocab() if v not in project.load_speakers()]),   # people's names stay here
                    progress, lambda: self.cancel, self.log.emit)
            else:
                segs, meta = self.engine.run(
                    samples, opts["model"], opts["device"], opts["language"], vocab,
                    on_progress=progress, is_cancelled=lambda: self.cancel,
                    model_dir=opts.get("model_dir", ""), cpu_percent=opts.get("cpu_percent", 80),
                    resume=resume, on_checkpoint=lambda done: write_safe(ck, json.dumps({"audio": str(path), "segments": done}, ensure_ascii=False)))
            if not segs and not relabel:
                raise Trouble("silent", f"No speech was heard in {path.name}.")

            # -- who is speaking -------------------------------------------------
            turns, voices, order = [], {}, {}
            if relabel or opts.get("diarize", True):
                self.progress.emit(audio, -1, "", 0)
                self.log.emit(f"Listening for different voices in {path.name}…")
                try:
                    turns = self.finder.find(samples, threads=threads_for(opts.get("cpu_percent", 80)),
                                             num_speakers=int(opts.get("num_speakers", -1)),
                                             is_cancelled=lambda: self.cancel)
                except Cancelled:
                    raise
                except Exception as e:
                    tech_log(traceback.format_exc())
                    if relabel:
                        raise Trouble("speakers", "The voices in this recording could not be told apart; the transcript was left as it was.") from e
                    self.log.emit(f"Speaker detection was skipped ({type(e).__name__}: {e}).")
                    turns = []
            if turns:
                if relabel:                      # the person's own words and corrections stay; only the voices change
                    order = {k: i + 1 for i, k in enumerate(dict.fromkeys(t[2] for t in turns))}
                    lines = []
                else:
                    lines, order = label_lines(segs, turns)
                lib_on = bool(project.settings.get("voice_library"))
                voices = voices_summary(self.finder, samples, turns, order, with_prints=lib_on)
                if lib_on:
                    suggest(voices, VoiceLibrary(project.root))
                self.log.emit(f"Found {len(order)} voice(s).")
            elif relabel:
                raise Trouble("speakers", "No voices were found; the transcript was left as it was.")
            else:
                lines = [(s_["start"], None, s_["text"]) for s_ in segs]

            # -- automatic names, only when the project allows it --------------------
            assigned = {}
            if voices and project.settings.get("auto_assign_voices"):
                for lab_, v in voices.items():
                    sug = v.get("suggestion")
                    if sug and sug[1] >= STRONG:
                        assigned[lab_] = sug[0]
                lines = [(st, assigned.get(sp, sp), tx) for st, sp, tx in lines]
                for lab_, name in assigned.items():
                    voices[lab_]["confirmed"] = name
                    voices[lab_]["auto"] = True

            result = {"meta": meta, "segments": segs, "turns": turns, "order": {str(k): v for k, v in order.items()}, "voices": voices}
            rows = project.load_glossary()
            fixed, n = [], 0
            for st, sp, tx in lines:
                t2, k = apply_glossary_line(tx, rows)
                fixed.append((st, sp, t2))
                n += k
            meta["speakers"] = len(order) if order else ""
            out = transcript_path(path)
            if has_transcript(path):
                project.backup(out)
            write_in_place(out, relabel_markdown(out.read_text(encoding="utf-8"), result) if relabel
                           else build_markdown(path, fixed, meta))

            sc_file = sidecar_path(path)
            sc = read_json(sc_file, {}) or {}
            sc.update({"app": APP_NAME, "version": max(1, int(sc.get("version") or 1)), "source": path.name,
                       "updated": now_iso(), "result": result})
            write_json(sc_file, sc)
            for name in assigned.values():
                project.add_speaker(name)
            try:
                ck.unlink(missing_ok=True)
            except Exception:
                pass
            pending = sum(1 for v in voices.values() if not v.get("confirmed"))
            self.done.emit(audio, str(out), n, pending)
        except Cancelled:
            self.failed.emit(audio, "cancelled")
        except Trouble as e:
            self.failed.emit(audio, f"{e.kind}|{e}")
        except ModelDownloadError as e:
            tech_log(traceback.format_exc())
            self.failed.emit(audio, "network|" + str(e))
        except MemoryError:
            self.failed.emit(audio, "memory|This recording needs more memory than is free now. Close other programs and try again.")
        except Exception as e:
            tech_log(traceback.format_exc())
            self.failed.emit(audio, f"error|{type(e).__name__}: {e}")

    def _passage(self, audio, samples, opts, vocab, progress):
        """Hear only a few lines again, perhaps in another language or with a more careful model."""
        a, b = opts["span"]
        i, j = max(0, int((a - 0.3) * SR)), min(len(samples), int(b * SR)) if b else len(samples)
        segs, _meta = self.engine.run(samples[i:j], opts["model"], opts["device"], opts["language"], vocab,
                                      on_progress=progress, is_cancelled=lambda: self.cancel,
                                      model_dir="" if opts.get("own_model") else opts.get("model_dir", ""), cpu_percent=opts.get("cpu_percent", 80))
        off = i / SR
        for s in segs:
            s["start"], s["end"] = round(max(a, s["start"] + off), 2), round(s["end"] + off, 2)
            s["words"] = [[round(max(a, w[0] + off), 2), round(w[1] + off, 2), *w[2:]] for w in s.get("words") or []]
        if not segs:
            raise Trouble("silent", "No speech was heard in those lines; they were left as they were.")
        self.passage.emit(audio, {"span": (a, b), "segments": segs})


# ======================================================================== main window
class MainWindow(QMainWindow):
    startJob = Signal(str, dict)

    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.vault: Vault | None = None
        self.current: Path | None = None       # current audio file
        self.dirty = False
        self.disk_text = None                   # the open transcript as it was last seen on disk
        self.segments: list[dict] = []          # what the machine heard in it, with word times
        self.vault_stamp = None
        self.quiet_job = False                  # the open transcript stays visible while it is worked on
        self.queue: list[Path] = []
        self.running: Path | None = None
        self._loading = False
        self.model_dir = ""
        self.job_t = None                       # wall-clock time when audio started being processed
        self.speed = None

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(resource("rangnge.ico")))
        self.resize(1400, 840)

        # worker thread
        self.thread = QThread(self)
        self.worker = Worker()
        self.worker.moveToThread(self.thread)
        self.startJob.connect(self.worker.job)
        self.worker.progress.connect(self.on_progress)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self.worker.log.connect(self.log)
        self.worker.passage.connect(self.on_passage)
        self.thread.start()

        self.order_jobs: dict[str, str] = {}     # audio path in the engine cache -> order id
        self.voices_cache: dict = {}
        self.monitor = SystemMonitor()
        self.autosave = QTimer(self, singleShot=True, interval=1200, timeout=self.save_current)
        self.vocab_timer = QTimer(self, singleShot=True, interval=800, timeout=self.save_vocab)

        self._build_ui()
        self._build_player()
        self._shortcuts()
        self.apply_theme(self.settings.value("dark", False, type=bool))

        self.mon_timer = QTimer(self, interval=1000, timeout=self.sample_system)
        self.mon_timer.start()
        QTimer.singleShot(400, lambda: migrate_old_models(self.log))

        self.set_mode(self.settings.value("mode", "engine"))
        last = self.settings.value("vault", "")
        if last and Path(last).is_dir():
            self.open_vault(Path(last))
        else:
            self.stack.setCurrentIndex(0)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        top = QWidget(objectName="topbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 8, 14, 8)
        self.vault_label = QLabel("No folder open", objectName="vaultName")
        b_open = QPushButton("Open folder…")
        b_open.clicked.connect(self.choose_vault)
        b_explorer = QPushButton("Show in Explorer")
        b_explorer.clicked.connect(lambda: self.vault and self.reveal(self.vault.root))
        self.b_theme = QPushButton("☾  Night")
        self.b_theme.setToolTip("Switch between day and night colours")
        self.b_theme.clicked.connect(lambda: self.apply_theme(not self.dark))
        self.b_one = QPushButton("Transcribe this file", objectName="primary")
        self.b_one.clicked.connect(self.transcribe_current)
        self.b_all = QPushButton("Transcribe all new")
        self.b_all.clicked.connect(self.transcribe_all_new)
        self.b_cancel = QPushButton("Stop")
        self.b_cancel.clicked.connect(self.cancel_jobs)
        self.b_cancel.setEnabled(False)
        brand = QLabel("Rangnge", objectName="vaultName")
        brand.setStyleSheet("font-family: 'Averia Libre', Georgia; font-size: 15pt; font-weight: 700;")
        tl.addWidget(brand)
        tl.addSpacing(8)
        self.b_mode_engine = QPushButton("Engine")
        self.b_mode_engine.setToolTip("Rangnge engine: orders other people sent to this laptop")
        self.b_mode_local = QPushButton("My recordings")
        self.b_mode_local.setToolTip("Transcribe recordings in a folder on this laptop")
        for b in (self.b_mode_engine, self.b_mode_local):
            b.setCheckable(True)
            tl.addWidget(b)
        self.b_mode_engine.clicked.connect(lambda: self.set_mode("engine"))
        self.b_mode_local.clicked.connect(lambda: self.set_mode("local"))
        tl.addSpacing(14)
        self.local_widgets = [self.vault_label, b_open, b_explorer]
        for w in (self.vault_label,):
            tl.addWidget(w)
        tl.addSpacing(10)
        tl.addWidget(b_open)
        tl.addWidget(b_explorer)
        tl.addWidget(self.b_theme)
        tl.addStretch(1)
        tl.addWidget(self.b_all)
        tl.addWidget(self.b_one)
        tl.addWidget(self.b_cancel)
        self.local_widgets += [self.b_all, self.b_one]
        lay.addWidget(top)

        self.modes = QStackedWidget()
        lay.addWidget(self.modes, 1)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._welcome())
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        split.addWidget(self._sidebar())
        split.addWidget(self._center())
        split.addWidget(self._rightbar())
        split.setSizes([280, 740, 380])
        split.setStretchFactor(1, 1)
        self.stack.addWidget(split)
        from engine_view import EngineView
        self.engine_view = EngineView(self)
        self.modes.addWidget(self.engine_view)
        self.modes.addWidget(self.stack)
        self.setCentralWidget(root)

        sb = self.statusBar()
        self.status = QLabel("")
        self.prog = QProgressBar()
        self.prog.setFixedWidth(240)
        self.prog.setTextVisible(False)
        self.prog.hide()
        sb.addWidget(self.status, 1)
        sb.addPermanentWidget(self.prog)

    def _welcome(self):
        w = QWidget(objectName="center")
        v = QVBoxLayout(w)
        v.addStretch(1)
        v.addWidget(QLabel(APP_NAME, objectName="welcomeTitle", alignment=Qt.AlignCenter))
        v.addSpacing(6)
        v.addWidget(QLabel("Offline transcription for Indonesian recordings.\n"
                           "Choose the folder where you keep your recordings to begin.",
                           objectName="muted", alignment=Qt.AlignCenter))
        v.addSpacing(18)
        b = QPushButton("Open recordings folder", objectName="primary")
        b.setFixedWidth(240)
        b.clicked.connect(self.choose_vault)
        v.addWidget(b, 0, Qt.AlignCenter)
        v.addStretch(2)
        return w

    def _sidebar(self):
        w = QWidget(objectName="sidebar")
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 10, 4, 8)
        hdr = QHBoxLayout()
        lab = QLabel("RECORDINGS", objectName="muted")
        lab.setStyleSheet("font-size: 8.5pt; font-weight: 600; letter-spacing: 1px;")
        hdr.addWidget(lab)
        hdr.addStretch(1)
        b_new = QToolButton(text="＋", toolTip="New sub-folder")
        b_new.clicked.connect(self.new_folder)
        b_ref = QToolButton(text="⟳", toolTip="Refresh")
        b_ref.clicked.connect(self.refresh_tree)
        hdr.addWidget(b_new)
        hdr.addWidget(b_ref)
        v.addLayout(hdr)
        self.search = QLineEdit(placeholderText="Search recordings…")
        self.search.setClearButtonEnabled(True)
        v.addWidget(self.search)

        self.fs = AudioFsModel()
        self.proxy = TreeFilter()
        self.proxy.setSourceModel(self.fs)
        self.search.textChanged.connect(self.proxy.set_text)
        self.tree = QTreeView()
        self.tree.setModel(self.proxy)
        for c in (1, 2, 3):
            self.tree.hideColumn(c)
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setIndentation(14)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        self.tree.selectionModel().currentChanged.connect(self.on_tree_current)
        v.addWidget(self.tree, 1)
        self.count_label = QLabel("", objectName="muted")
        self.count_label.setStyleSheet("font-size: 8.5pt;")
        v.addWidget(self.count_label)
        self.legend = QLabel("●  transcribed      ○  not yet", objectName="muted")
        self.legend.setStyleSheet("font-size: 8.5pt;")
        v.addWidget(self.legend)
        return w

    def _center(self):
        w = QWidget(objectName="center")
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 18, 28, 10)
        self.doc_title = QLabel("Select a recording", objectName="docTitle")
        self.doc_sub = label("Pick a file on the left. Files with a filled dot already have a transcript.",
                             "muted")
        v.addWidget(self.doc_title)
        v.addWidget(self.doc_sub)
        v.addSpacing(8)

        pb = QWidget(objectName="playerbar")
        pl = QHBoxLayout(pb)
        pl.setContentsMargins(10, 6, 10, 6)
        self.b_back = QToolButton(text="« 5s", toolTip="Back 5 seconds (Alt+Left)")
        self.b_play = QToolButton(text="▶", toolTip="Play / pause (Ctrl+Space)")
        self.b_play.setStyleSheet("font-size: 13pt; min-width: 28px;")
        self.b_fwd = QToolButton(text="5s »", toolTip="Forward 5 seconds (Alt+Right)")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        self.time_label = QLabel("00:00:00 / 00:00:00", objectName="muted")
        self.speed_cb = QComboBox()
        for s in ("0.5×", "0.75×", "1×", "1.25×", "1.5×", "2×"):
            self.speed_cb.addItem(s)
        self.speed_cb.setCurrentText("1×")
        self.speed_cb.setToolTip("Playback speed (voices keep their normal pitch)")
        self.follow = QCheckBox("Follow")
        self.follow.setChecked(True)
        self.follow.setToolTip("Highlight and scroll to the line being played")
        for wdg in (self.b_back, self.b_play, self.b_fwd):
            pl.addWidget(wdg)
        pl.addWidget(self.slider, 1)
        pl.addWidget(self.time_label)
        pl.addWidget(self.speed_cb)
        pl.addWidget(self.follow)
        v.addWidget(pb)
        tools = QHBoxLayout()
        self.b_doubt = QPushButton("Next unsure")
        self.b_doubt.setToolTip("Go to the next line the machine was unsure about, and play it (Alt+Down)")
        self.b_doubt.clicked.connect(self.next_doubt)
        b_find = QPushButton("Find and replace")
        b_find.setToolTip("Ctrl+F")
        b_find.clicked.connect(self.open_find)
        self.b_export = QPushButton("Export")
        em = QMenu(self.b_export)
        for text, kind in (("Word (.docx, with times)", "docx"), ("Clean text (.txt, paragraphs, no times)", "txt"),
                           ("Subtitles (.srt)", "srt"), (None, None), ("Anonymous copy…", "anonymous")):
            em.addAction(text, lambda k=kind: self.export(k)) if text else em.addSeparator()
        self.b_export.setMenu(em)
        for b in (self.b_doubt, b_find, self.b_export):
            tools.addWidget(b)
        tools.addStretch(1)
        self.tools = [self.b_doubt, b_find, self.b_export]
        v.addLayout(tools)
        self.player_msg = label("", "muted")
        self.player_msg.hide()
        v.addWidget(self.player_msg)
        self.banner = QWidget(objectName="banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(12, 6, 8, 6)
        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        bl.addWidget(self.banner_text, 1)
        self.banner_btn = QPushButton("Who is speaking?", objectName="star")
        self.banner_btn.clicked.connect(self.open_voices_dialog)
        bl.addWidget(self.banner_btn)
        self.banner.hide()
        v.addSpacing(4)
        v.addWidget(self.banner)
        v.addSpacing(6)

        self.editor = TranscriptEditor()
        self.editor.setPlaceholderText("No transcript yet. Press “Transcribe this file”.")
        self.editor.textChanged.connect(self.on_edit)
        self.editor.seekRequested.connect(self.seek_play)
        self.editor.addCorrection.connect(self.add_correction)
        self.editor.addVocab.connect(self.add_vocab_word)
        self.editor.newSpeaker.connect(self.new_speaker_for_line)
        self.editor.hearAgain.connect(self.hear_again)
        self.editor.copyQuote.connect(self.copy_quote)
        self.editor.speakers_fn = self.speaker_names
        self.editor.now_fn = self.playback_time
        v.addWidget(self.editor, 1)
        tip = label("Ctrl+click a line to play it · right-click for speaker, split line, corrections · "
                    "Alt+1…9 speaker · Ctrl+Enter split · edits save automatically", "muted")
        tip.setStyleSheet("font-size: 8.5pt;")
        v.addWidget(tip)
        return w

    def _page(self):
        w = QWidget(objectName="tabpage")
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 8, 4, 4)
        return w, v

    def _rightbar(self):
        w = QWidget(objectName="rightbar")
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 8, 8, 8)
        tabs = PanelTabs(per_row=4)
        v.addWidget(tabs)
        self.tabs = tabs

        # glossary ------------------------------------------------------
        g, gl = self._page()
        gl.addWidget(label("When Whisper writes the word on the left, Rangnge replaces it with the "
                           "word on the right. Tip: right-click any word in the transcript (or press "
                           "Ctrl+G) to add one while listening."))
        self.gloss = QTableWidget(0, 2)
        self.gloss.setHorizontalHeaderLabels(["Heard as", "Correct to"])
        self.gloss.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.gloss.verticalHeader().hide()
        self.gloss.itemChanged.connect(self.save_glossary)
        gl.addWidget(self.gloss, 1)
        row = QHBoxLayout()
        b = QPushButton("＋ Add")
        b.clicked.connect(lambda: self.add_gloss_row("", ""))
        row.addWidget(b)
        b = QPushButton("− Remove")
        b.clicked.connect(self.remove_gloss_rows)
        row.addWidget(b)
        gl.addLayout(row)
        b = QPushButton("Apply glossary to this transcript", objectName="primary")
        b.clicked.connect(self.apply_glossary_current)
        gl.addWidget(b)
        b = QPushButton("Learn from my corrections…")
        b.setToolTip("Words you corrected more than once in the open transcript, offered as glossary entries")
        b.clicked.connect(self.learn_corrections)
        gl.addWidget(b)
        b = QPushButton("Apply to all transcripts in folder")
        b.clicked.connect(self.apply_glossary_all)
        gl.addWidget(b)
        tabs.addTab(g, "Glossary")

        # vocabulary ----------------------------------------------------
        vw, vl = self._page()
        vl.addWidget(label("Names, places and local words to listen for, one per line (e.g. marapu, "
                           "kabisu, Waingapu). Whisper is nudged towards these spellings."))
        self.vocab = QPlainTextEdit()
        self.vocab.textChanged.connect(lambda: self.vocab_timer.start())
        vl.addWidget(self.vocab, 1)
        tabs.addTab(vw, "Vocabulary")

        # speakers ------------------------------------------------------
        sw, sl = self._page()
        sl.addWidget(label("People speaking in this folder's recordings. After transcribing, Rangnge "
                           "labels voices as Speaker 1, 2… — press “Who is speaking?” to name them. "
                           "Label a line by hand with right-click → Speaker, or Alt+1 … Alt+9."))
        self.spk = QTableWidget(0, 5)
        self.spk.setHorizontalHeaderLabels(["Key", "Name", "Role", "Code", "Colour"])
        hh = self.spk.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.spk.setToolTip("Role: e.g. interviewer, elder, farmer · Code: a pseudonym for exports "
                            "(e.g. P01) · double-click a colour to change it")
        self.spk.verticalHeader().hide()
        self.spk.itemChanged.connect(self.save_speakers)
        self.spk.cellDoubleClicked.connect(self.pick_speaker_colour)
        sl.addWidget(self.spk, 1)
        row = QHBoxLayout()
        b = QPushButton("＋ Add person")
        b.clicked.connect(lambda: self.add_speaker_row({"name": ""}, edit=True))
        row.addWidget(b)
        b = QPushButton("− Remove")
        b.clicked.connect(self.remove_speaker_rows)
        row.addWidget(b)
        sl.addLayout(row)
        self.b_who = QPushButton("Who is speaking?", objectName="primary")
        self.b_who.setToolTip("Name the voices Rangnge found in this recording")
        self.b_who.clicked.connect(self.open_voices_dialog)
        sl.addWidget(self.b_who)
        b = QPushButton("Find speakers in this recording again")
        b.setToolTip("Re-detect voices for the open transcript. Your corrections stay; only the speaker names change")
        b.clicked.connect(self.redetect_speakers)
        sl.addWidget(b)
        sl.addSpacing(6)
        sl.addWidget(label("Voice library (this folder)", "section"))
        self.cb_library = QCheckBox("Remember voices so Rangnge can recognise people next time")
        self.cb_library.toggled.connect(self.on_library_toggle)
        sl.addWidget(self.cb_library)
        self.cb_autoassign = QCheckBox("Name recognised voices automatically (otherwise: suggest, I confirm)")
        self.cb_autoassign.toggled.connect(lambda v: self._loading or not self.vault or
                                           self.vault.set_setting("auto_assign_voices", bool(v)))
        sl.addWidget(self.cb_autoassign)
        self.lbl_library = label("")
        sl.addWidget(self.lbl_library)
        b = QPushButton("Forget a voice…")
        b.clicked.connect(self.forget_voice)
        sl.addWidget(b)
        tabs.addTab(sw, "Speakers")

        tabs.addTab(self._settings_page(), "Settings")
        tabs.addTab(self._performance_page(), "Performance")

        # activity ------------------------------------------------------
        aw, al = self._page()
        al.addWidget(label("What Rangnge has been doing. Technical error details are kept in a "
                           "separate log file, for when you need to send them to Claude."))
        self.activity = QPlainTextEdit(readOnly=True)
        al.addWidget(self.activity, 1)
        b = QPushButton("Open technical log")
        b.clicked.connect(self.open_log)
        al.addWidget(b)
        tabs.addTab(aw, "Activity")
        return w

    def _settings_page(self):
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setFrameShape(QScrollArea.NoFrame)
        s, sl = self._page()
        outer.setWidget(s)
        self.cb_model = QComboBox()
        for lab_, key in MODEL_CHOICES:
            self.cb_model.addItem(lab_, key)
        self.cb_device = QComboBox()
        for lab_, key in DEVICE_CHOICES:
            self.cb_device.addItem(lab_, key)
        self.cb_lang = QComboBox()
        for lab_, key in LANG_CHOICES:
            self.cb_lang.addItem(lab_, key)
        for cb, name, default in ((self.cb_model, "model", "large-v3-turbo"),
                                  (self.cb_device, "device", "cpu"),
                                  (self.cb_lang, "language", "id")):
            i = cb.findData(self.settings.value(name, default))
            cb.setCurrentIndex(max(0, i))
            cb.currentIndexChanged.connect(lambda _i, c=cb, n=name: self.settings.setValue(n, c.currentData()))
        for title, cb in (("Accuracy (model)", self.cb_model), ("Run on", self.cb_device),
                          ("Spoken language", self.cb_lang)):
            sl.addWidget(label(title, "section"))
            sl.addWidget(cb)
            sl.addSpacing(6)
        sl.addWidget(label("Intel options use OpenVINO on your Arc graphics or NPU. If they fail, "
                           "Rangnge falls back to the processor and notes it in Activity.\n\n"
                           "Local languages Whisper doesn't know (e.g. Kambera) come out as Indonesian-"
                           "sounding guesses; the glossary and vocabulary help, real support needs "
                           "retraining."))
        sl.addSpacing(8)
        sl.addWidget(label("Speakers", "section"))
        self.cb_diarize = QCheckBox("Find who is speaking after transcribing")
        self.cb_diarize.setChecked(self.settings.value("diarize", True, type=bool))
        self.cb_diarize.toggled.connect(lambda v: self.settings.setValue("diarize", bool(v)))
        sl.addWidget(self.cb_diarize)
        self.cb_nspk = QComboBox()
        self.cb_nspk.addItem("Number of people: let Rangnge decide", -1)
        for k in range(1, 9):
            self.cb_nspk.addItem(f"Number of people: {k}", k)
        self.cb_nspk.setCurrentIndex(max(0, self.cb_nspk.findData(self.settings.value("num_speakers", -1, type=int))))
        self.cb_nspk.currentIndexChanged.connect(lambda _i: self.settings.setValue("num_speakers", self.cb_nspk.currentData()))
        sl.addWidget(self.cb_nspk)
        self.cb_doubt = QCheckBox("Underline lines Whisper was unsure about")
        self.cb_doubt.setChecked(self.settings.value("show_doubt", True, type=bool))
        self.cb_doubt.toggled.connect(self.on_doubt_toggle)
        sl.addWidget(self.cb_doubt)

        sl.addSpacing(8)
        sl.addWidget(label("Who does the listening", "section"))
        self.cb_engine = QComboBox()
        self.cb_engine.addItem("This computer (free, private, offline)", "local")
        for lab_, key in cloud.PROVIDERS:
            self.cb_engine.addItem(lab_, key)
        self.cb_engine.setCurrentIndex(max(0, self.cb_engine.findData(self.settings.value("engine", "local"))))
        self.cb_engine.currentIndexChanged.connect(self.on_engine_choice)
        sl.addWidget(self.cb_engine)
        self.key_row = QWidget()
        kr = QHBoxLayout(self.key_row)
        kr.setContentsMargins(0, 0, 0, 0)
        self.key_edit = QLineEdit(placeholderText="Paste your own OpenAI API key (sk-…)")
        self.key_edit.setEchoMode(QLineEdit.Password)
        b = QPushButton("Save key")
        b.clicked.connect(self.save_cloud_key)
        kr.addWidget(self.key_edit, 1)
        kr.addWidget(b)
        sl.addWidget(self.key_row)
        self.key_hint = label("Your key stays in Windows Credential Manager on this computer. Audio goes "
                              "straight to OpenAI and you pay them directly; Rangnge never sees it. "
                              "Speaker detection still runs here.")
        sl.addWidget(self.key_hint)
        self.on_engine_choice()

        sl.addSpacing(10)
        sl.addWidget(label("Model files", "section"))
        self.lbl_modeldir = label("")
        sl.addWidget(self.lbl_modeldir)
        row = QHBoxLayout()
        b = QPushButton("Use model folder…")
        b.clicked.connect(self.choose_model_dir)
        self.b_clear_model = QPushButton("Clear")
        self.b_clear_model.clicked.connect(lambda: self.set_model_dir(""))
        row.addWidget(b)
        row.addWidget(self.b_clear_model)
        sl.addLayout(row)
        b = QPushButton("Open models folder")
        b.clicked.connect(lambda: self.reveal(models_dir()))
        sl.addWidget(b)
        self.set_model_dir(self.settings.value("model_dir", ""), save=False)
        sl.addStretch(1)
        sl.addWidget(QLabel(f"{APP_NAME} {APP_VERSION} · rangnge = “to hear” in Laboya", objectName="muted"))
        return outer

    def _performance_page(self):
        outer = QScrollArea()
        outer.setWidgetResizable(True)
        outer.setFrameShape(QScrollArea.NoFrame)
        p, pl = self._page()
        outer.setWidget(p)
        pl.addWidget(label("Processor limit while transcribing", "section"))
        row = QHBoxLayout()
        self.cpu_slider = QSlider(Qt.Horizontal)
        self.cpu_slider.setRange(2, 10)            # x10 %
        self.cpu_slider.setPageStep(1)
        self.cpu_slider.setValue(int(self.settings.value("cpu_percent", 80, type=int)) // 10)
        self.cpu_value = QLabel("", objectName="section")
        self.cpu_value.setMinimumWidth(42)
        row.addWidget(self.cpu_slider, 1)
        row.addWidget(self.cpu_value)
        pl.addLayout(row)
        self.cpu_hint = label("")
        pl.addWidget(self.cpu_hint)
        row = QHBoxLayout()
        for name, pct in (("Light 40%", 40), ("Balanced 70%", 70), ("Maximum 90%", 90)):
            b = QPushButton(name)
            b.clicked.connect(lambda _=False, v=pct: self.cpu_slider.setValue(v // 10))
            row.addWidget(b)
        pl.addLayout(row)
        pl.addWidget(label("A new limit is used from the next recording. Light also gives Rangnge "
                           "low priority, so other programs stay smooth."))
        self.cpu_slider.valueChanged.connect(self.on_cpu_limit)
        self.on_cpu_limit(self.cpu_slider.value())

        pl.addSpacing(10)
        pl.addWidget(label("Live usage", "section"))
        self.chart_cpu = SparkChart("Processor (CPU)")
        self.chart_ram = SparkChart("Memory (RAM)")
        self.chart_gpu = SparkChart("Intel Arc graphics (GPU)")
        for c in (self.chart_cpu, self.chart_ram, self.chart_gpu):
            pl.addWidget(c)
        self.legend_perf = label("")
        pl.addWidget(self.legend_perf)
        self.speed_lbl = label("Speed appears here while a recording is being transcribed.")
        pl.addWidget(self.speed_lbl)
        pl.addStretch(1)
        return outer

    def _build_player(self):
        self.engine = AudioEngine()
        self.engine.ready.connect(self.on_audio_ready)
        self.engine.loaded.connect(self.on_audio_loaded)
        self.engine.failed.connect(self.on_audio_failed)
        self.play_timer = QTimer(self, interval=50, timeout=self.tick)
        self.play_timer.start()
        self.slider.sliderMoved.connect(lambda v: self.engine.seek(v / 1000))
        self.slider.sliderReleased.connect(lambda: self.engine.seek(self.slider.value() / 1000))
        self.b_play.clicked.connect(self.toggle_play)
        self.b_back.clicked.connect(lambda: self.nudge(-5))
        self.b_fwd.clicked.connect(lambda: self.nudge(5))
        self.speed_cb.currentTextChanged.connect(lambda t: self.engine.set_rate(float(t.rstrip("×"))))
        if not self.engine.available:
            self.show_player_msg(f"Sound output is not available on this computer ({self.engine.error}).")

    def _shortcuts(self):
        keys = [("Ctrl+S", self.save_current), ("Ctrl+Space", self.toggle_play),
                ("Ctrl+Shift+Space", self.play_current_line),
                ("Alt+Left", lambda: self.nudge(-5)), ("Alt+Right", lambda: self.nudge(5)),
                ("Ctrl+F", self.open_find), ("Alt+Down", self.next_doubt),
                ("Ctrl+O", self.choose_vault), ("Alt+0", lambda: self.editor.assign_speaker(None))]
        for i in range(9):
            keys.append((f"Alt+{i + 1}", lambda n=i: self.assign_speaker_index(n)))
        for k, fn in keys:
            a = QAction(self)
            a.setShortcut(QKeySequence(k))
            a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(fn)
            self.addAction(a)

    # ------------------------------------------------------------------ theme
    def apply_theme(self, dark: bool):
        self.dark = bool(dark)
        self.settings.setValue("dark", self.dark)
        T.clear()
        T.update(DARK if self.dark else LIGHT)
        QApplication.instance().setStyleSheet(qss())
        self.b_theme.setText("☀  Day" if self.dark else "☾  Night")
        self.fs.refresh_icons()
        self.tree.viewport().update()
        self.legend.setStyleSheet(f"font-size: 8.5pt; color: {T['ts']};")
        self.legend_perf.setText(f"<span style='color:{T['chart1']}'>■</span> Rangnge &nbsp;&nbsp; "
                                 f"<span style='color:{T['chart2']}'>■</span> whole computer")
        self.editor.hl.rehighlight()
        self.tick(force=True)
        for c in (self.chart_cpu, self.chart_ram, self.chart_gpu):
            c.update()

    # ------------------------------------------------------------------ vault
    def choose_vault(self):
        start = str(self.vault.root) if self.vault else str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "Choose your recordings folder", start)
        if d:
            self.open_vault(Path(d))

    def open_vault(self, root: Path):
        self.save_current()
        self.vault_stamp = None
        self.vault = Project(root)
        self.vault.ensure()
        if self.vault.data.get("migrated_from") and not self.vault.data.get("migration_noted"):
            self.vault.data["migration_noted"] = True
            self.vault.save()
            self.log("Glossary, vocabulary and speakers were brought over from Transkrip.")
        self.settings.setValue("vault", str(root))
        self.vault_label.setText(f"▣  {root.name}")
        self.vault_label.setToolTip(str(root))
        self.fs.setRootPath(str(root))
        self.tree.setRootIndex(self.proxy.mapFromSource(self.fs.index(str(root))))
        self.load_vault_settings()
        self.stack.setCurrentIndex(1)
        self.clear_doc()
        self.update_counts()
        self.log(f"Opened folder {root}")

    def load_vault_settings(self):
        self._loading = True
        self.gloss.setRowCount(0)
        for a, b in self.vault.load_glossary():
            self.add_gloss_row(a, b, save=False)
        self.vocab.setPlainText("\n".join(self.vault.load_vocab()))
        self.spk.setRowCount(0)
        for prof in self.vault.profiles():
            self.add_speaker_row(prof, save=False)
        self.cb_library.setChecked(bool(self.vault.settings.get("voice_library")))
        self.cb_autoassign.setChecked(bool(self.vault.settings.get("auto_assign_voices")))
        self.cb_autoassign.setEnabled(self.cb_library.isChecked())
        self._loading = False
        self.update_library_label()
        self.editor.hl.colour_fn = self.vault.colour_for

    def refresh_tree(self):
        if self.vault:
            root = self.vault.root
            self.fs.setRootPath("")
            self.fs.setRootPath(str(root))
            self.tree.setRootIndex(self.proxy.mapFromSource(self.fs.index(str(root))))
            self.update_counts()

    def update_counts(self):
        if not self.vault:
            return
        all_ = list_audio(self.vault.root)
        done = sum(1 for p in all_ if has_transcript(p))
        self.count_label.setText(f"{len(all_)} recordings · {done} transcribed")

    def new_folder(self):
        if not self.vault:
            return
        base = self.vault.root
        idx = self.tree.currentIndex()
        if idx.isValid():
            p = Path(self.fs.filePath(self.proxy.mapToSource(idx)))
            base = p if p.is_dir() else p.parent
        name, ok = QInputDialog.getText(self, "New folder", f"New folder inside {base.name}:")
        if ok and name.strip():
            (base / name.strip()).mkdir(exist_ok=True)

    def tree_menu(self, pos):
        idx = self.tree.indexAt(pos)
        if not idx.isValid():
            return
        p = Path(self.fs.filePath(self.proxy.mapToSource(idx)))
        m = QMenu(self)
        if p.is_file():
            m.addAction("Transcribe", lambda: self.enqueue([p], confirm_overwrite=True))
            if has_transcript(p):
                m.addAction("Open transcript in default app (e.g. Obsidian)",
                            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(transcript_path(p)))))
        else:
            m.addAction("Transcribe all new in this folder", lambda: self.enqueue(list_audio(p, only_new=True)))
        m.addAction("Show in Explorer", lambda: self.reveal(p if p.is_dir() else p.parent))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def reveal(self, p: Path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def open_log(self):
        f = app_data_dir() / "rangnge.log"
        if not f.exists():
            f.write_text("Rangnge technical log\n", encoding="utf-8")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

    # ------------------------------------------------------------------ document
    def clear_doc(self):
        self.current = None
        self._loading = True
        self.editor.clear()
        self._loading = False
        self.doc_title.setText("Select a recording")
        self.doc_sub.setText("Pick a file on the left. Files with a filled dot already have a transcript.")
        self.engine.unload()
        self.slider.setRange(0, 0)

    def on_tree_current(self, cur, _prev):
        if not cur.isValid():
            return
        p = Path(self.fs.filePath(self.proxy.mapToSource(cur)))
        if p.is_file() and p != self.current:
            self.open_audio(p)

    def open_audio(self, p: Path):
        self.save_current()
        self.current = p
        self.doc_title.setText(p.stem)
        self.load_transcript()
        self.slider.setRange(0, 0)
        self.time_label.setText("loading…")
        if self.engine.available:
            self.player_msg.hide()
            self.engine.load(p)

    def load_transcript(self):
        p = self.current
        tp = transcript_path(p)
        self.disk_text = tp.read_text(encoding="utf-8") if tp.exists() else None
        self._loading = True
        if tp.exists() and not has_transcript(p):
            self.editor.setPlainText("")
            self.doc_sub.setText(f"{p.name}  ·  waiting for an engine (sent from the web app)")
        elif tp.exists():
            self.editor.setPlainText(self.disk_text)
            self.doc_sub.setText(f"{p.name}  ·  transcript: {tp.name}")
        else:
            self.editor.setPlainText("")
            self.doc_sub.setText(f"{p.name}  ·  not transcribed yet")
        self.editor.setReadOnly(self.running == p)
        self.segments = (((read_json(sidecar_path(p), {}) or {}).get("result")) or {}).get("segments") or []
        lines = transcript.parse(self.editor.toPlainText()).lines
        self.editor.hl.doubt = {int(lines[i].t) for i in transcript.doubt_lines(lines, self.segments)}
        for b in self.tools:
            b.setEnabled(bool(lines))
        self.b_doubt.setVisible(bool(self.editor.hl.doubt))
        self.b_doubt.setText(f"Next unsure ({len(self.editor.hl.doubt)})")
        self.editor.hl.rehighlight()
        self._loading = False
        self.dirty = False
        self.update_banner()

    def on_edit(self):
        if self._loading or self.current is None or self.editor.isReadOnly():
            return
        self.dirty = True
        self.autosave.start()

    def save_current(self) -> bool:
        """True when nothing typed is left unsaved."""
        if not (self.dirty and self.current):
            return True
        text, tp = self.editor.toPlainText(), transcript_path(self.current)
        if not text.strip():                        # an emptied editor never empties the file
            self.dirty = False
            return True
        try:
            there = tp.read_text(encoding="utf-8") if tp.exists() else None
            note = ""
            if there is not None and there != self.disk_text and there != text:      # the web app or Drive wrote here meanwhile
                kept = self.vault.backup(tp)
                note = f" It was also changed elsewhere; that version is kept in .rangnge/backups as “{kept.name}”."
                self.log(f"{tp.name} was changed here and elsewhere. The other version is kept as {kept.name}.")
            write_in_place(tp, text)
        except OSError as e:
            self.status.setText(f"Not saved yet: {tp.name} is in use or the disk is full. Trying again…")
            tech_log(f"save: {tp}: {e}")
            self.autosave.start(5000)
            return False
        self.autosave.setInterval(1200)
        self.disk_text, self.dirty = text, False
        self.status.setText(f"Saved {tp.name}.{note}")
        return True

    def look_again(self):
        """Back in this window: pick up what the web app or Google Drive changed in the meantime."""
        if not self.vault or self.running or QApplication.activeModalWidget():
            return
        try:
            stamp = self.vault.file.stat().st_mtime_ns
            if stamp != self.vault_stamp and self.gloss.state() != QAbstractItemView.EditingState \
                    and self.spk.state() != QAbstractItemView.EditingState and not self.vocab_timer.isActive():
                if self.vault_stamp is not None:
                    self.vault.reload()
                    self.load_vault_settings()
                self.vault_stamp = stamp
            if self.current and not self.dirty:
                tp = transcript_path(self.current)
                if tp.exists() and tp.read_text(encoding="utf-8") != self.disk_text:
                    sb = self.editor.verticalScrollBar().value()
                    self.load_transcript()
                    self.editor.verticalScrollBar().setValue(sb)
                    self.status.setText("This transcript was changed elsewhere; you see the newest version.")
        except OSError as e:
            tech_log(f"look again: {e}")

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "editor"):
            QTimer.singleShot(0, self.look_again)

    # ------------------------------------------------------------------ correcting faster
    def doc_now(self) -> transcript.Doc:
        return transcript.parse(self.editor.toPlainText())

    def next_doubt(self):
        t = self.editor.next_doubt() if self.current else None
        if t is None:
            self.status.setText("No unsure lines in this transcript.")
        else:
            self.seek_play(t)

    def copy_quote(self):
        n = sum(1 for _t, k in self.editor._marks if k <= self.editor.textCursor().blockNumber()) - 1
        lines = self.doc_now().lines
        if 0 <= n < len(lines) and self.current:
            ln = lines[n]
            QApplication.clipboard().setText(f"“{ln.text.strip()}” ({ln.spk or 'unknown speaker'}, {self.current.name}, {fmt_ts(ln.t)})")
            self.status.setText("Quote copied.")

    def open_find(self):
        if not self.current:
            return
        if not getattr(self, "find_box", None):
            self.find_box = FindBox(self)
        w = self.editor.textCursor().selectedText()
        if w and "\u2029" not in w and len(w) < 80:
            self.find_box.find.setText(w)
        self.find_box.show()
        self.find_box.raise_()
        self.find_box.find.setFocus()
        self.find_box.find.selectAll()
        self.find_box.count()

    def learn_corrections(self):
        found = transcript.learned(self.doc_now(), self.segments, self.glossary_rows()) if self.current else []
        if not found:
            QMessageBox.information(self, APP_NAME, "Nothing to suggest yet. When you correct the same word at least twice in a "
                                    "transcript, it is offered here.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Learn from my corrections")
        v = QVBoxLayout(dlg)
        v.addWidget(label("You corrected these more than once in this transcript. Tick the ones Rangnge should always correct:"))
        boxes = []
        for e in found:
            cb = QCheckBox(f"{e['heard']}  →  {e['correct']}   ({e['n']}×)")
            boxes.append((cb, e))
            v.addWidget(cb)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() == QDialog.Accepted:
            rows = [(e["heard"], e["correct"]) for cb, e in boxes if cb.isChecked()]
            for a, b in rows:
                self.add_gloss_row(a, b)
            self.status.setText(f"{len(rows)} correction(s) added to the glossary." + (" Press “Apply glossary” to use them here too." if rows else ""))

    def hear_again(self):
        span = self.editor.selected_span()
        if not span or not self.current:
            return
        if self.running:
            self.status.setText("Wait for the running job to finish first.")
            return
        a, b = span
        dlg = QDialog(self)
        dlg.setWindowTitle("Hear these lines again")
        v = QVBoxLayout(dlg)
        v.addWidget(label(f"Rangnge listens again from {fmt_ts(a)} to {fmt_ts(b) if b else 'the end'} and replaces only those lines. Useful when "
                          "people switch to another language, or with a more careful model. Your current version is kept in .rangnge/backups."))
        form = QFormLayout()
        lang, model = QComboBox(), QComboBox()
        for text, k in LANG_CHOICES:
            lang.addItem(text, k)
        lang.setCurrentIndex(max(0, lang.findData(self.cb_lang.currentData())))
        if self.model_dir:
            model.addItem("Your own model folder", "")
        for text, k in MODEL_CHOICES:
            here = valid_model_dir(models_dir() / "cpu" / k)
            model.addItem(text + ("" if here else "  · downloads first"), k)
        model.setCurrentIndex(0 if self.model_dir else max(0, model.findData(self.cb_model.currentData())))
        form.addRow("Language:", lang)
        form.addRow("Accuracy:", model)
        v.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.addButton("Hear again", QDialogButtonBox.AcceptRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() == QDialog.Accepted:
            k = model.currentData()
            self.enqueue([self.current], extra={"span": (a, b), "language": lang.currentData(), "engine": "local", "device": "cpu",
                                                **({"model": k, "own_model": True} if k else {})})

    @Slot(str, dict)
    def on_passage(self, audio, res):
        try:
            self._put_passage(audio, res)
        except Exception as e:  # noqa: BLE001
            tech_log(traceback.format_exc())
            self.on_failed(audio, f"error|{type(e).__name__}: {e}")
            return
        self._finish(audio)

    def _put_passage(self, audio, res):
        """The lines were heard again: put them in place of the old ones, in the file and in the machine's record."""
        path, (a, b) = Path(audio), res["span"]
        b = b if b is not None else float("inf")
        tp, sc_file = transcript_path(path), sidecar_path(path)
        d = transcript.parse(tp.read_text(encoding="utf-8"))
        sc = read_json(sc_file, {}) or {}
        result = sc.setdefault("result", {})
        who = {ln.spk for ln in d.lines if a <= ln.t < b}
        turns = [tuple(t) for t in result.get("turns") or []]
        if len(who) == 1 or not turns:
            only = who.pop() if len(who) == 1 else None
            new = [(g["start"], only, g["text"]) for g in res["segments"]]
        else:                                        # several voices: the turns found earlier say who
            order = {int(k): v for k, v in (result.get("order") or {}).items()} or None
            new, _o = label_lines(res["segments"], turns, order)
            names = {k: v.get("confirmed") or k for k, v in (result.get("voices") or {}).items()}
            new = [(t, names.get(sp, sp), x) for t, sp, x in new]
        rows = self.vault.load_glossary()
        transcript.replace_span(d, a, b, [transcript.Line(max(a, int(t)), sp, apply_glossary_line(x, rows)[0]) for t, sp, x in new])
        self.vault.backup(tp)
        write_in_place(tp, transcript.serialize(d))
        result["segments"] = transcript.splice_segments(result.get("segments"), a, b, res["segments"])
        write_json(sc_file, sc)
        self.log(f"Heard {fmt_ts(a)} again in {path.name}: {len(new)} line(s).")

    # ------------------------------------------------------------------ exports
    def export(self, kind):
        if not self.current:
            return
        self.save_current()
        d, stem = self.doc_now(), self.current.stem
        if kind == "anonymous":
            return AnonymousDialog(self, d, self.speaker_profiles(), stem).exec()
        duration = (((read_json(sidecar_path(self.current), {}) or {}).get("result") or {}).get("meta") or {}).get("duration")
        if kind == "docx":
            people = ", ".join(dict.fromkeys(ln.spk for ln in d.lines if ln.spk))
            data = docx(d.title or stem, transcript.paragraphs(d), [("Recording", self.current.name), ("Length", fmt_ts(duration) if duration else ""), ("Speakers", people)])
        else:
            data = (transcript.to_text(d) if kind == "txt" else transcript.to_srt(d, duration, self.segments)).encode("utf-8")
        self.save_export(stem, kind, data)

    def save_export(self, stem, ext, data: bytes) -> Path | None:
        names = {"docx": "Word document (*.docx)", "txt": "Text (*.txt)", "srt": "Subtitles (*.srt)", "csv": "Table (*.csv)"}
        where = self.settings.value("export_dir", "") or str(self.current.parent)
        f, _ = QFileDialog.getSaveFileName(self, "Export", str(Path(where) / f"{stem}.{ext}"), names[ext])
        if not f:
            return None
        try:
            Path(f).write_bytes(data)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Could not write that file. Is it open in Word?\n\n{e}")
            return None
        self.settings.setValue("export_dir", str(Path(f).parent))
        self.status.setText(f"Exported {Path(f).name}")
        return Path(f)

    # ------------------------------------------------------------------ player
    def show_player_msg(self, text):
        self.player_msg.setText(text)
        self.player_msg.show()

    def on_audio_ready(self, path, dur):
        if self.current and str(self.current) == path:
            self.slider.setRange(0, int(dur * 1000))
            self.tick(force=True)

    def on_audio_loaded(self, path, dur):
        if self.current and str(self.current) == path:
            self.slider.setRange(0, int(dur * 1000))

    def on_audio_failed(self, path, msg):
        if self.current and str(self.current) == path or not path:
            self.show_player_msg("This recording can't be played. The file may be damaged or incomplete. (Details in the technical log.)")
            tech_log(f"playback: {path}: {msg}")

    def playback_time(self):
        if self.current and self.engine.path == str(self.current) and (
                self.engine.playing or self.engine.position() > 0):
            return self.engine.position()
        return None

    def tick(self, force=False):
        e = self.engine
        if not (e.playing or force):
            return
        if e.ended:
            e.pause()
        pos, dur = e.position(), e.duration()
        if not self.slider.isSliderDown():
            self.slider.setValue(int(pos * 1000))
        if e.path:
            self.time_label.setText(f"{fmt_ts(pos)} / {fmt_ts(dur)}")
        self.b_play.setText("❚❚" if e.playing else "▶")
        self.editor.highlight_time(pos if e.path and (e.playing or pos > 0) else None,
                                   self.follow.isChecked() and e.playing)

    def toggle_play(self):
        if not self.current:
            return
        if not self.engine.playing and self.engine.position() > 1.5:
            self.engine.seek(self.engine.position() - 1.5)       # like a transcriber's pedal: start again a breath earlier
        self.engine.toggle()
        self.tick(force=True)

    def nudge(self, sec):
        self.engine.seek(self.engine.position() + sec)
        self.tick(force=True)

    def seek_play(self, sec: float):
        if self.current:
            self.engine.seek(sec)
            self.engine.play()
            self.tick(force=True)

    def play_current_line(self):
        b = self.editor.textCursor().block()
        t = self.editor._prev_ts(b)
        self.seek_play(t)

    # ------------------------------------------------------------------ glossary / vocab
    def add_gloss_row(self, a, b, save=True):
        was = self._loading
        self._loading = True
        r = self.gloss.rowCount()
        self.gloss.insertRow(r)
        self.gloss.setItem(r, 0, QTableWidgetItem(a))
        self.gloss.setItem(r, 1, QTableWidgetItem(b))
        self._loading = was
        if not a:
            self.gloss.editItem(self.gloss.item(r, 0))
        if save:
            self.save_glossary()

    def remove_gloss_rows(self):
        for r in sorted({i.row() for i in self.gloss.selectedIndexes()}, reverse=True):
            self.gloss.removeRow(r)
        self.save_glossary()

    def glossary_rows(self):
        out = []
        for r in range(self.gloss.rowCount()):
            a, b = self.gloss.item(r, 0), self.gloss.item(r, 1)
            if a and a.text().strip():
                out.append((a.text().strip(), b.text().strip() if b else ""))
        return out

    def save_glossary(self, *_):
        if self._loading or not self.vault:
            return
        self.vault.save_glossary(self.glossary_rows())

    def save_vocab(self):
        if self._loading or not self.vault:
            return
        self.vault.save_vocab(self.vocab.toPlainText().splitlines())

    def add_correction(self, heard: str):
        if not self.vault:
            return
        dlg = CorrectionDialog(self, heard)
        if dlg.exec() != QDialog.Accepted:
            return
        heard, right = dlg.heard.text().strip(), dlg.correct.text().strip()
        if not heard:
            return
        for r in range(self.gloss.rowCount()):        # replace an existing rule for the same word
            it = self.gloss.item(r, 0)
            if it and it.text().strip().lower() == heard.lower():
                self.gloss.item(r, 1).setText(right)
                break
        else:
            self.add_gloss_row(heard, right)
        self.save_glossary()
        if dlg.now.isChecked():
            self.apply_rows_to_editor([(heard, right)])
        self.status.setText(f"Glossary: “{heard}” → “{right}” saved.")

    def apply_rows_to_editor(self, rows):
        if not self.current or self.editor.isReadOnly():
            return 0
        new, n = apply_glossary(self.editor.toPlainText(), rows)
        if n:
            sb = self.editor.verticalScrollBar().value()
            pos = self.editor.textCursor().position()
            cur = self.editor.textCursor()
            cur.beginEditBlock()            # keeps Ctrl+Z working
            cur.select(QTextCursor.Document)
            cur.insertText(new)
            cur.endEditBlock()
            c = self.editor.textCursor()
            c.setPosition(min(pos, len(new)))
            self.editor.setTextCursor(c)
            self.editor.verticalScrollBar().setValue(sb)
            self.save_current()
        return n

    def add_vocab_word(self, word: str):
        items = self.vocab.toPlainText().splitlines()
        if word not in items:
            items.append(word)
            self.vocab.setPlainText("\n".join(i for i in items if i.strip()))
            self.save_vocab()
        self.status.setText(f"“{word}” added to vocabulary.")

    def apply_glossary_current(self):
        n = self.apply_rows_to_editor(self.glossary_rows())
        self.status.setText(f"Glossary applied: {n} replacement(s).")

    def apply_glossary_all(self):
        if not self.vault:
            return
        rows = self.glossary_rows()
        files = [transcript_path(p) for p in list_audio(self.vault.root) if has_transcript(p)]
        if not files or QMessageBox.question(
                self, "Apply to all", f"Apply the glossary to {len(files)} transcript(s)? "
                "A backup of each changed file is kept in .rangnge/backups.") != QMessageBox.Yes:
            return
        self.save_current()
        total = 0
        for f in files:
            new, n = apply_glossary(f.read_text(encoding="utf-8"), rows)
            if n:
                self.vault.backup(f)
                write_in_place(f, new)
                total += n
        if self.current:
            self.load_transcript()
        self.status.setText(f"Glossary applied to {len(files)} transcript(s): {total} replacement(s).")

    # ------------------------------------------------------------------ speakers
    def speaker_names(self):
        return [p["name"] for p in self.speaker_profiles()]

    def speaker_profiles(self):
        out = []
        for r in range(self.spk.rowCount()):
            it = self.spk.item(r, 1)
            if it and transcript.clean_name(it.text()):
                g = lambda c: (self.spk.item(r, c).text().strip() if self.spk.item(r, c) else "")
                col = self.spk.item(r, 4)
                out.append({"name": transcript.clean_name(it.text()), "role": g(2), "code": g(3),
                            "colour": col.data(Qt.UserRole) if col else SPEAKER_COLOURS[r % len(SPEAKER_COLOURS)]})
        return out

    def _renumber_speakers(self):
        was = self._loading
        self._loading = True
        for r in range(self.spk.rowCount()):
            it = QTableWidgetItem(f"Alt+{r + 1}" if r < 9 else "")
            it.setFlags(Qt.ItemIsEnabled)
            self.spk.setItem(r, 0, it)
        self._loading = was

    def _colour_item(self, colour):
        it = QTableWidgetItem("  ●  ")
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        it.setData(Qt.UserRole, colour)
        it.setForeground(QColor(colour))
        it.setToolTip("Double-click to change")
        return it

    def add_speaker_row(self, prof, save=True, edit=False):
        if isinstance(prof, str):
            prof = {"name": prof}
        was = self._loading
        self._loading = True
        r = self.spk.rowCount()
        self.spk.insertRow(r)
        self.spk.setItem(r, 1, QTableWidgetItem(prof.get("name", "")))
        self.spk.setItem(r, 2, QTableWidgetItem(prof.get("role", "")))
        self.spk.setItem(r, 3, QTableWidgetItem(prof.get("code", "")))
        self.spk.setItem(r, 4, self._colour_item(prof.get("colour") or SPEAKER_COLOURS[r % len(SPEAKER_COLOURS)]))
        self._renumber_speakers()
        self._loading = was
        if edit:
            self.spk.setCurrentCell(r, 1)
            self.spk.editItem(self.spk.item(r, 1))
        if save:
            self.save_speakers()

    def pick_speaker_colour(self, r, c):
        if c != 4:
            return
        from PySide6.QtWidgets import QColorDialog
        cur = QColor(self.spk.item(r, 4).data(Qt.UserRole))
        col = QColorDialog.getColor(cur, self, "Speaker colour")
        if col.isValid():
            self.spk.setItem(r, 4, self._colour_item(col.name()))
            self.save_speakers()

    def remove_speaker_rows(self):
        for r in sorted({i.row() for i in self.spk.selectedIndexes()}, reverse=True):
            self.spk.removeRow(r)
        self._renumber_speakers()
        self.save_speakers()

    def save_speakers(self, *_):
        if self._loading or not self.vault:
            return
        self.vault.save_profiles(self.speaker_profiles())
        self.editor.hl.rehighlight()

    def assign_speaker_index(self, i):
        names = self.speaker_names()
        if i < len(names):
            self.editor.assign_speaker(names[i])
        else:
            self.status.setText(f"No speaker {i + 1} yet — add people in the Speakers tab.")

    def new_speaker_for_line(self):
        name, ok = QInputDialog.getText(self, "New speaker", "Name (e.g. Pak Umbu, Ibu Rambu, Interviewer):")
        name = transcript.clean_name(name)
        if ok and name:
            if name not in self.speaker_names():
                self.add_speaker_row({"name": name})
            self.editor.assign_speaker(name)

    # -- detected voices ------------------------------------------------------
    def current_voices(self) -> dict:
        if not self.current:
            return {}
        sc = read_json(sidecar_path(self.current), {}) or {}
        return ((sc.get("result") or {}).get("voices")) or {}

    def update_banner(self):
        voices = self.current_voices()
        pending = [k for k, v in voices.items() if not v.get("confirmed")]
        auto = [v.get("confirmed") for v in voices.values() if v.get("auto")]
        if pending and self.current and has_transcript(self.current):
            sug = sum(1 for k in pending if voices[k].get("suggestion"))
            extra = f" · {sug} with a suggestion from the voice library" if sug else ""
            self.banner_text.setText(f"<b>{len(pending)} voice(s) to name</b> in this recording{extra}.")
            self.banner_btn.setText("Who is speaking?")
            self.banner.show()
        elif auto:
            self.banner_text.setText("Named automatically from the voice library: " + ", ".join(auto) +
                                     ". Check them while you listen.")
            self.banner_btn.setText("Review")
            self.banner.show()
        else:
            self.banner.hide()

    def open_voices_dialog(self):
        if not (self.current and self.vault):
            return
        voices = self.current_voices()
        if not voices:
            QMessageBox.information(self, APP_NAME, "No voices were detected for this recording yet.\n\n"
                                    "Use “Find speakers in this recording again” in the Speakers tab.")
            return
        lib_on = bool(self.vault.settings.get("voice_library"))
        dlg = VoicesDialog(self, voices, self.speaker_names(), lib_on, self.seek_play)
        if dlg.exec() != QDialog.Accepted:
            return
        mapping = dlg.result_map()
        if not mapping:
            return
        self.save_current()
        text = self.editor.toPlainText()
        lib = VoiceLibrary(self.vault.root) if lib_on else None
        text, _n = rename_speakers(text, {voices[k].get("confirmed") or k: name for k, (name, _r) in mapping.items()})
        for lab_, (name, remember) in mapping.items():
            voices[lab_]["confirmed"] = name
            voices[lab_].pop("auto", None)
            if name not in self.speaker_names():
                self.add_speaker_row({"name": name})
            if lib is not None and remember and voices[lab_].get("print"):
                lib.add(name, voices[lab_]["print"], self.current.name)
        sc_file = sidecar_path(self.current)
        sc = read_json(sc_file, {}) or {}
        sc.setdefault("result", {})["voices"] = voices
        write_json(sc_file, sc)
        self._replace_editor_text(text)
        self.update_banner()
        self.update_library_label()
        self.status.setText("Speakers named. Saved.")

    def _replace_editor_text(self, text):
        sb = self.editor.verticalScrollBar().value()
        cur = self.editor.textCursor()
        cur.beginEditBlock()
        cur.select(QTextCursor.Document)
        cur.insertText(text)
        cur.endEditBlock()
        self.editor.verticalScrollBar().setValue(sb)
        self.dirty = True
        self.save_current()

    def redetect_speakers(self):
        if not self.current or self.running:
            self.status.setText("Open a recording first (and wait for any running job).")
            return
        if not has_transcript(self.current):
            self.status.setText("Transcribe this recording first.")
            return
        if QMessageBox.question(
                self, "Find speakers again",
                "Rangnge will listen for voices again and give every line a speaker. The words, with your corrections, stay as "
                "they are.\n\nNames you gave the lines are replaced by Speaker 1, 2…; your current version is saved in "
                ".rangnge/backups first. Continue?") != QMessageBox.Yes:
            return
        self.enqueue([self.current], extra={"relabel_only": True})

    def on_library_toggle(self, on):
        self.cb_autoassign.setEnabled(bool(on))
        if self._loading or not self.vault:
            return
        if on and QMessageBox.question(
                self, "Voice library",
                "Rangnge will keep a voiceprint (192 numbers that describe a voice) for each person you "
                "name, in rangnge-voices.json in this folder.\n\nVoiceprints are biometric personal data. "
                "Only turn this on if the people recorded agreed (check your ethics consent form).\n\n"
                "Turn it on?") != QMessageBox.Yes:
            self._loading = True
            self.cb_library.setChecked(False)
            self._loading = False
            return
        self.vault.set_setting("voice_library", bool(on))
        self.update_library_label()

    def update_library_label(self):
        if not self.vault:
            return
        lib = VoiceLibrary(self.vault.root)
        if self.vault.settings.get("voice_library"):
            names = sorted(lib.people)
            self.lbl_library.setText(("Remembers: " + ", ".join(names)) if names else
                                     "On. Voices you confirm will be remembered from the next transcription.")
        else:
            self.lbl_library.setText("Off. Nothing about voices is stored." +
                                     (f" ({len(lib.people)} voice(s) still saved from before.)" if lib.people else ""))

    def forget_voice(self):
        if not self.vault:
            return
        lib = VoiceLibrary(self.vault.root)
        if not lib.people:
            self.status.setText("The voice library is empty.")
            return
        name, ok = QInputDialog.getItem(self, "Forget a voice", "Remove this person's voiceprints:",
                                        sorted(lib.people), 0, False)
        if ok and name:
            lib.forget(name)
            self.update_library_label()
            self.status.setText(f"{name}'s voiceprints were removed.")

    def on_doubt_toggle(self, v):
        self.settings.setValue("show_doubt", bool(v))
        self.editor.hl.show_doubt = bool(v)
        self.editor.hl.rehighlight()

    # ------------------------------------------------------------------ engine (cloud key)
    def on_engine_choice(self, *_):
        key = self.cb_engine.currentData()
        self.settings.setValue("engine", key)
        cloud_on = key != "local"
        self.key_row.setVisible(cloud_on)
        self.key_hint.setVisible(cloud_on)
        if cloud_on:
            self.key_edit.setText("")
            self.key_edit.setPlaceholderText("Key saved — paste a new one to replace it"
                                             if cloud.get_key(key) else "Paste your own OpenAI API key (sk-…)")

    def save_cloud_key(self):
        key = self.cb_engine.currentData()
        ok = cloud.set_key(key, self.key_edit.text().strip())
        self.key_edit.clear()
        self.on_engine_choice()
        self.status.setText("Key saved in Windows Credential Manager." if ok else
                            "Could not save the key on this computer.")

    # ------------------------------------------------------------------ model folder
    def set_model_dir(self, folder, save=True):
        folder = str(folder or "")
        if save:
            self.settings.setValue("model_dir", folder)
        self.model_dir = folder
        self.lbl_modeldir.setText(
            f"Using your own model folder:\n{folder}\n(the Accuracy and Run-on choices above are ignored)"
            if folder else "Downloaded automatically the first time (saved in the models folder).")
        self.b_clear_model.setEnabled(bool(folder))

    def choose_model_dir(self):
        repo = CPU_REPOS.get(self.cb_model.currentData(), CPU_REPOS["large-v3-turbo"])
        url = f"https://huggingface.co/{repo}/tree/main"
        box = QMessageBox(self)
        box.setWindowTitle("Use a model folder")
        box.setTextFormat(Qt.RichText)
        box.setText(
            "If the automatic download keeps failing, download the model in your browser:<br><br>"
            f"1. Open <a href='{url}'>{url}</a><br>"
            "2. Download these files (click each, then the download arrow):<br>"
            f"&nbsp;&nbsp;&nbsp;<b>{', '.join(MODEL_FILES).replace('.*', ' (.json or .txt)')}</b><br>"
            "3. Put them together in one new folder, e.g. Documents\\Rangnge model.<br>"
            "4. Press <b>Choose folder</b> and select that folder.")
        box.setTextInteractionFlags(Qt.TextBrowserInteraction)
        choose = box.addButton("Choose folder…", QMessageBox.AcceptRole)
        box.addButton("Open download page", QMessageBox.HelpRole).clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(url)))
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is not choose:
            return False
        d = QFileDialog.getExistingDirectory(self, "Choose the folder with model.bin", str(Path.home()))
        if not d:
            return False
        found = valid_model_dir(d)
        if not found:
            QMessageBox.warning(self, APP_NAME, "That folder doesn't contain a complete model.\n\n"
                                "It needs at least model.bin, config.json, tokenizer.json and vocabulary.json (or .txt).")
            return False
        self.set_model_dir(str(found))
        self.log(f"Model folder set: {found}")
        return True

    # ------------------------------------------------------------------ performance
    def on_cpu_limit(self, v):
        pct = v * 10
        self.settings.setValue("cpu_percent", pct)
        import os
        n = os.cpu_count() or 1
        self.cpu_value.setText(f"{pct}%")
        mood = ("comfortable for other work" if pct <= 40 else
                "some room for other work" if pct <= 70 else "fastest; the laptop may feel busy")
        self.cpu_hint.setText(f"About {threads_for(pct)} of {n} processor cores · {mood}.")
        self.monitor.set_low_priority(pct <= 50)

    def sample_system(self):
        d = self.monitor.sample()
        if "cpu_all" in d:
            self.chart_cpu.push(d["cpu_app"], d["cpu_all"],
                                f"Rangnge {d['cpu_app']:.0f}% · total {d['cpu_all']:.0f}%")
            ram_pct = 100 * d["ram_used"] / d["ram_total"]
            self.chart_ram.push(100 * d["ram_app"] / d["ram_total"], ram_pct,
                                f"Rangnge {d['ram_app']:.1f} GB · {d['ram_used']:.1f} of {d['ram_total']:.0f} GB")
        else:
            self.chart_cpu.text = self.chart_ram.text = "not available"
        if "gpu_all" in d:
            self.chart_gpu.push(d["gpu_app"], d["gpu_all"],
                                f"Rangnge {d['gpu_app']:.0f}% · total {d['gpu_all']:.0f}%")
        else:
            self.chart_gpu.text = "not available"
            self.chart_gpu.update()

    # ------------------------------------------------------------------ modes
    def set_mode(self, mode):
        engine = mode != "local"
        self.settings.setValue("mode", "engine" if engine else "local")
        self.modes.setCurrentIndex(0 if engine else 1)
        self.b_mode_engine.setChecked(engine)
        self.b_mode_local.setChecked(not engine)
        for w in self.local_widgets:
            w.setVisible(not engine)
        if engine:
            self.engine_view.refresh()

    # ------------------------------------------------------------------ jobs
    def opts(self):
        return {"vault": str(self.vault.root) if self.vault else "", "model": self.cb_model.currentData(),
                "model_dir": self.model_dir, "cpu_percent": self.cpu_slider.value() * 10,
                "device": self.cb_device.currentData(), "language": self.cb_lang.currentData(),
                "engine": self.cb_engine.currentData(), "diarize": self.cb_diarize.isChecked(),
                "num_speakers": self.cb_nspk.currentData()}

    def transcribe_current(self):
        if self.current:
            self.enqueue([self.current], confirm_overwrite=True)
        else:
            self.status.setText("Select a recording first.")

    def transcribe_all_new(self):
        if not self.vault:
            return
        files = list_audio(self.vault.root, only_new=True)
        if not files:
            QMessageBox.information(self, APP_NAME, "Every recording in this folder already has a transcript.")
            return
        if QMessageBox.question(self, "Transcribe all new",
                                f"Transcribe {len(files)} recording(s) without a transcript?\n"
                                "You can keep working while it runs.") == QMessageBox.Yes:
            self.enqueue(files)

    def enqueue(self, files, confirm_overwrite=False, extra=None):
        if not self.vault:
            return
        if confirm_overwrite and len(files) == 1 and has_transcript(files[0]):
            if QMessageBox.question(self, "Transcribe again?",
                                    f"“{files[0].name}” already has a transcript. Transcribe it again?\n"
                                    "Your current version (with any edits) is kept in .rangnge/backups.") \
                    != QMessageBox.Yes:
                return
        if self.cb_engine.currentData() != "local" and not cloud.get_key(self.cb_engine.currentData()) \
                and not (extra or {}).get("relabel_only") and not (extra or {}).get("span"):
            QMessageBox.information(self, APP_NAME, "Add your own API key in Settings → Who does the "
                                    "listening, or switch back to “This computer”.")
            return
        if not self.save_current():
            return
        busy = {str(p) for p, _ in self.queue} | ({str(self.running)} if self.running else set())
        for f in files:
            if str(f) not in busy:
                self.queue.append((f, dict(extra or {})))
        self.next_job()

    def next_job(self):
        if self.running or not self.queue:
            self._set_busy(bool(self.running))
            return
        path, extra = self.queue.pop(0)
        self.running = path
        self.job_t = None
        self._set_busy(True)
        o = self.opts()
        if extra.get("from_order"):
            o["engine"] = "local"          # an engine order always uses this computer's free engine
            self.order_jobs[str(path)] = extra["from_order"]
        o.update(extra)
        self.log(f"{'Order: ' if extra.get('from_order') else ''}Transcribing {path.name} …")
        if self.running == self.current:
            self._loading = True
            self.quiet_job = bool(extra.get("relabel_only") or extra.get("span"))
            if not self.quiet_job:
                self.editor.setPlainText("")
            self._loading = False
            self.editor.setReadOnly(True)
        self.startJob.emit(str(path), o)

    def _set_busy(self, busy):
        self.b_cancel.setEnabled(busy)
        self.prog.setVisible(busy)
        if not busy:
            self.status.setText("Ready.")

    def cancel_jobs(self):
        for p, x in self.queue:
            if x.get("from_order"):
                self.engine_view.job_done(x["from_order"], False, "cancelled")
        self.queue.clear()
        self.worker.cancel = True
        self.status.setText("Stopping after the current sentence…")

    @Slot(str, float, str, float)
    def on_progress(self, audio, frac, line, secs):
        name = Path(audio).name
        if audio in self.order_jobs:
            self.engine_view.job_progress(audio, frac, line)
        left = f" · {len(self.queue)} more in queue" if self.queue else ""
        if frac < 0:
            self.prog.setRange(0, 0)
            self.status.setText(f"Preparing {name}…{left}")
            return
        now = time.time()
        if self.job_t is None:
            self.job_t = (now, secs)
        eta = ""
        t0, s0 = self.job_t
        if now - t0 > 3 and secs > s0:
            speed = (secs - s0) / (now - t0)
            total = secs / frac if frac > 0 else 0
            remain = max(0, total - secs) / speed if speed > 0 else 0
            eta = f" · about {max(1, round(remain / 60))} min left"
            self.speed_lbl.setText(f"Speed: {speed:.1f}× real time — one minute of audio takes about "
                                   f"{60 / speed:.0f} seconds.")
        self.prog.setRange(0, 1000)
        self.prog.setValue(int(frac * 1000))
        self.status.setText(f"Transcribing {name} — {frac * 100:.0f}%{eta}{left}")
        if line and not self.quiet_job and self.current and str(self.current) == audio:
            self._loading = True
            self.editor.appendPlainText(line)
            self._loading = False

    @Slot(str, str, int, int)
    def on_done(self, audio, tp, n, pending):
        extra = f" ({n} glossary correction(s) applied)" if n else ""
        voices = f" · {pending} voice(s) to name" if pending else ""
        self.log(f"Finished {Path(audio).name}{extra}{voices}")
        oid = self.order_jobs.pop(audio, None)
        self._finish(audio)
        if oid:
            self.engine_view.job_done(oid, True)

    @Slot(str, str)
    def on_failed(self, audio, msg):
        oid = self.order_jobs.pop(audio, None)
        if oid:
            self.engine_view.job_done(oid, False, msg)
        if msg == "cancelled":
            self.log(f"Stopped {Path(audio).name} (the part done so far is saved and will be resumed)")
        elif msg.startswith("network|"):
            pending = ([] if oid else [Path(audio)]) + [p for p, x in self.queue if not x.get("from_order")]
            for _p, x in self.queue:
                if x.get("from_order"):
                    self.engine_view.job_done(x["from_order"], False, "cancelled")
            self.queue = []
            self._finish(audio)
            self.log("The model could not be downloaded, so nothing was transcribed.")
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Model download failed")
            head, _, rest = msg.split("|", 1)[1].partition("\n\n")
            box.setText(head)
            box.setInformativeText(rest)
            again = box.addButton("Try again", QMessageBox.AcceptRole)
            folder = box.addButton("Use model folder…", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Close)
            box.exec()
            if box.clickedButton() is again or (box.clickedButton() is folder and self.choose_model_dir()):
                self.enqueue(pending)
            return
        else:
            self.log(f"Could not transcribe {Path(audio).name}. (Details in the technical log.)")
            if not oid:
                kind, _, text = msg.partition("|")
                QMessageBox.warning(self, APP_NAME, text if kind != "error" else
                                    f"Could not transcribe {Path(audio).name}:\n\n{text}\n\n"
                                    "Use Activity → Open technical log to see the details.")
        self._finish(audio)

    def _finish(self, audio):
        self.running = None
        if self.current and str(self.current) == audio:
            self.load_transcript()
        idx = self.fs.index(audio)
        if idx.isValid():
            self.fs.dataChanged.emit(idx, idx, [Qt.DecorationRole])
        self.update_counts()
        self.next_job()

    def log(self, msg):
        msg = msg.rstrip()
        if "Traceback (most recent call last)" in msg:
            tech_log(msg)
            return
        self.activity.appendPlainText(f"{datetime.now():%H:%M}   {msg}")

    def closeEvent(self, e):
        if self.running and QMessageBox.question(
                self, APP_NAME, "A transcription is still running. Quit anyway?") != QMessageBox.Yes:
            e.ignore()
            return
        if not self.save_current() and QMessageBox.question(
                self, APP_NAME, "Your latest changes could not be saved. Quit anyway?") != QMessageBox.Yes:
            e.ignore()
            return
        self.engine.pause()
        self.worker.cancel = True
        self.thread.quit()
        self.thread.wait(3000)
        e.accept()


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    from PySide6.QtGui import QFontDatabase
    fonts = Path(resource("fonts"))
    if fonts.is_dir():
        for f in fonts.glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
