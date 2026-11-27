"""Operator-run retry worker for queued private-media deletions."""
from app.account_store import init_db
from app.media_service import process_deletion_queue

if __name__ == "__main__":
    init_db()
    result = process_deletion_queue(limit=100)
    print(f"Processed: {result['processed']}; failed: {result['failed']}")
