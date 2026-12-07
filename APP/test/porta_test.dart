// A conexão com a porta do motor: senha lida do arquivo, erros viram frases para a tela.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/porta.dart';

const respostaDaPorta = {
  'hoje': '2026-12-02',
  'total': 2,
  'colunas': {'a_fazer': [1], 'em_espera': [], 'feito': [2]},
  'tarefas': [
    {'id': 1, 'texto': 'ligar para o contador', 'dia': '2026-12-02', 'hora': '15:00', 'status': 'aberta',
      'coluna': 'a_fazer', 'atrasada': false, 'prioridade': 'alta', 'espera': '', 'etiquetas': ['casa'],
      'projeto': '', 'feita_em': ''},
    {'id': 2, 'texto': 'comprar pão', 'dia': '2026-12-01', 'hora': '', 'status': 'feita', 'coluna': 'feito',
      'atrasada': false, 'prioridade': '', 'espera': '', 'etiquetas': [], 'projeto': '',
      'feita_em': '2026-12-01T09:00:00-03:00'},
  ],
};

void main() {
  late Directory pasta;
  late String arquivoSenha;

  setUp(() {
    pasta = Directory.systemTemp.createTempSync('porta_test');
    arquivoSenha = '${pasta.path}${Platform.pathSeparator}senha';
    File(arquivoSenha).writeAsStringSync('senha-certa\n');
  });
  tearDown(() => pasta.deleteSync(recursive: true));

  PortaDoMotor porta(MockClient c) => PortaDoMotor(cliente: c, arquivoSenha: arquivoSenha);

  test('busca /tarefas com a senha do arquivo e entende a resposta', () async {
    late http.Request pedido;
    final q = await porta(MockClient((r) async {
      pedido = r;
      return http.Response.bytes(utf8.encode(jsonEncode(respostaDaPorta)), 200,
          headers: {'content-type': 'application/json; charset=utf-8'});
    })).buscar();

    expect(pedido.method, 'GET');
    expect(pedido.url.toString(), 'http://127.0.0.1:8766/tarefas');
    expect(pedido.headers['Authorization'], 'Bearer senha-certa');
    expect(q.hoje, '2026-12-02');
    expect(q.daColuna('a_fazer').single.texto, 'ligar para o contador');
    expect(q.daColuna('a_fazer').single.etiquetas, ['casa']);
    expect(q.daColuna('feito').single.texto, 'comprar pão'); // acento chega certo
  });

  test('lê a senha de novo a cada busca (a porta troca a senha quando religa)', () async {
    final vistas = <String?>[];
    final p = porta(MockClient((r) async {
      vistas.add(r.headers['Authorization']);
      return http.Response(jsonEncode({'hoje': '2026-12-02', 'tarefas': []}), 200);
    }));
    await p.buscar();
    File(arquivoSenha).writeAsStringSync('senha-nova');
    await p.buscar();
    expect(vistas, ['Bearer senha-certa', 'Bearer senha-nova']);
  });

  test('porta desligada vira aviso com o comando para ligar', () async {
    final p = porta(MockClient((r) async => throw http.ClientException('Connection refused')));
    expect(p.buscar(), throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'desligada')));
  });

  test('sem o arquivo da senha: avisa, sem chamar a porta', () async {
    var chamou = false;
    final p = PortaDoMotor(
        cliente: MockClient((r) async {
          chamou = true;
          return http.Response('{}', 200);
        }),
        arquivoSenha: '${pasta.path}${Platform.pathSeparator}nao_existe');
    await expectLater(p.buscar(), throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'sem_senha')));
    expect(chamou, isFalse);
  });

  test('senha recusada (401) e resposta torta viram avisos', () async {
    expect(porta(MockClient((r) async => http.Response('{}', 401))).buscar(),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'senha')));
    expect(porta(MockClient((r) async => http.Response('isto não é json', 200))).buscar(),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'resposta')));
    expect(porta(MockClient((r) async => http.Response('{}', 500))).buscar(),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'resposta')));
  });

  test('mover: POST em JSON com a senha, a coluna, o motivo e uma chave nova a cada gesto', () async {
    final pedidos = <http.Request>[];
    final p = porta(MockClient((r) async {
      pedidos.add(r);
      return http.Response.bytes(
          utf8.encode(jsonEncode({'pedido': 'REQ-1', 'status': 'completed', 'terminado': true, 'ok': true,
            'mensagem': '⏸️ Em espera: ligar ‹contador›'})),
          200,
          headers: {'content-type': 'application/json'});
    }));
    final r = await p.mover(2, 'em_espera', motivo: '  contador ');
    await p.mover(2, 'a_fazer');

    expect(r.ok, isTrue);
    expect(r.terminado, isTrue);
    expect(r.mensagem, '⏸️ Em espera: ligar ‹contador›');
    final a = pedidos[0];
    expect(a.method, 'POST');
    expect(a.url.toString(), 'http://127.0.0.1:8766/tarefas/2/mover');
    expect(a.headers['Authorization'], 'Bearer senha-certa');
    expect(a.headers['Content-Type'], startsWith('application/json'));
    final corpoA = jsonDecode(a.body) as Map<String, dynamic>;
    final corpoB = jsonDecode(pedidos[1].body) as Map<String, dynamic>;
    expect(corpoA['coluna'], 'em_espera');
    expect(corpoA['motivo'], 'contador');
    expect(corpoB.containsKey('motivo'), isFalse);
    expect(corpoA['chave'], matches(RegExp(r'^[0-9a-f]{32}$')));
    expect(corpoA['chave'], isNot(corpoB['chave']));
    expect(corpoA.keys.toSet(), {'coluna', 'chave', 'motivo'});
  });

  test('mover: recusa da porta (motor desligado, já está lá) vira a frase dela', () async {
    Future<void> confere(int codigo, String tipo, String frase) async {
      final p = porta(MockClient((r) async =>
          http.Response.bytes(utf8.encode(jsonEncode({'detail': frase})), codigo)));
      await expectLater(p.mover(1, 'feito'),
          throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', tipo).having((e) => e.mensagem, 'mensagem', frase)));
    }

    await confere(503, 'recusado', 'O motor está desligado, então nada foi mexido.');
    await confere(409, 'recusado', 'A tarefa já está nessa coluna.');
    await confere(404, 'recusado', 'Essa tarefa não está mais na lista. Atualize o quadro.');
  });

  test('mover: porta antiga (sem a rota) avisa em português para religar', () async {
    for (final (codigo, corpo) in [(404, '{"detail": "Not Found"}'), (405, '{"detail": "Method Not Allowed"}')]) {
      await expectLater(porta(MockClient((r) async => http.Response(corpo, codigo))).mover(1, 'feito'),
          throwsA(isA<PortaErro>()
              .having((e) => e.tipo, 'tipo', 'desatualizada')
              .having((e) => e.mensagem, 'mensagem', contains('Religue a porta'))));
    }
  });

  test('mover: porta fora do ar e senha recusada', () async {
    expect(porta(MockClient((r) async => throw http.ClientException('Connection refused'))).mover(1, 'feito'),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'desligada')));
    expect(porta(MockClient((r) async => http.Response('{"detail": "sem a senha da porta"}', 401))).mover(1, 'feito'),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'senha')));
    expect(porta(MockClient((r) async => http.Response('torto', 500))).mover(1, 'feito'),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'resposta')));
  });

  test('humor: lê /humor com a senha e registra por POST com nota, frase e chave', () async {
    final pedidos = <http.Request>[];
    final p = porta(MockClient((r) async {
      pedidos.add(r);
      final corpo = r.method == 'GET'
          ? {'hoje': '2026-12-02', 'media_7': 3.5, 'media_30': null, 'registros': [
              {'id': 1, 'quando': '2026-12-02T09:30:00-03:00', 'dia': '2026-12-02', 'nota': 4, 'texto': 'ótimo'}]}
          : {'pedido': 'REQ-1', 'status': 'completed', 'terminado': true, 'ok': true, 'mensagem': 'Humor anotado'};
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200);
    }));
    final h = await p.buscarHumor();
    expect(h.media7, 3.5);
    expect(h.media30, isNull);
    expect(h.registros.single.texto, 'ótimo');
    expect(h.registros.single.hora, '09:30');
    expect(mediaTexto(h.media7), '3,5');
    expect(mediaTexto(null), '—');

    final r = await p.registrarHumor(4, texto: '  ótimo ');
    await p.registrarHumor(2);
    expect(r.ok, isTrue);
    expect(pedidos[0].url.toString(), 'http://127.0.0.1:8766/humor');
    expect(pedidos[0].headers['Authorization'], 'Bearer senha-certa');
    final a = jsonDecode(pedidos[1].body) as Map<String, dynamic>;
    final b = jsonDecode(pedidos[2].body) as Map<String, dynamic>;
    expect(pedidos[1].method, 'POST');
    expect(a['nota'], 4);
    expect(a['texto'], 'ótimo');
    expect(b.containsKey('texto'), isFalse);
    expect(a['chave'], isNot(b['chave']));
  });

  test('humor: porta antiga e humor desligado viram frases em português', () async {
    await expectLater(porta(MockClient((r) async => http.Response('{"detail": "Not Found"}', 404))).buscarHumor(),
        throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'desatualizada')));
    final frase = 'O registro de humor está desligado neste PC.';
    await expectLater(
        porta(MockClient((r) async => http.Response.bytes(utf8.encode(jsonEncode({'detail': frase})), 404)))
            .registrarHumor(3),
        throwsA(isA<PortaErro>().having((e) => e.mensagem, 'mensagem', frase)));
  });

  test('metas: lê /metas e manda criar, avançar e mudar com chave nova', () async {
    final pedidos = <http.Request>[];
    final p = porta(MockClient((r) async {
      pedidos.add(r);
      final corpo = r.method == 'GET'
          ? {'hoje': '2026-12-02', 'metas': [
              {'id': 1, 'titulo': 'Ler livros', 'alvo': 12, 'unidade': 'livros', 'prazo': '2026-12-31',
                'situacao': 'ativa', 'progresso': 3, 'percentual': 25, 'atingida': false, 'dias_restantes': 29,
                'avancos': [{'quando': '2026-12-02T09:00:00-03:00', 'valor': 3, 'nota': 'ótimo'}]},
              {'id': 2, 'titulo': 'Migrar', 'alvo': null, 'situacao': 'concluida', 'progresso': 0}]}
          : {'pedido': 'REQ-1', 'status': 'completed', 'terminado': true, 'ok': true, 'mensagem': 'ok'};
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200);
    }));
    final ms = await p.buscarMetas();
    expect(ms.ativas.single.progressoTexto, '3/12 livros');
    expect(ms.ativas.single.avancos.single.nota, 'ótimo');
    expect(ms.encerradas.single.temAlvo, isFalse);

    await p.criarMeta(' Ler livros ', alvo: 12, unidade: 'livros', prazo: '2026-12-31');
    await p.criarMeta('Migrar', unidade: 'ignorada');
    await p.avancarMeta(1, -1.5, nota: ' corrigi ');
    await p.mudarMeta(1, 'arquivada');
    Map<String, dynamic> corpo(int i) => jsonDecode(pedidos[i].body) as Map<String, dynamic>;
    expect(pedidos[1].url.path, '/metas');
    expect(corpo(1)..remove('chave'), {'titulo': 'Ler livros', 'alvo': 12.0, 'unidade': 'livros', 'prazo': '2026-12-31'});
    expect(corpo(2)..remove('chave'), {'titulo': 'Migrar'}); // sem alvo, a unidade não vai
    expect(pedidos[3].url.path, '/metas/1/avancar');
    expect(corpo(3)..remove('chave'), {'valor': -1.5, 'nota': 'corrigi'});
    expect(pedidos[4].url.path, '/metas/1/situacao');
    expect(corpo(4)['situacao'], 'arquivada');
    expect({for (var i = 1; i < 5; i++) corpo(i)['chave']}.length, 4);
  });

  test('coluna desconhecida cai em "a fazer" e dia curto em português', () {
    final t = Tarefa.deJson({'id': 9, 'texto': 'x', 'dia': '2026-12-02', 'coluna': 'outra'});
    expect(t.coluna, 'a_fazer');
    expect(diaCurto('2026-12-02', '2026-12-02'), 'hoje');
    expect(diaCurto('2026-12-01', '2026-12-02'), 'ontem');
    expect(diaCurto('2026-11-25', '2026-12-02'), '25/11');
    expect(diaCurto('', '2026-12-02'), '');
  });
}
