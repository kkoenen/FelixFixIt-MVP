FROM python:3.12-slim

# System deps for Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg-dev \
    libpng-dev \
    libwebp-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY . .

# Create data directories (will be overridden by volume mount)
RUN mkdir -p /data/uploads/games /data/uploads/issues /data/exports

# Non-root user for security
RUN useradd -m -u 1000 felix && chown -R felix:felix /app /data
USER felix

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
