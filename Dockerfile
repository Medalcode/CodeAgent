# Build the canonical desktop frontend in the image build context.
FROM node:22 AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim

# Evitar generación de bytecode .pyc y forzar salida unbuffered en logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app:/app/mis_agentes_inteligentes

# Instalar dependencias necesarias del sistema
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Crear usuario sin privilegios root para ejecutar la aplicación
RUN useradd -m -s /bin/bash appuser

WORKDIR /app

# Copiar dependencias de Python
COPY mis_agentes_inteligentes/requirements.txt .

# Instalar dependencias
RUN pip3 install --no-cache-dir -r requirements.txt

# Copiar el código del proyecto
COPY desktop_app.py ./
COPY mis_agentes_inteligentes/ ./mis_agentes_inteligentes/
COPY sdd_contract/ ./sdd_contract/
COPY --from=frontend-build /frontend/dist/ ./frontend/dist/

# Asignar propiedad de los archivos al usuario sin privilegios
RUN chown -R appuser:appuser /app

# Cambiar a usuario sin privilegios
USER appuser

EXPOSE 8000 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl --fail http://localhost:8000/metrics || exit 1

WORKDIR /app/mis_agentes_inteligentes

ENTRYPOINT ["python3", "localcode_server.py"]
