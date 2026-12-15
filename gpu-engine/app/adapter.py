"""Strict adapter boundary between the service and real model inference."""
from dataclasses import dataclass
from typing import Protocol


MODES = ("photo", "face", "body", "movement", "full")


@dataclass(frozen=True)
class AdapterStatus:
    loaded: bool
    qualified_modes: tuple[str, ...]
    model_name: str | None
    model_version: str | None
    reason: str


class InferenceAdapter(Protocol):
    async def status(self) -> AdapterStatus: ...
    async def infer(self, *, mode: str, source: bytes, identity: bytes) -> bytes: ...
    async def animate_portrait(self, *, identity_image: bytes, driving_video: bytes) -> bytes: ...


class UnavailableAdapter:
    """Fail-closed default. It cannot fabricate swapped images or videos."""
    async def status(self) -> AdapterStatus:
        return AdapterStatus(
            loaded=False,
            qualified_modes=(),
            model_name=None,
            model_version=None,
            reason="No real model adapter and qualified model weights are installed.",
        )

    async def infer(self, *, mode: str, source: bytes, identity: bytes) -> bytes:
        raise RuntimeError("Inference is disabled: no qualified model is installed.")

    async def animate_portrait(self, *, identity_image: bytes, driving_video: bytes) -> bytes:
        raise RuntimeError("Portrait animation is disabled: no qualified face model is installed.")


adapter: InferenceAdapter = UnavailableAdapter()
