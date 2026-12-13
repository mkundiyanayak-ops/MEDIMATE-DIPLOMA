import json
import os
import numpy as np

try:
    import faiss
except ImportError:
    faiss = None

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None

try:
    from transformers import pipeline
except ImportError:
    pipeline = None


class MedicalRAGEngine:
    """
    Transformer-powered Retrieval-Augmented Generation (RAG) engine.
    Uses a HuggingFace SentenceTransformer to embed medical knowledge chunks,
    indexes them with FAISS (with NumPy cosine fallback), and optionally uses a
    HuggingFace zero-shot / text-classification Transformer for intent/triage.
    """

    def __init__(self, kb_path=None):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.kb_path = kb_path or os.path.join(base_dir, "data", "medical_knowledge.json")
        self.documents = self._load_knowledge_base()
        self.embedder = None
        self.index = None
        self.doc_embeddings = None
        self.classifier = None
        self._init_models()

    def _load_knowledge_base(self):
        if not os.path.exists(self.kb_path):
            return []
        with open(self.kb_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _init_models(self):
        if not self.documents:
            return

        if SentenceTransformer is not None:
            try:
                model_name = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
                try:
                    self.embedder = SentenceTransformer(model_name, local_files_only=True)
                except Exception:
                    self.embedder = SentenceTransformer(model_name)
                texts = [
                    f"{doc['category']} - {doc['title']}: {doc['content']}"
                    for doc in self.documents
                ]
                embeddings = self.embedder.encode(texts, convert_to_numpy=True, normalize_embeddings=True)
                self.doc_embeddings = embeddings.astype("float32")

                if faiss is not None:
                    dim = self.doc_embeddings.shape[1]
                    self.index = faiss.IndexFlatIP(dim)
                    self.index.add(self.doc_embeddings)
            except Exception as e:
                print(f"[RAG] Embedding model init warning: {e}")

    def retrieve(self, query, top_k=3):
        """Retrieve top_k relevant medical knowledge chunks for a query."""
        if not self.documents:
            return []

        if self.embedder is not None and self.doc_embeddings is not None:
            query_vec = self.embedder.encode(
                [query], convert_to_numpy=True, normalize_embeddings=True
            ).astype("float32")

            if self.index is not None:
                scores, indices = self.index.search(query_vec, min(top_k, len(self.documents)))
                results = []
                for score, idx in zip(scores[0], indices[0]):
                    if idx >= 0:
                        doc = dict(self.documents[idx])
                        doc["score"] = round(float(score), 4)
                        results.append(doc)
                return results
            else:
                sims = np.dot(self.doc_embeddings, query_vec[0])
                top_indices = np.argsort(-sims)[:top_k]
                results = []
                for idx in top_indices:
                    doc = dict(self.documents[idx])
                    doc["score"] = round(float(sims[idx]), 4)
                    results.append(doc)
                return results

        # Lightweight keyword fallback if embedder couldn't load offline
        q_words = set(query.lower().split())
        scored = []
        for doc in self.documents:
            text = f"{doc['category']} {doc['title']} {doc['content']}".lower()
            overlap = sum(1 for w in q_words if w in text)
            d = dict(doc)
            d["score"] = float(overlap)
            scored.append(d)
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]
