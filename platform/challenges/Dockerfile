# Linux amd64 and arm64. The CPU wheels avoid installing CUDA libraries.
FROM python:3.12.15-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70
COPY requirements-cpu.txt /tmp/requirements-cpu.txt
RUN python -m pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu 'torch==2.14.1+cpu' \
    && python -m pip install --no-cache-dir -r /tmp/requirements-cpu.txt \
    && python -m pip check \
    && python -c "import torch.distributed as d; assert d.is_gloo_available()"
WORKDIR /workspace
