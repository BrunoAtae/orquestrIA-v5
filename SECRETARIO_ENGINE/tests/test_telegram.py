"""Fase 3: Telegram (com um Telegram de mentira; nunca toca na rede)."""
import pytest

from app.core.contracts import Status
from app.motor import ligar_telegram
from app.telegram.api import TelegramErro
from tests.fakes.telegram_falso import TelegramFalso

DONO = "111"


@pytest.fixture
def tg(motor):
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(motor, falso, DONO)
    return motor, servico, falso


def rodar_tudo(motor, servico, voltas=10):
    """Lê o Telegram, anda com os pedidos e avisa, até não haver mais nada."""
    for _ in range(voltas):
        servico.ler_uma_vez(espera_s=0)
        motor.orquestrador.ciclo()
        servico.avisar()


def test_pedido_pelo_telegram_mostra_o_estado_ate_concluir(tg):
    motor, servico, falso = tg
    falso.escrever("/teste comprar café")
    servico.ler_uma_vez(espera_s=0)

    [req] = motor.estado.listar()
    assert req.from_ == "telegram" and req.status is Status.RECEIVED
    recebido = falso.para(DONO)[0]
    assert req.request_id in recebido.texto and "recebido" in recebido.texto

    rodar_tudo(motor, servico)
    final = motor.estado.carregar(req.request_id)
    assert final.status is Status.COMPLETED
    assert "concluído" in falso.msgs[recebido.id].texto  # a mensagem "Recebido" foi atualizada
    assert any("✅" in t and req.request_id in t and "leitura_do_arquivo" in t for t in falso.textos())


def test_mesma_mensagem_entregue_duas_vezes_cria_um_pedido_so(tg):
    motor, servico, falso = tg
    u = falso.escrever("/teste uma vez", message_id=42)
    servico.ler_uma_vez(espera_s=0)
    servico.offset.gravar(u["update_id"])  # simula queda antes de gravar o offset: chega de novo
    servico.ler_uma_vez(espera_s=0)
    assert len(motor.estado.listar()) == 1
    assert len(falso.para(DONO)) == 1  # e o "Recebido" não saiu duas vezes


def test_estranho_e_recusado_e_nada_e_criado(tg):
    motor, servico, falso = tg
    falso.escrever("/teste invasão", de="999")
    falso.escrever("/status", de="999")
    servico.ler_uma_vez(espera_s=0)
    assert motor.estado.listar() == []
    assert [m.texto for m in falso.para("999")] == ["Não autorizado.", "Não autorizado."]


def test_clique_de_estranho_nao_decide(tg):
    motor, servico, falso = tg
    falso.escrever("/teste_aprovacao algo restrito")
    rodar_tudo(motor, servico, 3)
    [msg] = falso.com_botoes()
    falso.clicar(msg.id, "Aprovar", de="999")
    rodar_tudo(motor, servico, 3)
    [req] = motor.estado.listar()
    assert req.status is Status.AWAITING_APPROVAL


def test_aprovacao_p2_por_botao_e_clique_repetido_nao_executa_duas_vezes(tg, cfg):
    motor, servico, falso = tg
    falso.escrever("/teste_aprovacao pagar fornecedor X")
    rodar_tudo(motor, servico, 3)
    [req] = motor.estado.listar()
    assert req.status is Status.AWAITING_APPROVAL
    [msg] = falso.com_botoes()
    assert "pagar fornecedor X" in msg.texto and msg.silencioso is False  # avisa com som

    falso.clicar(msg.id, "Aprovar")
    falso.clicar_dado(msg.id, [c for r, c in msg.botoes if "Aprovar" in r][0])  # clique repetido
    rodar_tudo(motor, servico)

    final = motor.estado.carregar(req.request_id)
    assert final.status is Status.COMPLETED
    linhas = (cfg.pasta_trabalho / f"{req.request_id}.txt").read_text(encoding="utf-8").splitlines()
    assert linhas == [f"{req.request_id}|pagar fornecedor X"]  # efeito uma vez só
    assert any("Já estava decidido" in t for _, t in falso.respostas_clique)
    assert falso.msgs[msg.id].botoes == []  # botões sumiram


def test_negar_pelo_botao_falha_com_motivo(tg):
    motor, servico, falso = tg
    falso.escrever("/teste_aprovacao apagar pasta")
    rodar_tudo(motor, servico, 3)
    [msg] = falso.com_botoes()
    falso.clicar(msg.id, "Negar")
    rodar_tudo(motor, servico)
    [req] = motor.estado.listar()
    assert req.status is Status.FAILED and req.error.code == "aprovacao_negada"
    assert any("❌" in t and "não aprovou" in t for t in falso.textos())


def test_botao_com_conteudo_alterado_nao_aprova(tg):
    motor, servico, falso = tg
    falso.escrever("/teste_aprovacao conteúdo A")
    rodar_tudo(motor, servico, 3)
    [msg] = falso.com_botoes()
    rid = motor.estado.listar()[0].request_id
    falso.clicar_dado(msg.id, f"a:{rid}:1:00000000")  # hash que não bate
    rodar_tudo(motor, servico, 3)
    assert motor.estado.carregar(rid).status is Status.AWAITING_APPROVAL
    assert any("mudou" in t for _, t in falso.respostas_clique)


def test_aprovacao_pedida_pela_cli_tambem_chega_no_telegram(tg):
    motor, servico, falso = tg
    motor.estado.criar("test_approval", {"texto": "veio da linha de comando"}, origem="cli",
                       quando=motor.relogio())
    rodar_tudo(motor, servico, 3)
    [msg] = falso.com_botoes()
    assert "veio da linha de comando" in msg.texto


def test_consultas_respondem_na_hora_sem_criar_pedido(tg):
    motor, servico, falso = tg
    motor.estado.criar("test_echo", {"texto": "x"}, origem="cli", quando=motor.relogio())
    falso.escrever("/status")
    falso.escrever("/pedidos")
    falso.escrever("/status REQ-20261124-0001")
    falso.escrever("/ajuda")
    falso.escrever("bom dia, tudo bem?")
    falso.escrever("/inexistente")
    servico.ler_uma_vez(espera_s=0)
    t = [m.texto for m in falso.para(DONO)]
    assert "recebido: 1" in t[0]
    assert "REQ-20261124-0001" in t[1] and "REQ-20261124-0001" in t[2]
    assert "/teste" in t[3]
    assert "Nada foi executado" in t[4]
    assert "Não conheço" in t[5]
    assert len(motor.estado.listar()) == 1


def test_foto_recebe_resposta_honesta(tg):
    motor, servico, falso = tg
    falso.mandar_foto()
    servico.ler_uma_vez(espera_s=0)
    assert "Recebi. Estou lendo" in falso.para(DONO)[0].texto  # 01/12/2026: foto vira leitura em quarentena


def test_sem_rede_o_aviso_fica_para_o_proximo_ciclo(tg):
    motor, servico, falso = tg
    falso.escrever("/teste_aprovacao espera a rede")
    servico.ler_uma_vez(espera_s=0)
    falso.falhar_envio = TelegramErro("sem conexão", repetir=True)
    for _ in range(3):
        motor.orquestrador.ciclo()
        assert servico.avisar() == 0
    falso.falhar_envio = None
    servico.avisar()
    assert len(falso.com_botoes()) == 1


def test_erro_ao_tratar_uma_mensagem_nao_derruba_o_bot(tg, monkeypatch):
    motor, servico, falso = tg
    falso.escrever("/teste primeira")
    falso.escrever("/teste segunda")
    original = servico.recepcao.roteador.decidir
    chamadas = []

    def quebra_na_primeira(texto):
        chamadas.append(texto)
        if len(chamadas) == 1:
            raise RuntimeError("bug")
        return original(texto)

    monkeypatch.setattr(servico.recepcao.roteador, "decidir", quebra_na_primeira)
    servico.ler_uma_vez(espera_s=0)
    assert len(motor.estado.listar()) == 1  # a segunda passou
    assert servico.offset.ler() == 3  # e o offset andou (a primeira não trava o bot)


# ---------------------------------------------------------------- pareamento
def test_pareamento_por_codigo_de_uso_unico(motor):
    falso = TelegramFalso(dono="222")
    servico = ligar_telegram(motor, falso, None)  # sem TELEGRAM_USER_ID
    codigo = servico.dono.codigo()
    assert codigo and len(codigo) == 6

    falso.escrever("/teste antes de parear", de="222")
    falso.escrever("/start 000000" if codigo != "000000" else "/start 111111", de="222")
    falso.escrever(f"/start {codigo}", de="222")
    falso.escrever(f"/start {codigo}", de="333")  # depois de pareado, outro não entra
    servico.ler_uma_vez(espera_s=0)
    t222 = [m.texto for m in falso.para("222")]
    assert t222[0] == "Não autorizado." and t222[1] == "Não autorizado." and "Pareado" in t222[2]
    assert [m.texto for m in falso.para("333")] == ["Não autorizado."]
    assert servico.dono.id() == "222" and servico.dono.codigo() is None


def test_cinco_erros_trocam_o_codigo(motor):
    servico = ligar_telegram(motor, TelegramFalso(dono="222"), None)
    c1 = servico.dono.codigo()
    errado = "000000" if c1 != "000000" else "111111"
    for _ in range(5):
        assert not servico.dono.tentar_parear("222", errado)
    c2 = servico.dono.codigo()
    assert c2 is not None
    assert not servico.dono.tentar_parear("222", c1) or c1 == c2


def test_id_do_env_precisa_ser_numero(motor):
    with pytest.raises(ValueError):
        ligar_telegram(motor, TelegramFalso(), "@fulano")
