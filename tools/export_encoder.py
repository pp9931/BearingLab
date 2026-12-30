"""从指定 Ultralytics v8.3.0 分类权重导出冻结的池化层及图像缩放。"""

from pathlib import Path

import torch
from net import load

torch.set_num_threads(2)


class Encoder(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = load()

    def forward(self, x):
        t = torch.nn.functional.interpolate(
            x, size=(160, 160), mode="bilinear", align_corners=False
        )
        return self.encoder(t.repeat(1, 3, 1, 1))


if __name__ == "__main__":
    m = Encoder().eval()
    target = Path(__file__).resolve().parents[1] / "assets" / "encoder.onnx"
    with torch.inference_mode():
        torch.onnx.export(
            m,
            torch.zeros(2, 1, 129, 125),
            str(target),
            opset_version=17,
            dynamo=False,
            input_names=["spectrum"],
            output_names=["embedding"],
            dynamic_axes={"spectrum": {0: "windows"}, "embedding": {0: "windows"}},
        )
    print(target, target.stat().st_size)
