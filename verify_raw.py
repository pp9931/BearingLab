"""按原始文件 SHA-256 和论文逐窗结果复核 CSV→ONNX→分类全流程。"""

import json
import sys
from pathlib import Path

import numpy as np
from engine import A, W, card, predict, read_signal, rows


def check(seu, jnu):
    truth = rows("windows_v2.csv")
    archive = np.load(A / "archive.npy", mmap_mode="r") if (A / "archive.npy").exists() else None
    buffers = []
    with np.load(A / "preview.npz") as subset:
        preview = dict(zip(subset["rows"],subset["signals"]))
    offsets = []
    counts = []
    cursor = 0
    for r in rows("files.csv"):
        path = Path(seu if int(r["condition"]) < 2 else jnu) / r["file"]
        x, meta = read_signal(path.read_bytes(), path.name)
        assert meta["sha"] == r["sha256"], path
        n, a, f, h, g, _ = predict(x, meta["fold"])
        sub = truth[cursor : cursor + len(x)]
        signal=x.astype("f")
        if archive is not None:
            np.testing.assert_array_equal(signal, archive[cursor : cursor + len(x)])
        for j, samples in enumerate(signal,cursor):
            if j in preview:
                np.testing.assert_array_equal(samples,preview[j])
        buffers.append(signal)
        assert all(
            t["file"] == path.name and int(t["start"]) == j * W
            for j, t in enumerate(sub)
        )
        delta = float(
            np.max(
                abs(
                    f
                    - np.array(
                        [
                            [float(t["unit_score" + str(i)]) for i in range(4)]
                            for t in sub
                        ]
                    )
                )
            )
        )
        assert np.array_equal(h, [int(t["final"]) for t in sub]), path
        assert np.array_equal(f.argmax(1), [int(t["unit"]) for t in sub])
        assert np.array_equal(a.argmax(1), [int(t["pred_GN"]) for t in sub])
        counts.append(dict(file=path.name, checked=len(x), max_score_error=delta))
        offsets.extend(meta["offsets"])
        cursor += len(x)
        print(path.name, len(h), delta, flush=True)
    assert cursor == len(truth) == 2114
    if "--restore" in sys.argv:
        from io import BytesIO
        from engine import sha
        out = BytesIO()
        np.save(out, np.concatenate(buffers))
        if sha(out.getvalue())!="2f0b23325448a4ca6d44400064c8adbb49e539f2bb82ccb758550dd59113fcff":
            raise RuntimeError("重建波形摘要与参考档案不一致")
        np.testing.assert_allclose(offsets, np.load(A / "dc.npy"))
        newfile=A / "archive.pending"
        newfile.write_bytes(out.getvalue())
        newfile.replace(A / "archive.npy")
    return counts, offsets


if __name__ == "__main__":
    results, offsets = check(*sys.argv[1:3])
    if "--store" in sys.argv:
        np.save(A / "dc.npy", offsets)
        (A / "parity.json").write_text(
            json.dumps(dict(version=card()["version"], results=results), indent=2)
        )
    else:
        np.testing.assert_allclose(offsets, np.load(A / "dc.npy"))
    print("Verified 2114 windows")
