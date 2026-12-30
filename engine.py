"""共享诊断核心。训练、命令行和 Web 端使用同一套窗口定义与决策。"""

import csv
import hashlib
import io
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.signal import stft

ROOT = Path(__file__).resolve().parent
A = ROOT / "assets"
W = 8192
CONDITIONS = ["SEU 20-0", "SEU 30-2", "JNU 600", "JNU 800", "JNU 1000"]
LABELS = ["正常", "内圈故障", "外圈故障", "滚动体故障"]


def rows(file):
    with (A / file).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fold_from_name(name):
    name = Path(name).stem.lower()
    m = re.fullmatch(r"(?:health|inner|outer|ball|comb)_(20_0|30_2)(?:_.*)?", name)
    if m:
        return ["20_0", "30_2"].index(m[1])
    m = re.fullmatch(r"(?:ib|ob|tb|n)(600|800|1000)(?:_.*)?", name)
    return ["600", "800", "1000"].index(m[1]) + 2 if m else None


def read_signal(raw, name, condition="auto"):
    if not name.lower().endswith(".csv"):
        raise ValueError("请使用 CSV 文件")
    if not raw or len(raw) > 128 * 1024**2:
        raise ValueError("文件为空或超过 128 MB")
    if b"\0" in raw:
        raise ValueError("无法读取二进制数据，请导出为 UTF-8 CSV")
    guess = fold_from_name(name)
    if condition not in ["auto", "0", "1", "2", "3", "4", 0, 1, 2, 3, 4]:
        raise ValueError("未知工况编号")
    k = guess if condition == "auto" else int(condition)
    if k not in range(5):
        raise ValueError("无法从文件名推断工况，请手动选择")
    if guess is not None and guess != k:
        raise ValueError("文件名对应的工况与选择不符，请检查文件或选择自动识别")
    fh = io.BytesIO(raw)
    header = [fh.readline() for _ in range(16)]
    tag = header[0].decode("utf-8-sig", errors="replace").strip()
    meta = header[15].strip().lower().startswith(b"data") and tag.lower().startswith(
        "title"
    )
    if meta and k >= 2:
        raise ValueError("检测到 SEU 表头，请核对数据集")
    if not meta:
        fh.seek(0)
    start = fh.tell()
    first = fh.readline()
    fh.seek(start)
    sep = b"\t" if b"\t" in first else b","
    columns = first.strip().rstrip(sep).count(sep) + 1
    if (k < 2 and columns != 8) or (k >= 2 and columns != 1):
        raise ValueError("SEU 需 8 列振动记录，JNU 需单列数值，请检查表头和分隔符")
    target = 1 if k < 2 else 0
    x = np.empty(2500000, dtype=np.float64)
    n = 0
    for lineno, line in enumerate(fh, 17 if meta else 1):
        if lineno == 1:
            line = line.removeprefix(b"\xef\xbb\xbf")
        if n >= len(x):
            raise ValueError("单份文件最多 250 万个采样点")
        cols = line.rstrip(b"\r\n").split(sep)
        if len(cols) == columns + 1 and cols[-1] == b"" and columns == 8:
            cols.pop()
        if len(cols) != columns or not all(v.strip() for v in cols):
            raise ValueError(f"第 {lineno} 行有缺失值或列数异常，已停止以保留采样位置")
        try:
            x[n] = float(cols[target])
        except (ValueError, OverflowError):
            raise ValueError(f"第 {lineno} 行通道 {target + 1} 不是有效数值")
        if not np.isfinite(x[n]) or abs(x[n]) > 1e25:
            raise ValueError(f"第 {lineno} 行通道 {target + 1} 存在非有限值或超范围值")
        n += 1
    if n < W:
        raise ValueError(f"仅 {n} 点，需至少 {W} 点")
    z = x[: n // W * W].reshape(-1, W)
    dc = z.mean(axis=1, keepdims=True)
    z = z - dc
    if (np.std(z, axis=1) < 1e-12).any():
        raise ValueError("存在平直或接近零的窗口，请检查信号")
    notes = []
    if k < 2 and (not meta or Path(name).stem.lower() not in tag.lower()):
        notes.append("原表头与文件名未匹配，请复核元数据")
    if Path(name).stem.lower() in {
        "ball_20_0",
        "ball_30_2",
        "inner_30_2",
        "outer_30_2",
    }:
        notes.append("SEU 同名公开记录存在旧标题冲突")
    if name.lower().startswith("comb"):
        notes.append("复合故障超出四类训练范围，须独立检查")
    return z, dict(
        offsets=dc.ravel().tolist(),
        fold=k,
        points=n,
        tail=n % W,
        header=16 if meta else 0,
        channel=target + 1,
        sha=sha(raw),
        notes=notes,
    )


def features(x):
    """输入已去均值。前三项及16个频带能量占比取自然对数，另含5个形态量。"""
    rms = np.sqrt(np.mean(x * x, 1))
    u = x / rms[:, None]
    v = np.abs(u)
    p = np.abs(np.fft.rfft(u, axis=1)[:, 1:]) ** 2
    b = p.reshape(len(u), 16, -1).sum(2) / p.sum(1, keepdims=True)
    return np.column_stack(
        [
            np.log(rms),
            np.log(abs(x).max(1)),
            np.log(abs(x).mean(1)),
            v.max(1),
            (u**3).mean(1),
            (u**4).mean(1),
            np.ptp(u, axis=1),
            1 / v.mean(1),
            np.log(b + 1e-10),
        ]
    )


def spectrogram(x):
    v = abs(
        stft(
            x,
            window="hann",
            nperseg=256,
            noverlap=192,
            nfft=256,
            boundary=None,
            padded=False,
        )[2]
    )
    return np.clip(
        1 + np.log10(np.maximum(v / v.max((1, 2), keepdims=True), 1e-6)) / 3, 0, 1
    )[:, ::-1, :]


@lru_cache(maxsize=1)
def session():
    import onnxruntime as ort

    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 3
    opt.inter_op_num_threads = 1
    if sha((A / "encoder.onnx").read_bytes()) != card()["encoder_sha"]:
        raise ValueError("图像编码器版本与模型卡不一致")
    return ort.InferenceSession(
        str(A / "encoder.onnx"), opt, providers=["CPUExecutionProvider"]
    )


def encode(x, notify=None):
    out = []
    for j in range(0, len(x), 24):
        z = spectrogram(x[j : j + 24])[:, None, :, :].astype("f")
        out.append(session().run(None, {"spectrum": z})[0])
        if notify:
            notify(min(j + 24, len(x)), len(x))
    return np.vstack(out).astype(float)


def project(n, i, m):
    u = (n - m["mn"]) / m["sn"] / np.sqrt(24)
    v = (i - m["mi"]) / m["si"] / np.sqrt(1280)
    v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    return u, np.c_[u, v] / np.sqrt(2)


def fit(n, i, y):
    """只用训练工况估计尺度、类别权重和增益敏感方向。"""
    m = dict(mn=n.mean(0), sn=n.std(0) + 1e-8, mi=i.mean(0), si=i.std(0) + 1e-8)
    weights = len(y) / 4 / np.bincount(y)[y]
    for key, z in zip(("n", "f"), project(n, i, m)):
        c = np.average(z, axis=0, weights=weights)
        x = z - c
        r = np.zeros(z.shape[1])
        r[:3] = n[:, 0].std() / m["sn"][:3] / np.sqrt(24 if key == "n" else 48)
        R = (x.T * weights) @ x + len(y) * np.outer(r, r)
        R.flat[:: len(R) + 1] += 0.01 * len(y)
        m["c" + key] = c
        m["w" + key] = np.linalg.solve(R, (x.T * weights) @ (np.eye(4)[y] - 0.25))
    return m


def classify(n, i, m):
    """融合首选正常时才允许数值支路介入，分差仍取自回退前。"""
    a, z = project(n, i, m)
    numeric = (a - m["cn"]) @ m["wn"] + 0.25
    fusion = (z - m["cf"]) @ m["wf"] + 0.25
    u = fusion.argmax(1)
    v = numeric.argmax(1)
    final = np.where(u == 0, v, u)
    gap = np.diff(np.sort(fusion, axis=1)[:, -2:]).ravel()
    return numeric, fusion, final, gap


@lru_cache(maxsize=1)
def card():
    return json.loads((A / "model.json").read_text(encoding="utf8"))


@lru_cache(maxsize=5)
def model(k):
    file = A / f"fold{k}.npz"
    if sha(file.read_bytes()) != card()["folds"][k]["sha"]:
        raise ValueError("模型文件与归档版本不符")
    return dict(np.load(file))


def rank(gap, final, flag, budget):
    """半数名额优先留给小分差的预测正常窗口，余下优先复核回退窗口。"""
    ids = np.arange(len(gap))
    normal = ids[final == 0]
    first = normal[np.argsort(gap[normal], kind="stable")[: budget // 2]]
    rest = np.setdiff1d(ids, first)
    more = rest[np.lexsort((gap[rest], -flag[rest].astype(int)))[: budget - len(first)]]
    return np.isin(ids, np.r_[first, more])


def predict(x, k, notify=None):
    n = features(x)
    i = encode(x, notify)
    a, f, h, g = classify(n, i, model(k))
    review = rank(g, h, h != f.argmax(1), max(1, len(h) // 5))
    return n, a, f, h, g, review


def build():
    d = np.load(A / "data.npz")
    n = d["num"]
    i = d["img"].astype(float)
    y = d["y"]
    g = d["g"]
    expected = np.array([int(r["final"]) for r in rows("windows_v2.csv")])
    version = sha((A / "data.npz").read_bytes())
    info = dict(
        dataset=version,
        encoder_sha=sha((A / "encoder.onnx").read_bytes()),
        folds=[],
        window=W,
        alpha=1,
        ridge=0.01,
    )
    for k in range(5):
        train = (g != k) & ((g < 2) == (k < 2))
        test = g == k
        m = fit(n[train], i[train], y[train])
        _, _, p, _ = classify(n[test], i[test], m)
        if not np.array_equal(p, expected[test]):
            raise RuntimeError("分类与归档不一致")
        file = A / f"fold{k}.npz"
        np.savez(file, **m)
        info["folds"].append(
            dict(
                name=CONDITIONS[k],
                source=[CONDITIONS[j] for j in np.unique(g[train])],
                train=int(train.sum()),
                test=int(test.sum()),
                sha=sha(file.read_bytes()),
            )
        )
    info["version"] = sha(json.dumps(info, sort_keys=True).encode())[:12]
    (A / "model.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(info["version"], "通过 2114 窗预测一致性检查")


if __name__ == "__main__":
    build()
