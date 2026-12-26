"""Optional offline Chinese sentence embeddings. No model downloads at runtime."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile


ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "private" / "models" / "bge-small-zh-v1.5"
CACHE = ROOT / "private" / "semantic-index.npz"
REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
FILES = {
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "onnx/model.onnx": "69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a",
}
DIM = 512


def verified(path, digest):
    return path.is_file() and sha256(path.read_bytes()).hexdigest() == digest


class LocalIndex:
    """Encode each excerpt independently. Only score the caller's eligible rows."""

    def __init__(self, items):
        packages = ROOT / ".venv" / "semantic"
        if packages.is_dir() and str(packages) not in sys.path:
            sys.path.append(str(packages))
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        self.tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=160)
        self.tokenizer.enable_padding(pad_to_multiple_of=8)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        self.session = ort.InferenceSession(str(MODEL / "model.onnx"), sess_options=options,
                                            providers=["CPUExecutionProvider"])
        self.positions = {m: i for i, m in enumerate(items)}
        self.vectors = self._load_or_build(items)

    def _encode(self, texts):
        np = self.np
        tokens = self.tokenizer.encode_batch(texts)
        batch = {"input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
                 "attention_mask": np.array([t.attention_mask for t in tokens], dtype=np.int64),
                 "token_type_ids": np.array([t.type_ids for t in tokens], dtype=np.int64)}
        vectors = self.session.run(["last_hidden_state"], batch)[0][:, 0, :]
        return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)

    def _load_or_build(self, items):
        # No user text, conversation IDs or dates are persisted in the cache.
        # Vectors are still private. Invalidate when the visible excerpts change.
        np = self.np
        cache = CACHE
        signature = sha256((REVISION + "-cls-160-v1").encode())
        for m in items:
            signature.update(m.text.encode("utf-8") + b"\0")
        key = signature.hexdigest()
        shape = (len(items), DIM)
        if cache.exists():
            try:
                with np.load(cache, allow_pickle=False) as data:
                    if data["key"].item() == key:
                        vectors = data["vectors"]
                        if vectors.shape == shape and vectors.dtype == np.float32 and np.isfinite(vectors).all():
                            return vectors
            except (KeyError, ValueError, OSError, EOFError, BadZipFile):
                pass
        print(f"正在本机为 {len(items)} 条可用记忆建立语义索引…", flush=True)
        vectors = np.empty(shape, dtype=np.float32)
        order = sorted(range(len(items)), key=lambda i: len(items[i].text))
        for offset in range(0, len(items), 32):
            ids = order[offset:offset+32]
            vectors[ids] = self._encode([items[i].text for i in ids])
        with NamedTemporaryFile(dir=cache.parent, delete=False) as tmp:
            np.savez(tmp, key=key, vectors=vectors)
        Path(tmp.name).replace(cache)
        return vectors

    def scores(self, query, candidates):
        if not candidates:
            return {}
        q = self._encode([query])[0]
        rows = self.vectors[[self.positions[m] for m in candidates]]
        similarity = self.np.einsum("ij,j->i", rows, q)
        return {m: round(float(s), 4) for m, s in zip(candidates, similarity)}

    def related(self, anchors, candidates):
        rows = self.vectors[[self.positions[m] for m in candidates]]
        previous = self.vectors[[self.positions[m] for m in anchors]]
        scores = (rows @ previous.T).max(axis=1)
        return {m: round(float(s), 4) for m, s in zip(candidates, scores)}


def open_local(items):
    if not MODEL.exists() or not items:
        return None
    try:
        if all(verified(MODEL / Path(name).name, digest) for name, digest in FILES.items()):
            return LocalIndex(items)
        print("本地语义模型文件不完整或校验失败。", file=sys.stderr)
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        print(f"无法加载本地语义索引（{type(error).__name__}）。", file=sys.stderr)
    return None
