"""Hybrid Vector RAG Retriever using TF-IDF (word + char n-grams) + SVD Dense Embeddings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.knowledge_base import build_rag_documents


@dataclass
class RetrievalHit:
    doc_id: str
    doc_type: str
    title: str
    department: str
    score: float
    lexical_score: float
    dense_score: float
    snippet: str
    metadata: dict[str, Any]


class HybridVectorRAG:
    """Combines sparse lexical TF-IDF (word + char_wb) with SVD dense embeddings via weighted fusion."""

    def __init__(self, documents: list[dict[str, Any]] | None = None, n_components: int = 10):
        self.documents = documents if documents is not None else build_rag_documents()
        corpus = [f"{d['title']} {d['text']}" for d in self.documents]

        # Word n-grams capture exact medical terms + Hindi tokens
        self.word_vectorizer = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            sublinear_tf=True,
            token_pattern=r"(?u)\b[\w\-]+\b",
        )
        self.word_matrix = self.word_vectorizer.fit_transform(corpus)

        # Char n-grams add Hinglish / typo resilience (e.g., "xray" vs "x-ray", "cardiologist" vs "cardio")
        self.char_vectorizer = TfidfVectorizer(
            lowercase=True,
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
        )
        self.char_matrix = self.char_vectorizer.fit_transform(corpus)

        # Dense latent semantic embeddings (TruncatedSVD over TF-IDF)
        max_k = max(2, min(n_components, self.word_matrix.shape[0] - 1, self.word_matrix.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=max_k, random_state=42)
        self.dense_embeddings = self.svd.fit_transform(self.word_matrix)

    def retrieve(
        self,
        query: str,
        top_k: int = 4,
        doc_type: str | None = None,
    ) -> list[RetrievalHit]:
        if not query or not query.strip():
            return []

        q_word = self.word_vectorizer.transform([query])
        q_char = self.char_vectorizer.transform([query])
        q_dense = self.svd.transform(q_word)

        sim_word = cosine_similarity(q_word, self.word_matrix).ravel()
        sim_char = cosine_similarity(q_char, self.char_matrix).ravel()

        # Guard against zero-norm dense vector when query has only OOV terms
        if np.linalg.norm(q_dense) > 1e-9:
            sim_dense = cosine_similarity(q_dense, self.dense_embeddings).ravel()
            sim_dense = np.clip(sim_dense, 0.0, 1.0)
        else:
            sim_dense = np.zeros(len(self.documents), dtype=float)

        lexical = 0.65 * sim_word + 0.35 * sim_char
        hybrid = 0.72 * lexical + 0.28 * sim_dense

        order = np.argsort(-hybrid)
        hits: list[RetrievalHit] = []
        for idx in order:
            doc = self.documents[int(idx)]
            if doc_type and doc["type"] != doc_type:
                continue
            hits.append(
                RetrievalHit(
                    doc_id=doc["doc_id"],
                    doc_type=doc["type"],
                    title=doc["title"],
                    department=doc["department"],
                    score=round(float(hybrid[idx]), 4),
                    lexical_score=round(float(lexical[idx]), 4),
                    dense_score=round(float(sim_dense[idx]), 4),
                    snippet=doc["text"][:220],
                    metadata=doc["metadata"],
                )
            )
            if len(hits) >= top_k:
                break

        return hits

    def corpus_stats(self) -> dict[str, Any]:
        return {
            "num_documents": len(self.documents),
            "word_vocab_size": len(self.word_vectorizer.vocabulary_),
            "char_vocab_size": len(self.char_vectorizer.vocabulary_),
            "dense_embedding_dim": int(self.dense_embeddings.shape[1]),
        }
