"""
Download the embedding and reranker models ahead of time, so a container
doesn't fetch them on its first request. Used by the Dockerfile at build
time; can also be run locally:  python scripts/download_models.py

Deliberately doesn't import `app`, so the Docker layer holding the models
isn't rebuilt on every code change.
"""
import os

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
MODEL_CACHE_DIR = os.getenv("MODEL_CACHE_DIR") or None


def download_embedding_model():
    from fastembed import TextEmbedding

    model = TextEmbedding(model_name=EMBEDDING_MODEL, cache_dir=MODEL_CACHE_DIR)
    dims = len(next(iter(model.embed(["warm up"]))))
    print(f"Embedding model ready: {EMBEDDING_MODEL} ({dims}-d)")


def download_reranker_model():
    # Mirrors RerankerService._get_model: quantized ONNX first, then plain.
    from huggingface_hub import hf_hub_download

    for filename in ("onnx/model_quint8_avx2.onnx", "onnx/model.onnx"):
        try:
            hf_hub_download(repo_id=RERANKER_MODEL, filename=filename)
            break
        except Exception:
            continue
    else:
        raise RuntimeError(f"No ONNX weights found for reranker {RERANKER_MODEL}")

    hf_hub_download(repo_id=RERANKER_MODEL, filename="tokenizer.json")
    print(f"Reranker model ready: {RERANKER_MODEL}")


if __name__ == "__main__":
    download_embedding_model()
    download_reranker_model()
