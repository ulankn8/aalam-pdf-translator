# SPDX-License-Identifier: AGPL-3.0-only
# Source-only preview. Asset acquisition is an explicit separate operator action.
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core libglib2.0-0 libgl1 && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 1000 --create-home worker
WORKDIR /translator
COPY requirements.txt requirements-tested.lock ./
RUN python -m pip install --no-cache-dir --upgrade pip==26.2 && pip install --no-cache-dir -r requirements.txt -c requirements-tested.lock
COPY layout_worker.py runtime.py providers.py translate_pdf.py sandbox_entry.py LICENSE NOTICE ./
USER worker
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "/translator/translate_pdf.py"]
