import re
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from huggingface_hub import snapshot_download
from rank_bm25 import BM25Okapi

from .catalog import RECORDS, ROOT, VERSION

REV = "d13954661f83248295ba75c1ed411eef3b7b936e"
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CACHE = ROOT / ".cache"
INDEX = CACHE / f"{VERSION}-{REV}.npz"


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def encoder():
    return TextEmbedding(
        model_name=MODEL, specific_model_path=str(CACHE / REV), threads=2
    )


def build():
    snapshot_download(
        "Qdrant/all-MiniLM-L6-v2-onnx",
        revision=REV,
        local_dir=CACHE / REV,
        allow_patterns=["*.json", "model.onnx", "vocab.txt", "*.txt"],
    )
    vectors = list(
        encoder().embed([r["title"] + ". " + r["text"] for r in RECORDS.values()])
    )
    np.savez_compressed(INDEX, ids=list(RECORDS), vectors=vectors)


class Index:
    def __init__(self):
        with np.load(INDEX) as data:
            self.ids = data["ids"].tolist()
            self.vectors = data["vectors"]
        self.encoder = encoder()
        self.bm25 = BM25Okapi(
            [tokens(RECORDS[i]["title"] + " " + RECORDS[i]["text"]) for i in self.ids]
        )

    def search(self, query, project_id="", mode="hybrid"):
        keyword = self.bm25.get_scores(tokens(query))
        semantic = self.vectors @ next(self.encoder.embed([query]))
        scores = np.zeros(len(self.ids))
        for values, enabled in [
            (keyword, mode != "semantic"),
            (semantic, mode != "keyword"),
        ]:
            if enabled:
                for rank, i in enumerate(np.argsort(-values)):
                    if values[i] > 0:
                        scores[i] += 1 / (10 + rank)
        if project_id in self.ids:
            scores[self.ids.index(project_id)] += 0.04
        return [
            dict(RECORDS[self.ids[i]], score=round(float(scores[i]), 4))
            for i in np.argsort(-scores)[:3]
            if scores[i] > 0
        ]


if __name__ == "__main__":
    build()
