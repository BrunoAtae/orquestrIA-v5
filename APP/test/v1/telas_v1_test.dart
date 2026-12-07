// F4: as telas do modo nuvem contra a API simulada (prova da Tarefa 10, sem servidor de verdade).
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

Widget _casco(ApiSimulada sim, {bool windows = false}) =>
    MaterialApp(home: CascoNuvem(api: _api(sim), ehWindows: windows));

void main() {
  testWidgets('conversa: a mensagem vira bolha e a resposta aparece', (tester) async {
    final sim = ApiSimulada();
    await tester.pumpWidget(_casco(sim));
    await tester.enterText(find.byKey(const ValueKey('v1-conversa-texto')), 'comprar pão');
    await tester.tap(find.byKey(const ValueKey('v1-conversa-mandar')));
    await tester.pumpAndSettle();
    expect(find.text('comprar pão'), findsOneWidget);
    expect(find.textContaining('Anotei: comprar pão'), findsOneWidget);
  });

  testWidgets('aprovações: plano com a % da cota; aprovar some da lista', (tester) async {
    final sim = ApiSimulada()..criarPlanoMaestro(custoPct: 15);
    await tester.pumpWidget(_casco(sim));
    await tester.tap(find.text('Aprovações'));
    await tester.pumpAndSettle();
    expect(find.text('Deve usar ~15% da sua cota do mês.'), findsOneWidget);
    await tester.tap(find.text('Aprovar'));
    await tester.pumpAndSettle();
    expect(find.text('Aprovado. O trabalho começou.'), findsOneWidget);
    expect(find.text('Nenhum pedido esperando o seu OK.'), findsOneWidget);
  });

  testWidgets('cota que não cabe: sem botão de aprovar, com as opções', (tester) async {
    final sim = ApiSimulada()..criarPlanoMaestro(custoPct: 80, cabe: false);
    await tester.pumpWidget(_casco(sim));
    await tester.tap(find.text('Aprovações'));
    await tester.pumpAndSettle();
    expect(find.text('Aprovar'), findsNothing);
    expect(find.text('• Esperar o próximo mês.'), findsOneWidget);
  });

  testWidgets('lista: rota da F5 ainda não pronta mostra Em breve', (tester) async {
    await tester.pumpWidget(_casco(ApiSimulada()));
    await tester.tap(find.text('Lista'));
    await tester.pumpAndSettle();
    expect(find.text('Em breve.'), findsOneWidget);
  });

  testWidgets('aba Este PC só no Windows; cadastrar e permitir', (tester) async {
    await tester.pumpWidget(_casco(ApiSimulada()));
    expect(find.text('Este PC'), findsNothing);
    final sim = ApiSimulada();
    await tester.pumpWidget(_casco(sim, windows: true));
    await tester.tap(find.text('Este PC'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('v1-pc-cadastrar')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('v1-pc-permitir')));
    await tester.pumpAndSettle();
    expect(sim.pcs.values.single, isTrue);
  });
}
