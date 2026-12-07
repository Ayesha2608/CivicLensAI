FROM python:3.11-slim
WORKDIR /app
ARG INSTALL_AI=false
ARG INSTALL_ADMIN=false
COPY requirements*.txt ./
RUN if [ "$INSTALL_ADMIN" = "true" ]; then pip install --no-cache-dir -r requirements-admin.txt; elif [ "$INSTALL_AI" = "true" ]; then pip install --no-cache-dir -r requirements-ai.txt; else pip install --no-cache-dir -r requirements.txt; fi
COPY app app
RUN useradd --create-home civic && mkdir -p /data/uploads && chown -R civic:civic /data /app
USER civic
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
