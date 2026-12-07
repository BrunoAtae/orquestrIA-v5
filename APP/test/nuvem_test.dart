// App do celular (P-56, Fase 5): login, painel da nuvem e envio das notificações. Tudo com uma nuvem de mentira.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/avisos.dart';
import 'package:orquestria_app/celular.dart';
import 'package:orquestria_app/nuvem.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';

const url = 'https://abcdefghijklmnopqrst.supabase.co';
const config = ConfigNuvem(url: url, chavePublica: 'sb_publishable_teste');
const dono = '11111111-2222-3333-4444-555555555555';

const quadro = {
  'hoje': '2026-12-03',
  'tarefas': [
    {'id': 1, 'texto': 'ligar para o contador', 'dia': '2026-12-03', 'hora': '', 'status': 'aberta',
      'coluna': 'a_fazer', 'atrasada': false, 'prioridade': '', 'espera': '', 'etiquetas': [], 'projeto': '',
      'feita_em': ''},
  ],
};
const humor = {'hoje': '2026-12-03', 'media_7': 4.0, 'media_30': 3.5, 'registros': []};
const metas = {
  'hoje': '2026-12-03',
  'metas': [
    {'id': 7, 'titulo': 'ler 12 livros', 'alvo': 12, 'unidade': 'livros', 'situacao': 'ativa', 'progresso': 3},
  ],
};

const notif = '{"pacote":"com.nu.production","titulo":"Compra aprovada","texto":"Compra de R\$ 45,90 APROVADA",'
    '"postado_em":1796300000000}';

/// Imita o Supabase só no que o app usa. Guarda os pedidos recebidos.
class NuvemFalsa {
  NuvemFalsa({Map<String, Object>? blocos})
      : blocos = blocos ??
            {
              'quadro': quadro, 'humor': humor, 'metas': metas,
              'batimento': {'agora': DateTime.now().toUtc().toIso8601String()}, // o PC está vivo
            };

  Map<String, Object> blocos;
  final pedidos = <http.Request>[];
  final caixa = <Map<String, dynamic>>[];
  final aparelhos = <String>[]; // tabela dispositivos (endereços do aviso)
  String senhaCerta = 'senha-certa';
  bool renovarRecusa = false;
  int falharCaixaDepoisDe = 999;
  int tokens = 0;

  http.Response _json(Object j, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(j)), status,
      headers: {'content-type': 'application/json; charset=utf-8'});

  Map<String, dynamic> _sessao() {
    tokens++;
    return {
      'access_token': 'acesso-$tokens',
      'refresh_token': 'renovar-$tokens',
      'expires_in': 3600,
      'user': {'id': dono, 'email': 'eu@exemplo.com'},
    };
  }

  late final cliente = MockClient((r) async {
    pedidos.add(r);
    final caminho = r.url.path;
    if (caminho == '/auth/v1/token') {
      final corpo = jsonDecode(r.body) as Map<String, dynamic>;
      if (r.url.queryParameters['grant_type'] == 'password') {
        return corpo['password'] == senhaCerta ? _json(_sessao()) : _json({'error': 'invalid_grant'}, 400);
      }
      return renovarRecusa ? _json({'error': 'invalid_grant'}, 400) : _json(_sessao());
    }
    if (r.headers['Authorization'] == 'Bearer vencido') return _json({'message': 'JWT expired'}, 401);
    if (caminho == '/rest/v1/painel' && r.method == 'GET') {
      return _json([
        for (final e in blocos.entries) {'chave': e.key, 'dados': e.value, 'atualizado_em': '2026-12-03T10:00:00Z'},
      ]);
    }
    if (caminho == '/rest/v1/dispositivos' && r.method == 'POST') {
      final token = (jsonDecode(r.body) as Map<String, dynamic>)['token'] as String;
      if (!aparelhos.contains(token)) aparelhos.add(token);
      return http.Response('', 201);
    }
    if (caminho == '/rest/v1/dispositivos' && r.method == 'DELETE') {
      aparelhos.remove(r.url.queryParameters['token']!.replaceFirst('eq.', ''));
      return http.Response('', 204);
    }
    if (caminho == '/rest/v1/caixa_entrada' && r.method == 'POST') {
      if (caixa.length >= falharCaixaDepoisDe) return _json({'message': 'falhou'}, 500);
      caixa.add(jsonDecode(r.body) as Map<String, dynamic>);
      return http.Response('', 201);
    }
    return _json({}, 404);
  });
}

class CanalFalso implements CanalCelular {
  bool ligada = true;
  int abriuAjuste = 0;
  final fila = <String>[];

  @override
  Future<String> pasta() async => '/nao-usada';

  @override
  Future<bool> leituraLigada() async => ligada;

  @override
  Future<void> abrirAjuste() async => abriuAjuste++;

  @override
  Future<List<String>> pendentes() async => List.of(fila.take(50));

  @override
  Future<void> confirmar(int quantas) async => fila.removeRange(0, quantas);
}

/// O Firebase do Android, de mentira. `endereco` null = .apk montado sem o google-services.json.
class AvisosFalsos implements AvisosCelular {
  AvisosFalsos({this.enderecoFalso = 'endereco-do-celular-0123456789abcdef'});

  String? enderecoFalso;
  bool tocouProximo = false;
  int pediuPermissao = 0;

  @override
  Future<String?> endereco() async => enderecoFalso;

  @override
  Future<void> pedirPermissao() async => pediuPermissao++;

  @override
  Future<bool> tocou() async {
    final t = tocouProximo;
    tocouProximo = false;
    return t;
  }
}

/// Qual tela está à mostra (as abas ficam vivas num IndexedStack).
Key? telaVisivel(WidgetTester t) {
  final pilha = t.widget<IndexedStack>(find.byType(IndexedStack).first);
  return pilha.children[pilha.index!].key;
}

void main() {
  group('configuração', () {
    test('diz o que falta e recusa a chave secreta', () {
      expect(const ConfigNuvem(url: '', chavePublica: 'x').falta, contains('endereço'));
      expect(const ConfigNuvem(url: url, chavePublica: '').falta, contains('chave pública'));
      expect(const ConfigNuvem(url: url, chavePublica: 'sb_secret_abc').falta, contains('SECRETA'));
      expect(config.falta, '');
    });
  });

  group('login', () {
    test('entra, guarda o passe (nunca a senha) e manda a chave pública', () async {
      final n = NuvemFalsa();
      final guarda = GuardaSessaoNaMemoria();
      final s = await ClienteNuvem(config, guarda, cliente: n.cliente).entrar(' eu@exemplo.com ', 'senha-certa');
      expect(s.dono, dono);
      expect(guarda.s!.acesso, 'acesso-1');
      expect(jsonEncode(guarda.s!.json()), isNot(contains('senha-certa')));
      expect(n.pedidos.single.headers['apikey'], 'sb_publishable_teste');
      expect(jsonDecode(n.pedidos.single.body)['email'], 'eu@exemplo.com');
    });

    test('senha errada vira frase', () async {
      final c = ClienteNuvem(config, GuardaSessaoNaMemoria(), cliente: NuvemFalsa().cliente);
      expect(() => c.entrar('eu@exemplo.com', 'errada'),
          throwsA(isA<PortaErro>().having((e) => e.mensagem, 'mensagem', contains('não conferem'))));
    });

    test('renova o passe perto de vencer, e uma vez só com várias telas pedindo juntas', () async {
      final n = NuvemFalsa();
      var agora = 1000;
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 1030, dono: dono);
      final c = ClienteNuvem(config, guarda, cliente: n.cliente, agora: () => agora);
      await c.carregar();
      await Future.wait([c.painel(), c.painel(), c.painel()]);
      expect(n.tokens, 1);
      expect(guarda.s!.acesso, 'acesso-1');
      agora += 10; // ainda vale: não renova de novo
      await c.painel();
      expect(n.tokens, 1);
    });

    test('renovação recusada: sai da conta e avisa', () async {
      final n = NuvemFalsa()..renovarRecusa = true;
      final guarda = GuardaSessaoNaMemoria()..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 0, dono: dono);
      final c = ClienteNuvem(config, guarda, cliente: n.cliente, agora: () => 1000);
      var avisou = 0;
      c.aoPerderSessao = () => avisou++;
      await c.carregar();
      await expectLater(c.painel(), throwsA(isA<PortaErro>()));
      expect((c.sessao, guarda.s, avisou), (null, null, 1));
    });

    test('a nuvem recusa o passe (401): sai da conta', () async {
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'vencido', renovar: 'r', expiraEm: 99999999999, dono: dono);
      final c = ClienteNuvem(config, guarda, cliente: NuvemFalsa().cliente);
      await c.carregar();
      await expectLater(c.painel(), throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'sessao')));
      expect(guarda.s, isNull);
    });
  });

  group('painel', () {
    Future<(FonteNuvem, NuvemFalsa)> fonte({Map<String, Object>? blocos}) async {
      final n = NuvemFalsa(blocos: blocos ?? const {'quadro': quadro, 'humor': humor, 'metas': metas});
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: dono);
      final c = ClienteNuvem(config, guarda, cliente: n.cliente);
      await c.carregar();
      return (FonteNuvem(c), n);
    }

    test('as telas leem o painel da nuvem, numa busca só', () async {
      final (f, n) = await fonte();
      final q = await f.buscar();
      final h = await f.buscarHumor();
      final m = await f.buscarMetas();
      expect(q.daColuna('a_fazer').single.texto, 'ligar para o contador');
      expect(h.media7, 4.0);
      expect(m.ativas.single.titulo, 'ler 12 livros');
      expect(n.pedidos.length, 1);
      expect(n.pedidos.single.headers['Authorization'], 'Bearer a');
    });

    test('conversa: pede só o que mudou, com o "+" do horário codificado (senão o Supabase lê espaço)', () async {
      final (f, n) = await fonte();
      await f.cliente.conversa(desde: '2026-12-03T13:00:00+00:00');
      final url = n.pedidos.last.url;
      expect(url.query, contains('%2B00'));
      expect(url.query, isNot(contains('+')));
      expect(url.queryParameters['atualizado_em'], 'gt.2026-12-03T13:00:00+00:00');
      expect(url.queryParameters['chave'], 'eq.conversa');
    });

    test('bloco que o PC não mandou vira frase', () async {
      final (f, _) = await fonte(blocos: const {'quadro': quadro});
      expect(f.buscarHumor(), throwsA(isA<PortaErro>().having((e) => e.mensagem, 'mensagem', contains('o humor'))));
    });

    test('no celular, os botões viram pedido na caixa de entrada (o PC confere com as regras da porta)', () async {
      final (f, n) = await fonte();
      final r = await f.mover(1, 'em_espera', motivo: ' oficina ');
      expect(r.ok, isFalse);
      expect(r.terminado, isFalse); // não é erro: o PC faz na próxima rodada
      await f.registrarHumor(4);
      await f.criarMeta('ler', alvo: 12, unidade: 'livros');
      await f.avancarMeta(2, 1.5);
      await f.mudarMeta(2, 'concluida');
      expect([for (final c in n.caixa) c['tipo']], everyElement('acao'));
      final dados = [for (final c in n.caixa) c['dados'] as Map<String, dynamic>];
      expect([for (final d in dados) d['acao']], ['mover', 'humor', 'meta_criar', 'meta_avancar', 'meta_situacao']);
      expect(dados[0]['id'], 1);
      expect(dados[0]['corpo']['coluna'], 'em_espera');
      expect(dados[0]['corpo']['motivo'], 'oficina');
      expect(dados[1].containsKey('id'), isFalse);
      expect(dados[1]['corpo']['nota'], 4);
      expect(dados[2]['corpo']['unidade'], 'livros');
      expect(dados[3]['corpo']['valor'], 1.5);
      for (final d in dados) {
        expect(d['corpo']['chave'], matches(RegExp(r'^[a-f0-9]{32}$')));
      }
    });
  });

  group('notificações', () {
    Future<(EntregaNotificacoes, NuvemFalsa, CanalFalso)> entrega() async {
      final n = NuvemFalsa();
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: dono);
      final c = ClienteNuvem(config, guarda, cliente: n.cliente);
      await c.carregar();
      final canal = CanalFalso();
      return (EntregaNotificacoes(c, canal.pendentes, canal.confirmar), n, canal);
    }

    test('manda para a caixa de entrada e só depois tira da fila; linha torta é descartada', () async {
      final (e, n, canal) = await entrega();
      canal.fila.addAll([notif, 'torta', '{"pacote":"x","extra":1}', notif]);
      await e.rodar();
      expect(n.caixa.length, 2);
      expect(n.caixa.first, {'tipo': 'notificacao_banco', 'dados': jsonDecode(notif)});
      expect(n.pedidos.last.headers['Prefer'], 'return=minimal');
      expect(canal.fila, isEmpty);
      expect((e.enviadas, e.erro), (2, ''));
    });

    test('nuvem falhou no meio: o que não foi fica na fila para a próxima', () async {
      final (e, n, canal) = await entrega();
      n.falharCaixaDepoisDe = 1;
      canal.fila.addAll([notif, notif.replaceAll('45,90', '10,00')]);
      await e.rodar();
      expect(n.caixa.length, 1);
      expect(canal.fila.single, contains('10,00'));
      expect(e.erro, contains('não aceitou'));
      n.falharCaixaDepoisDe = 999;
      await e.rodar();
      expect(canal.fila, isEmpty);
      expect((n.caixa.length, e.erro), (2, ''));
    });

    test('fila em arquivo (teste no PC): lê na ordem e tira só as confirmadas', () async {
      final dir = Directory.systemTemp.createTempSync('fila_celular');
      addTearDown(() => dir.deleteSync(recursive: true));
      final canal = CanalArquivo('${dir.path}/sub');
      await canal.pasta();
      File('${dir.path}/sub/fila_notificacoes.jsonl').writeAsStringSync('a\n\nb\nc\n');
      expect(await canal.pendentes(), ['a', 'b', 'c']);
      await canal.confirmar(2);
      expect(await canal.pendentes(), ['c']);
      await canal.confirmar(1);
      expect(await canal.pendentes(), isEmpty);
    });

    test('sem login, não manda nada', () async {
      final canal = CanalFalso()..fila.add(notif);
      final c = ClienteNuvem(config, GuardaSessaoNaMemoria(), cliente: NuvemFalsa().cliente);
      await EntregaNotificacoes(c, canal.pendentes, canal.confirmar).rodar();
      expect(canal.fila.length, 1);
    });
  });

  group('app do celular', () {
    Widget app(NuvemFalsa n, CanalFalso canal, GuardaSessao guarda) => AppCelular(
          config: config,
          canal: canal,
          cliente: n.cliente,
          guardaSessao: guarda,
          guardaPreferencias: GuardaNaMemoria(),
          aCada: null,
        );

    testWidgets('sem login mostra a tela de entrar; entrando, abre o quadro da nuvem e manda a fila', (t) async {
      final n = NuvemFalsa();
      final canal = CanalFalso()..fila.add(notif);
      final guarda = GuardaSessaoNaMemoria();
      await t.pumpWidget(app(n, canal, guarda));
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('entrar-botao')), findsOneWidget);

      await t.enterText(find.byKey(const ValueKey('entrar-email')), 'eu@exemplo.com');
      await t.enterText(find.byKey(const ValueKey('entrar-senha')), 'errada');
      await t.tap(find.byKey(const ValueKey('entrar-botao')));
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('entrar-erro')), findsOneWidget);

      await t.enterText(find.byKey(const ValueKey('entrar-senha')), 'senha-certa');
      await t.tap(find.byKey(const ValueKey('entrar-botao')));
      await t.pumpAndSettle();
      expect(find.text('ligar para o contador'), findsOneWidget);
      expect(n.caixa.length, 1);
      expect(canal.fila, isEmpty);
      expect(find.text('Notificações do banco enviadas: 1.'), findsOneWidget);

      await t.tap(find.byKey(const ValueKey('sair')));
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('entrar-botao')), findsOneWidget);
      expect(guarda.s, isNull);
    });

    testWidgets('leitura desligada: a faixa pede para ligar e abre o ajuste', (t) async {
      final canal = CanalFalso()..ligada = false;
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: dono);
      await t.pumpWidget(app(NuvemFalsa(), canal, guarda));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('ligar-leitura')));
      expect(canal.abriuAjuste, 1);
    });

    testWidgets('PC parado há 10 min: a faixa avisa (e o botão Ligar continua lá)', (t) async {
      final n = NuvemFalsa()
        ..blocos['batimento'] = {
          'agora': DateTime.now().subtract(const Duration(minutes: 10)).toUtc().toIso8601String()
        };
      final canal = CanalFalso()..ligada = false;
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: dono);
      await t.pumpWidget(app(n, canal, guarda));
      await t.pumpAndSettle();
      final faixa = t.widget<Text>(find.byKey(const ValueKey('faixa-celular'))).data!;
      expect(faixa, contains('sem dar notícia há 10 min'));
      expect(find.byKey(const ValueKey('ligar-leitura')), findsOneWidget);
    });

    test('aviso do PC: vivo, parado, nunca deu sinal', () {
      final agora = DateTime.utc(2026, 12, 3, 12);
      expect(avisoDoPc(agora.subtract(const Duration(minutes: 2)), agora), isNull);
      expect(avisoDoPc(agora.subtract(const Duration(minutes: 5)), agora), contains('5 min'));
      expect(avisoDoPc(agora.subtract(const Duration(hours: 3)), agora), contains('3 h'));
      expect(avisoDoPc(agora.subtract(const Duration(days: 4)), agora), contains('4 dias'));
      expect(avisoDoPc(null, agora), contains('ainda não deu sinal'));
    });

    group('aviso no celular (push)', () {
      Widget comAvisos(NuvemFalsa n, AvisosFalsos avisos, GuardaSessao guarda) => AppCelular(
            config: config,
            canal: CanalFalso(),
            cliente: n.cliente,
            guardaSessao: guarda,
            guardaPreferencias: GuardaNaMemoria(),
            aCada: null,
            avisos: avisos,
          );
      GuardaSessaoNaMemoria logado() => GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: dono);

      testWidgets('grava o endereço do aparelho uma vez, pede a permissão e apaga ao sair', (t) async {
        final n = NuvemFalsa();
        final avisos = AvisosFalsos();
        await t.pumpWidget(comAvisos(n, avisos, logado()));
        await t.pumpAndSettle();
        expect(n.aparelhos, ['endereco-do-celular-0123456789abcdef']);
        expect(avisos.pediuPermissao, 1);
        final post = n.pedidos.firstWhere((r) => r.url.path == '/rest/v1/dispositivos');
        expect(post.url.queryParameters['on_conflict'], 'dono,token');
        expect(post.headers['Authorization'], 'Bearer a'); // com o login do usuário, nunca a chave secreta
        expect(post.headers['Prefer'], contains('merge-duplicates'));

        t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
        t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed); // volta ao app: não grava de novo
        await t.pumpAndSettle();
        expect(n.pedidos.where((r) => r.url.path == '/rest/v1/dispositivos').length, 1);
        expect(avisos.pediuPermissao, 1);

        await t.tap(find.byKey(const ValueKey('sair')));
        await t.pumpAndSettle();
        expect(n.aparelhos, isEmpty); // este celular para de receber os avisos da conta
      });

      testWidgets('sem Firebase no .apk: não grava nada nem pede permissão', (t) async {
        final n = NuvemFalsa();
        final avisos = AvisosFalsos(enderecoFalso: null);
        await t.pumpWidget(comAvisos(n, avisos, logado()));
        await t.pumpAndSettle();
        expect(find.text('ligar para o contador'), findsOneWidget); // o resto do app segue igual
        expect(n.pedidos.where((r) => r.url.path == '/rest/v1/dispositivos'), isEmpty);
        expect(avisos.pediuPermissao, 0);
      });

      testWidgets('tocar no aviso abre a Conversa (app fechado e em segundo plano)', (t) async {
        final n = NuvemFalsa();
        final aberto = AvisosFalsos()..tocouProximo = true; // o app abriu pelo toque
        await t.pumpWidget(comAvisos(n, aberto, logado()));
        await t.pumpAndSettle();
        expect(telaVisivel(t), const ValueKey('tela-conversa'));

        await t.pumpWidget(const SizedBox());
        final avisos = AvisosFalsos();
        await t.pumpWidget(comAvisos(NuvemFalsa(), avisos, logado()));
        await t.pumpAndSettle();
        expect(telaVisivel(t), const ValueKey('tela-quadro'));
        avisos.tocouProximo = true; // em segundo plano: o toque traz o app de volta
        t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
        t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
        await t.pumpAndSettle();
        expect(telaVisivel(t), const ValueKey('tela-conversa'));
      });
    });

    testWidgets('montado sem a chave: explica em vez de quebrar', (t) async {
      await t.pumpWidget(AppCelular(
          config: const ConfigNuvem(url: url, chavePublica: ''), canal: CanalFalso(), aCada: null));
      await t.pumpAndSettle();
      expect(find.textContaining('chave pública'), findsOneWidget);
    });
  });
}
