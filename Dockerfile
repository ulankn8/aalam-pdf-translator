# SPDX-License-Identifier: AGPL-3.0-only
# Source-only preview. Asset acquisition is an explicit separate operator action.
FROM python:3.12-slim-bookworm AS patched-native
RUN apt-get update && apt-get install -y --no-install-recommends build-essential patch && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir swig==4.5.1
WORKDIR /build
COPY docs/native-source.json ./native-source.json
COPY scripts/fetch_native_source.py ./fetch_native_source.py
COPY patches/ ./patches/
RUN python fetch_native_source.py && tar -xzf mupdf-1.28.2-source.tar.gz && patch -d mupdf-1.28.2-source -p1 < patches/mupdf-709768.patch && patch -d mupdf-1.28.2-source -p1 < patches/mupdf-python3.patch && tar -xzf pymupdf-1.28.2.tar.gz && patch -d pymupdf-1.28.2 -p1 < patches/pymupdf-python3.patch
RUN PYMUPDF_SETUP_MUPDF_BUILD=/build/mupdf-1.28.2-source PYMUPDF_SETUP_MUPDF_BUILD_TYPE=release PYMUPDF_SETUP_MUPDF_BUILD_NCPU=2 pip wheel --no-deps --wheel-dir /wheels ./pymupdf-1.28.2
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core libglib2.0-0 libgl1 tesseract-ocr && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 1000 --create-home worker
WORKDIR /translator
COPY requirements.txt requirements-tested.lock ./
RUN python -m pip install --no-cache-dir --upgrade pip==26.2 && pip install --no-cache-dir -r requirements.txt -c requirements-tested.lock
COPY --from=patched-native /wheels /wheels
RUN pip install --no-cache-dir --no-deps --force-reinstall /wheels/*.whl && rm -rf /wheels
COPY ocr_layout.py languages.py layout_worker.py runtime.py providers.py translate_pdf.py sandbox_entry.py LICENSE NOTICE ./
USER worker
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "/translator/translate_pdf.py"]
