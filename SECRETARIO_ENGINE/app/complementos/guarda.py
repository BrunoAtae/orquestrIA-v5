"""Guarda da caixa do complemento (Fase 6 do ROTEIRO_APP, 02/12/2026). Roda DENTRO do processo do complemento.

Só usa a biblioteca padrão e é chamado assim (pela `caixa.py`, nunca à mão):
    python -I -S -B -X utf8 guarda.py <pasta_do_codigo> <pasta_de_trabalho> <arquivo_principal>

O que ele faz, nesta ordem, ANTES de o código do complemento existir na memória:
1. carrega os módulos que o complemento pode usar (lista de permitidos, `MODULOS_OK`) e arranca do `_imp` as
   funções que criariam módulo nativo novo (assim `_winapi`, `_socket`, `_ctypes`, `_msi` não podem mais nascer);
2. instala um gancho de auditoria do Python (`sys.addaudithook`), que não pode ser removido depois. Tudo o que o
   gancho usa fica em variáveis próprias dele, copiadas agora: o complemento não consegue trocar as peças
   (revisão de 02/12/2026: trocar `os._exit`, as listas ou a conferência de pasta furava a versão anterior);
3. espera a "partida" do motor numa linha de stdin (nesse meio-tempo o motor põe o processo no Job Object do Windows);
4. lê o código do complemento (só da pasta dele), roda `processar(entrada, porta)` e devolve o resultado em JSON.

Regra do gancho: LISTA DE PERMITIDOS, para eventos e para módulos. O que não está na lista (rede, processo,
registro, ctypes, cofre, módulo de fora da lista...) ou caminho fora das pastas liberadas = mensagem "barrado" no
canal e o processo morre na hora.
- Ler: só a pasta do código dele, a pasta de trabalho dele e a biblioteca padrão do Python (sem o site-packages).
- Escrever: só a pasta de trabalho dele, e nunca arquivo executável (.pyd, .dll, .exe, .bat, .ps1...).
- Caminho medido pelo Windows (`nt._getfullpathname`), sem atalho: `\\\\?\\`, `..` e nome curto caem fora.

HONESTIDADE (vale também no relatório): isto é uma trava DO PYTHON, não do Windows. A documentação do Python avisa
que o gancho de auditoria não é caixa de areia contra código feito para fugir dele. As portas óbvias foram testadas
e fechadas (tests/test_complementos_caixa.py), mas um atacante decidido que ache um furo no interpretador fica com
o poder do seu usuário do Windows. Por isso a trava principal contra complemento malicioso é o ✅ com o resumo
(hash) do código, a recusa de binários e a lista fechada do que o complemento pode pedir.
"""
import json
import os
import sys

SAIDA_BARRADO = 13
# executável escrito na pasta de trabalho viraria código nativo fora do gancho
EXT_PROIBIDAS = (".pyd", ".dll", ".exe", ".so", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".js", ".hta", ".scr",
                 ".com", ".msi", ".lnk", ".pth", ".reg", ".sys", ".cpl", ".jar", ".wsf", ".cab")
# módulos que o complemento pode importar (e as peças internas deles). Fora daqui: barrado.
MODULOS_OK = frozenset({
    "re", "_sre", "json", "_json", "collections", "_collections", "_collections_abc", "keyword", "operator",
    "_operator", "reprlib", "itertools", "functools", "_functools", "heapq", "_heapq", "bisect", "_bisect", "math",
    "cmath", "statistics", "fractions", "decimal", "_decimal", "_pydecimal", "numbers", "random", "_random", "_sha2",
    "hashlib", "_hashlib", "_blake2", "_md5", "_sha1", "_sha3", "string", "_string", "textwrap", "unicodedata",
    "difflib", "datetime", "_datetime", "_pydatetime", "_strptime", "time", "calendar", "locale", "_locale", "enum",
    "types", "typing", "copy", "copyreg", "weakref", "_weakref", "_weakrefset", "contextvars", "_contextvars",
    "contextlib", "base64", "binascii", "struct", "_struct", "html", "csv", "_csv", "io", "_io", "abc", "_abc",
    "warnings", "_warnings", "encodings", "codecs", "_codecs", "stat", "_stat", "ntpath", "genericpath", "os", "nt",
    "sys", "builtins", "zlib", "array", "pprint", "marshal", "_thread", "_signal", "_frozen_importlib",
    "_frozen_importlib_external", "_imp", "time",
})
# carregados antes do gancho (os nativos não podem mais nascer depois)
PRE_CARREGAR = ("re", "json", "collections", "collections.abc", "itertools", "functools", "heapq", "bisect", "math",
                "cmath", "statistics", "fractions", "decimal", "numbers", "random", "hashlib", "string", "textwrap",
                "unicodedata", "difflib", "datetime", "_strptime", "calendar", "locale", "enum", "types", "typing",
                "copy", "weakref", "contextvars", "contextlib", "base64", "binascii", "struct", "html", "csv",
                "warnings", "stat", "zlib", "array", "pprint", "operator", "keyword", "reprlib")
# eventos inofensivos do dia a dia do Python (lista de permitidos)
PERMITIDOS = frozenset({
    "exec", "compile", "code.__new__", "function.__new__", "sys._getframe", "sys._getframemodulename",
    "object.__getattr__", "builtins.id", "marshal.loads", "marshal.dumps", "marshal.load", "time.sleep",
    "sys.excepthook", "sys.unraisablehook", "cpython._PySys_ClearAuditHooks", "cpython.run_file",
    "cpython.PyInterpreterState_Clear",  # limpeza do próprio Python ao desligar
    "array.__new__", "builtins.input", "builtins.input/result", "os.putenv", "os.unsetenv", "locale.setlocale",
    "sys.settrace", "sys.setprofile", "sys.monitoring.register_callback", "_thread.start_new_thread",
    "sys.set_asyncgen_hooks_firstiter", "sys.set_asyncgen_hooks_finalizer", "pickle.find_class",
    "copyreg.__reduce_ex__", "sys.addaudithook",
})
ATRIBUTOS_SENSIVEIS = frozenset({"__code__", "__closure__", "__globals__", "__defaults__", "__kwdefaults__"})
# eventos que mexem em caminho: índices dos argumentos que são caminho
LEITURA = {"os.listdir": (0,), "os.scandir": (0,), "os.chdir": (0,), "glob.glob": (0,), "glob.glob/2": (0, 2)}
ESCRITA = {"os.mkdir": (0,), "os.remove": (0,), "os.rmdir": (0,), "os.rename": (0, 1), "os.truncate": (0,),
           "os.utime": (0,), "os.chmod": (0,), "shutil.copyfile": (1,), "shutil.copymode": (1,),
           "shutil.copystat": (1,), "shutil.copytree": (1,), "shutil.rmtree": (0,), "shutil.move": (0, 1),
           "tempfile.mkstemp": (0,), "tempfile.mkdtemp": (0,)}
COPIAS = {"shutil.copyfile": 0, "shutil.copytree": 0, "shutil.copymode": 0, "shutil.copystat": 0}

_canal = sys.stdout  # o canal com o motor; o print do complemento vai para o stderr (nunca para este canal)


def _mandar(msg):
    _canal.write(json.dumps(msg, ensure_ascii=False) + "\n")
    _canal.flush()


def pre_carregar():
    for nome in PRE_CARREGAR:
        try:
            __import__(nome)
        except ImportError:
            pass
    import _imp
    for nome in ("create_builtin", "create_dynamic", "exec_builtin", "exec_dynamic"):
        if hasattr(_imp, nome):
            delattr(_imp, nome)  # não há outra referência a elas: módulo nativo novo não nasce mais


def instalar_gancho(codigo, trabalho):
    """Monta o gancho só com cópias locais: nada que o complemento consiga trocar depois."""
    import nt
    cheio = nt._getfullpathname          # função em C: resolve '..' e caminho relativo, sem atalho
    sair = os._exit                      # função em C, guardada antes do complemento existir
    w_ok, w_rd, w_wr = os.O_WRONLY, os.O_RDWR, os.O_CREAT | os.O_TRUNC | os.O_APPEND
    _str, _int, _bytes, _len, _tuple = str, int, bytes, len, tuple
    fspath, eh = os.fspath, isinstance
    canal_escrever, canal_esvaziar, para_json = _canal.write, _canal.flush, json.dumps
    baixo, troca, comeca, termina, partir = str.lower, str.replace, str.startswith, str.endswith, str.split
    permitidos, modulos_ok, sensiveis = PERMITIDOS, MODULOS_OK, ATRIBUTOS_SENSIVEIS
    leitura, escrita, copias, ext_proibidas = dict(LEITURA), dict(ESCRITA), dict(COPIAS), EXT_PROIBIDAS
    codigo_saida = SAIDA_BARRADO

    def normal(p):
        return baixo(troca(cheio(p), "/", "\\"))

    def com_barra(p):
        p = normal(p)
        return p if termina(p, "\\") else p + "\\"

    base = sys.base_prefix
    pode_ler = _tuple(com_barra(p) for p in (codigo, trabalho, base + "\\Lib", base + "\\DLLs"))
    nunca_ler = (com_barra(base + "\\Lib\\site-packages"),)
    pode_escrever = (com_barra(trabalho),)

    def barrar(evento, detalhe):
        try:
            canal_escrever(para_json({"tipo": "barrado", "evento": _str(evento)[:80], "detalhe": _str(detalhe)[:300]},
                                     ensure_ascii=False) + "\n")
            canal_esvaziar()
        finally:
            sair(codigo_saida)
        raise PermissionError("barrado")  # nunca chega aqui; se chegar, a ação não acontece

    def conferir(evento, caminho, escreve):
        if caminho is None:
            caminho = "."
        if eh(caminho, _int):  # descritor já aberto (só stdin, stdout e stderr chegam abertos)
            if escreve and caminho > 2:
                barrar(evento, "descritor")
            return
        if eh(caminho, _bytes):
            caminho = caminho.decode("utf-8", "replace")
        texto = fspath(caminho)
        if not eh(texto, _str):
            barrar(evento, "caminho estranho")
        alvo = normal(texto) + "\\"
        lista = pode_escrever if escreve else pode_ler
        dentro = False
        for p in lista:
            if comeca(alvo, p):
                dentro = True
        for p in nunca_ler:
            if comeca(alvo, p):
                dentro = False
        if not dentro:
            barrar(evento, ("escrever" if escreve else "ler") + " fora da caixa: " + texto)
        if escreve:
            for e in ext_proibidas:
                if termina(alvo, e + "\\"):
                    barrar(evento, "escrever executável: " + texto)

    def gancho(evento, args):
        if evento in permitidos:
            return
        if evento == "import":
            nome = args[0] if _len(args) else ""
            if not eh(nome, _str) or partir(nome, ".")[0] not in modulos_ok:
                barrar(evento, nome)
            return
        if evento == "object.__setattr__" or evento == "object.__delattr__":
            if _len(args) > 1 and args[1] in sensiveis:
                barrar(evento, args[1])
            return
        if evento == "open":
            caminho = args[0] if _len(args) else None
            modo = args[1] if _len(args) > 1 else None
            bandeiras = args[2] if _len(args) > 2 and eh(args[2], _int) else 0
            escreve = False
            if eh(modo, _str):
                for c in "wax+":
                    if c in modo:
                        escreve = True
            if bandeiras & (w_ok | w_rd | w_wr):
                escreve = True
            conferir(evento, caminho, escreve)
            return
        if evento in leitura:
            for i in leitura[evento]:
                if i < _len(args) and (i == 0 or args[i] is not None):
                    conferir(evento, args[i], False)
            return
        if evento in escrita:
            if evento in copias:
                conferir(evento, args[copias[evento]], False)
            for i in escrita[evento]:
                if i < _len(args):
                    conferir(evento, args[i], True)
            return
        barrar(evento, "ação fora da lista de permitidos")

    sys.addaudithook(gancho)


class Porta:
    """O que o complemento recebe para falar com o motor. Tudo vira mensagem JSON; o motor confere cada uma."""

    def avisar(self, texto):
        _mandar({"tipo": "aviso", "texto": str(texto)[:2000]})

    def pedir(self, acao, **dados):
        _mandar({"tipo": "pedido", "acao": str(acao)[:60], "dados": dados})


def main():
    codigo, trabalho, principal = sys.argv[1], sys.argv[2], sys.argv[3]
    sys.stdout = sys.stderr  # print do complemento não entra no canal
    pre_carregar()
    instalar_gancho(codigo, trabalho)
    os.chdir(trabalho)
    partida = json.loads(sys.stdin.readline() or "{}")  # o motor só manda depois de pôr o processo no Job Object
    arquivo = os.path.join(codigo, principal)
    with open(arquivo, encoding="utf-8") as f:
        fonte = f.read()
    espaco = {"__name__": "complemento", "__file__": arquivo}
    try:
        exec(compile(fonte, arquivo, "exec"), espaco)
        processar = espaco.get("processar")
        if not callable(processar):
            _mandar({"tipo": "erro", "texto": "o complemento não tem a função processar(entrada, porta)"})
            return 2
        resultado = processar(partida.get("entrada", {}), Porta())
        _mandar({"tipo": "resultado", "dados": resultado})
        return 0
    except Exception as e:  # noqa: BLE001 - o erro do complemento volta como mensagem, sem derrubar nada
        _mandar({"tipo": "erro", "texto": f"{type(e).__name__}: {e}"[:500]})
        return 1


if __name__ == "__main__":
    sys.exit(main())
