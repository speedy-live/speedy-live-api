"""Cloudflare Python Worker entrypoint for the D1/KV-backed API."""
import json
from workers import WorkerEntrypoint, asgi

from app.cloudflare_app import app
from app.d1_media_repository import D1MediaRepository
from app.media_deletion_consumer import process_deletion_message


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await asgi.fetch(app, request, self.env)

    async def queue(self, batch):
        messages = batch.messages
        debug = str(getattr(self.env, "DEBUG", "")).lower() == "true"
        if debug:
            print(f"SPEEDY LIVE queue event received: {len(messages)} message(s)")
        for message in messages:
            completed = await process_deletion_message(
                message,
                self.env.DB,
                self.env.MEDIA_KV,
            )
            if debug:
                print(
                    "SPEEDY LIVE queue message acknowledged"
                    if completed
                    else "SPEEDY LIVE queue message scheduled for retry or discarded"
                )

    async def scheduled(self, controller, env, ctx):
        # Recover jobs persisted in D1 if an upload/delete request could not
        # publish to the Queue, or if a previous queue delivery was exhausted.
        repository = D1MediaRepository(env.DB)
        pending = await repository.pending_deletions(limit=100)
        debug = str(getattr(env, "DEBUG", "")).lower() == "true"
        if debug:
            print(f"SPEEDY LIVE deletion recovery found {len(pending)} pending job(s)")
        for item in pending:
            await env.MEDIA_DELETIONS.send(json.dumps({"media_id": item["media_id"]}), contentType="text")
