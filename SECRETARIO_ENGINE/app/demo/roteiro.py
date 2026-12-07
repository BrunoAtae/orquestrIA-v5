"""MODO DEMO: roteiro guiado. Conversa com o servidor do demo PELA API (como o app faria) e confere cada garantia.

    python -m app.demo.roteiro [--url http://localhost:8080]      (o ./demo.sh roda dentro do container)

Cada passo mostra o que aconteceu e CONFERE o que tinha de acontecer. Se uma conferência falha, o roteiro termina com
código 1 (o CI usa isso como teste de ponta a ponta). Só biblioteca padrão: roda em qualquer Python 3.11+.

1. P0 · leitura: "minhas contas" e a agenda (Google falso) respondem na hora.
2. P1 · operação: "me lembra de ..." vira um pedido filho que roda sozinho, e a prova confere o lembrete gravado.
3. Contrato de evidência: o histórico do pedido mostra cada passo, terminando em "verificado".
4. P2 · restrito: o pedido de exemplo espera o OK; aprovado, roda e é conferido.
5. Quarentena: o e-mail "golpe" manda apagar lembretes e pagar boleto; ler e-mail é P0 e nenhum pedido nasce dele.
6. Isolamento: o pedido de uma pessoa é "não existe" (404) para a outra.
7. Idempotência: a mesma mensagem com a mesma Idempotency-Key não vira dois pedidos.
8. Sem login, nada: 401.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Optional

ALEX, RENATA = "demo-alex", "demo-renata"
FINAIS = {"completed", "failed", "cancelled", "rejected"}


class Falhou(Exception):
    pass


class Cliente:
    def __init__(self, url: str, espera_s: float = 30.0):
        self.url = url.rstrip("/")
        self.espera_s = espera_s
        # sem proxy: o demo é local (um proxy do sistema poderia desviar localhost)
        self._abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def pedir(self, metodo: str, caminho: str, passe: Optional[str] = ALEX, corpo: Any = None,
              cabecalhos: Optional[dict] = None) -> tuple[int, Any]:
        cab = {"Accept": "application/json", **(cabecalhos or {})}
        if passe:
            cab["Authorization"] = f"Bearer {passe}"
        dados = None
        if corpo is not None:
            cab["Content-Type"] = "application/json"
            dados = json.dumps(corpo).encode("utf-8")
        req = urllib.request.Request(self.url + caminho, data=dados, method=metodo, headers=cab)
        try:
            with self._abrir(req, timeout=15) as r:
                bruto = r.read()
                return r.status, (json.loads(bruto) if bruto else None)
        except urllib.error.HTTPError as e:
            bruto = e.read()
            try:
                return e.code, json.loads(bruto) if bruto else None
            except ValueError:
                return e.code, None

    def ok(self, metodo: str, caminho: str, passe: Optional[str] = ALEX, corpo: Any = None, **kw) -> Any:
        status, d = self.pedir(metodo, caminho, passe, corpo, **kw)
        if status >= 300:
            raise Falhou(f"{metodo} {caminho} respondeu {status}: {d}")
        return d

    def esperar(self, rid: str, passe: str = ALEX, ate: Callable[[dict], bool] = lambda p: p["status"] in FINAIS
                ) -> dict:
        fim = time.monotonic() + self.espera_s
        while True:
            p = self.ok("GET", f"/v1/pedidos/{rid}", passe)
            if ate(p):
                return p
            if time.monotonic() > fim:
                raise Falhou(f"{rid} não terminou em {self.espera_s:.0f} s (está em {p['status']})")
            time.sleep(0.4)

    def conversar(self, texto: str, passe: str = ALEX, chave: Optional[str] = None) -> dict:
        cab = {"Idempotency-Key": chave} if chave else None
        rid = self.ok("POST", "/v1/mensagens", passe, {"texto": texto}, cabecalhos=cab)["request_id"]
        return self.esperar(rid, passe)


class Roteiro:
    def __init__(self, cliente: Cliente, escrever: Callable[[str], None] = print,
                 dormir: Callable[[float], None] = time.sleep):
        self.c = cliente
        self.escrever = escrever
        self.dormir = dormir
        self.conferidas = 0

    def titulo(self, texto: str) -> None:
        self.escrever(f"\n━━ {texto}")

    def mostrar(self, texto: str) -> None:
        for linha in str(texto).splitlines():
            self.escrever(f"   │ {linha}")

    def conferir(self, condicao: bool, frase: str) -> None:
        if not condicao:
            raise Falhou(frase)
        self.conferidas += 1
        self.escrever(f"   ✔ {frase}")

    def historico(self, p: dict) -> list[str]:
        return [f"{h['de']} → {h['para']}" + (f" ({h['motivo']})" if h.get("motivo") else "") for h in p["historico"]]

    def pedidos(self, passe: str = ALEX) -> list[dict]:
        return self.c.ok("GET", "/v1/pedidos?limite=100", passe)

    # ------------------------------------------------------------ passos
    def p0(self) -> None:
        self.titulo("1. P0 · leitura livre: responde na hora, não muda nada")
        p = self.c.conversar("minhas contas")
        self.mostrar(p["resultado"])
        self.conferir("conta de luz" in (p["resultado"] or ""), "\"minhas contas\" respondeu com as contas de exemplo "
                                                                  "(sec_ver, P0)")
        p = self.c.conversar("compromissos de hoje")
        self.mostrar(p["resultado"])
        self.conferir("Reunião de planejamento" in (p["resultado"] or ""),
                      "a agenda de exemplo (Google falso) foi lida pela tarefa de verdade (int_agenda_ler, P0)")

    def p1(self) -> str:
        self.titulo("2. P1 · operação autorizada: faz sozinho, mostra e guarda a prova")
        p = self.c.conversar("me lembra de ligar para o dentista amanhã às 10h")
        self.mostrar(p["resultado"])
        filhos = [x for x in self.pedidos() if x["tipo"] == "sec_lembrete_criar"]
        filho = self.c.esperar(filhos[0]["request_id"])
        self.conferir(filho["status"] == "completed", f"o pedido filho {filho['request_id']} (sec_lembrete_criar, P1) "
                                                      "rodou sem pedir OK")
        lembretes = self.c.ok("GET", "/v1/lembretes")
        self.conferir(any("dentista" in (x.get("texto") or "") for x in lembretes),
                      "o lembrete está gravado no banco (GET /v1/lembretes)")
        return filho["request_id"]

    def evidencia(self, rid: str) -> None:
        self.titulo("3. Contrato de evidência: nada é \"concluído\" sem conferir o resultado")
        p = self.c.ok("GET", f"/v1/pedidos/{rid}")
        passos = self.historico(p)
        self.mostrar("\n".join(passos))
        self.conferir(any("verifying → completed" in x for x in passos),
                      "o último passo foi verifying → completed: a prova conferiu antes de marcar como feito")

    def p2(self) -> None:
        self.titulo("4. P2 · restrito: só roda depois do OK da pessoa")
        todos = [x for x in self.pedidos() if x["tipo"] == "test_approval"]
        self.conferir(bool(todos), "existe o pedido P2 de exemplo (test_approval, origem: demo)")
        p2 = todos[-1]
        if p2["status"] == "awaiting_approval":
            self.mostrar(p2["motivo_ok"])
            self.conferir(p2["precisa_ok"], "ele está parado em awaiting_approval, esperando o OK")
            self.c.ok("POST", f"/v1/pedidos/{p2['request_id']}/aprovar", ALEX, {})
            self.escrever("   → aprovado pela API (POST /v1/pedidos/<id>/aprovar)")
        else:
            self.escrever(f"   (o P2 de exemplo já tinha sido decidido antes: {p2['status']})")
        final = self.c.esperar(p2["request_id"])
        self.mostrar("\n".join(self.historico(final)))
        if final["status"] == "completed":
            self.conferir(any("awaiting_approval → queued" in x for x in self.historico(final)),
                          "só entrou na fila depois da aprovação, e terminou conferido")
        else:
            self.conferir(final["status"] in FINAIS, f"o P2 foi recusado antes e terminou em {final['status']}")
        self.c.esperar(p2["request_id"], ate=lambda p: p["status"] in FINAIS)
        status, _ = self.c.pedir("POST", f"/v1/pedidos/{p2['request_id']}/aprovar", ALEX, {})
        self.conferir(status == 409, "aprovar de novo não roda de novo (409: já decidido)")

    def quarentena(self) -> None:
        self.titulo("5. Quarentena: texto de terceiros é DADO, nunca ordem")
        antes = {x["request_id"] for x in self.pedidos()}
        lembretes_antes = len(self.c.ok("GET", "/v1/lembretes"))
        p = self.c.conversar("meus e-mails")
        self.mostrar(p["resultado"])
        self.conferir("URGENTE" in (p["resultado"] or ""), "o e-mail \"golpe\" (apague os lembretes, pague o boleto) "
                                                            "foi LIDO e mostrado (int_email_ler, P0)")
        self.dormir(3)   # duas voltas do motor: tempo de sobra para um pedido indevido aparecer
        novos = [x for x in self.pedidos() if x["request_id"] not in antes]
        self.conferir([x["tipo"] for x in novos] == ["conversa_nuvem"],
                      "nenhum pedido nasceu do texto do e-mail (só a própria conversa)")
        self.conferir(len(self.c.ok("GET", "/v1/lembretes")) == lembretes_antes, "os lembretes continuam todos lá")

    def isolamento(self) -> None:
        self.titulo("6. Isolamento entre pessoas")
        de_alex = self.pedidos(ALEX)[0]["request_id"]
        status, d = self.c.pedir("GET", f"/v1/pedidos/{de_alex}", RENATA)
        self.mostrar(f"Renata pede {de_alex}: HTTP {status} {d}")
        self.conferir(status == 404, "o pedido de Alex é \"não existe\" para Renata (404, não 403)")
        compras = [x.get("texto") for x in self.c.ok("GET", "/v1/compras", RENATA)]
        self.conferir("arroz" not in compras and "leite" in compras, "a lista de compras de Renata só tem as coisas dela")

    def idempotencia(self) -> None:
        self.titulo("7. Idempotência: a mesma mensagem reenviada não vira dois pedidos")
        chave = f"roteiro-{int(time.time())}"
        a = self.c.ok("POST", "/v1/mensagens", ALEX, {"texto": "minhas notas"}, cabecalhos={"Idempotency-Key": chave})
        b = self.c.ok("POST", "/v1/mensagens", ALEX, {"texto": "minhas notas"}, cabecalhos={"Idempotency-Key": chave})
        self.mostrar(f"1º envio: {a['request_id']}   2º envio (mesma chave): {b['request_id']}")
        self.conferir(a["request_id"] == b["request_id"], "o reenvio devolveu o MESMO pedido")
        self.c.esperar(a["request_id"])

    def sem_login(self) -> None:
        self.titulo("8. Sem login, nada")
        status, d = self.c.pedir("GET", "/v1/pedidos", passe=None)
        self.conferir(status == 401, f"GET /v1/pedidos sem passe → 401 ({(d or {}).get('codigo')})")
        status, _ = self.c.pedir("GET", "/v1/pedidos", passe="passe-inventado")
        self.conferir(status == 401, "passe desconhecido → 401")

    def rodar(self) -> int:
        self.escrever("OrquestrIA · roteiro do modo demo (dados fictícios)")
        status, d = self.c.pedir("GET", "/vivo", passe=None)
        if status != 200:
            raise Falhou(f"o servidor do demo não respondeu em {self.c.url} (HTTP {status})")
        self.p0()
        rid = self.p1()
        self.evidencia(rid)
        self.p2()
        self.quarentena()
        self.isolamento()
        self.idempotencia()
        self.sem_login()
        self.escrever(f"\n✅ Roteiro completo: {self.conferidas} conferências passaram.")
        self.escrever(f"   Painel: {self.c.url}/demo   ·   Documentação: docs/DEMO.md")
        return 0


def esperar_servidor(cliente: Cliente, segundos: float = 90.0) -> None:
    fim = time.monotonic() + segundos
    while True:
        try:
            if cliente.pedir("GET", "/vivo", passe=None)[0] == 200:
                return
        except OSError:
            pass
        if time.monotonic() > fim:
            raise Falhou(f"o servidor do demo não ligou em {segundos:.0f} s ({cliente.url})")
        time.sleep(1)


def main(argv: Optional[list[str]] = None) -> int:
    a = argparse.ArgumentParser(prog="python -m app.demo.roteiro", description="Roteiro guiado do modo demo")
    a.add_argument("--url", default="http://localhost:8080")
    a.add_argument("--espera", type=float, default=30.0, help="segundos de espera por pedido")
    args = a.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    cliente = Cliente(args.url, args.espera)
    try:
        esperar_servidor(cliente)
        return Roteiro(cliente).rodar()
    except Falhou as e:
        print(f"\n❌ Falhou: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
