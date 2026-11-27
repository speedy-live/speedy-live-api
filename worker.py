"""Cloudflare Worker entrypoint (staging scaffold; not wired for deployment yet).

The HTTP FastAPI app still uses its local SQLite/filesystem adapters. Do not
point Wrangler at this entrypoint until the request-scoped D1/R2 auth and media
routes, and a Workers-compatible email delivery adapter, are fully integrated.
"""
from workers import WorkerEntrypoint
from workers import asgi

from app.main import app
from app.media_deletion_consumer import process_deletion_message


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await asgi.fetch(app, request, self.env)

    async def queue(self, batch):
        for message in batch.messages:
            await process_deletion_message(
                message,
                self.env.DB,
                self.env.MEDIA,
            )
