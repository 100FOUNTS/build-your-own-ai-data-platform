FROM python:3.12.15-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70
ENV PYTHONPATH=/lab/ot:/lab/sim PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY ot/requirements.txt /lab/requirements.txt
RUN pip install --no-cache-dir -r /lab/requirements.txt
COPY ot/ /lab/ot/
COPY sim/physics.py /lab/sim/physics.py
CMD ["python", "/lab/ot/plc/server.py"]
