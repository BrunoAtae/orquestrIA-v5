// Visual novo (04/12/2026): com a janela bem larga, o app abre a área de trabalho da imagem aprovada
// (painel do Maestro, faixa do topo e coluna da direita) com os dados da porta; abaixo disso, o layout de sempre.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/preferencias.dart';

import 'widget_test.dart' show FonteFalsa, quadro;

Future<FonteFalsa> abrirLargo(WidgetTester tester, {double largura = 1600, bool area = true}) async {
  tester.view.physicalSize = Size(largura, 1000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  final fonte = FonteFalsa([quadro]);
  await tester.pumpWidget(OrquestriaApp(
      fonte: fonte,
      atualizarACada: null,
      guarda: GuardaNaMemoria(const Preferencias(carrossel: false)),
      areaDeTrabalho: area));
  await tester.pumpAndSettle();
  return fonte;
}

void main() {
  testWidgets('janela larga abre o painel do Maestro com os números da porta', (tester) async {
    await abrirLargo(tester);
    expect(find.byKey(const ValueKey('painel-maestro')), findsOneWidget);
    expect(find.byType(NavigationRail), findsNothing);
    expect(find.text('Minhas Tarefas'), findsOneWidget);
    expect(find.text('pagar boleto'), findsOneWidget); // a atrasada vem primeiro
    expect(find.text('Atrasada'), findsOneWidget);
    expect(find.text('3 pendentes'), findsOneWidget); // 2 a fazer + 1 em espera
    expect(find.text('1 compromisso'), findsOneWidget); // a de hoje com hora
    expect(find.text('Online'), findsWidgets);
  });

  testWidgets('tocar no círculo pede ao motor para concluir a tarefa', (tester) async {
    final fonte = await abrirLargo(tester);
    await tester.tap(find.byKey(const ValueKey('concluir-1')));
    await tester.pumpAndSettle();
    expect(fonte.movidos, contains((1, 'feito', '')));
    expect(find.text('Feito: x'), findsOneWidget); // a frase do motor
  });

  testWidgets('a caixa do Maestro abre a Conversa e manda a mensagem por lá', (tester) async {
    final fonte = await abrirLargo(tester);
    await tester.enterText(find.byKey(const ValueKey('maestro-campo')), 'planeje meu dia');
    await tester.tap(find.byKey(const ValueKey('maestro-enviar')));
    await tester.pumpAndSettle();
    expect(fonte.mandadas.map((m) => m.$1), ['planeje meu dia']);
    expect(find.byKey(const ValueKey('painel-maestro')), findsNothing);
  });

  testWidgets('a barra da esquerda troca de tela e volta ao início', (tester) async {
    await abrirLargo(tester);
    await tester.tap(find.byKey(const ValueKey('aba-meudia')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('painel-maestro')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('aba-inicio')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('painel-maestro')), findsOneWidget);
  });

  testWidgets('janela mais estreita do PC (1100) também abre a área de trabalho, apertada', (tester) async {
    await abrirLargo(tester, largura: 1100);
    expect(find.byKey(const ValueKey('painel-maestro')), findsOneWidget);
    expect(find.text('Minhas Tarefas'), findsOneWidget);
    expect(find.text('Seu Assistente Pessoal Inteligente'), findsNothing); // sem o subtítulo
  });

  testWidgets('janela abaixo de 1000 continua com o layout de sempre', (tester) async {
    await abrirLargo(tester, largura: 900);
    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byKey(const ValueKey('painel-maestro')), findsNothing);
  });

  testWidgets('sem a área de trabalho ligada (celular), nem a janela larga muda o layout', (tester) async {
    await abrirLargo(tester, area: false);
    expect(find.byType(NavigationRail), findsOneWidget);
    expect(find.byKey(const ValueKey('painel-maestro')), findsNothing);
  });

  testWidgets('Meu dia: Humor e Metas viram uma aba só na área de trabalho, lado a lado', (tester) async {
    await abrirLargo(tester);
    expect(find.byKey(const ValueKey('aba-humor')), findsNothing);
    expect(find.byKey(const ValueKey('aba-metas')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('aba-meudia')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('tela-meudia')), findsOneWidget);
    expect(find.text('Como você está agora?'), findsOneWidget);
    expect(find.byKey(const ValueKey('nova-meta')), findsOneWidget);
  });

  testWidgets('a foto de perfil e o fundo pronto ficam nas preferências', (tester) async {
    const p = Preferencias(fundoPronto: 'aurora', foto: 'C:/x/foto_1.png');
    expect(Preferencias.deJson(p.paraJson()), p);
    expect(Preferencias.deJson({'fundo_pronto': 'neon'}).fundoPronto, 'noite'); // desconhecido = padrão
    expect(p.semFundo().foto, 'C:/x/foto_1.png'); // tirar a imagem de fundo não tira a foto
  });
}
