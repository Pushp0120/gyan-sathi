"""Re-embed knowledge chunks with the currently configured embedding model.

NVIDIA retired nvidia/nemotron-3-embed-1b (HTTP 410 Gone), so chunks embedded
with it sit in a different vector space from the replacement model
(nvidia/nemotron-3.5-embed-1b) and distance-based search stops being
meaningful. Run this once after any AI_EMBEDDING_MODEL change.

Chat keeps working while this runs (retrieval degrades to keyword search).

Usage (from the repo root, with DATABASE_URL set):
    PYTHONPATH=backend python scripts/reembed_chunks.py --dry-run --limit 20
    PYTHONPATH=backend python scripts/reembed_chunks.py
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.database import SessionLocal  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.models.knowledge import KnowledgeChunk  # noqa: E402
from app.services.embedding_service import embed_texts  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, default=16,
                        help="chunks per embedding request (default 16)")
    parser.add_argument("--limit", type=int, default=0,
                        help="only process the first N chunks (0 = all)")
    parser.add_argument("--dry-run", action="store_true",
                        help="embed but roll back instead of writing")
    args = parser.parse_args()

    settings = get_settings()
    print(f"embedding model: {settings.ai_embedding_model} "
          f"(dim {settings.ai_embedding_dim})")

    db = SessionLocal()
    done = 0
    offset = 0
    try:
        while True:
            budget = args.batch
            if args.limit:
                budget = min(budget, args.limit - done)
                if budget <= 0:
                    break
            rows = (db.query(KnowledgeChunk)
                    .order_by(KnowledgeChunk.id)
                    .offset(offset)
                    .limit(budget)
                    .all())
            if not rows:
                break
            texts = [(r.content or "").strip() for r in rows]
            vecs = embed_texts(texts, input_type="passage")
            if len(vecs) != len(rows):
                raise RuntimeError(f"got {len(vecs)} vectors for {len(rows)} chunks")
            for row, vec in zip(rows, vecs):
                row.embedding = vec
            done += len(rows)
            offset += len(rows)
            if args.dry_run:
                db.rollback()
            else:
                db.commit()
            print(f"re-embedded {done} chunks")
    finally:
        db.close()

    print(("dry run: " if args.dry_run else "") + f"done, {done} chunks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
