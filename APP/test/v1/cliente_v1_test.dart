// F4: cliente da API v1, API simulada, mãos locais e aviso de versão (sem servidor de verdade).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:orquestria_app/nuvem.dart';
import 'package:orquestria_app/v1/cliente_v1.dart';
import 'package:orquestria_app/v1/entrada_v1.dart';
import 'package:orquestria_app/v1/maos_locais.dart';
import 'package:orquestria_app/v1/modelos_v1.dart';
import 'package:orquestria_app/v1/simulada.dart';
import 'package:orquestria_app/v1/versao_v1.dart';

ClienteApiV1 _api(http.Client c, {List<String>? renovados, void Function()? perdeu}) => ClienteApiV1(
      base: Uri.parse('https://servidor.exemplo/'),
      transporte: c,
      passe: () async => 'passe-1',
      renovarPasse: () async {
        renovados?.add('renovou');
        return 'passe-2';
      },
      aoPerderLogin: perdeu,
    );

http.Response _j(Object corpo, int s) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), s,
    headers: {'content-type': 'application/json; charset=utf-8'});

void main() {
  test('manda o passe em toda rota e monta a URL com /v1', () async {
    late http.Request pedido;
    final eu = await _api(MockClient((r) async {
      pedido = r;
      return _j({'usuario_id': 'u', 'espaco_pessoal': 'e', 'admin': false}, 200);
    })).eu();
    expect(pedido.url.toString(), 'https://servidor.exemplo/v1/eu');
    expect(pedido.headers['Authorization'], 'Bearer passe-1');
    expect(eu.admin, isFalse);
  });

  test('nunca manda dono nem espaco no corpo', () async {
    final sim = ApiSimulada();
    final api = _api(sim.cliente());
    await api.mandarMensagem('oi');
    await api.cadastrarPC('Meu PC');
    for (final r in sim.recebidos) {
      final corpo = r['corpo'];
      if (corpo is Map) {
        expect(corpo.containsKey('dono'), isFalse);
        expect(corpo.containsKey('espaco'), isFalse);
      }
    }
  });

  test('login vencido: renova uma vez e repete com a mesma chave', () async {
    final chaves = <String?>[];
    final renovados = <String>[];
    var n = 0;
    final api = _api(MockClient((r) async {
      chaves.add(r.headers['Idempotency-Key']);
      n++;
      if (n == 1) return _j({'erro': 'venceu', 'codigo': 'login_vencido'}, 401);
      expect(r.headers['Authorization'], 'Bearer passe-2');
      return _j({'request_id': 'REQ-1'}, 202);
    }), renovados: renovados);
    expect(await api.mandarMensagem('oi'), 'REQ-1');
    expect(renovados, ['renovou']);
    expect(chaves.length, 2);
    expect(chaves[0], chaves[1]);
  });

  test('renovação que não resolve leva ao login (sem laço)', () async {
    var perdeu = 0;
    var chamadas = 0;
    final api = _api(MockClient((r) async {
      chamadas++;
      return _j({'erro': 'venceu', 'codigo': 'login_vencido'}, 401);
    }), perdeu: () => perdeu++);
    await expectLater(api.eu(), throwsA(isA<ErroApiV1>()));
    expect(chamadas, 2);
    expect(perdeu, 1);
  });

  test('erro mostra a frase do servidor; sem frase, a do app', () async {
    final api = _api(MockClient((r) async => _j({'erro': 'Este pedido já foi decidido.', 'codigo': 'ja_decidido'}, 409)));
    await expectLater(api.aprovar('REQ-1'),
        throwsA(isA<ErroApiV1>().having((e) => e.codigo, 'codigo', 'ja_decidido')));
    final semFrase = _api(MockClient((r) async => http.Response('', 503)));
    await expectLater(semFrase.atividades(),
        throwsA(isA<ErroApiV1>().having((e) => e.frase, 'frase', ErroApiV1.frases['banco_indisponivel'])));
  });

  test('sem rede vira frase', () async {
    final api = _api(MockClient((r) async => throw const SocketException('caiu')));
    await expectLater(api.pedidos(), throwsA(isA<ErroApiV1>().having((e) => e.codigo, 'codigo', 'sem_rede')));
  });

  test('a simulada responde as rotas: conversa, atividade, plano com cota, 409 e 501', () async {
    final sim = ApiSimulada()..criarPlanoMaestro(custoPct: 15);
    final api = _api(sim.cliente());
    final id = await api.mandarMensagem('comprar pão');
    expect((await api.pedido(id)).resultado, contains('comprar pão'));
    expect((await api.atividades()).first.resumo, 'Respondi sua mensagem');
    final planos = await api.pedidos(status: 'awaiting_approval');
    final d = await api.pedido(planos.single.requestId);
    expect(d.cota!.custoPct, 15);
    expect(d.plano!.passos, hasLength(2));
    await api.aprovar(d.resumo.requestId);
    await expectLater(api.aprovar(d.resumo.requestId),
        throwsA(isA<ErroApiV1>().having((e) => e.codigo, 'codigo', 'ja_decidido')));
    await expectLater(api.lista('contas'), throwsA(isA<ErroApiV1>().having((e) => e.codigo, 'codigo', 'ainda_nao')));
  });

  test('pedido sem plano nem cota não inventa número', () {
    final d = PedidoDetalhe.deJson({'request_id': 'R', 'status': 'awaiting_approval', 'resumo': 'x'});
    expect(d.cota, isNull);
    expect(d.plano, isNull);
  });

  group('mãos locais', () {
    test('botão desligado não busca; tipo desconhecido volta falhou; programa fora da lista recusado', () async {
      final sim = ApiSimulada();
      final api = _api(sim.cliente());
      final pc = await api.cadastrarPC('PC');
      final exec = _ExecutorFalso();
      final maos = MaosLocais(api: api, pcId: pc.pcId, executor: exec, programas: {'planilha': r'C:\x.exe'});
      sim.trabalhosPc.add({'id': 1, 'tipo': 'apagar_tudo', 'payload': <String, dynamic>{}});
      expect(await maos.umaVolta(), isFalse); // desligado: nem pergunta
      expect(sim.recebidos.where((r) => (r['caminho'] as String).endsWith('/trabalho')), isEmpty);
      await api.permitirPC(pc.pcId, true);
      maos.permitido = true;
      expect(await maos.umaVolta(), isTrue);
      expect(sim.resultadosPc.single['ok'], isFalse);
      expect(sim.resultadosPc.single['resumo'], 'Este app ainda não sabe fazer isso.');
      sim.trabalhosPc.add({'id': 2, 'tipo': 'abrir_programa', 'payload': {'nome': 'virus'}});
      await maos.umaVolta();
      expect(sim.resultadosPc.last['ok'], isFalse);
      sim.trabalhosPc.add({'id': 3, 'tipo': 'abrir_programa', 'payload': {'nome': 'planilha'}});
      await maos.umaVolta();
      expect(exec.abertos, [r'C:\x.exe']);
      expect(sim.resultadosPc.last['ok'], isTrue);
    });
  });

  group('versão nova', () {
    http.Client github(String tag) => MockClient((r) async => _j({'tag_name': tag, 'html_url': 'https://x/r'}, 200));

    test('maior avisa, igual não, e consulta no máximo 1 vez por dia', () async {
      var agora = DateTime(2026, 12, 4, 9);
      final v = VerificadorVersao(transporte: github('v1.1.0'), versaoAtual: '1.0.0', agora: () => agora);
      expect((await v.conferir())!.versao, 'v1.1.0');
      expect(await v.conferir(), isNull); // mesmo dia
      agora = agora.add(const Duration(days: 1));
      expect(await v.conferir(), isNotNull);
      final igual = VerificadorVersao(transporte: github('1.0.0'), versaoAtual: '1.0.0', agora: () => agora);
      expect(await igual.conferir(), isNull);
    });

    test('sem internet não quebra', () async {
      final v = VerificadorVersao(
          transporte: MockClient((r) async => throw const SocketException('x')), versaoAtual: '1.0.0',
          agora: DateTime.now);
      expect(await v.conferir(), isNull);
    });

    test('a versão do código bate com o pubspec.yaml', () {
      final pubspec = File('pubspec.yaml').readAsStringSync();
      expect(RegExp(r'^version:\s*(\S+)', multiLine: true).firstMatch(pubspec)!.group(1)!.split('+').first,
          versaoDoApp);
    });
  });

  test('configuração: sem https recusa; simulada não precisa de nuvem', () {
    const vazia = ConfigNuvem(url: '', chavePublica: '');
    expect(const ConfiguracaoV1(api: 'http://servidor.exemplo', nuvem: vazia).falta, contains('https'));
    expect(const ConfiguracaoV1(api: 'simulada', nuvem: vazia).falta, isEmpty);
    expect(const ConfiguracaoV1(api: '', nuvem: vazia).ligado, isFalse);
  });
}

class _ExecutorFalso implements ExecutorLocal {
  final abertos = <String>[];

  @override
  Future<ResultadoLocal> abrirPasta(String caminho) async => (ok: true, resumo: 'pasta');

  @override
  Future<ResultadoLocal> abrirPrograma(String caminhoDoExe) async {
    abertos.add(caminhoDoExe);
    return (ok: true, resumo: 'abri');
  }
}
