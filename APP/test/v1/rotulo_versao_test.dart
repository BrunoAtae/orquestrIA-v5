// Versão na tela: o rótulo diz qual montagem do app está aberta (scripts/gerar_app_windows.ps1).
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/v1/cliente_v1.dart';
import 'package:orquestria_app/v1/rotulo_versao.dart';
import 'package:orquestria_app/v1/simulada.dart';
import 'package:orquestria_app/v1/telas_v1.dart';

ClienteApiV1 _api(ApiSimulada sim) => ClienteApiV1(
    base: Uri.parse('https://simulada.local'),
    transporte: sim.cliente(),
    passe: () async => 'simulado',
    renovarPasse: () async => 'simulado');

void main() {
  test('com o commit e a hora da montagem', () {
    expect(rotuloVersao('1.0.0', commit: 'a1b2c3d', data: '05/12 14:32'), 'v1.0.0 · a1b2c3d · 05/12 14:32');
  });

  test('só com o commit', () {
    expect(rotuloVersao('1.0.0', commit: 'a1b2c3d', data: ''), 'v1.0.0 · a1b2c3d');
  });

  test('montado sem o script vira "teste"', () {
    expect(rotuloVersao('1.2.3', commit: '  ', data: '05/12 14:32'), 'v1.2.3 · teste');
  });

  testWidgets('o rótulo aparece no topo do app', (tester) async {
    await tester.pumpWidget(MaterialApp(
        home: CascoNuvem(api: _api(ApiSimulada()), rotuloVersao: 'v1.0.0 · a1b2c3d · 05/12 14:32')));
    await tester.pump();
    expect(find.byKey(const ValueKey('v1-rotulo-versao')), findsOneWidget);
    expect(find.text('v1.0.0 · a1b2c3d · 05/12 14:32'), findsOneWidget);
  });

  testWidgets('cabe no celular estreito (360 px), na aba de título mais comprido', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(
        home: CascoNuvem(
            api: _api(ApiSimulada()), rotuloVersao: 'v1.0.0 · a1b2c3d+local · 05/12 14:32', aoSair: () {})));
    await tester.tap(find.text('Aprovações').last);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('v1-rotulo-versao')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('sem rótulo, nada aparece', (tester) async {
    await tester.pumpWidget(MaterialApp(home: CascoNuvem(api: _api(ApiSimulada()))));
    await tester.pump();
    expect(find.byKey(const ValueKey('v1-rotulo-versao')), findsNothing);
  });

  testWidgets('visual do PC: o rótulo fica num canto, por cima da tela', (tester) async {
    await tester.pumpWidget(MaterialApp(
        builder: (context, tela) => ComRotuloVersao(rotulo: 'v1.0.0 · a1b2c3d · 05/12 14:32', child: tela!),
        home: const Scaffold(body: Text('tela do PC'))));
    expect(find.text('tela do PC'), findsOneWidget);
    expect(find.byKey(const ValueKey('pc-rotulo-versao')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('visual do PC sem rótulo: só a tela', (tester) async {
    await tester.pumpWidget(MaterialApp(
        builder: (context, tela) => ComRotuloVersao(rotulo: '', child: tela!), home: const Scaffold()));
    expect(find.byKey(const ValueKey('pc-rotulo-versao')), findsNothing);
  });
}
