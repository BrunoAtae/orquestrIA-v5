// Aprendizado da noite (05/12/2026): a tela "O que aprendi" contra a API simulada.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/v1/aprendizado_v1.dart';
import 'package:orquestria_app/v1/cliente_v1.dart';
import 'package:orquestria_app/v1/simulada.dart';
import 'package:orquestria_app/v1/telas_v1.dart';

ClienteApiV1 _api(ApiSimulada sim) => ClienteApiV1(
    base: Uri.parse('https://simulada.local'),
    transporte: sim.cliente(),
    passe: () async => 'simulado',
    renovarPasse: () async => 'simulado');

ApiSimulada _comSugestoes({bool admin = false}) => ApiSimulada(admin: admin)
  ..propostas.addAll([
    {'id': 1, 'tipo': 'preset', 'resumo': 'Quando você disser "bora mercado", eu já mostro o que você tem, sem pensar.',
      'situacao': 'pendente', 'frase': 'bora mercado'},
    {'id': 2, 'tipo': 'iniciativa', 'resumo': 'Mostrar a lista de compras (seg, 08:00)', 'situacao': 'pendente'},
    {'id': 3, 'tipo': 'iniciativa', 'resumo': 'Lembrar de beber água (todo dia, 10:00)', 'situacao': 'aprovada'},
  ])
  ..perfil = 'Fala curto e informal.';

Future<void> _abrir(WidgetTester tester, ApiSimulada sim) async {
  tester.view.physicalSize = const Size(900, 2400); // a tela inteira cabe (a lista só desenha o que aparece)
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: CascoNuvem(api: _api(sim))));
  await tester.tap(find.byKey(const ValueKey('v1-aprendi')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a lâmpada abre a tela com sugestões, o que faço sozinho, atalhos e o perfil', (tester) async {
    await _abrir(tester, _comSugestoes());
    expect(find.text('O que aprendi'), findsOneWidget);
    expect(find.text('Mostrar a lista de compras (seg, 08:00)'), findsOneWidget);
    expect(find.text('Posso fazer sozinho'), findsOneWidget);
    expect(find.text('Lembrar de beber água (todo dia, 10:00)'), findsOneWidget);
    expect(find.text('Nenhum atalho ainda.'), findsOneWidget);
    expect(find.text('Fala curto e informal.'), findsOneWidget);
    expect(find.textContaining('Lições do Maestro'), findsNothing); // não é admin
  });

  testWidgets('aprovar o atalho: some das sugestões e aparece nos atalhos', (tester) async {
    final sim = _comSugestoes();
    await _abrir(tester, sim);
    await tester.tap(find.byKey(const ValueKey('v1-sugestao-aprovar-1')));
    await tester.pumpAndSettle();
    expect(find.text('Pronto. Esse atalho já vale.'), findsOneWidget);
    expect(find.byKey(const ValueKey('v1-sugestao-1')), findsNothing);
    expect(find.text('"bora mercado"'), findsOneWidget);
    expect(sim.recebidos.any((r) => r['caminho'] == '/v1/aprendizado/1' && (r['corpo'] as Map)['aprovar'] == true),
        isTrue);
  });

  testWidgets('aprovar a iniciativa a liga; Parar desliga', (tester) async {
    final sim = _comSugestoes();
    await _abrir(tester, sim);
    await tester.tap(find.byKey(const ValueKey('v1-sugestao-aprovar-2')));
    await tester.pumpAndSettle();
    expect(find.text('Combinado. Vou fazer isso.'), findsOneWidget);
    expect(find.byKey(const ValueKey('v1-ligada-2')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('v1-ligada-parar-3')));
    await tester.pumpAndSettle();
    expect(find.text('Parei. Não faço mais isso.'), findsOneWidget);
    expect(find.byKey(const ValueKey('v1-ligada-3')), findsNothing);
  });

  testWidgets('Agora não e Esquecer', (tester) async {
    final sim = _comSugestoes();
    await _abrir(tester, sim);
    await tester.tap(find.byKey(const ValueKey('v1-sugestao-recusar-2')));
    await tester.pumpAndSettle();
    expect(find.text('Tudo bem. Não sugiro de novo.'), findsOneWidget);
    expect(sim.propostas[1]['situacao'], 'recusada');
    await tester.tap(find.byKey(const ValueKey('v1-perfil-esquecer')));
    await tester.pumpAndSettle();
    expect(find.text('Ainda não aprendi nada sobre o seu jeito.'), findsOneWidget);
    expect(sim.perfil, isNull);
  });

  testWidgets('servidor sem o aprendizado: frase simples, sem termo técnico', (tester) async {
    await _abrir(tester, ApiSimulada()..aprendizadoDesligado = true);
    expect(find.text(fraseDesligado), findsOneWidget);
    expect(find.textContaining('018'), findsNothing);
  });

  testWidgets('admin vê e aprova as lições do Maestro', (tester) async {
    final sim = _comSugestoes(admin: true)
      ..licoes.add({'id': 5, 'titulo': 'Planilha grande', 'texto': 'Dividir por mês antes de somar evita erro.',
        'situacao': 'pendente'});
    await _abrir(tester, sim);
    expect(find.text('Planilha grande'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('v1-licao-aprovar-5')));
    await tester.pumpAndSettle();
    expect(sim.licoes.single['situacao'], 'aprovada');
    expect(find.text('Nenhuma lição esperando.'), findsOneWidget);
  });
}
