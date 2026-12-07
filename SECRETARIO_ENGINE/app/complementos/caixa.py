"""Caixa do complemento (Fase 6 do ROTEIRO_APP, 02/12/2026): roda o complemento num processo separado e confere,
pela porta estreita, tudo o que ele devolve.

O QUE O WINDOWS GARANTE (trava do sistema operacional, vale mesmo contra código malicioso):
- processo próprio, com o ambiente montado do zero: só `SystemRoot`. Nenhuma variável do motor, nenhum token, nada
  do `.env` (o motor nunca passa segredo para a caixa);
- pasta atual = a pasta de trabalho do complemento; só stdin, stdout e stderr ligados ao motor;
- Job Object criado pelo motor: no máximo 1 processo (não abre `curl`, `powershell` nem outro programa), teto de
  memória, sem área de transferência (que pode ter senha copiada), sem desligar o PC, sem mexer na tela de outros
  programas, e morre junto quando o motor fecha a caixa ou o tempo acaba.

O QUE SÓ O PYTHON GARANTE (gancho de auditoria em `guarda.py`; segura o descuido e o golpe comum, não um atacante
decidido que ache um furo no interpretador):
- não ler arquivo fora da pasta dele e da biblioteca do Python (ex.: o `.env`, o cofre, o Vault);
- não abrir rede (socket, http) e não carregar código nativo (ctypes);
- não escrever fora da pasta de trabalho dele.

O QUE NÃO ESTÁ GARANTIDO (pendência escrita no Vault): o processo roda com o SEU usuário do Windows. Uma caixa de
verdade do sistema (AppContainer, usuário separado ou Windows Sandbox) barraria arquivo e rede pelo próprio Windows,
mas pede mudar permissões da pasta do Python ou ser administrador. Até lá, contra complemento malicioso a trava que
vale é o ✅ do usuário com o resumo (hash) do código, a recusa de binários na instalação e a lista fechada de pedidos.

A porta estreita: cada linha que sai da caixa é um JSON de uma lista fechada (resultado, aviso, pedido, barrado,
erro), com limite de tamanho e de quantidade. Pedido ao motor só passa se a ação estiver em `ACOES_PORTA` E tiver
sido declarada no manifesto (e aprovada no ✅). Tudo o que volta é DADO, nunca ordem: não entra no roteador.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError

GUARDA = Path(__file__).resolve().parent / "guarda.py"
SAIDA_BARRADO = 13
MAX_LINHA = 64 * 1024
MAX_LINHAS = 100
MAX_RESULTADO = 32 * 1024
MAX_STDERR = 4000

# O que o complemento PODE pedir ao motor (lista fechada; cresce só por código, com teste).
ACOES_PORTA = {"avisar_usuario": "mostrar um texto curto para você (como dado, nunca como ordem)"}
# O que o manifesto pode declarar em "pede". Fora daqui, a instalação é recusada.
ACESSOS = {
    "texto_de_entrada": "recebe o texto que você mandar no /complemento rodar",
    "pasta_de_trabalho": "lê e escreve só na pasta própria dele (nada de executável)",
    **{a: f"pedir ao motor: {d}" for a, d in ACOES_PORTA.items()},
}
# Pedidos que nunca são concedidos a complemento, nem com ✅ (o motivo vai na recusa).
NUNCA = {"rede": "internet", "internet": "internet", "senhas": "senhas", "senha": "senhas", "cofre": "cofre",
         "env": "o arquivo .env", ".env": "o arquivo .env", "pc": "mexer no PC", "arquivos": "arquivos do PC",
         "comandos": "rodar comandos", "telegram": "o Telegram", "email": "o e-mail", "agenda": "a agenda",
         "vault": "o Vault", "memoria": "a memória", "clipboard": "a área de transferência"}


# ---------------------------------------------------------------- mensagens da porta estreita (lista fechada)
class _Msg(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MsgResultado(_Msg):
    tipo: Literal["resultado"]
    dados: Any = None


class MsgAviso(_Msg):
    tipo: Literal["aviso"]
    texto: str = Field(max_length=2000)


class MsgPedido(_Msg):
    tipo: Literal["pedido"]
    acao: str = Field(max_length=60)
    dados: dict = Field(default_factory=dict)


class MsgBarrado(_Msg):
    tipo: Literal["barrado"]
    evento: str = Field(max_length=80)
    detalhe: str = Field(default="", max_length=300)


class MsgErro(_Msg):
    tipo: Literal["erro"]
    texto: str = Field(max_length=500)


Mensagem = Union[MsgResultado, MsgAviso, MsgPedido, MsgBarrado, MsgErro]
_MODELOS = {"resultado": MsgResultado, "aviso": MsgAviso, "pedido": MsgPedido, "barrado": MsgBarrado,
            "erro": MsgErro}


@dataclass
class Saida:
    ok: bool = False
    resultado: Any = None
    avisos: list[str] = field(default_factory=list)
    pedidos_aceitos: list[dict] = field(default_factory=list)
    barrados: list[str] = field(default_factory=list)   # o que a caixa ou a porta barrou (texto para você)
    erro: str = ""
    codigo_saida: Optional[int] = None
    job: bool = False
    segundos: float = 0.0
    saida_extra: str = ""  # o print do complemento (stderr), cortado; é dado


def _so_dados(valor: Any, profundidade: int = 0) -> bool:
    """Só texto, número, sim/não, lista e dicionário com chave texto; sem fundura absurda."""
    if profundidade > 8:
        return False
    if valor is None or isinstance(valor, (bool, int, float, str)):
        return True
    if isinstance(valor, list):
        return all(_so_dados(v, profundidade + 1) for v in valor)
    if isinstance(valor, dict):
        return all(isinstance(k, str) and _so_dados(v, profundidade + 1) for k, v in valor.items())
    return False


def conferir_linhas(linhas: list[str], pede: set[str], saida: Saida) -> None:
    """O porteiro da porta estreita: aceita só a lista fechada; o resto vira 'barrado'."""
    if len(linhas) > MAX_LINHAS:
        saida.barrados.append(f"mandou {len(linhas)} mensagens (o limite é {MAX_LINHAS}); só as primeiras contam")
        linhas = linhas[:MAX_LINHAS]
    for linha in linhas:
        if not linha.strip():
            continue
        if len(linha) > MAX_LINHA:
            saida.barrados.append("mensagem grande demais (barrada)")
            continue
        try:
            bruto = json.loads(linha)
            modelo = _MODELOS.get(bruto.get("tipo")) if isinstance(bruto, dict) else None
            if modelo is None:
                raise ValueError("tipo fora da lista")
            msg = modelo.model_validate(bruto)
        except (ValueError, ValidationError, AttributeError):
            saida.barrados.append("mensagem fora do formato da porta (barrada)")
            continue
        if isinstance(msg, MsgBarrado):
            saida.barrados.append(f"a caixa barrou: {msg.evento}" + (f" ({msg.detalhe})" if msg.detalhe else ""))
        elif isinstance(msg, MsgErro):
            saida.erro = msg.texto
        elif isinstance(msg, MsgAviso):
            saida.avisos.append(msg.texto)
        elif isinstance(msg, MsgPedido):
            if msg.acao not in ACOES_PORTA:
                saida.barrados.append(f"pediu '{msg.acao}', que não existe na lista da porta (barrado)")
            elif msg.acao not in pede:
                saida.barrados.append(f"pediu '{msg.acao}' sem ter declarado isso no ✅ (barrado)")
            elif not _so_dados(msg.dados) or len(json.dumps(msg.dados, ensure_ascii=False)) > 4000:
                saida.barrados.append(f"pedido '{msg.acao}' com dados fora do formato (barrado)")
            else:
                saida.pedidos_aceitos.append({"acao": msg.acao, "dados": msg.dados})
        elif isinstance(msg, MsgResultado):
            if not _so_dados(msg.dados) or len(json.dumps(msg.dados, ensure_ascii=False)) > MAX_RESULTADO:
                saida.barrados.append("resultado fora do formato ou grande demais (barrado)")
            else:
                saida.resultado = msg.dados


# ---------------------------------------------------------------- Job Object do Windows (via ctypes, no MOTOR)
class _Job:
    """Job Object: no máximo 1 processo, teto de memória, sem área de transferência, morre ao fechar."""

    def __init__(self, memoria_mb: int):
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k32 = k32
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)

        class Basica(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("R", "W", "O", "RB", "WB", "OB")]

        class Estendida(ctypes.Structure):
            _fields_ = [("Basic", Basica), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        self.handle = k32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObject falhou")
        info = Estendida()
        LIMITE_PROCESSOS, LIMITE_MEMORIA, MATAR_AO_FECHAR, SEM_JANELA_DE_ERRO = 0x8, 0x100, 0x2000, 0x400
        info.Basic.LimitFlags = LIMITE_PROCESSOS | LIMITE_MEMORIA | MATAR_AO_FECHAR | SEM_JANELA_DE_ERRO
        info.Basic.ActiveProcessLimit = 1
        info.ProcessMemoryLimit = int(memoria_mb) * 1024 * 1024
        if not k32.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject (limites) falhou")
        tela = wintypes.DWORD(0xFF)  # sem área de transferência, sem desligar, sem mexer em outras janelas
        if not k32.SetInformationJobObject(self.handle, 4, ctypes.byref(tela), ctypes.sizeof(tela)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject (tela) falhou")

    def prender(self, processo: subprocess.Popen) -> None:
        if not self.k32.AssignProcessToJobObject(self.handle, int(processo._handle)):  # noqa: SLF001
            raise OSError(self.ctypes.get_last_error(), "AssignProcessToJobObject falhou")

    def fechar(self) -> None:
        if self.handle:
            self.k32.CloseHandle(self.handle)  # MATAR_AO_FECHAR: o que sobrou morre aqui
            self.handle = None


def python_da_caixa() -> str:
    """O python.exe da instalação base (o do venv é um lançador que abriria um 2º processo e não teria o -S)."""
    return getattr(sys, "_base_executable", None) or sys.executable


def rodar(pasta_codigo: Path | str, pasta_trabalho: Path | str, principal: str, entrada: dict, pede: set[str],
          tempo_s: float = 20, memoria_mb: int = 256, python: Optional[str] = None) -> Saida:
    """Roda o complemento na caixa e devolve a Saida já conferida pela porta estreita. Nunca lança erro do complemento.
    Sem o Job Object do Windows, NÃO roda (falha segura)."""
    saida = Saida()
    if os.name != "nt":
        saida.erro = "a caixa de complementos só existe no Windows; nada foi rodado"
        return saida
    pasta_trabalho = Path(pasta_trabalho)
    pasta_trabalho.mkdir(parents=True, exist_ok=True)
    try:
        job = _Job(memoria_mb)
    except OSError as e:
        saida.erro = f"não consegui montar a caixa do Windows ({e}); sem ela, nada roda"
        return saida
    ambiente = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows")}  # só isto; nada do motor
    cmd = [python or python_da_caixa(), "-I", "-S", "-B", "-X", "utf8", str(GUARDA), str(Path(pasta_codigo)),
           str(pasta_trabalho), principal]
    inicio = time.monotonic()
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=str(pasta_trabalho), env=ambiente, creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError as e:
        job.fechar()
        saida.erro = f"o processo da caixa não abriu ({e})"
        return saida
    try:
        try:
            job.prender(proc)  # o guarda ainda está parado esperando a partida: nada do complemento rodou
            saida.job = True
        except OSError as e:
            proc.kill()
            proc.communicate()
            saida.erro = f"não consegui prender o processo na caixa do Windows ({e}); nada foi rodado"
            return saida
        partida = json.dumps({"entrada": entrada}, ensure_ascii=False) + "\n"
        try:
            out, err = proc.communicate(partida.encode("utf-8"), timeout=tempo_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            saida.barrados.append(f"passou do tempo ({tempo_s:.0f} s) e a caixa foi fechada")
        saida.codigo_saida = proc.returncode
    finally:
        job.fechar()
        saida.segundos = round(time.monotonic() - inicio, 2)
    saida.saida_extra = err.decode("utf-8", "replace")[-MAX_STDERR:]
    conferir_linhas(out.decode("utf-8", "replace").splitlines(), pede, saida)
    if saida.codigo_saida == SAIDA_BARRADO and not any(b.startswith("a caixa barrou") for b in saida.barrados):
        saida.barrados.append("a caixa barrou uma ação e fechou o complemento")
    saida.ok = (saida.codigo_saida == 0 and not saida.erro and not saida.barrados)
    return saida


__all__ = ["rodar", "Saida", "conferir_linhas", "ACOES_PORTA", "ACESSOS", "NUNCA", "python_da_caixa", "GUARDA"]
