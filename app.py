"""BearingLab 本地单用户工作台。程序数据写入 LAB_HOME，不修改实验档案。"""

import argparse
import base64
import csv
import datetime
import io
import json
import os
import sqlite3
import threading
import uuid
import webbrowser
from contextlib import closing

import numpy as np
from engine import (
    CONDITIONS,
    LABELS,
    ROOT,
    A,
    W,
    card,
    predict,
    read_signal,
    rows,
    sha,
    spectrogram,
)
from flask import Flask, abort, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

HOME = ROOT / os.getenv("LAB_HOME", "var")
HOME.mkdir(exist_ok=True, parents=True)
app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=129 * 1024**2, TRUSTED_HOSTS=["127.0.0.1", "localhost", "[::1]"]
)
app.json.ensure_ascii = False
gate = threading.Lock()
states = ["确认判断", "修正类别", "需复测", "重新待审"]


def db():
    c = sqlite3.connect(HOME / "history.sqlite", timeout=15)
    c.row_factory = sqlite3.Row
    return c


with closing(db()) as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,meta TEXT NOT NULL,wins TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS notes(seq INTEGER PRIMARY KEY,rid TEXT,idx INTEGER,
      created TEXT,person TEXT,status TEXT,label INTEGER,memo TEXT);
    CREATE INDEX IF NOT EXISTS lookup ON notes(rid,idx,seq);
    """)


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def metrics(n):
    return [
        *np.exp(n[:3]).tolist(),
        *n[3:8].tolist(),
        *(100 * (np.exp(n[8:]) - 1e-10)).tolist(),
    ]


def win(index, n, a, f, final, gap, review):
    return dict(
        i=index,
        stats=metrics(n),
        a=list(map(float, a)),
        f=list(map(float, f)),
        h=int(final),
        u=int(np.argmax(f)),
        v=int(np.argmax(a)),
        gap=float(gap),
        pick=bool(review),
    )


def summary(meta, wins):
    return dict(
        meta,
        count=len(wins),
        flag=sum(w["pick"] for w in wins),
        faults=sum(w["h"] != 0 for w in wins),
    )


def segments(wins):
    """相同非正常预测且窗口连续才合并，区间采用左闭右开表示。"""
    out = []
    for w in wins:
        i, h = w["i"], w["h"]
        if not h:
            continue
        if not out or out[-1]["end"] != i or out[-1]["h"] != h:
            out.append(dict(i=i, end=i, h=h, pick=0, gap=w["gap"]))
        s = out[-1]
        s["end"] += 1
        s["pick"] += int(w["pick"])
        s["gap"] = min(s["gap"], w["gap"])
    return out


ARCH = {}
EVAL = []
if sha((A / "data.npz").read_bytes()) != card()["dataset"]:
    raise RuntimeError("训练特征校验失败，请恢复原始文件")
LIMIT = "本工况归档中的外圈召回率为 0，需额外核查外圈情况"
# Keep the public repository small. Only an exact source match restores extra waveforms.
if (A / "archive.npy").is_file():
    wave = np.load(A / "archive.npy", mmap_mode="r")
    previews = None
else:
    wave = None
    with np.load(A / "preview.npz", allow_pickle=False) as selected:
        previews = dict(zip(selected["rows"].tolist(), selected["signals"]))
dc = np.load(A / "dc.npy")
with np.load(A / "data.npz") as data:
    num, groups, labels = data["num"], data["g"], data["y"]
refs = []
for k in range(5):
    health = (labels == 0) & (groups != k) & ((groups < 2) == (k < 2))
    refs.append(np.median([metrics(n) for n in num[health]], axis=0).tolist())


def seed():
    scores = rows("windows_v2.csv")
    queue = rows("reserve_windows.csv")
    preds = rows("predictions.csv")
    j = 0
    for q, src in enumerate(rows("files.csv")):
        rid = "A%02d" % (q + 1)
        name = src["file"]
        k = int(src["condition"])
        notes = []
        if name in (
            "ball_20_0.csv",
            "ball_30_2.csv",
            "inner_30_2.csv",
            "outer_30_2.csv",
        ):
            notes.append("SEU 原始标题与文件名存在冲突，归档按文件名分组")
        if k == 1:
            notes.append(LIMIT)
        meta = dict(
            id=rid,
            name=name,
            sha=src["sha256"],
            fold=k,
            channel=2 if k < 2 else 1,
            header=16 if k < 2 else 0,
            points=int(src["points"]),
            tail=int(src["tail"]),
            truth=int(src["label"]),
            offset=j,
            notes=notes,
            version="论文归档 v2",
            created="",
        )
        wins = []
        for i in range(int(src["windows"])):
            row, r, p = scores[j], queue[j], preds[j]
            for t in (row, r, p):
                if (t["file"], int(t["start"]), int(t["y"])) != (
                    name,
                    i * W,
                    meta["truth"],
                ):
                    raise RuntimeError("档案索引不一致")
            a, f = (
                [float(row[key + str(b)]) for b in range(4)]
                for key in ("num_score", "unit_score")
            )
            w = win(
                i, num[j], a, f, row["final"], row["gap"], r["reserved_50"] == "True"
            )
            wins.append(w)
            EVAL.append(
                dict(
                    id=rid,
                    i=i,
                    k=k,
                    y=meta["truth"],
                    Final=w["h"],
                    Unit=w["u"],
                    GN=w["v"],
                    reserve=[
                        r["reserved_" + str(t)] == "True" for t in range(0, 101, 25)
                    ],
                    **{
                        m: int(p["pred_" + m])
                        for m in ["Num", "Img", "Equal", "SVM", "RF", "Stack", "1"]
                    },
                )
            )
            j += 1
        ARCH[rid] = (summary(meta, wins), wins)
    assert j == len(dc) == len(scores) and (wave is None or len(wave)==j)


seed()


def runs():
    with closing(db()) as c:
        return [
            json.loads(r[0])
            for r in c.execute("SELECT meta FROM runs ORDER BY rowid DESC")
        ] + [m for m, w in ARCH.values()]


def get(rid):
    if rid in ARCH:
        return ARCH[rid]
    with closing(db()) as c:
        row = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
    if not row:
        abort(404, "记录不存在")
    return json.loads(row["meta"]), json.loads(row["wins"])


def log(rid=None):
    with closing(db()) as c:
        q = "SELECT * FROM notes" + (" WHERE rid=?" if rid else "") + " ORDER BY seq"
        return [dict(r) for r in c.execute(q, (rid,) if rid else ())]


def reviewed(row):
    return bool(row) and row["status"] in states[:2]


def detail(rid):
    meta, wins = get(rid)
    history = log(rid)
    last = {r["idx"]: r for r in history}
    return dict(
        meta=meta,
        wins=[dict(w, note=last.get(w["i"])) for w in wins],
        log=history,
        segments=segments(wins),
        reference=refs[meta["fold"]],
    )


@app.before_request
def guard():
    if request.method == "POST" and request.headers.get("X-BearingLab") != "local":
        abort(403, "请从本机工作台提交")


@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(HTTPException)
def fail(e):
    return jsonify(error="文件超过 128 MB" if e.code == 413 else e.description), e.code


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/catalog")
def catalog():
    return jsonify(
        runs=runs(),
        card=card(),
        conditions=CONDITIONS,
        labels=LABELS,
        states=states,
        parity=json.loads((A / "parity.json").read_text()),
    )


@app.post("/api/import")
def upload():
    if not gate.acquire(False):
        abort(409, "后台正在处理文件，请稍后重试")
    try:
        f = request.files.get("file")
        if not f:
            abort(400, "请选择 CSV")
        name = f.filename.replace("\\", "/").split("/")[-1].strip()
        if len(name) > 220 or any(ord(v) < 32 for v in name):
            abort(400, "请检查文件名")
        raw = f.read()
        try:
            x, meta = read_signal(raw, name, request.form.get("condition", "auto"))
        except ValueError as e:
            abort(422, str(e))
        k = meta["fold"]
        for m in runs():
            if (
                m["sha"] == meta["sha"]
                and m["fold"] == k
                and m["created"]
                and m["version"] == card()["version"]
            ):
                return jsonify(id=m["id"], duplicate=True)
        if k == 1:
            meta["notes"].append(LIMIT)
        z = x + np.asarray(meta.pop("offsets"))[:, None]
        wins = [win(i, *p) for i, p in enumerate(zip(*predict(x, k)))]
        rid = uuid.uuid4().hex
        meta.update(
            id=rid, name=name, created=now(), version=card()["version"], truth=None
        )
        path = HOME / (rid + ".npy")
        try:
            np.save(path, z)
            with closing(db()) as c, c:
                c.execute(
                    "INSERT INTO runs VALUES(?,?,?)",
                    (rid, json.dumps(summary(meta, wins)), json.dumps(wins)),
                )
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return jsonify(id=rid, duplicate=False)
    finally:
        gate.release()


@app.get("/api/run/<rid>")
def run(rid):
    return jsonify(detail(rid))


@app.get("/api/run/<rid>/signal/<int:i>")
def signal(rid, i):
    m, wins = get(rid)
    if i >= len(wins):
        abort(404, "窗口越界")
    if rid in ARCH:
        j = m["offset"] + i
        if wave is None and j not in previews:
            return jsonify(wave=None, spec=None, message="此归档窗口只保留指标和判定。可查看该文件前 12 窗或最终错判窗，完整波形需在本机按说明重建。")
        x = (wave[j] if wave is not None else previews[j]).astype(float)
        raw = x + dc[j]
    else:
        raw = np.load(HOME / (rid + ".npy"), mmap_mode="r")[i]
        x = raw - raw.mean()
    s = np.rint(255 * spectrogram(x[None])).astype("uint8")
    return jsonify(
        wave=raw.tolist(), spec=base64.b64encode(s.tobytes()).decode("ascii")
    )


@app.post("/api/run/<rid>/review/<int:i>")
def review(rid, i):
    m, wins = get(rid)
    if i >= len(wins):
        abort(404)
    r = request.get_json()
    if not isinstance(r, dict):
        abort(422)
    if not isinstance(r.get("person"), str) or not isinstance(r.get("memo", ""), str):
        abort(422, "请填写有效的复核信息")
    person = str(r.get("person", "")).strip()
    memo = str(r.get("memo", "")).strip()
    status = r.get("status")
    label = r.get("label")
    if status not in states or not 1 <= len(person) <= 48 or len(memo) > 1000:
        abort(422, "请检查复核人、状态和备注长度")
    if status == states[1]:
        if (
            type(label) != int
            or label not in range(4)
            or label == wins[i]["h"]
            or not memo
        ):
            abort(422, "请选择不同的类别并填写修正依据")
    else:
        label = wins[i]["h"] if status == states[0] else None
    with closing(db()) as c, c:
        c.execute(
            "INSERT INTO notes(rid,idx,created,person,status,label,memo) VALUES(?,?,?,?,?,?,?)",
            (rid, i, now(), person, status, label, memo),
        )
    return jsonify(ok=True)


@app.get("/api/queue")
def queue():
    last = {(r["rid"], r["idx"]): r for r in log()}
    items = []
    for m in runs():
        rid = m["id"]
        for w in get(rid)[1]:
            note = last.get((rid, w["i"]))
            if w["pick"] or note:
                items.append(
                    dict(
                        id=rid,
                        i=w["i"],
                        gap=w["gap"],
                        fallback=w["u"] != w["h"],
                        h=w["h"],
                        note=note,
                        done=reviewed(note),
                        pick=w["pick"],
                    )
                )
    return jsonify(items)


@app.get("/api/eval")
def evaluation():
    return jsonify(samples=EVAL, models=rows("comparison_v2.csv"))


def safe(v):
    if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + v
    return v


@app.get("/api/run/<rid>/report.csv")
def report(rid):
    d = detail(rid)
    m = d["meta"]
    segment_ids = {
        j: number
        for number, seg in enumerate(d["segments"], 1)
        for j in range(seg["i"], seg["end"])
    }
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(
        [
            "文件名",
            "SHA256",
            "版本",
            "工况",
            "通道",
            "数据点数",
            "尾部弃点",
            "窗口",
            "起点(含)",
            "终点(不含)",
            "CSV起始行",
            "RMS",
            "峰值",
            "平均绝对值",
            "峰值因子",
            "偏度",
            "峭度",
            "归一化峰峰值",
            "波形因子",
            *[f"频带{i + 1}占比(%)" for i in range(16)],
            *["融合分_" + l for l in LABELS],
            *["数值分_" + l for l in LABELS],
            "融合判断",
            "数值判断",
            "回退",
            "疑似类别",
            "融合分差",
            "建议复核",
            "复核状态",
            "人工类别",
            "复核人",
            "复核意见",
            "时间",
            "备注",
            "CSV结束行(含)",
            "故障段号(文件内)",
            "健康参照状态",
            "文件标签(仅归档)",
            "名额范围",
            "来源",
            "记录ID",
            "复核次数",
        ]
    )
    for w in d["wins"]:
        i = w["i"]
        r = w["note"] or {}
        writer.writerow(
            map(
                safe,
                [
                    m["name"],
                    m["sha"],
                    m["version"],
                    CONDITIONS[m["fold"]],
                    m["channel"],
                    m["points"],
                    m["tail"],
                    i + 1,
                    i * W,
                    (i + 1) * W,
                    i * W + m["header"] + 1,
                    *w["stats"],
                    *w["f"],
                    *w["a"],
                    LABELS[w["u"]],
                    LABELS[w["v"]],
                    int(w["u"] != w["h"]),
                    LABELS[w["h"]],
                    w["gap"],
                    int(w["pick"]),
                    r.get("status", "未复核"),
                    LABELS[r["label"]] if r.get("label") is not None else "",
                    r.get("person", ""),
                    r.get("memo", ""),
                    r.get("created", ""),
                    " / ".join(m["notes"]),
                    (i + 1) * W + m["header"],
                    segment_ids.get(i, ""),
                    "训练集无同工况健康参考",
                    LABELS[m["truth"]] if m.get("truth") is not None else "",
                    "按工况" if rid in ARCH else "按文件",
                    "论文归档" if rid in ARCH else "本机导入",
                    rid,
                    sum(t["idx"] == i for t in d["log"]),
                ],
            )
        )
    return send_file(
        io.BytesIO(out.getvalue().encode("utf-8-sig")),
        as_attachment=True,
        download_name="巡检报告_" + m["name"],
        mimetype="text/csv",
    )


if __name__ == "__main__":
    opt = argparse.ArgumentParser()
    opt.add_argument("--open", action="store_true")
    opt.add_argument("--port", type=int, default=8765)
    args = opt.parse_args()
    # 区分本目录与从压缩包解出的另一份项目。重复启动本目录时直接打开现有服务。
    import http.client
    import socket

    from werkzeug.serving import make_server

    instance = sha(str(HOME.resolve()).encode())[:16]

    @app.get("/api/instance")
    def service_id():
        return jsonify(bearinglab=instance)

    @app.post("/api/shutdown")
    def shutdown():
        if gate.locked():
            abort(409, "有文件正在处理中，请稍后关闭")
        threading.Timer(0.3, server.shutdown).start()
        return jsonify(ok=True)

    if args.open and args.port:
        try:
            with socket.create_connection(("127.0.0.1", args.port), timeout=0.5):
                pass
        except OSError:
            pass
        else:
            conn = http.client.HTTPConnection("127.0.0.1", args.port, timeout=1)
            try:
                conn.request("GET", "/api/instance")
                info = json.loads(conn.getresponse().read(256))
                if isinstance(info, dict) and info.get("bearinglab") == instance:
                    webbrowser.open(f"http://127.0.0.1:{args.port}/")
                    raise SystemExit(0)
            except (OSError, ValueError, http.client.HTTPException):
                pass
            finally:
                conn.close()
            args.port = 0
    server = make_server("127.0.0.1", args.port, app, threaded=True)
    url = "http://127.0.0.1:%s/" % server.server_port
    print("BearingLab", url, flush=True)
    if args.open:
        webbrowser.open(url)
    server.serve_forever()
