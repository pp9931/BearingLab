import enum
from pathlib import Path

import torch
import torch.nn as nn


class Conv(nn.Module):
    def forward(self, x):
        return self.act(self.bn(self.conv(x)))


class Bottleneck(nn.Module):
    def forward(self, x):
        y = self.cv2(self.cv1(x))
        return x + y if self.add else y


class C2f(nn.Module):
    def forward(self, x):
        y = list(self.cv1(x).chunk(2, 1))
        for m in self.m:
            y.append(m(y[-1]))
        return self.cv2(torch.cat(y, 1))


class Classify(nn.Module):
    def forward(self, x):
        return self.pool(self.conv(x)).flatten(1)


class ClassificationModel(nn.Module):
    def forward(self, x):
        return self.model(x)


class InterpolationMode(enum.Enum):
    BILINEAR = "bilinear"
    BICUBIC = "bicubic"


class Ignore:
    pass


def load():
    f = Path(__file__).parent / "yolov8n-cls.pt"
    import hashlib

    if (
        hashlib.sha256(f.read_bytes()).hexdigest()
        != "11fa19f2aea79bc960d680a13f82f22105982b325eb9e17a4a5e1a9f8245980a"
    ):
        raise ValueError("Check yolov8n-cls.pt SHA-256")

    def limited(obj, attr):
        if obj is not InterpolationMode or attr != "BILINEAR":
            raise ValueError(attr)
        return getattr(obj, attr)

    items = []
    for key in torch.serialization.get_unsafe_globals_in_checkpoint(f):
        typ = key.split(".")[-1]
        if key.startswith("torch.nn."):
            cls = getattr(nn, typ)
        elif key.startswith("torchvision.transforms.transforms"):
            cls = Ignore
        elif key == "builtins.getattr":
            cls = limited
        else:
            cls = globals()[typ]
        items.append((cls, key))
    with torch.serialization.safe_globals(items):
        d = torch.load(f, weights_only=True, map_location="cpu")
    m = d["model"].float().eval()
    return m


if __name__ == "__main__":
    m = load()
    print(m.model[-1], m(torch.zeros(2, 3, 128, 128)).shape)
