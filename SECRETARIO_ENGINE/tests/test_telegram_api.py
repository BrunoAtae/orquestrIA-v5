"""Cliente da Bot API: repetição segura e token fora das mensagens de erro (sem rede)."""
import io
import json
import socket
import urllib.error

import pytest

from app.telegram import api as api_mod
from app.telegram.api import TelegramAPI, TelegramErro, quebrar_texto, teclado

TOKEN = "123456789:" + "A" * 35


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _ok(resultado):
    return _Resp(json.dumps({"ok": True, "result": resultado}).encode())


def _api(monkeypatch, respostas):
    chamadas = []

    def falso_urlopen(pedido, timeout):
        chamadas.append(json.loads(pedido.data))
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(api_mod.urllib.request, "urlopen", falso_urlopen)
    return TelegramAPI(TOKEN, pausa=lambda s: None), chamadas


def test_envio_simples(monkeypatch):
    api, chamadas = _api(monkeypatch, [_ok({"message_id": 7})])
    assert api.send_message("1", "oi", botoes=[("Sim", "s")]) == 7
    assert chamadas[0]["reply_markup"] == {"inline_keyboard": [[{"text": "Sim", "callback_data": "s"}]]}
    assert chamadas[0]["disable_notification"] is True


def test_sem_conexao_repete_ate_entregar(monkeypatch):
    api, chamadas = _api(monkeypatch, [urllib.error.URLError(ConnectionRefusedError()),
                                       urllib.error.URLError(ConnectionRefusedError()), _ok({"message_id": 9})])
    assert api.send_message("1", "oi") == 9
    assert len(chamadas) == 3


def test_tempo_esgotado_ao_enviar_nao_repete(monkeypatch):
    api, chamadas = _api(monkeypatch, [socket.timeout(), _ok({"message_id": 9})])
    with pytest.raises(TelegramErro) as e:
        api.send_message("1", "oi")
    assert e.value.talvez_entregue and len(chamadas) == 1  # repetir poderia duplicar a mensagem


def test_erro_de_pedido_nao_repete_e_nao_vaza_token(monkeypatch):
    corpo = json.dumps({"ok": False, "error_code": 400, "description": f"bad bot{TOKEN}"}).encode()
    erro = urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(corpo))
    api, chamadas = _api(monkeypatch, [erro])
    with pytest.raises(TelegramErro) as e:
        api.send_message("1", "oi")
    assert TOKEN not in str(e.value) and len(chamadas) == 1


def test_429_espera_e_repete(monkeypatch):
    corpo = json.dumps({"ok": False, "error_code": 429, "description": "Too Many",
                        "parameters": {"retry_after": 3}}).encode()
    api, chamadas = _api(monkeypatch, [urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(corpo)),
                                       _ok({"message_id": 1})])
    assert api.send_message("1", "oi") == 1


def test_leitura_com_tempo_esgotado_devolve_vazio(monkeypatch):
    api, _ = _api(monkeypatch, [socket.timeout()])
    assert api.get_updates(None, timeout=1) == []


def test_editar_sem_mudanca_nao_e_erro(monkeypatch):
    corpo = json.dumps({"ok": False, "error_code": 400,
                        "description": "Bad Request: message is not modified"}).encode()
    api, _ = _api(monkeypatch, [urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(corpo))])
    api.edit_message("1", 2, "igual")


def test_token_invalido_e_recusado():
    with pytest.raises(ValueError):
        TelegramAPI("")


def test_callback_grande_demais_e_recusado():
    with pytest.raises(ValueError):
        teclado([("x", "a" * 65)])


def test_texto_longo_e_quebrado():
    partes = quebrar_texto("linha\n" * 2000, limite=4000)
    assert len(partes) > 1 and all(len(p) <= 4000 for p in partes)
