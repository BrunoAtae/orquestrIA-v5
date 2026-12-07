// Fundo com imagem (04/12/2026): a imagem vira o fundo, o tema sai dela e tudo fica só neste aparelho.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/fundo.dart';
import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/preferencias.dart';

import 'personalizar_test.dart' show FonteVazia;

const corFalsa = Color(0xFF8E3B9A);

FerramentasFundo ferramentasFalsas({String? escolhida = '/fotos/praia.jpg', bool falhar = false}) => FerramentasFundo(
      escolher: () async => escolhida,
      guardar: (origem) async => '/copia/fundo.jpg',
      corDaImagem: (_) async => falhar ? throw const FormatException('imagem torta') : corFalsa,
    );

Future<GuardaNaMemoria> abrirPersonalizar(WidgetTester tester, FerramentasFundo f,
    [Preferencias inicio = const Preferencias()]) async {
  tester.view.physicalSize = const Size(1280, 1400);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  final guarda = GuardaNaMemoria(inicio);
  await tester.pumpWidget(OrquestriaApp(fonte: FonteVazia(), atualizarACada: null, guarda: guarda, ferramentasFundo: f));
  await tester.pumpAndSettle();
  await tester.tap(find.descendant(of: find.byType(NavigationRail), matching: find.text('Personalizar')));
  await tester.pumpAndSettle();
  return guarda;
}

void main() {
  group('preferências do fundo', () {
    test('ida e volta pelo JSON', () {
      const p = Preferencias(cor: corDaImagem, fundo: '/x/fundo_1.png', corImagem: 0xFF112233, veu: 0.3);
      expect(Preferencias.deJson(p.paraJson()), p);
      expect(p.corBase, const Color(0xFF112233));
    });

    test('cor "Imagem" sem a cor guardada volta ao padrão; véu fora da faixa é cortado', () {
      final p = Preferencias.deJson({'cor': corDaImagem, 'veu': 5});
      expect(p.cor, const Preferencias().cor);
      expect(p.veu, veuMaximo);
      expect(Preferencias.deJson({'veu': 'muito'}).veu, const Preferencias().veu);
    });

    test('arquivo antigo (versão 2) abre sem fundo', () {
      final p = Preferencias.deJson({'versao': 2, 'cor': 'Verde', 'abas': ['quadro']});
      expect(p.temFundo, isFalse);
      expect(p.cor, 'Verde');
    });

    test('tirar a imagem devolve a cor padrão só se a cor vinha dela', () {
      const daImagem = Preferencias(cor: corDaImagem, fundo: '/f.png', corImagem: 1, veu: 0.2, tema: 'escuro');
      expect(daImagem.semFundo().temFundo, isFalse);
      expect(daImagem.semFundo().cor, const Preferencias().cor);
      expect(daImagem.semFundo().tema, 'escuro');
      expect(daImagem.semFundo().corImagem, isNull);
      expect(const Preferencias(cor: 'Vinho', fundo: '/f.png').semFundo().cor, 'Vinho');
    });
  });

  test('guarda no arquivo: copia a imagem ao lado das preferências e apaga a cópia antiga', () async {
    final pasta = Directory.systemTemp.createTempSync('fundo_');
    addTearDown(() => pasta.deleteSync(recursive: true));
    final s = Platform.pathSeparator;
    final g = GuardaNoArquivo('${pasta.path}${s}app${s}preferencias.json');
    final original = File('${pasta.path}${s}Foto.JPG')..writeAsBytesSync([1, 2, 3]);

    final primeira = await g.guardarFundo(original.path);
    expect(primeira.endsWith('.jpg'), isTrue);
    expect(File(primeira).readAsBytesSync(), [1, 2, 3]);

    await Future<void>.delayed(const Duration(milliseconds: 5)); // nome novo a cada troca
    final segunda = await g.guardarFundo(original.path);
    expect(segunda, isNot(primeira));
    expect(File(primeira).existsSync(), isFalse);
    expect(File(segunda).existsSync(), isTrue);
    expect(original.existsSync(), isTrue); // o original nunca é mexido
  });

  testWidgets('escolher imagem: vira o fundo, o tema usa a cor dela e dá para tirar', (tester) async {
    final guarda = await abrirPersonalizar(tester, ferramentasFalsas());
    expect(find.byKey(const ValueKey('imagem-fundo')), findsNothing);

    await tester.tap(find.byKey(const ValueKey('escolher-fundo')));
    await tester.pumpAndSettle();

    expect(guarda.atual.fundo, '/copia/fundo.jpg');
    expect(guarda.atual.cor, corDaImagem);
    expect(guarda.atual.corBase, corFalsa);
    expect(find.byKey(const ValueKey('imagem-fundo')), findsOneWidget);
    expect(tester.widget<ChoiceChip>(find.byKey(const ValueKey('cor-$corDaImagem'))).selected, isTrue);
    expect(find.text('Trocar imagem'), findsOneWidget);

    // trocar para uma cor fixa mantém a imagem
    await tester.tap(find.byKey(const ValueKey('cor-Verde')));
    await tester.pumpAndSettle();
    expect(guarda.atual.cor, 'Verde');
    expect(guarda.atual.temFundo, isTrue);

    await tester.tap(find.byKey(const ValueKey('tirar-fundo')));
    await tester.pumpAndSettle();
    expect(guarda.atual.temFundo, isFalse);
    expect(find.byKey(const ValueKey('imagem-fundo')), findsNothing);
  });

  testWidgets('desistir na janela de escolher não muda nada', (tester) async {
    final guarda = await abrirPersonalizar(tester, ferramentasFalsas(escolhida: null));
    await tester.tap(find.byKey(const ValueKey('escolher-fundo')));
    await tester.pumpAndSettle();
    expect(guarda.gravacoes, 0);
    expect(guarda.atual, const Preferencias());
  });

  testWidgets('imagem que não abre: aviso em português e nada muda', (tester) async {
    final guarda = await abrirPersonalizar(tester, ferramentasFalsas(falhar: true));
    await tester.tap(find.byKey(const ValueKey('escolher-fundo')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('erro-fundo')), findsOneWidget);
    expect(guarda.atual.temFundo, isFalse);
  });

  testWidgets('com imagem, o fundo das telas fica transparente e o véu segue o ajuste', (tester) async {
    const inicio = Preferencias(fundo: '/nao/existe.png', corImagem: 0xFF336699, cor: corDaImagem, veu: 0.4);
    final guarda = await abrirPersonalizar(tester, ferramentasFalsas(), inicio);
    // imagem que sumiu do disco não quebra a tela
    expect(tester.takeException(), isNull);
    final veu = tester.widget<ColoredBox>(find.byKey(const ValueKey('veu-fundo')));
    expect(veu.color.a, closeTo(0.4, 0.01));
    expect(temaDoApp(inicio, Brightness.light).scaffoldBackgroundColor, Colors.transparent);
    expect(temaDoApp(const Preferencias(), Brightness.light).scaffoldBackgroundColor, isNot(Colors.transparent));

    final slider = tester.widget<Slider>(find.byKey(const ValueKey('ajuste-veu')));
    slider.onChanged!(0.8);
    await tester.pumpAndSettle();
    expect(guarda.atual.veu, 0.8);
  });
}
