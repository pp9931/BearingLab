"""批量推理并导出逐窗报告，复用工作台的导入、去重、入库和导出代码。"""

import argparse
import sys
from pathlib import Path

from app import app, get


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument(
        "--condition", choices=["auto", "0", "1", "2", "3", "4"], default="auto"
    )
    p.add_argument("--out", type=Path, default=Path("reports"))
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    code = 0
    with app.test_client() as client:
        for f in args.files:
            try:
                with f.open("rb") as data:
                    r = client.post(
                        "/api/import",
                        headers={"X-BearingLab": "local"},
                        data={"file": (data, f.name), "condition": args.condition},
                    )
                if r.status_code != 200:
                    raise ValueError((r.json or {}).get("error", r.status_code))
                rid = r.json["id"]
                meta, _ = get(rid)
                target = args.out / ("巡检_" + f.stem + "_" + rid[:8] + ".csv")
                result = client.get("/api/run/" + rid + "/report.csv")
                if result.status_code != 200:
                    raise ValueError("报告导出失败")
                target.write_bytes(result.data)
                print(
                    f"{f.name}  共 {meta['count']} 窗，疑似故障 {meta['faults']} 窗，建议复核 {meta['flag']} 窗  {target}"
                )
            except (ValueError, OSError) as e:
                print(f"{f.name}  {e}", file=sys.stderr)
                code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
