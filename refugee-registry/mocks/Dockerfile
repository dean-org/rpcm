# RPCMS external-system mocks. ONE image, seven services (MOCK_SERVICE selects).
# (The MOCK biometric scanner is MOSIP MockMDS: its own image, mock-mds/Dockerfile.)
# These mocks exist so the demo can show failure as well as success, and so the
# connector seam is exercised for real. They are NOT any real system.
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt /app/requirements.txt
# --timeout/--retries: the parallel build strains PyPI and a read timeout
# otherwise fails the whole image.
RUN pip install --no-cache-dir --timeout 120 --retries 5 -r /app/requirements.txt

COPY refugee_mocks/ /app/refugee_mocks/
# The ID catalogue the mocks read at import time.
COPY data/ /app/data/

ENV MOCK_SERVICE=progres
EXPOSE 8000
CMD ["uvicorn", "refugee_mocks.main:app", "--host", "0.0.0.0", "--port", "8000"]
