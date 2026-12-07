#!/usr/bin/env sh
# OrquestrIA · MODO DEMO, num comando só. Precisa só do Docker (com o "docker compose"). Nenhuma conta.
#
#   ./demo.sh            sobe tudo, roda o roteiro guiado e mostra como acessar
#   ./demo.sh subir      só sobe (banco + PostgREST + servidor) e espera ficar pronto
#   ./demo.sh roteiro    roda o roteiro guiado de novo (o demo precisa estar ligado)
#   ./demo.sh logs       acompanha o log do servidor (Ctrl+C para sair)
#   ./demo.sh parar      desliga (os dados do demo ficam guardados)
#   ./demo.sh limpar     desliga e apaga os dados do demo (o próximo "subir" começa do zero)
#
# Porta: 8080 (só em 127.0.0.1). Para outra: ORQUESTRIA_DEMO_PORTA=8090 ./demo.sh
set -eu
cd "$(dirname "$0")"
PORTA="${ORQUESTRIA_DEMO_PORTA:-8080}"

precisa_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "Preciso do Docker: https://docs.docker.com/get-docker/" >&2; exit 1
  fi
  if ! docker compose version >/dev/null 2>&1; then
    echo "Preciso do 'docker compose' (Compose v2). Atualize o Docker Desktop ou instale o plugin compose." >&2; exit 1
  fi
  if ! docker info >/dev/null 2>&1; then
    echo "O Docker não está rodando. Abra o Docker Desktop (ou inicie o serviço) e tente de novo." >&2; exit 1
  fi
}

subir() {
  echo "▶ Subindo o demo (a primeira vez baixa as imagens e monta o servidor; leva alguns minutos)…"
  docker compose up -d --build --wait
}

roteiro() {
  docker compose exec -T servidor python -m app.demo.roteiro --url http://localhost:8080
}

acesso() {
  cat <<FIM

══════════════════════════════════════════════════════════════════════════
  OrquestrIA · modo demo ligado (dados fictícios; nada sai desta máquina)

  Painel no navegador:  http://localhost:${PORTA}/demo
  API (como o app usa): http://localhost:${PORTA}/v1/...
     curl --oauth2-bearer demo-alex http://localhost:${PORTA}/v1/pedidos
     (segunda pessoa, para ver o isolamento: Bearer demo-renata)

  ./demo.sh roteiro   roda o roteiro guiado de novo
  ./demo.sh parar     desliga  ·  ./demo.sh limpar  apaga os dados do demo
  Documentação: docs/DEMO.md
══════════════════════════════════════════════════════════════════════════
FIM
}

acao="${1:-tudo}"
precisa_docker
case "$acao" in
  tudo)    subir; roteiro; acesso ;;
  subir)   subir; acesso ;;
  roteiro) roteiro ;;
  logs)    docker compose logs -f servidor ;;
  parar)   docker compose down ;;
  limpar)  docker compose down -v ;;
  *)       echo "Uso: ./demo.sh [subir|roteiro|logs|parar|limpar]" >&2; exit 2 ;;
esac
