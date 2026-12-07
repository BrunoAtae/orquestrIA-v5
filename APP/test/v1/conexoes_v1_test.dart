// F7 no app: a aba Conexões contra a API simulada (conectar abre o link; desconectar pede confirmação).
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/v1/cliente_v1.dart';
import 'package:orquestria_app/v1/simulada.dart';
import 'package:orquestria_app/v1/telas_v1.dart';

ClienteApiV1 _api(ApiSimulada sim) => ClienteApiV1(
    base: Uri.parse('https://simulada.local'),
    transporte: sim.cliente(),
    passe: () async => 'simulado',
    renovarPasse: () async => 'simulado');

Future<void> _tocar(WidgetTester tester, String chave) async {
  final alvo = find.byKey(ValueKey(chave));
  if (alvo.evaluate().isEmpty) {
    // a lista só monta o que está perto da tela: rola até aparecer
    await tester.scrollUntilVisible(alvo, 120,
        scrollable: find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)).first);
  }
  await tester.ensureVisible(alvo);
  await tester.pumpAndSettle();
  await tester.tap(alvo);
  await tester.pumpAndSettle();
}

Future<void> _abrirAba(WidgetTester tester, ApiSimulada sim, List<Uri> abertos, {bool abre = true}) async {
  await tester.pumpWidget(MaterialApp(
      home: CascoNuvem(
          api: _api(sim),
          abrirLink: (u) async {
            abertos.add(u);
            return abre;
          })));
  await tester.tap(find.text('Conexões'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('sem nada ligado: os dois aparecem como não conectados', (tester) async {
    await _abrirAba(tester, ApiSimulada(), []);
    expect(find.text('Não conectado'), findsNWidgets(2));
    expect(find.byKey(const ValueKey('v1-conectar-spotify')), findsOneWidget);
    expect(find.byKey(const ValueKey('v1-conectar-google')), findsOneWidget);
  });

  testWidgets('conectar Spotify abre a página no navegador e, ao voltar, mostra a conta', (tester) async {
    final sim = ApiSimulada();
    final abertos = <Uri>[];
    await _abrirAba(tester, sim, abertos);
    await _tocar(tester, 'v1-conectar-spotify');
    expect(abertos.single.host, 'contas.spotify.simulada');
    expect(find.byKey(const ValueKey('v1-conexoes-aviso')), findsOneWidget);
    expect(sim.recebidos.any((r) => r['metodo'] == 'POST' && r['caminho'] == '/v1/integracoes/spotify/conectar'),
        isTrue);

    // a pessoa autorizou no navegador; o servidor já tem a conta
    sim.conexoes['spotify'] = {'provedor': 'spotify', 'conta_exibicao': 'Alex', 'situacao': 'ok',
      'escopos': <String>[], 'conectado_em': '2026-12-04T15:10:00-03:00'};
    await _tocar(tester, 'v1-conexoes-atualizar');
    expect(find.text('Conectado: Alex'), findsOneWidget);
    expect(find.byKey(const ValueKey('v1-desconectar-spotify')), findsOneWidget);
    expect(find.byKey(const ValueKey('v1-conectar-spotify')), findsNothing);
  });

  testWidgets('navegador não abriu: mostra o link para copiar', (tester) async {
    await _abrirAba(tester, ApiSimulada(), [], abre: false);
    await _tocar(tester, 'v1-conectar-google');
    expect(find.textContaining('contas.google.simulada'), findsOneWidget);
  });

  testWidgets('servidor sem as variáveis: a frase do servidor aparece', (tester) async {
    final sim = ApiSimulada()..integracoesDesligadas.add('google');
    await _abrirAba(tester, sim, []);
    await _tocar(tester, 'v1-conectar-google');
    expect(find.text('Ainda não foi configurado no servidor.'), findsOneWidget);
  });

  testWidgets('conexão vencida pede para conectar de novo; desconectar pede confirmação', (tester) async {
    final sim = ApiSimulada();
    sim.conexoes['google'] = {'provedor': 'google', 'conta_exibicao': 'b@x.com', 'situacao': 'reconectar'};
    await _abrirAba(tester, sim, []);
    expect(find.text('A conexão venceu. Conecte de novo.'), findsOneWidget);
    expect(find.text('Conectar de novo'), findsOneWidget);
    await _tocar(tester, 'v1-desconectar-google');
    await _tocar(tester, 'v1-conexao-confirmar-google');
    expect(sim.conexoes, isEmpty);
    expect(find.text('Não conectado'), findsNWidgets(2));
  });
}
