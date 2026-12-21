FROM astral/uv:0.13.5 AS uv
FROM python:3.12.16-slim-bookworm

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /deps
COPY pyproject.toml uv.lock ./
RUN uv export -q --frozen --only-group vision --only-group dev --no-header -o /tmp/vision-requirements.txt \
    && uv export -q --frozen --no-header --no-hashes -o /tmp/project-constraints.txt \
    && uv pip sync --system --no-cache /tmp/vision-requirements.txt \
    && uv pip install --system --no-cache --constraint /tmp/project-constraints.txt --torch-backend cpu 'torch==2.14.1+cpu' \
    && rm /tmp/vision-requirements.txt /tmp/project-constraints.txt \
    && python -c 'import onnx, onnxruntime, torch; assert torch.version.cuda is None'

WORKDIR /repo
