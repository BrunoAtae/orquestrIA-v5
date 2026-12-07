# OrquestrIA · servidor da nuvem (Railway), montado a partir da RAIZ do repositório.
# O Railway olha a raiz: com este arquivo ele monta sozinho, sem configurar "Root Directory".
# Só a pasta SECRETARIO_ENGINE entra (ver .dockerignore). Nenhum segredo entra: as chaves são variáveis do Railway.
# Etapa só para baixar o Claude Code (o programa vai para a imagem final; o Node fica para trás).
FROM node:22-slim AS claude
RUN npm install -g @anthropic-ai/claude-code && /usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe --version

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/orquestria

# Claude Code (programa `claude`): a IA pela ASSINATURA do dono, quando existir a variável CLAUDE_CODE_OAUTH_TOKEN.
# Só atende o admin (ORQUESTRIA_ADMIN_ID). Sem a variável, o programa fica parado e nada muda.
# O pacote traz um programa pronto (não precisa de Node para rodar): a etapa "claude" só o copia para cá.
COPY --from=claude /usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe /usr/local/bin/claude
ENV DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

COPY SECRETARIO_ENGINE/requirements-nuvem.txt .
RUN pip install -r requirements-nuvem.txt

COPY SECRETARIO_ENGINE/ .

# Usuário comum (sem root). O disco é temporário: só /tmp/orquestria é usado.
RUN useradd --create-home --uid 10001 orquestria && mkdir -p /tmp/orquestria && chown orquestria /tmp/orquestria
USER orquestria

EXPOSE 8080
CMD ["python", "main.py", "nuvem"]
