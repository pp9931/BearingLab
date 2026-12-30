"""BearingLab 独立窗口。界面、推理、复核均在当前电脑完成。"""

import os
import sys
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QUrl, QTimer, QStandardPaths, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from werkzeug.serving import make_server


class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return (url.scheme(), url.host(), url.port()) == (
            "http",
            "127.0.0.1",
            self.port,
        )

    def chooseFiles(self, mode, old, types):
        if hasattr(self, "test_files"):
            return self.test_files
        return QFileDialog.getOpenFileNames(
            self.view, "导入振动记录", str(self.samples), "振动数据 (*.csv)"
        )[0]


class Workbench(QMainWindow):
    def __init__(self, port, root, gate, base):
        super().__init__()
        self.gate = gate
        self.confirmed = False
        self.setWindowTitle("BearingLab   |   轴承故障诊断与巡检复核")
        self.setWindowIcon(QIcon(str(root / "static/mark.svg")))
        self.resize(1440, 960)
        self.setMinimumSize(850, 600)
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        page = LocalPage(self.view)
        page.port = port
        page.view = self.view
        page.samples = base / "samples"
        self.view.setPage(page)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.statusBar().showMessage(
            "本地模式    |    Ctrl+O 导入 CSV     Ctrl+S 导出当前记录     ←  → 切换窗口     F11 全屏"
        )
        self.statusBar().setStyleSheet(
            "color:#335070;background:#edf3fc;padding:3px 12px;"
        )
        QShortcut(QKeySequence("F11"), self, activated=self.fullscreen)
        for key, control in [("Ctrl+O", "upload"), ("Ctrl+S", "export")]:
            QShortcut(
                QKeySequence(key),
                self,
                activated=lambda c=control: page.runJavaScript(
                    "if(!document.querySelector('dialog[open]')) document.querySelector('#"
                    + c
                    + ":not([hidden])')?.click()"
                ),
            )
        page.windowCloseRequested.connect(self.close)
        page.profile().downloadRequested.connect(self.save_report)
        self.view.load(QUrl(f"http://127.0.0.1:{port}/?desktop=1"))

    def fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def save_report(self, req):
        # 从本机报告接口按快照生成，取消时不产生任何文件。
        folder = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        name = (
            getattr(self, "test_output", None)
            or QFileDialog.getSaveFileName(
                self,
                "保存逐窗巡检报告",
                str(Path(folder) / req.suggestedFileName()),
                "CSV 报告 (*.csv)",
            )[0]
        )
        if not name:
            req.cancel()
            return
        dest = Path(name)
        req.setDownloadDirectory(str(dest.parent))
        req.setDownloadFileName(dest.name)

        def finished():
            if not req.isFinished():
                return
            if req.state() == req.DownloadState.DownloadCompleted:
                self.statusBar().showMessage("已保存到 " + str(dest), 10000)
            else:
                QMessageBox.warning(self, "导出未完成", req.interruptReasonString())
            self.downloading = False

        self.downloading = True
        req.isFinishedChanged.connect(finished)
        req.accept()

    def closeEvent(self, event):
        if self.confirmed:
            return
        event.ignore()
        if self.gate.locked() or getattr(self, "downloading", False):
            self.statusBar().showMessage("正在分析或导出，请在完成后退出。", 5000)
            return

        def check(state):
            if state == "busy":
                self.statusBar().showMessage("正在保存或分析，请在完成后退出。", 5000)
                return
            if (
                state == "editing"
                and QMessageBox.question(
                    self, "退出工作台", "当前复核表单尚未保存，确认放弃本次编辑并退出？"
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            self.confirmed = True
            QTimer.singleShot(0, self.close)

        self.view.page().runJavaScript(
            "typeof busy!=='undefined' && busy || document.querySelector('dialog[open] #reviewForm button:disabled')?'busy':document.querySelector('dialog[open] #reviewForm')?'editing':'ready'",
            check,
        )


def main():
    if sys.stderr is None:
        sys.stderr = open(os.devnull,"w")
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("BearingLab")
    frozen = getattr(sys, "frozen", False)
    base = Path(sys.executable if frozen else __file__).resolve().parent
    audit = "--verify" in sys.argv
    if audit:
        import tempfile

        tmp = tempfile.TemporaryDirectory()
        os.environ["LAB_HOME"] = tmp.name
    elif frozen:
        os.environ.setdefault("LAB_HOME", str(base / "var"))
    try:
        from app import app, ROOT, gate

        server = make_server("127.0.0.1", 0, app, threaded=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        win = Workbench(server.server_port, ROOT, gate, base)
        if audit:
            from desktop_check import verify

            verify(win, base, qt)
        else:
            win.showMaximized()
        result = qt.exec()
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
        if audit:
            tmp.cleanup()
        return result
    except Exception:
        if audit:
            (base / "verify_error.log").write_text(
                traceback.format_exc(), encoding="utf8"
            )
        else:
            QMessageBox.critical(
                None,
                "启动失败",
                "请在可写目录中完整解压程序。\n" + traceback.format_exc()[-900:],
            )
        return 1


if __name__ == "__main__":
    sys.exit(main())
