FROM node:22-alpine AS frontend-builder

# Set working directory for frontend build
WORKDIR /app/frontend

# Copy frontend source files
COPY frontend/package.json ./
COPY frontend/package-lock.json* ./
RUN npm install

# Unset (self-hosted default) hides the "Billing" nav link entirely - this
# repo never talks to Stripe itself, only a separate, optional marketing/
# billing site (see GENERATION.md's "Billing" section).
ARG VITE_MARKETING_URL=""
ENV VITE_MARKETING_URL=$VITE_MARKETING_URL

COPY frontend/ ./
RUN npm run build

# Backend build stage
FROM python:3.11-slim

WORKDIR /app

# For letters the insurance report's own font lacks: Greek, Cyrillic, Chinese,
# Japanese and Korean (see backend/app/services/report_pdf.py)
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-droid-fallback \
    && rm -rf /var/lib/apt/lists/*

# Copy Python requirements and install dependencies
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt

# Copy backend code
COPY backend/ /app/backend/

# Copy compiled frontend from previous stage
COPY --from=frontend-builder /app/frontend/dist /app/static

# Set environment variables
ENV PYTHONPATH=/app
ENV STATIC_FILES_DIR=/app/static
# Without this, stdout is fully-buffered (not line-buffered) since it's
# never attached to a TTY under Docker - uvicorn's access log then sits in
# that buffer and never reaches `docker logs` until it fills or the process
# exits, making live debugging of individual requests impossible.
ENV PYTHONUNBUFFERED=1

# Expose port
EXPOSE 8000

# Run the application
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
