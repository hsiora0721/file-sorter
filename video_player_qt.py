import os
import sys

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)


def format_time(ms):
    total = max(0, int(ms // 1000))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class VideoPlayer(QWidget):
    def __init__(self, path):
        super().__init__()
        self.path = os.path.abspath(path)
        self._slider_down = False

        self.setWindowTitle(f"内置视频播放器 - {os.path.basename(self.path)}")
        self.resize(960, 640)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.video = QVideoWidget()
        self.video.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(self.video, 1)

        self.progress = QSlider(Qt.Horizontal)
        self.progress.setRange(0, 0)
        root.addWidget(self.progress)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        root.addLayout(controls)

        self.play_btn = QPushButton("暂停")
        self.play_btn.setFixedWidth(72)
        controls.addWidget(self.play_btn)

        self.time_lbl = QLabel("00:00 / 00:00")
        self.time_lbl.setMinimumWidth(110)
        controls.addWidget(self.time_lbl)

        controls.addStretch(1)

        self.mute_btn = QPushButton("静音")
        self.mute_btn.setFixedWidth(64)
        controls.addWidget(self.mute_btn)

        controls.addWidget(QLabel("音量"))
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(0)
        self.volume.setFixedWidth(140)
        controls.addWidget(self.volume)

        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.0)
        self.audio.setMuted(True)

        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setSource(QUrl.fromLocalFile(self.path))

        self.play_btn.clicked.connect(self.toggle_play)
        self.mute_btn.clicked.connect(self.toggle_mute)
        self.volume.valueChanged.connect(self.set_volume)
        self.progress.sliderPressed.connect(self._progress_pressed)
        self.progress.sliderReleased.connect(self._progress_released)
        self.progress.sliderMoved.connect(self.player.setPosition)

        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.playbackStateChanged.connect(self._state_changed)
        self.player.errorOccurred.connect(self._error)

        QTimer.singleShot(0, self.player.play)

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def toggle_mute(self):
        if self.audio.isMuted():
            if self.volume.value() == 0:
                self.volume.setValue(50)
            self.audio.setMuted(False)
        else:
            self.audio.setMuted(True)
        self._update_mute_button()

    def set_volume(self, value):
        self.audio.setVolume(value / 100.0)
        self.audio.setMuted(value == 0)
        self._update_mute_button()

    def _update_mute_button(self):
        self.mute_btn.setText("静音" if self.audio.isMuted() else "有声")

    def _progress_pressed(self):
        self._slider_down = True

    def _progress_released(self):
        self._slider_down = False
        self.player.setPosition(self.progress.value())

    def _position_changed(self, pos):
        if not self._slider_down:
            self.progress.setValue(pos)
        self.time_lbl.setText(f"{format_time(pos)} / {format_time(self.player.duration())}")

    def _duration_changed(self, duration):
        self.progress.setRange(0, max(0, duration))
        self.time_lbl.setText(f"{format_time(self.player.position())} / {format_time(duration)}")

    def _state_changed(self, state):
        self.play_btn.setText("暂停" if state == QMediaPlayer.PlayingState else "播放")

    def _error(self, error, message):
        if error == QMediaPlayer.NoError:
            return
        QMessageBox.warning(self, "视频播放失败", message or "当前系统缺少此视频格式的解码器。")

    def closeEvent(self, event):
        self.player.stop()
        super().closeEvent(event)


def main():
    if len(sys.argv) < 2 or not os.path.exists(sys.argv[1]):
        app = QApplication(sys.argv)
        QMessageBox.warning(None, "视频播放失败", "视频文件不存在。")
        return 1
    app = QApplication(sys.argv)
    player = VideoPlayer(sys.argv[1])
    player.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
