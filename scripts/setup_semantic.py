"""Fetch the pinned public ONNX model. Never reads the user's export or API key."""

from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from shutil import copyfileobj

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pastme.semantic import FILES, MODEL, REVISION, verified


def main():
    base = f"https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/{REVISION}/"
    MODEL.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        dest = MODEL / Path(name).name
        if not verified(dest, digest):
            print(f"Downloading {name}", flush=True)
            with NamedTemporaryFile(dir=MODEL, delete=False) as tmp:
                with urlopen(base + name, timeout=90) as response:
                    copyfileobj(response, tmp)
            path = Path(tmp.name)
            if not verified(path, digest):
                raise ValueError(f"Unexpected checksum for {name}")
            path.replace(dest)
        print(f"Verified {dest.name}")


if __name__ == "__main__":
    main()
