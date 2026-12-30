"""桌面版自检。所有导入与批注写入临时目录，不触及使用者历史。"""

import csv
import traceback
import uuid
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from pathlib import Path
from PySide6.QtCore import QTimer


def verify(win, base, qt):
    out = base / ("verify-"+uuid.uuid4().hex[:8])
    out.mkdir()
    log = out / "results.txt"
    win.view.page().test_files = [
        str(base / "samples" / f)
        for f in ["ib800_2.csv", "outer_30_2.csv", "n600_3_2.csv"]
    ]
    win.test_output = str(out / "report.csv")
    win.resize(1440, 965)
    win.show()
    steps = [
        (
            "诊断首页",
            "!!signal && run.meta.id==='A11' && !!$('#wave').width",
            "show(0,'A08',81)",
        ),
        (
            "外圈回退",
            "!!signal && rid==='A08' && index===81 && run.wins[index].h===1 && run.wins[index].u===0",
            "$('#upload').click();$('#files').focus()",
        ),
        ("选择样例", "$('#files')?.files.length===3", "$('#submit').click()"),
        (
            "导入推理",
            "!busy && !!signal && !!run.meta.created && run.wins.length===12 && cat.runs.length===23",
            "$('[data-action=next]').click()",
        ),
        (
            "窗口定位",
            "index===1 && !!signal && $('#num').value==='2'",
            "$('[data-action=stats]').click()",
        ),
        (
            "特征详情",
            "modal.open && !!$('.bands')",
            "modal.close();$('[data-action=review]').click()",
        ),
        (
            "复核表单",
            "modal.open && !!$('#reviewForm')",
            "$('[name=person]').value='软件自检';$('textarea').value='仅验证保存与导出';$('#reviewForm button').click()",
        ),
        (
            "人工复核",
            "!modal.open && !!signal && run?.wins[1].note?.person==='软件自检'",
            "$('#export').click()",
        ),
        ("导出报告", "!$('#export').disabled", "show(3)"),
        (
            "跨工况评估",
            "page===3 && !!$('.matrix')",
            "scope='1';evaluate();$('[data-i=\"2\"][data-j=\"1\"]').click()",
        ),
        (
            "错判筛选",
            "cell?.[0]===2 && cell?.[1]===1 && !!$('[data-action=jump]')",
            "$('[data-action=jump]').click()",
        ),
        ("回查信号", "page===0 && rid==='A08' && !!signal", "show(2)"),
        ("复核队列", "page===2 && !!$('#qFilter')", "show(4)"),
        ("模型档案", "page===4 && !!$('.hash')", "show(1)"),
        ("记录管理", "page===1 && !!$('#group')", "void 0"),
    ]

    def write(text):
        with log.open("a", encoding="utf8") as f:
            f.write(text + "\n")

    def poll():
        name, test, action = steps[0]

        def checked(ok):
            try:
                if not ok or (
                    name == "导出报告"
                    and (
                        not Path(win.test_output).exists()
                        or getattr(win, "downloading", False)
                    )
                ):
                    QTimer.singleShot(160, poll)
                    return
                if name == "导出报告":
                    with open(win.test_output, encoding="utf-8-sig", newline="") as f:
                        rows = list(csv.DictReader(f))
                    assert (
                        len(rows) == 12
                        and rows[1]["复核意见"] == "仅验证保存与导出"
                        and rows[1]["CSV起始行"] == "8193"
                    )
                if name in (
                    "外圈回退",
                    "诊断首页",
                    "跨工况评估",
                    "人工复核",
                    "错判筛选",
                ):
                    win.view.grab().save(str(out / (name + ".png")))
                write("PASS " + name)
                steps.pop(0)
                if not steps:
                    qt.aboutToQuit.connect(lambda:write("PASS ALL"))
                    win.close()
                    return
                win.view.page().runJavaScript(action)
                if name=="外圈回退":
                    QTimer.singleShot(200,lambda:QTest.keyClick(win.view.focusProxy(),Qt.Key.Key_Space))
                QTimer.singleShot(550, poll)
            except Exception:
                write(traceback.format_exc())
                qt.exit(1)

        win.view.page().runJavaScript(
            "(()=>{try{return !!(" + test + ")} catch(e){return false}})()", checked
        )

    def timeout():
        write("FAIL " + str(steps[:1]))
        qt.exit(2)

    QTimer.singleShot(800, poll)
    QTimer.singleShot(65000, timeout)
