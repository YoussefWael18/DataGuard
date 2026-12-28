"""Local ONNX encoders. They run on CPU from files in models/ and never open a network connection.

SentenceEncoder  text -> unit vector (all-MiniLM-L6-v2). Answers "what is this phrase about?"
NLIEncoder       (premise, hypothesis) -> P(entailment) (nli-MiniLM2-L6-H768). Answers "does this phrase
                 mean that the data is used for X?"
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .errors import AdvisorUnavailable


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)


class _OnnxModel:
    def __init__(self, folder: Path, max_length: int = 128, threads: int = 4):
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise AdvisorUnavailable("onnxruntime and tokenizers are needed (pip install -r requirements-ai.txt)") from exc
        folder = Path(folder)
        if not (folder / "model.onnx").exists():
            raise AdvisorUnavailable(f"model files not found in {folder.name}/ (run: python app.py models pull)")
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.log_severity_level = 3
        self.session = ort.InferenceSession(str(folder / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.session.get_inputs()}

    def _run(self, batch) -> tuple[np.ndarray, np.ndarray]:
        enc = self.tokenizer.encode_batch(batch)
        feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
        if "token_type_ids" in self.input_names:
            feed["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
        return self.session.run(None, feed)[0], feed["attention_mask"]


class SentenceEncoder(_OnnxModel):
    def embed(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch_size):
            hidden, mask = self._run(list(texts[i:i + batch_size]))
            m = mask[..., None].astype(float)
            out.append((hidden * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None))
        vecs = np.concatenate(out)
        return vecs / np.clip(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9, None)


class NLIEncoder(_OnnxModel):
    ENTAILMENT = 1  # label order of the cross-encoder/nli-* models: contradiction, entailment, neutral

    def entailment(self, pairs: list[tuple[str, str]], batch_size: int = 64) -> np.ndarray:
        out = []
        for i in range(0, len(pairs), batch_size):
            logits, _ = self._run(list(pairs[i:i + batch_size]))
            out.append(_softmax(logits)[:, self.ENTAILMENT])
        return np.concatenate(out)
