"""
enhance_runner.py — Hàng đợi làm nét AI chạy nền (QProcess), không chặn giao diện.

Mỗi job = 1 Slot + ĐƯỜNG DẪN ẢNH lúc xếp hàng. Job chạy lần lượt (1 GPU): dùng cache nếu
có, ngược lại prepare_input → realesrgan-ncnn-vulkan (đọc % từ stderr) → finalize_output.
Xong thì gán slot.enhanced_path / enhance_level rồi phát `slotDone`.
Nếu ảnh trong ô đã bị đổi (kéo thả / dán / Đổi ảnh) trước khi job chạy hoặc trong lúc chạy,
job bị bỏ (`SKIPPED`): kết quả không được gán vào ô (tránh ô hiện ảnh cũ đã làm nét).
Logic ảnh/lệnh/cache nằm ở `enhance.py` — file này chỉ điều phối tiến trình.
"""
import os
import tempfile

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

import enhance
from models import Slot


SKIPPED = "Ảnh trong ô đã đổi"     # lý do bỏ job — panel không báo lỗi


class EnhanceQueue(QObject):
    jobStarted = pyqtSignal(object, int, int)    # slot, thứ tự (0-based), tổng
    progress = pyqtSignal(object, float)         # slot, % ảnh đang chạy
    slotDone = pyqtSignal(object)                # slot (đã gán enhanced_path)
    slotFailed = pyqtSignal(object, str)         # slot, lý do
    allDone = pyqtSignal(int, int, bool)         # số ok, số lỗi, đã hủy?

    def __init__(self, parent=None):
        super().__init__(parent)
        self._jobs: list[tuple[Slot, str, str]] = []    # (ô, mức, ảnh lúc xếp hàng)
        self._idx = 0
        self._ok = 0
        self._fail = 0
        self._proc: QProcess | None = None
        self._cur: tuple[Slot, str, str] | None = None
        self._tmp_in = self._tmp_out = ""
        self._stderr = ""
        self._cancelled = False

    # ── public ───────────────────────────────────────────────────────────────
    def busy(self) -> bool:
        return self._cur is not None or self._idx < len(self._jobs)

    def pending_slots(self) -> list[Slot]:
        """Các ô đang chạy + đang chờ (chỉ việc còn đúng ảnh hiện tại của ô)."""
        cur = [self._cur[0]] if self._cur is not None else []
        return cur + [s for s, _, p in self._jobs[self._idx:] if s.path == p]

    def start(self, slots: list[Slot], level: str):
        """Thêm các ô vào hàng đợi và chạy nếu đang rảnh. Bỏ trùng theo (ô, ẢNH): ô đã đổi
        ảnh sau khi xếp hàng vẫn được xếp lại cho ảnh mới (việc cũ sẽ bị bỏ qua)."""
        if not self.busy():
            self._jobs, self._idx, self._ok, self._fail = [], 0, 0, 0
            self._cancelled = False
        # việc đang chờ của ảnh đã bị thay → bỏ luôn (đằng nào cũng bị SKIPPED)
        self._jobs[self._idx:] = [j for j in self._jobs[self._idx:] if j[0].path == j[2]]
        waiting = {(id(s), p) for s, _, p in self._jobs[self._idx:]}
        if self._cur is not None:
            waiting.add((id(self._cur[0]), self._cur[2]))
        for s in slots:
            if s.path and (id(s), s.path) not in waiting:
                self._jobs.append((s, level, s.path))
                waiting.add((id(s), s.path))
        if self._cur is None:
            self._next()

    def total(self) -> int:
        return len(self._jobs)

    def cancel(self):
        self._cancelled = True
        self._jobs = self._jobs[:self._idx]
        if self._proc is not None:
            self._proc.kill()          # → _on_finished báo lỗi "đã hủy" rồi dừng
        elif self._cur is None:
            self._finish()

    # ── internal ─────────────────────────────────────────────────────────────
    def _next(self):
        if self._idx >= len(self._jobs):
            self._finish()
            return
        slot, level, path = self._cur = self._jobs[self._idx]
        self.jobStarted.emit(slot, self._idx, len(self._jobs))
        self._idx += 1

        if slot.path != path:
            self._failed(slot, SKIPPED)
            return
        hit = enhance.cached(path, level)
        if hit:
            self._done(slot, level, hit)
            return
        tmp = os.path.join(tempfile.gettempdir(), "photobooth_enhance")
        self._tmp_in = os.path.join(tmp, f"in_{os.getpid()}.png")
        self._tmp_out = os.path.join(tmp, f"out_{os.getpid()}.png")
        if not enhance.prepare_input(path, self._tmp_in):
            self._failed(slot, "Không đọc được ảnh gốc")
            return
        try:
            program, args = enhance.build_command(self._tmp_in, self._tmp_out)
        except FileNotFoundError as e:
            self._failed(slot, str(e))
            return
        self._stderr = ""
        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._on_output)
        self._proc.finished.connect(self._on_finished)
        self._proc.errorOccurred.connect(self._on_error)
        self.progress.emit(slot, 0.0)
        self._proc.start(program, args)

    def _on_output(self):
        if self._proc is None or self._cur is None:
            return
        text = bytes(self._proc.readAllStandardOutput()).decode("utf-8", "replace")
        self._stderr = (self._stderr + text)[-4000:]
        pct = enhance.parse_progress(text)
        if pct is not None and self._cur[0].path == self._cur[2]:   # ảnh chưa bị đổi
            self.progress.emit(self._cur[0], pct)

    def _on_error(self, err):
        if err == QProcess.ProcessError.FailedToStart and self._cur is not None:
            self._proc = None
            self._failed(self._cur[0], "Không chạy được engine làm nét AI")

    def _on_finished(self, code: int, status):
        proc, self._proc = self._proc, None
        if proc is not None:
            proc.deleteLater()
        if self._cur is None:
            return
        slot, level, path = self._cur
        if self._cancelled:
            self._failed(slot, "Đã hủy")
            return
        if code != 0 or not os.path.isfile(self._tmp_out):
            if slot.path != path:
                self._failed(slot, SKIPPED)      # ảnh đã đổi: lỗi của ảnh cũ, không báo
                return
            msg = "Engine báo lỗi"
            if "vkCreateInstance" in self._stderr or "invalid gpu" in self._stderr:
                msg = "Máy không hỗ trợ GPU Vulkan (cần card đồ họa + driver mới)"
            self._failed(slot, msg)
            return
        # khóa cache theo ảnh LÚC XẾP HÀNG (đúng ảnh đã đưa vào engine)
        out = enhance.finalize_output(path, self._tmp_out, level)
        for f in (self._tmp_in, self._tmp_out):
            try:
                os.remove(f)
            except OSError:
                pass
        if out is None:
            self._failed(slot, "Không lưu được ảnh làm nét")
        else:
            self._done(slot, level, out)

    def _done(self, slot: Slot, level: str, out: str):
        if self._cur is not None and slot.path != self._cur[2]:
            self._failed(slot, SKIPPED)      # ảnh đổi trong lúc chạy: cache vẫn đúng, không gán
            return
        slot.enhanced_path = out
        slot.enhance_level = level
        slot.use_enhanced = True
        self._ok += 1
        self._cur = None
        self.slotDone.emit(slot)
        self._next()

    def _failed(self, slot: Slot, msg: str):
        self._fail += 1
        self._cur = None
        self.slotFailed.emit(slot, msg)
        if self._cancelled:
            self._finish()
        else:
            self._next()

    def _finish(self):
        cancelled = self._cancelled
        self._cur = None
        self._idx = len(self._jobs)
        self.allDone.emit(self._ok, self._fail, cancelled)
