"""Authenticated discovery of the separately hosted GPU inference service."""
import httpx

from .runtime import EngineCapability, swap_engine

VALID_MODES = ("photo", "face", "body", "movement", "full")


async def get_engine_capability(env) -> EngineCapability:
    base_url = str(getattr(env, "ENGINE_BASE_URL", "") or "").strip().rstrip("/")
    token = str(getattr(env, "ENGINE_SERVICE_TOKEN", "") or "")
    if not base_url.startswith("https://") or len(token) < 32:
        return await swap_engine.capability()

    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
            response = await client.get(
                f"{base_url}/v1/capabilities",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
        if response.status_code != 200:
            raise ValueError("GPU capability endpoint rejected the request")
        payload = response.json()
        qualified = tuple(
            mode for mode in payload.get("qualified_modes", [])
            if mode in VALID_MODES
        )
        available = payload.get("available") is True and bool(qualified)
        model_name = payload.get("model_name")
        model_version = payload.get("model_version")
        qualified = qualified if available and model_name and model_version else ()
        return EngineCapability(
            name=str(payload.get("engine") or "SPEEDY LIVE GPU inference")[:120],
            contract_version="1.0.0",
            available=bool(qualified),
            qualified=bool(qualified),
            status="qualified" if qualified else "foundation_only",
            supported_modes=qualified,
            planned_modes=tuple(mode for mode in VALID_MODES if mode not in qualified),
            reason=str(payload.get("reason") or (
                "GPU service has no qualified model modes." if not qualified
                else "GPU inference service is ready."
            ))[:300],
        )
    except Exception:
        # Never infer readiness from a configured URL or an HTTP server being alive.
        return await swap_engine.capability()
