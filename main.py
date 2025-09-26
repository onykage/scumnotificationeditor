
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, asdict
from typing import List, Optional, Union

from PySide6.QtCore import Qt, QRegularExpression, QSize
from PySide6.QtGui import QColor, QIcon, QPixmap, QSyntaxHighlighter, QTextCharFormat, QFont
from PySide6.QtWidgets import (
    QApplication, QWidget, QMainWindow, QLabel, QComboBox, QCheckBox,
    QLineEdit, QPushButton, QTextEdit, QFileDialog, QSplitter, QPlainTextEdit,
    QVBoxLayout, QHBoxLayout, QFormLayout, QSlider, QSpinBox, QMessageBox
)

APP_NAME = "SCUM Notification Editor"
DEFAULT_JSON_FILE = "notifications.json"


@dataclass
class NotificationEntry:
    day: Optional[str] = None
    time: Optional[Union[str, List[str]]] = None
    duration: Optional[str] = None
    color: Optional[str] = None
    wait: Optional[str] = None
    message: str = ""


class JsonHighlighter(QSyntaxHighlighter):
    """Very small JSON syntax highlighter for the preview pane."""
    def __init__(self, parent):
        super().__init__(parent)
        self.rules: List[tuple[QRegularExpression, QTextCharFormat]] = []

        # braces
        brace_format = QTextCharFormat()
        brace_format.setForeground(QColor("#999"))
        for ch in [r"\{", r"\}", r"\[", r"\]", r"\:", r","]:
            self.rules.append((QRegularExpression(ch), brace_format))

        # keys
        key_format = QTextCharFormat()
        key_format.setForeground(QColor("#007acc"))
        key_format.setFontWeight(QFont.Bold)
        self.rules.append((QRegularExpression(r'"[^"]*"\s*:'), key_format))

        # strings
        str_format = QTextCharFormat()
        str_format.setForeground(QColor("#22863a"))
        self.rules.append((QRegularExpression(r'"\s*[^"]*\s*"'), str_format))

        # numbers
        num_format = QTextCharFormat()
        num_format.setForeground(QColor("#b58900"))
        self.rules.append((QRegularExpression(r'\b[-+]?(?:\d*\.)?\d+\b'), num_format))

        # booleans/null
        bool_format = QTextCharFormat()
        bool_format.setForeground(QColor("#d73a49"))
        self.rules.append((QRegularExpression(r'\b(true|false|null)\b'), bool_format))

    def highlightBlock(self, text: str) -> None:
        for rx, fmt in self.rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(960, 620)
        self.setWindowIcon(QIcon.fromTheme("preferences-system"))
        # Left: form; Right: preview
        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)
	

        # ---- Left Form Panel ----
        form_wrap = QWidget()
        form_layout = QVBoxLayout(form_wrap)
        form = QFormLayout()
        form_layout.addLayout(form)

        # field1: Day (select)
        self.day_combo = QComboBox()
        self.day_combo.addItems(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Weekend"])
        form.addRow("Day", self.day_combo)

        # field2: Everyday checkbox
        everyday_row = QHBoxLayout()
        self.everyday_cb = QCheckBox("Everyday")
        self.everyday_cb.toggled.connect(self.on_everyday_toggled)
        everyday_row.addWidget(self.everyday_cb)
        everyday_row.addStretch(1)
        form.addRow("", everyday_row)

        # field3: Time (text)
        self.time_edit = QLineEdit()
        self.time_edit.setPlaceholderText('"6:00"   or   6:00,12:00,18:00,0:00   or   10:00-12:00')
        form.addRow("Time", self.time_edit)

        # field4: Duration (slider 1-30) with numeric display
        dur_row = QHBoxLayout()
        self.duration_slider = QSlider(Qt.Horizontal)
        self.duration_slider.setRange(1, 30)
        self.duration_slider.setValue(5)
        self.duration_val = QSpinBox()
        self.duration_val.setRange(1, 30)
        self.duration_val.setValue(5)
        self.duration_slider.valueChanged.connect(self.duration_val.setValue)
        self.duration_val.valueChanged.connect(self.duration_slider.setValue)
        dur_row.addWidget(self.duration_slider, 1)
        dur_row.addWidget(self.duration_val)
        form.addRow("Duration (sec)", dur_row)

        # field5: Color (text + picker button)
        color_row = QHBoxLayout()
        self.color_edit = QLineEdit()
        self.color_edit.setPlaceholderText('R-G-B (e.g., 255-255-255)')
        self.pick_btn = QPushButton("Pick…")
        self.pick_btn.clicked.connect(self.pick_color)
        color_row.addWidget(self.color_edit, 1)
        color_row.addWidget(self.pick_btn)
        form.addRow("Color", color_row)

        # field6: Wait (slider 1-9) with numeric display
        wait_row = QHBoxLayout()
        self.wait_slider = QSlider(Qt.Horizontal)
        self.wait_slider.setRange(1, 9)
        self.wait_slider.setValue(1)
        self.wait_val = QSpinBox()
        self.wait_val.setRange(1, 9)
        self.wait_val.setValue(1)
        self.wait_slider.valueChanged.connect(self.wait_val.setValue)
        self.wait_val.valueChanged.connect(self.wait_slider.setValue)
        wait_row.addWidget(self.wait_slider, 1)
        wait_row.addWidget(self.wait_val)
        form.addRow("Wait (min)", wait_row)

        # field7: Message (textarea 300 max)
        self.message_edit = QTextEdit()
        self.message_edit.setPlaceholderText("Your message (max 300 chars)…")
        self.message_edit.textChanged.connect(self.enforce_message_limit)
        form.addRow("Message", self.message_edit)

        self.char_note = QLabel("Max 300 chars. Placeholders:  #NumPlayers  #Date  #Time")
        self.char_note.setStyleSheet("color:#666; font-size:12px;")
        form_layout.addWidget(self.char_note)

        # Buttons: Clear (left) & Add (right)
        btn_row = QHBoxLayout()
        self.clear_btn = QPushButton("Clear")
        self.add_btn = QPushButton("Add")
        self.clear_btn.clicked.connect(self.clear_form)
        self.add_btn.clicked.connect(self.add_entry)
        btn_row.addWidget(self.clear_btn, 0, Qt.AlignLeft)
        btn_row.addStretch(1)
        btn_row.addWidget(self.add_btn, 0, Qt.AlignRight)
        form_layout.addLayout(btn_row)

        # Lower-left logo with tooltip
        logo = QLabel()
        logo.setPixmap(QPixmap(os.path.join(os.path.dirname(__file__), "assets", "ui_logo.png")).scaledToWidth(96, Qt.SmoothTransformation))
        logo.setToolTip("Made with ❤️ by ChatGPT")
        logo.setMinimumSize(QSize(96, 96))
        form_layout.addStretch(1)
        form_layout.addWidget(logo, 0, Qt.AlignLeft | Qt.AlignBottom)

        splitter.addWidget(form_wrap)

        # ---- Right Preview Panel ----
        preview_wrap = QWidget()
        pv_layout = QVBoxLayout(preview_wrap)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(False)  # allow editing before Save
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.highlighter = JsonHighlighter(self.preview.document())
        pv_layout.addWidget(self.preview, 1)

        save_row = QHBoxLayout()
        self.save_btn = QPushButton("Save JSON…")
        self.save_btn.clicked.connect(self.save_json_as)
        save_row.addStretch(1)
        save_row.addWidget(self.save_btn)
        pv_layout.addLayout(save_row)

        splitter.addWidget(preview_wrap)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        # Load existing JSON if present
        self.refresh_preview()

    # ---- Helpers ----
    # Add this below your other methods
    def clear_form(self):
        self.day_combo.setCurrentIndex(0)
        self.everyday_cb.setChecked(False)
        self.time_edit.clear()
        self.duration_slider.setValue(5)
        self.duration_val.setValue(5)
        self.color_edit.clear()
        self.wait_slider.setValue(1)
        self.wait_val.setValue(1)
        self.message_edit.clear()
        
    def on_everyday_toggled(self, checked: bool):
        self.day_combo.setEnabled(not checked)

    def enforce_message_limit(self):
        text = self.message_edit.toPlainText()
        if len(text) > 300:
            self.message_edit.blockSignals(True)
            self.message_edit.setPlainText(text[:300])
            self.message_edit.blockSignals(False)
            cursor = self.message_edit.textCursor()
            cursor.movePosition(cursor.End)
            self.message_edit.setTextCursor(cursor)
        self.char_note.setText(f"Max 300 chars. ({len(self.message_edit.toPlainText())}/300) Placeholders:  #NumPlayers  #Date  #Time")

    def pick_color(self):
        color = QColor(255, 255, 255)
        chosen = QColor(color)
        chosen = QColorDialogHelper.getColor(self, initial=self.color_edit.text())
        if chosen is not None:
            self.color_edit.setText(f"{chosen.red()}-{chosen.green()}-{chosen.blue()}")

    def build_entry(self) -> NotificationEntry:
        day = "Everyday" if self.everyday_cb.isChecked() else self.day_combo.currentText()

        # Time parsing: if user types commas, convert to list; else string
        raw_time = self.time_edit.text().strip()
        time_val: Optional[Union[str, List[str]]] = None
        if raw_time:
            if "," in raw_time:
                time_val = [t.strip() for t in raw_time.split(",") if t.strip()]
            else:
                time_val = raw_time

        entry = NotificationEntry(
            day=day if day else None,
            time=time_val,
            duration=str(self.duration_val.value()) if self.duration_val.value() else None,
            color=self.color_edit.text().strip() or None,
            wait=str(self.wait_val.value()) if self.wait_val.value() else None,
            message=self.message_edit.toPlainText().strip()
        )
        return entry

    def add_entry(self):
        entry = self.build_entry()
        if not entry.message:
            QMessageBox.warning(self, "Missing message", "Please enter a message (max 300 chars).")
            return

        data = self._load_json_file(DEFAULT_JSON_FILE)
        if "Notifications" not in data or not isinstance(data["Notifications"], list):
            data["Notifications"] = []
        # Convert dataclass to dict and drop None values
        d = {k: v for k, v in asdict(entry).items() if v not in (None, "", [])}
        data["Notifications"].append(d)
        self._write_json_file(DEFAULT_JSON_FILE, data)
        self.refresh_preview()
        QMessageBox.information(self, "Added", "Notification added to notifications.json")

    def refresh_preview(self):
        data = self._load_json_file(DEFAULT_JSON_FILE, create_if_missing=True)
        pretty = json.dumps(data, indent=2, ensure_ascii=False)
        self.preview.setPlainText(pretty)

    def save_json_as(self):
        # Start in Desktop by default
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        try:
            os.makedirs(desktop, exist_ok=True)
        except Exception:
            pass
        path, _ = QFileDialog.getSaveFileName(self, "Save notifications.json As", os.path.join(desktop, "notifications.json"), "JSON (*.json)")
        if not path:
            return
        try:
            # Save current preview text
            content = self.preview.toPlainText()
            parsed = json.loads(content)  # validate before writing
            self._write_json_file(path, parsed)
            QMessageBox.information(self, "Saved", f"Saved to:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Save failed", str(e))

    # ---- Low-level file helpers ----

    def _load_json_file(self, path: str, create_if_missing: bool = False):
        if not os.path.exists(path):
            if create_if_missing:
                return {"Notifications": []}
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            # If corrupt, start over but keep backup
            try:
                os.replace(path, path + ".bak")
            except Exception:
                pass
            return {"Notifications": []}

    def _write_json_file(self, path: str, data: dict):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


class QColorDialogHelper:
    @staticmethod
    def getColor(parent: QWidget, initial: Optional[str] = None) -> Optional[QColor]:
        from PySide6.QtWidgets import QColorDialog
        init = QColor(255, 255, 255)
        if initial:
            parts = initial.split("-")
            if len(parts) == 3 and all(p.isdigit() for p in parts):
                r, g, b = [int(p) for p in parts]
                init = QColor(r, g, b)
        color = QColorDialog.getColor(init, parent, "Pick Color", QColorDialog.ShowAlphaChannel)
        if color.isValid():
            return color
        return None


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
