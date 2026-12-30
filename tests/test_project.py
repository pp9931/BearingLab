"""真实样例、论文归档和本地 API 回归测试。在项目根目录运行 unittest discover -s tests。"""

import base64
import csv
import io
import os
import tempfile
import unittest

import numpy as np

tmp = tempfile.TemporaryDirectory()
os.environ["LAB_HOME"] = tmp.name
from app import ARCH, EVAL, app, segments
from engine import ROOT, A, W, classify, model, rank, read_signal, rows


def tearDownModule():
    tmp.cleanup()


class TestProject(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def post(self, path, **kwargs):
        reply = self.client.post(path, headers={"X-BearingLab": "local"}, **kwargs)
        reply.request.input_stream.close()
        return reply

    def upload(self, file):
        p = ROOT / "samples" / file
        response = self.post(
            "/api/import", data={"file": (io.BytesIO(p.read_bytes()), p.name)}
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def test_real_end_to_end(self):
        for name in ["ib800_2.csv", "n600_3_2.csv", "outer_30_2.csv"]:
            rid = self.upload(name)["id"]
            self.assertEqual(self.upload(name), dict(id=rid, duplicate=True))
            url = "/api/run/" + rid
            result = self.client.get(url).json
            original = next(w for m, w in ARCH.values() if m["name"] == name)
            self.assertEqual(len(result["wins"]), 12)
            for w, ref in zip(result["wins"], original):
                self.assertEqual(
                    (w["h"], w["u"], w["v"]), (ref["h"], ref["u"], ref["v"])
                )
                np.testing.assert_allclose(w["stats"], ref["stats"], atol=1e-8)
            data = self.client.get(url + "/signal/0").json
            self.assertEqual(len(data["wave"]), W)
            self.assertEqual(len(base64.b64decode(data["spec"])), 129 * 125)
            self.assertEqual(self.client.get(url + "/signal/12").status_code, 404)
            self.assertEqual(
                self.client.get(url + "/signal/0").json["wave"][0], data["wave"][0]
            )

    def test_archive(self):
        self.assertEqual((len(ARCH), len(EVAL)), (20, 2114))
        self.assertEqual(sum(len(segments(ws)) for m, ws in ARCH.values()), 83)
        self.assertEqual(sum(m["faults"] for m, ws in ARCH.values()), 1280)
        errors = [w for w in EVAL if w["Final"] != w["y"]]
        self.assertEqual(
            (
                len(errors),
                sum(w["Final"] == 0 for w in errors),
                sum(w["y"] == 0 for w in errors),
            ),
            (150, 31, 0),
        )
        self.assertEqual(
            [sum(w["reserve"][i] for w in errors) for i in range(5)],
            [119, 120, 96, 65, 31],
        )
        self.assertEqual(
            [sum(w["reserve"][i] and not w["Final"] for w in errors) for i in range(5)],
            [3, 28, 31, 31, 31],
        )
        for k in range(5):
            group = [w for w in EVAL if w["k"] == k]
            for r in rows("comparison_v2.csv"):
                key = r["model"]
                if key == "WDCNN":
                    continue
                cm = np.zeros((4, 4))
                for w in group:
                    cm[w["y"], w[key]] += 1
                f1 = (50 * np.diag(cm) / (cm.sum(0) + cm.sum(1))).sum()
                self.assertAlmostEqual(f1, float(r[str(k)]))

    def test_frozen_models(self):
        with np.load(A / "data.npz") as data:
            for k in range(5):
                b = data["g"] == k
                a, f, h, gap = classify(
                    data["num"][b], data["img"][b].astype(float), model(k)
                )
                group = [w for w in EVAL if w["k"] == k]
                np.testing.assert_array_equal(h, [w["Final"] for w in group])
                picked = rank(gap, h, h != f.argmax(1), len(h) // 5)
                np.testing.assert_array_equal(picked, [w["reserve"][2] for w in group])

    def test_reject_invalid(self):
        raw = (ROOT / "samples" / "ib800_2.csv").read_bytes()
        for d in [b"", b"1\n", b"\n" + raw, b"NaN\n" + raw, b"0\n" * W, b"4,2\n" + raw]:
            with self.assertRaises(ValueError):
                read_signal(d, "ib800_2.csv")
        with self.assertRaises(ValueError):
            read_signal(raw, "ib800_2.csv", "1")
        with self.assertRaises(ValueError):
            read_signal(raw, "unknown.csv")
        self.assertEqual(self.client.post("/api/import").status_code, 403)
        self.assertEqual(
            self.post(
                "/api/import", data={"file": (io.BytesIO(raw), "test.png")}
            ).status_code,
            422,
        )

    def test_review_and_export(self):
        url = "/api/run/A11"
        w = self.client.get(url).json["wins"][0]
        path = url + "/review/0"
        data = dict(person="测试", status="修正类别", label=(w["h"] + 1) % 4, memo="")
        self.assertEqual(self.post(path, json=data).status_code, 422)
        data["memo"] = "=1+1"
        self.assertEqual(self.post(path, json=data).status_code, 200)
        upd = self.client.get(url).json["wins"][0]
        self.assertEqual(upd["h"], w["h"])
        self.assertEqual(upd["note"]["label"], data["label"])
        report = self.client.get(url + "/report.csv")
        lines = list(csv.reader(io.StringIO(report.data.decode("utf-8-sig"))))
        self.assertEqual(len(lines), 62)
        self.assertIn("'=1+1", lines[1])
        self.assertTrue(all(len(r) == len(lines[0]) for r in lines))
        self.assertEqual(
            self.post(path, json=dict(data, status="重新待审")).status_code, 200
        )
        self.assertEqual(len(self.client.get(url).json["log"]), 2)

    def test_segments_and_source_rows(self):
        total = 0
        for rid, (meta, wins) in ARCH.items():
            report = self.client.get("/api/run/" + rid + "/report.csv")
            rows = list(csv.DictReader(io.StringIO(report.data.decode("utf-8-sig"))))
            self.assertEqual(len(rows), len(wins))
            seg = 0
            prev = 0
            for i, (w, r) in enumerate(zip(wins, rows)):
                if w["h"] and prev != w["h"]:
                    seg += 1
                prev = w["h"]
                self.assertEqual(r["故障段号(文件内)"], str(seg) if prev else "")
                self.assertEqual(int(r["CSV起始行"]), meta["header"] + W * i + 1)
                self.assertEqual(int(r["CSV结束行(含)"]), meta["header"] + W * (i + 1))
                self.assertEqual(r["记录ID"], rid)
                self.assertEqual(r["名额范围"], "按工况")
            total += seg
        self.assertEqual(total, 83)

    def test_invalid_rows_and_boundaries(self):
        raw = (ROOT / "samples" / "ib800_2.csv").read_bytes().splitlines()
        for invalid in (b"nan", b"-inf", b"", b"1e80"):
            with self.assertRaisesRegex(ValueError, "第 10 行"):
                read_signal(b"\n".join(raw[:9] + [invalid] + raw[10:]), "ib800_2.csv")
        x, meta = read_signal(b"\n".join(raw[: W + 5]), "ib800_2.csv")
        self.assertEqual((len(x), meta["tail"]), (1, 5))
        self.assertEqual(
            self.post(
                "/api/run/A01/review/0", json=dict(person=None, status="需复测")
            ).status_code,
            422,
        )

    def test_queue_coverage(self):
        selected = [w for w in EVAL if w["reserve"][2]]
        self.assertEqual(
            (
                len(selected),
                sum(w["y"] != w["Final"] for w in selected),
                sum(w["y"] != 0 and w["Final"] == 0 for w in selected),
            ),
            (421, 96, 31),
        )
        self.assertEqual(sum(w["Unit"] == 0 and w["Final"] != 0 for w in EVAL), 98)
        self.assertEqual(
            sum(w["Unit"] == 0 and w["Final"] == w["y"] != 0 for w in EVAL), 1
        )
        self.assertEqual(
            sum(w["GN"] != w["y"] and w["Final"] == w["y"] for w in EVAL), 29
        )
        self.assertEqual(
            sum(w["GN"] == w["y"] and w["Final"] != w["y"] for w in EVAL), 4
        )

    def test_public_preview(self):
        for row in EVAL:
            if row["Final"] != row["y"] or row["i"] < 12:
                data = self.client.get(f"/api/run/{row['id']}/signal/{row['i']}").json
                self.assertEqual(len(data["wave"]), W)
        if not (A / "archive.npy").exists():
            partial = self.client.get("/api/run/A11/signal/13").json
            self.assertIsNone(partial["wave"])
            self.assertIn("重建", partial["message"])
