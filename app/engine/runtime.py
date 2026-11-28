"""Runtime boundary for a future owned photorealistic inference implementation."""
from dataclasses import dataclass
from typing import Protocol


class EngineNotReadyError(RuntimeError):
    """Raised rather than returning fabricated frames when no qualified model exists."""


@dataclass(frozen=True)
class EngineCapability:
    name: str
    contract_version: str
    available: bool
    qualified: bool
    status: str
    supported_modes: tuple[str, ...]
    planned_modes: tuple[str, ...]
    reason: str


class SwapEngineRuntime(Protocol):
    async def capability(self) -> EngineCapability: ...
    async def prepare_identity(self, identity_id: str, owner_account_id: str) -> None: ...
    async def start_session(self, session_id: str, identity_id: str, mode: str) -> None: ...
    async def process_frame(self, session_id: str, frame: bytes, motion: dict) -> bytes: ...
    async def stop_session(self, session_id: str) -> None: ...


class UnavailableSwapEngine:
    """Safe default until a real, benchmarked inference runtime is installed."""
    async def capability(self) -> EngineCapability:
        return EngineCapability(
            name="SPEEDY LIVE Photorealistic Swap Engine",
            contract_version="1.0.0",
            available=False,
            qualified=False,
            status="foundation_only",
            supported_modes=(),
            planned_modes=("photo", "face", "body", "movement", "full"),
            reason="No photo-conditioned inference model/runtime is installed and qualified.",
        )

    async def prepare_identity(self, identity_id: str, owner_account_id: str) -> None:
        raise EngineNotReadyError("Photorealistic identity reconstruction is not deployed")

    async def start_session(self, session_id: str, identity_id: str, mode: str) -> None:
        raise EngineNotReadyError("Live swap sessions are not enabled")

    async def process_frame(self, session_id: str, frame: bytes, motion: dict) -> bytes:
        raise EngineNotReadyError("Photorealistic frame inference is not deployed")

    async def stop_session(self, session_id: str) -> None:
        return None


swap_engine: SwapEngineRuntime = UnavailableSwapEngine()
