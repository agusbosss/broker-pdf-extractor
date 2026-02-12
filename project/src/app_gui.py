import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from balanz_extractor import extract_balanz_pdf, write_xlsx
from utils_paths import get_log_path, resolve_output_dir


def _truncate_middle(text: str, max_len: int = 90) -> str:
    if len(text) <= max_len:
        return text
    keep = (max_len - 3) // 2
    return f"{text[:keep]}...{text[-keep:]}"


class DropZone(QFrame):
    file_dropped = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setProperty("dragActive", False)
        self.setAutoFillBackground(False)

        self.setMinimumHeight(170)
        self.setMaximumHeight(210)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignCenter)

        self.title_label = QLabel("Solta el PDF acá")
        self.title_label.setObjectName("dropTitle")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setStyleSheet("background: transparent;")

        self.sub_label = QLabel("Solo .pdf - Resumen de cuenta (Balanz)")
        self.sub_label.setObjectName("dropSub")
        self.sub_label.setAlignment(Qt.AlignCenter)
        self.sub_label.setWordWrap(True)
        self.sub_label.setStyleSheet("background: transparent;")

        self.path_label = QLabel("")
        self.path_label.setObjectName("dropPath")
        self.path_label.setAlignment(Qt.AlignCenter)
        self.path_label.setWordWrap(True)
        self.path_label.setStyleSheet("background: transparent;")

        layout.addWidget(self.title_label)
        layout.addWidget(self.sub_label)
        layout.addWidget(self.path_label)

    def set_file_info(self, filename: str, full_path: str) -> None:
        self.title_label.setText(f"{chr(10003)} {filename}")
        self.sub_label.setText("Listo para procesar")
        self.path_label.setText(_truncate_middle(full_path, 96))

    def reset_prompt(self) -> None:
        self.title_label.setText("Solta el PDF aca")
        self.sub_label.setText("Solo .pdf - Resumen de cuenta (Balanz)")
        self.path_label.setText("")

    def _refresh_style(self) -> None:
        for widget in (self, self.title_label, self.sub_label, self.path_label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def _set_drag_active(self, active: bool) -> None:
        self.setProperty("dragActive", active)
        self.title_label.setProperty("dragActive", active)
        self.sub_label.setProperty("dragActive", active)
        self.path_label.setProperty("dragActive", active)
        self._refresh_style()

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if len(urls) == 1 and urls[0].isLocalFile() and urls[0].toLocalFile().lower().endswith(".pdf"):
                self._set_drag_active(True)
                event.acceptProposedAction()
                return
        self._set_drag_active(False)
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # type: ignore[override]
        self._set_drag_active(False)
        event.accept()

    def dropEvent(self, event) -> None:  # type: ignore[override]
        self._set_drag_active(False)

        if not event.mimeData().hasUrls():
            event.ignore()
            return

        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            QMessageBox.warning(self, "Archivo invalido", "Solo se permite un archivo PDF.")
            event.ignore()
            return

        path = urls[0].toLocalFile()
        if not path.lower().endswith(".pdf"):
            QMessageBox.warning(self, "Archivo invalido", "Solo se aceptan archivos .pdf")
            event.ignore()
            return

        self.file_dropped.emit(path)
        event.acceptProposedAction()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Broker PDF Extractor (MVP)")
        self.resize(780, 480)

        self.selected_pdf: Optional[Path] = None
        self.generated_file: Optional[Path] = None
        self.logger = self._build_logger()

        self.broker_handlers: Dict[str, Callable[[str], Tuple[object, object, dict]]] = {
            "Balanz": extract_balanz_pdf,
        }

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        broker_row = QHBoxLayout()
        broker_row.setSpacing(10)
        broker_label = QLabel("Broker")
        self.broker_combo = QComboBox()
        self.broker_combo.setFixedWidth(280)
        self.broker_combo.addItems(list(self.broker_handlers.keys()))
        broker_row.addWidget(broker_label)
        broker_row.addWidget(self.broker_combo)
        broker_row.addStretch(1)
        layout.addLayout(broker_row)

        self.drop_zone = DropZone()
        self.drop_zone.file_dropped.connect(self.set_pdf_path)
        layout.addWidget(self.drop_zone)

        button_row = QHBoxLayout()
        self.select_btn = QPushButton("Seleccionar PDF...")
        self.select_btn.setMinimumHeight(40)
        self.select_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.select_btn.clicked.connect(self.pick_pdf)

        self.process_btn = QPushButton("Procesar")
        self.process_btn.setObjectName("primaryBtn")
        self.process_btn.setMinimumHeight(40)
        self.process_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.process_btn.setEnabled(False)
        self.process_btn.clicked.connect(self.process_pdf)

        self.open_btn = QPushButton("Abrir archivo")
        self.open_btn.setMinimumHeight(40)
        self.open_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self.open_generated)

        button_row.addWidget(self.select_btn, 1)
        button_row.addWidget(self.process_btn, 1)
        button_row.addWidget(self.open_btn, 1)
        layout.addLayout(button_row)

        layout.addStretch(1)
        self.setCentralWidget(root)
        status = self.statusBar()
        status.showMessage("Listo")

    def _build_logger(self) -> logging.Logger:
        out_dir, _, _ = resolve_output_dir()
        log_path = get_log_path(out_dir)

        logger = logging.getLogger("broker_pdf_extractor")
        logger.setLevel(logging.INFO)
        logger.handlers.clear()

        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        return logger

    def set_status(self, msg: str) -> None:
        self.statusBar().showMessage(msg)

    def set_pdf_path(self, path: str) -> None:
        p = Path(path)
        if p.suffix.lower() != ".pdf":
            QMessageBox.warning(self, "Archivo invalido", "Solo se aceptan archivos .pdf")
            return
        self.selected_pdf = p
        self.generated_file = None
        self.open_btn.setEnabled(False)
        self.process_btn.setEnabled(True)
        self.drop_zone.set_file_info(p.name, str(p))
        self.set_status("Listo para procesar")

    def pick_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Seleccionar PDF", "", "PDF files (*.pdf)")
        if not path:
            return
        self.set_pdf_path(path)

    def _build_output_name(self, meta: dict) -> str:
        report_date = str(meta.get("report_date", "")).replace("-", "")
        comitente = str(meta.get("comitente", "")).strip()
        comitente = re.sub(r"[^A-Za-z0-9_-]", "", comitente)

        if report_date and comitente:
            return f"balanz_extract_{report_date}_{comitente}.xlsx"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"balanz_extract_{ts}.xlsx"

    def process_pdf(self) -> None:
        if not self.selected_pdf:
            QMessageBox.warning(self, "Falta PDF", "Selecciona un PDF antes de procesar.")
            return

        broker = self.broker_combo.currentText()
        handler = self.broker_handlers.get(broker)
        if handler is None:
            QMessageBox.critical(self, "Broker invalido", f"No hay handler para broker: {broker}")
            return

        self.set_status("Procesando...")
        QApplication.processEvents()

        try:
            self.logger.info("pdf=%s broker=%s", str(self.selected_pdf), broker)
            positions_df, summary_df, meta = handler(str(self.selected_pdf))

            output_dir, used_fallback, fallback_msg = resolve_output_dir()
            out_name = self._build_output_name(meta)
            out_path = output_dir / out_name

            write_xlsx(positions_df, summary_df, out_path)

            self.generated_file = out_path
            self.open_btn.setEnabled(True)

            self.logger.info("positions_count=%s", len(positions_df))
            for warning in meta.get("warnings", []):
                self.logger.warning(warning)

            status_msg = f"OK: generado {out_path.name}"
            if used_fallback and fallback_msg:
                status_msg = f"{status_msg}. {fallback_msg}"
            self.set_status(status_msg)

        except ValueError as exc:
            self.logger.exception("error de validacion")
            self.set_status(f"Error: {exc}")
            QMessageBox.critical(self, "Error", str(exc))
        except Exception as exc:
            self.logger.exception("error no controlado")
            msg = f"Error inesperado: {exc}"
            self.set_status(msg)
            QMessageBox.critical(self, "Error", msg)

    def open_generated(self) -> None:
        if not self.generated_file:
            return
        try:
            os.startfile(str(self.generated_file))
        except Exception:
            QMessageBox.information(self, "Archivo generado", f"No pude abrir automaticamente.\n\n{self.generated_file}")


def apply_global_styles(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(
        """
QWidget {
  background: #121212;
  color: #EAEAEA;
  font-size: 13px;
}
QLabel {
  background: transparent;
}
QComboBox, QPushButton {
  padding: 8px 10px;
  border-radius: 8px;
  background: #1B1B1B;
  border: 1px solid #2A2A2A;
}
QPushButton:disabled {
  color: #666666;
  background: #141414;
  border: 1px solid #202020;
}
#dropZone {
  background: #171717;
  border: 1px dashed #3A3A3A;
  border-radius: 16px;
}
#dropTitle { color: #EAEAEA; font-size: 16px; font-weight: 600; }
#dropSub   { color: #BDBDBD; font-size: 13px; }
#dropPath  { color: #8F8F8F; font-size: 12px; }
#primaryBtn {
  background: #2B6DE9;
  border: 1px solid #2B6DE9;
}
#primaryBtn:hover { background: #3276F0; }
#primaryBtn:pressed { background: #245DD0; }
#primaryBtn:disabled {
  background: #1A2A45;
  border: 1px solid #1A2A45;
  color: #8AAAE5;
}
#dropZone[dragActive="true"] {
  background: #1E2320;
  border: 1px dashed #42B883;
}
#dropTitle[dragActive="true"] { color: #DFF7E9; }
#dropSub[dragActive="true"] { color: #BFEBD0; }
QStatusBar {
  color: #BDBDBD;
  border-top: 1px solid #222222;
  padding-top: 6px;
}
"""
    )


def main() -> None:
    app = QApplication(sys.argv)
    apply_global_styles(app)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
