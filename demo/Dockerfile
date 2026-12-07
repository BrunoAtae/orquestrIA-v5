# OrquestrIA · MODO DEMO: o servidor (mesmo código do Railway), sem o Claude Code e sem segredo nenhum.
# Montado pelo compose.yaml a partir da raiz do repositório (o .dockerignore deixa entrar só SECRETARIO_ENGINE).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/orquestria
COPY SECRETARIO_ENGINE/requirements-nuvem.txt .
RUN pip install -r requirements-nuvem.txt
COPY SECRETARIO_ENGINE/ .

RUN useradd --create-home --uid 10001 orquestria && mkdir -p /tmp/orquestria-demo && chown orquestria /tmp/orquestria-demo
USER orquestria

EXPOSE 8080
HEALTHCHECK --interval=3s --timeout=3s --retries=40 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/vivo', timeout=2)"
CMD ["python", "main.py", "demo"]
