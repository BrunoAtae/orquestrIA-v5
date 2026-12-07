// Aba Conversa (P-56, 03/12/2026): mandar, ver "enviando…" virar resposta, botões ✅/❌ e as duas fontes.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/conversa.dart';
import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/nuvem.dart';
import 'package:orquestria_app/porta.dart';

class FonteChat implements FonteTarefas {
  Conversa conversa = const Conversa();
  final mandadas = <(String, String)>[];
  Object? erro;
  bool responderNaHora = true;

  @override
  Future<Conversa> buscarConversa() async => conversa;

  @override
  Future<String> mandarMensagem(String texto, String id) async {
    if (erro != null) throw erro!;
    mandadas.add((texto, id));
    if (responderNaHora) {
      conversa = Conversa(mensagens: [
        ...conversa.mensagens,
        MensagemChat(de: 'voce', texto: texto, id: id, quando: '2026-12-03T10:00:00-03:00'),
        MensagemChat(de: 'maestro', texto: 'Feito: $texto', quando: '2026-12-03T10:00:02-03:00'),
      ]);
    }
    return id;
  }

  @override
  Future<Quadro> buscar() async => const Quadro(hoje: '2026-12-03', tarefas: []);
  @override
  Future<Humor> buscarHumor() async => const Humor(hoje: '2026-12-03');
  @override
  Future<Metas> buscarMetas() async => const Metas(hoje: '2026-12-03');
  static const _ok = ResultadoMover(ok: true, terminado: true, mensagem: '');
  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) async => _ok;
  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) async => _ok;
  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) async => _ok;
  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) async => _ok;
  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) async => _ok;
}

Future<void> abrir(WidgetTester t, FonteChat f, {Size tamanho = const Size(1000, 800)}) async {
  t.view.physicalSize = tamanho;
  t.view.devicePixelRatio = 1.0;
  addTearDown(t.view.reset);
  await t.pumpWidget(MaterialApp(home: TelaConversa(fonte: f, atualizarACada: null)));
  await t.pumpAndSettle();
}

const url = 'https://abcdefghijklmnopqrst.supabase.co';

void main() {
  testWidgets('sem conversa: explica o que dá para fazer', (t) async {
    await abrir(t, FonteChat());
    expect(find.textContaining('mesma conversa do Telegram'), findsOneWidget);
  });

  testWidgets('mandar: a mensagem vai, a resposta aparece e o campo limpa', (t) async {
    final f = FonteChat();
    await abrir(t, f);
    await t.enterText(find.byKey(const ValueKey('campo-mensagem')), 'anota pagar o boleto');
    await t.tap(find.byKey(const ValueKey('enviar-mensagem')));
    await t.pumpAndSettle();
    expect(f.mandadas.single.$1, 'anota pagar o boleto');
    expect(f.mandadas.single.$2, matches(RegExp(r'^[0-9a-f]{32}$')));
    expect(find.text('Feito: anota pagar o boleto'), findsOneWidget);
    expect(find.text('enviando…'), findsNothing);
    expect(t.widget<TextField>(find.byKey(const ValueKey('campo-mensagem'))).controller!.text, '');
  });

  testWidgets('enquanto a resposta não chega, fica "enviando…"', (t) async {
    final f = FonteChat()..responderNaHora = false;
    await abrir(t, f);
    await t.enterText(find.byKey(const ValueKey('campo-mensagem')), 'oi');
    await t.tap(find.byKey(const ValueKey('enviar-mensagem')));
    await t.pumpAndSettle();
    expect(find.text('enviando…'), findsOneWidget);
  });

  testWidgets('erro ao mandar: avisa e o texto volta para o campo', (t) async {
    final f = FonteChat()..erro = const PortaErro('desligada', 'Sem internet agora.');
    await abrir(t, f);
    await t.enterText(find.byKey(const ValueKey('campo-mensagem')), 'meu texto');
    await t.tap(find.byKey(const ValueKey('enviar-mensagem')));
    await t.pumpAndSettle();
    expect(find.text('Sem internet agora.'), findsOneWidget);
    expect(t.widget<TextField>(find.byKey(const ValueKey('campo-mensagem'))).controller!.text, 'meu texto');
  });

  testWidgets('botão ✅ numa mensagem do Secretário manda o comando escondido e mostra o rótulo', (t) async {
    final f = FonteChat()
      ..responderNaHora = false
      ..conversa = const Conversa(mensagens: [
        MensagemChat(de: 'maestro', texto: '🔐 Este pedido precisa do seu OK.', opcoes: [
          OpcaoChat(rotulo: '✅ Aprovar', texto: '/decidir a:REQ-20261203-0001:1:abcd1234'),
          OpcaoChat(rotulo: '❌ Negar', texto: '/decidir n:REQ-20261203-0001:1:abcd1234'),
        ]),
      ]);
    await abrir(t, f);
    await t.tap(find.byKey(const ValueKey('opcao-✅ Aprovar')));
    await t.pumpAndSettle();
    expect(f.mandadas.single.$1, '/decidir a:REQ-20261203-0001:1:abcd1234');
    expect(find.text('✅ Aprovar'), findsNWidgets(2)); // o botão e a sua mensagem "enviando…"
  });

  testWidgets('tela de celular: mensagens compridas e botões não estouram', (t) async {
    final longa = 'palavra ' * 200;
    final f = FonteChat()
      ..conversa = Conversa(pensando: true, mensagens: [
        MensagemChat(de: 'voce', texto: longa, quando: '2026-12-03T08:00:00-03:00'),
        const MensagemChat(de: 'voce', texto: 'oi', via: 'telegram', quando: '2026-12-03T09:00:00-03:00'),
        MensagemChat(de: 'maestro', texto: 'palavra ' * 30, opcoes: const [
          OpcaoChat(rotulo: '✅ Aprovar', texto: '/decidir a'),
          OpcaoChat(rotulo: '❌ Negar', texto: '/decidir n'),
          OpcaoChat(rotulo: '🧑‍💼 Secretário', texto: '/rumo abcdef12 s'),
        ]),
      ]);
    await abrir(t, f, tamanho: const Size(360, 780));
    expect(t.takeException(), isNull);
    expect(find.text('O Secretário está pensando…'), findsOneWidget);
    expect(find.textContaining('pelo Telegram'), findsOneWidget);
  });

  group('fontes', () {
    test('porta: lê /conversa e manda POST /conversa com a chave', () async {
      final pasta = Directory.systemTemp.createTempSync('conversa_porta');
      addTearDown(() => pasta.deleteSync(recursive: true));
      final senha = File('${pasta.path}${Platform.pathSeparator}senha')..writeAsStringSync('senha-certa');
      final pedidos = <http.Request>[];
      final porta = PortaDoMotor(
        cliente: MockClient((r) async {
          pedidos.add(r);
          if (r.method == 'GET') {
            return http.Response.bytes(utf8.encode(jsonEncode({
              'mensagens': [
                {'de': 'maestro', 'texto': 'Olá', 'quando': '2026-12-03T10:00:00-03:00'}
              ],
              'pensando': false
            })), 200);
          }
          return http.Response('{"ok": true}', 200);
        }),
        arquivoSenha: senha.path,
      );
      expect((await porta.buscarConversa()).mensagens.single.texto, 'Olá');
      expect(pedidos.single.url.path, '/conversa');
      expect(pedidos.single.headers['Authorization'], 'Bearer senha-certa');
      expect(await porta.mandarMensagem('oi', 'a1b2c3d4e5f6'), 'a1b2c3d4e5f6');
      expect(jsonDecode(pedidos.last.body), {'texto': 'oi', 'chave': 'a1b2c3d4e5f6'});
    });

    test('nuvem: só baixa a conversa quando mudou e manda a mensagem para a caixa', () async {
      final pedidos = <http.Request>[];
      var atualizado = '2026-12-03T13:00:00+00:00';
      final cliente = MockClient((r) async {
        pedidos.add(r);
        if (r.url.path == '/rest/v1/painel') {
          final desde = r.url.queryParameters['atualizado_em'];
          if (desde != null && desde == 'gt.$atualizado') return http.Response('[]', 200);
          return http.Response.bytes(utf8.encode(jsonEncode([
            {'dados': {'mensagens': [{'de': 'maestro', 'texto': 'Oi'}], 'pensando': false}, 'atualizado_em': atualizado}
          ])), 200);
        }
        return http.Response('', 201);
      });
      final guarda = GuardaSessaoNaMemoria()
        ..s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: 'd');
      final c = ClienteNuvem(const ConfigNuvem(url: url, chavePublica: 'sb_publishable_x'), guarda, cliente: cliente);
      await c.carregar();
      final f = FonteNuvem(c);
      expect((await f.buscarConversa()).mensagens.single.texto, 'Oi');
      expect((await f.buscarConversa()).mensagens.single.texto, 'Oi'); // nada mudou: a nuvem mandou []
      expect(pedidos[1].url.queryParameters['atualizado_em'], 'gt.$atualizado');

      expect(await f.mandarMensagem('oi', 'a1b2c3d4'), 'nuvem-a1b2c3d4');
      final envio = pedidos.last;
      expect(envio.url.path, '/rest/v1/caixa_entrada');
      expect(jsonDecode(envio.body), {'tipo': 'mensagem', 'dados': {'id': 'a1b2c3d4', 'texto': 'oi'}});
    });
  });
}
