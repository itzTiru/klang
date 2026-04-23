"""Klang GUI: a 3-click wizard (detect, configure, verify).

The heavy lifting (parsing /proc/asound, rendering WirePlumber config,
orchestrating pw-cat) lives in klang.core; this module is a thin Qt shell.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from klang.core.detect import detect_dacs
from klang.core.models import Dac
from klang.core.pipewire import (
    NoPlaybackFormatError,
    collect_graph_rates,
    config_path,
    graph_config_path,
    render_config,
    render_graph_config,
)
from klang.core.verify import (
    HwParams,
    VerifyResult,
    check_bit_perfect,
    find_sink_node_name,
    generate_sine_wav,
    hw_params_path,
    parse_hw_params,
    profile_hint,
)


@dataclass
class _VerifyOutcome:
    result: VerifyResult
    stderr: str
    target: str | None


def _run_verify(dac: Dac, rate: int, duration: float = 2.0) -> _VerifyOutcome:
    """Blocking verify: generate tone, play via pw-cat, poll hw_params."""
    wav = generate_sine_wav(rate=rate, duration=duration)
    hw_file = hw_params_path(dac.card_index)
    target_node = find_sink_node_name(dac.name)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav)
        tmp_path = Path(tmp.name)

    actual: HwParams | None = None
    cmd = ["pw-cat", "--playback"]
    if target_node is not None:
        cmd += ["--target", target_node]
    cmd += [str(tmp_path)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + min(duration, 5.0)
        while time.monotonic() < deadline:
            time.sleep(0.2)
            if hw_file.exists():
                parsed = parse_hw_params(hw_file.read_text())
                if parsed is not None:
                    actual = parsed
                    break
            if proc.poll() is not None:
                break
        try:
            proc.wait(timeout=duration + 2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    finally:
        tmp_path.unlink(missing_ok=True)

    stderr = (proc.stderr.read().decode(errors="replace") if proc.stderr else "").strip()
    return _VerifyOutcome(
        result=check_bit_perfect(expected_rate=rate, actual=actual),
        stderr=stderr,
        target=target_node,
    )


def _build_window():
    from PySide6.QtCore import QObject, QThread, Signal
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QHBoxLayout,
        QLabel,
        QMainWindow,
        QPlainTextEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    class VerifyWorker(QObject):
        done = Signal(object)

        def __init__(self, dac: Dac, rate: int) -> None:
            super().__init__()
            self._dac = dac
            self._rate = rate

        def run(self) -> None:
            self.done.emit(_run_verify(self._dac, self._rate))

    class Window(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("Klang: bit-perfect audio for Linux")
            self.resize(640, 440)

            central = QWidget()
            self.setCentralWidget(central)
            layout = QVBoxLayout(central)

            self.dac_picker = QComboBox()
            self.rate_picker = QComboBox()
            self.dsd_checkbox = QCheckBox("DSD (DoP) config")
            self.status = QLabel("Detecting DACs...")
            self.log = QPlainTextEdit()
            self.log.setReadOnly(True)

            self.detect_btn = QPushButton("Detect")
            self.configure_btn = QPushButton("Install config")
            self.verify_btn = QPushButton("Verify")

            row1 = QHBoxLayout()
            row1.addWidget(QLabel("DAC:"))
            row1.addWidget(self.dac_picker, 1)
            row1.addWidget(self.detect_btn)

            row2 = QHBoxLayout()
            row2.addWidget(QLabel("Source rate:"))
            row2.addWidget(self.rate_picker)
            row2.addWidget(self.dsd_checkbox)
            row2.addStretch(1)

            row3 = QHBoxLayout()
            row3.addWidget(self.configure_btn)
            row3.addWidget(self.verify_btn)
            row3.addStretch(1)

            layout.addLayout(row1)
            layout.addLayout(row2)
            layout.addWidget(self.status)
            layout.addLayout(row3)
            layout.addWidget(self.log, 1)

            self._dacs: list[Dac] = []
            self._thread: QThread | None = None
            self._worker: VerifyWorker | None = None

            self.detect_btn.clicked.connect(self._on_detect)
            self.dac_picker.currentIndexChanged.connect(self._on_dac_changed)
            self.configure_btn.clicked.connect(self._on_configure)
            self.verify_btn.clicked.connect(self._on_verify)

            self._on_detect()

        def _current_dac(self) -> Dac | None:
            idx = self.dac_picker.currentIndex()
            if idx < 0 or idx >= len(self._dacs):
                return None
            return self._dacs[idx]

        def _log_line(self, text: str) -> None:
            self.log.appendPlainText(text)

        def _on_detect(self) -> None:
            self._dacs = detect_dacs(include_all=True)
            self.dac_picker.clear()
            if not self._dacs:
                self.status.setText("No playback-capable cards found.")
                self.configure_btn.setEnabled(False)
                self.verify_btn.setEnabled(False)
                return
            for d in self._dacs:
                tag = "USB" if d.is_usb else "non-USB"
                self.dac_picker.addItem(f"card{d.card_index} [{d.card_id}] {d.name} ({tag})")
            usb_index = next((i for i, d in enumerate(self._dacs) if d.is_usb), 0)
            self.dac_picker.setCurrentIndex(usb_index)
            self._log_line(f"Detected {len(self._dacs)} card(s).")

        def _on_dac_changed(self) -> None:
            dac = self._current_dac()
            self.rate_picker.clear()
            if dac is None:
                return
            if not dac.playback_formats:
                self.status.setText(
                    f"card{dac.card_index} [{dac.card_id}] reports no playback formats."
                )
                self.configure_btn.setEnabled(False)
                self.verify_btn.setEnabled(False)
                return
            self.status.setText(
                f"{dac.name}: max {dac.max_bits}-bit / {dac.max_rate} Hz"
                + ("  · DSD-capable" if dac.supports_dsd else "")
            )
            for r in dac.supported_rates:
                self.rate_picker.addItem(str(r), r)
            self.rate_picker.setCurrentIndex(self.rate_picker.count() - 1)
            self.configure_btn.setEnabled(True)
            self.verify_btn.setEnabled(True)
            self.dsd_checkbox.setEnabled(dac.supports_dsd)

        def _on_configure(self) -> None:
            dac = self._current_dac()
            if dac is None:
                return
            dsd = self.dsd_checkbox.isChecked() and self.dsd_checkbox.isEnabled()
            try:
                config = render_config(dac, dsd=dsd)
            except NoPlaybackFormatError as exc:
                self._log_line(f"Cannot configure: {exc}")
                return
            wp_path = config_path(dac, dsd=dsd)
            wp_path.parent.mkdir(parents=True, exist_ok=True)
            wp_path.write_text(config)
            self._log_line(f"Wrote {wp_path}")

            graph_rates = collect_graph_rates(self._dacs)
            graph_config = render_graph_config(graph_rates)
            pw_path = graph_config_path()
            pw_path.parent.mkdir(parents=True, exist_ok=True)
            pw_path.write_text(graph_config)
            self._log_line(f"Wrote {pw_path}")

            self._log_line("Restart audio stack to apply:")
            self._log_line("    systemctl --user restart pipewire pipewire-pulse wireplumber")

        def _on_verify(self) -> None:
            dac = self._current_dac()
            if dac is None:
                return
            if shutil.which("pw-cat") is None:
                self._log_line("pw-cat not found on PATH; install the pipewire package.")
                return
            rate = self.rate_picker.currentData()
            if rate is None:
                return
            self.verify_btn.setEnabled(False)
            self.configure_btn.setEnabled(False)
            self._log_line(f"Playing a 1 kHz sine at {rate} Hz through card{dac.card_index}...")

            self._thread = QThread(self)
            self._worker = VerifyWorker(dac, int(rate))
            self._worker.moveToThread(self._thread)
            self._thread.started.connect(self._worker.run)
            self._worker.done.connect(self._on_verify_done)
            self._thread.start()

        def _on_verify_done(self, outcome: _VerifyOutcome) -> None:
            if outcome.target is not None:
                self._log_line(f"  target: {outcome.target}")
            else:
                self._log_line(
                    "  no sink matched the DAC's card name; audio went to the default sink"
                )
            hint = profile_hint(outcome.target)
            if hint is not None:
                self._log_line(f"  warning: {hint}")
            self._log_line(outcome.result.reason)
            if outcome.stderr:
                self._log_line(f"pw-cat: {outcome.stderr}")
            self.verify_btn.setEnabled(True)
            self.configure_btn.setEnabled(True)
            if self._thread is not None:
                self._thread.quit()
                self._thread.wait()
                self._thread = None
                self._worker = None

    return Window


def main() -> None:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        raise SystemExit(
            "Klang GUI needs PySide6. Install the gui extra: pip install 'klang[gui]'"
        ) from exc

    app = QApplication(sys.argv)
    Window = _build_window()
    window = Window()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
