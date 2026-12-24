# Research-only training image. Never use this image for customer inference.
FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-devel

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /opt/speedy-live/research

# The base image supplies CUDA-enabled PyTorch 2.5.1. Install only the
# matching torchvision and image dependency; do not replace torch with a CPU wheel.
RUN python -c "import torch; assert torch.cuda.is_available() is False or torch.version.cuda is not None" \
    && pip install --no-cache-dir --no-deps torchvision==0.20.1 \
    && pip install --no-cache-dir Pillow==11.1.0

COPY . .

RUN useradd --system --create-home --uid 10001 trainer \
    && mkdir -p /data /models \
    && chown -R trainer:trainer /opt/speedy-live /data /models

USER trainer
ENTRYPOINT ["bash", "run_training.sh"]
