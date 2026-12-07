// Tela de personalizar (P-56, Fase 2): cor, tema e blocos; guardado só no aparelho, arquivo torto vira o padrão.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';

/// Fonte que nunca responde nada de interessante (aqui só importa a moldura).
class FonteVazia implements FonteTarefas {
  @override
  Future<Quadro> buscar() async => const Quadro(hoje: '2026-12-02', tarefas: []);
  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) async => const ResultadoMover(ok: true, terminado: true, mensagem: '');
  @override
  Future<Humor> buscarHumor() async => const Humor(hoje: '2026-12-02');
  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) async => const ResultadoMover(ok: true, terminado: true, mensagem: '');
  @override
  Future<Metas> buscarMetas() async => const Metas(hoje: '2026-12-02');
  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) async =>
      const ResultadoMover(ok: true, terminado: true, mensagem: '');
  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) async =>
      const ResultadoMover(ok: true, terminado: true, mensagem: '');
  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) async => const ResultadoMover(ok: true, terminado: true, mensagem: '');

  @override
  Future<Conversa> buscarConversa() async => const Conversa();

  @override
  Future<String> mandarMensagem(String texto, String id) async => id;
}

Future<GuardaNaMemoria> abrir(WidgetTester tester, [Preferencias inicio = const Preferencias()]) async {
  tester.view.physicalSize = const Size(1280, 900);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  final guarda = GuardaNaMemoria(inicio);
  await tester.pumpWidget(OrquestriaApp(fonte: FonteVazia(), atualizarACada: null, guarda: guarda));
  await tester.pumpAndSettle();
  return guarda;
}

List<String> rotulosDaBarra(WidgetTester tester) =>
    [for (final d in tester.widget<NavigationRail>(find.byType(NavigationRail)).destinations) (d.label as Text).data!];

Future<void> irPara(WidgetTester tester, String aba) async {
  await tester.tap(find.descendant(of: find.byType(NavigationRail), matching: find.text(aba)));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('padrão: Quadro, Conversa, Humor, Metas e Personalizar no fim', (tester) async {
    await abrir(tester);
    expect(rotulosDaBarra(tester), ['Quadro', 'Conversa', 'Humor', 'Metas', 'Personalizar']);
  });

  testWidgets('trocar a cor e o tema muda o app na hora e fica guardado', (tester) async {
    final guarda = await abrir(tester);
    await irPara(tester, 'Personalizar');
    await tester.tap(find.byKey(const ValueKey('cor-Vinho')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('tema-escuro')));
    await tester.pumpAndSettle();

    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.themeMode, ThemeMode.dark);
    expect(app.darkTheme!.colorScheme, ColorScheme.fromSeed(seedColor: const Color(0xFF7B2D3B), brightness: Brightness.dark));
    expect(guarda.atual.cor, 'Vinho');
    expect(guarda.atual.tema, 'escuro');
  });

  testWidgets('esconder, mostrar e reordenar blocos; o último não some', (tester) async {
    final guarda = await abrir(tester);
    await irPara(tester, 'Personalizar');

    await tester.tap(find.byKey(const ValueKey('ver-humor')));
    await tester.pumpAndSettle();
    expect(rotulosDaBarra(tester), ['Quadro', 'Conversa', 'Metas', 'Personalizar']);
    expect(find.text('Escondido'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('subir-metas')));
    await tester.pumpAndSettle();
    expect(rotulosDaBarra(tester), ['Quadro', 'Metas', 'Conversa', 'Personalizar']);

    await tester.tap(find.byKey(const ValueKey('ver-humor'))); // volta, no fim
    await tester.pumpAndSettle();
    expect(guarda.atual.abas, ['quadro', 'metas', 'conversa', 'humor']);

    await tester.tap(find.byKey(const ValueKey('ver-quadro')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('ver-conversa')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('ver-humor')));
    await tester.pumpAndSettle();
    final ultimo = tester.widget<Checkbox>(find.byKey(const ValueKey('ver-metas')));
    expect(ultimo.onChanged, isNull); // sobrou um: não dá para esconder
    expect(rotulosDaBarra(tester), ['Metas', 'Personalizar']);

    await tester.ensureVisible(find.byKey(const ValueKey('voltar-padrao'))); // o fundo (PR #48) empurrou para baixo
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('voltar-padrao')));
    await tester.pumpAndSettle();
    expect(rotulosDaBarra(tester), ['Quadro', 'Conversa', 'Humor', 'Metas', 'Personalizar']);
    expect(guarda.atual, const Preferencias());
  });

  testWidgets('abre com o que estava guardado', (tester) async {
    await abrir(tester, const Preferencias(cor: 'Verde', tema: 'claro', abas: ['metas', 'quadro']));
    expect(rotulosDaBarra(tester), ['Metas', 'Quadro', 'Personalizar']);
    expect(tester.widget<MaterialApp>(find.byType(MaterialApp)).themeMode, ThemeMode.light);
  });

  testWidgets('tela estreita: barra embaixo, personalizar sem quebrar', (tester) async {
    tester.view.physicalSize = const Size(400, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(OrquestriaApp(fonte: FonteVazia(), atualizarACada: null));
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text('Ajustes')));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.byKey(const ValueKey('cor-Azul')), findsOneWidget);
  });

  test('arquivo: grava, lê e aguenta arquivo torto', () async {
    final pasta = Directory.systemTemp.createTempSync('prefs_test');
    addTearDown(() => pasta.deleteSync(recursive: true));
    final caminho = '${pasta.path}${Platform.pathSeparator}sub${Platform.pathSeparator}preferencias.json';
    final g = GuardaNoArquivo(caminho);
    expect(await g.ler(), const Preferencias()); // sem arquivo: padrão
    const p = Preferencias(cor: 'Roxo', tema: 'escuro', abas: ['humor']);
    await g.gravar(p);
    expect(await g.ler(), p);
    File(caminho).writeAsStringSync('isto não é json');
    expect(await g.ler(), const Preferencias());
    File(caminho).writeAsStringSync('{"cor": "Rosa-choque", "tema": "noite", "abas": ["metas", "metas", "spotify"]}');
    expect(await g.ler(), const Preferencias(abas: ['metas', 'conversa'])); // arquivo antigo: a Conversa aparece
    File(caminho).writeAsStringSync('{"abas": []}');
    expect((await g.ler()).abas, ['quadro', 'conversa', 'humor', 'metas']); // vazio = todas
    File(caminho).writeAsStringSync('{"versao": 1, "abas": ["quadro", "humor", "metas"]}');
    expect((await g.ler()).abas, ['quadro', 'conversa', 'humor', 'metas']); // de antes da Conversa
    File(caminho).writeAsStringSync('{"versao": 2, "abas": ["quadro", "humor"]}');
    expect((await g.ler()).abas, ['quadro', 'humor']); // escondida de propósito: continua escondida
  });
}
