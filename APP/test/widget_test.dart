// Fase 1 (P-56): o quadro mostra as tarefas da porta nas 3 colunas e avisa quando a porta está desligada.
// Mover o cartão (menu ou arrastando) chama a fonte, mostra a frase do motor e atualiza o quadro.
import 'dart:async';

import 'package:flutter/gestures.dart' show PointerDeviceKind;
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';

class FonteFalsa implements FonteTarefas {
  FonteFalsa(this.respostas, {this.aoMover});

  /// Cada busca usa a próxima resposta: um Quadro ou um erro.
  final List<Object> respostas;
  int buscas = 0;

  /// O que o "motor" responde ao mover: um ResultadoMover ou um erro. null = ok e terminado.
  final Object? Function(int id, String coluna, String motivo)? aoMover;
  final movidos = <(int, String, String)>[];

  /// Para segurar o motor no meio do movimento (testar o cartão "movendo").
  Completer<void>? segurar;

  @override
  Future<Quadro> buscar() async {
    final r = respostas[buscas < respostas.length ? buscas : respostas.length - 1];
    buscas++;
    if (r is Quadro) return r;
    throw r;
  }

  /// Humor: cada busca usa o próximo da lista (o último se repete).
  List<Object> humores = [const Humor(hoje: '2026-12-02')];
  int buscasHumor = 0;
  final registrados = <(int, String)>[];
  Object? respostaHumor;

  @override
  Future<Humor> buscarHumor() async {
    final r = humores[buscasHumor < humores.length ? buscasHumor : humores.length - 1];
    buscasHumor++;
    if (r is Humor) return r;
    throw r;
  }

  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) async {
    registrados.add((nota, texto));
    final r = respostaHumor ?? const ResultadoMover(ok: true, terminado: true, mensagem: 'Humor anotado');
    if (r is ResultadoMover) return r;
    throw r;
  }

  /// Metas: cada busca usa a próxima da lista (a última se repete); cada pedido fica anotado.
  List<Object> metas = [const Metas(hoje: '2026-12-02')];
  int buscasMetas = 0;
  final pedidosMeta = <String>[];
  Object? respostaMeta;

  @override
  Future<Metas> buscarMetas() async {
    final r = metas[buscasMetas < metas.length ? buscasMetas : metas.length - 1];
    buscasMetas++;
    if (r is Metas) return r;
    throw r;
  }

  Future<ResultadoMover> _meta(String pedido) async {
    pedidosMeta.add(pedido);
    final r = respostaMeta ?? const ResultadoMover(ok: true, terminado: true, mensagem: 'Meta ok');
    if (r is ResultadoMover) return r;
    throw r;
  }

  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) =>
      _meta('criar $titulo|$alvo|$unidade|$prazo');

  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) => _meta('avancar $id|$valor|$nota');

  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) => _meta('mudar $id|$situacao');

  /// Chat: a conversa que a "nuvem" devolve e o que foi mandado. `responder` monta a resposta do Secretário.
  Conversa conversa = const Conversa();
  final mandadas = <(String, String)>[];
  Object? erroAoMandar;
  Conversa Function(String texto, String id, Conversa antes)? responder;

  @override
  Future<Conversa> buscarConversa() async => conversa;

  @override
  Future<String> mandarMensagem(String texto, String id) async {
    if (erroAoMandar != null) throw erroAoMandar!;
    mandadas.add((texto, id));
    if (responder != null) conversa = responder!(texto, id, conversa);
    return id;
  }

  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) async {
    movidos.add((id, coluna, motivo));
    if (segurar != null) await segurar!.future;
    final r = aoMover?.call(id, coluna, motivo) ?? const ResultadoMover(ok: true, terminado: true, mensagem: 'Feito: x');
    if (r is ResultadoMover) return r;
    throw r;
  }
}

const quadro = Quadro(hoje: '2026-12-02', tarefas: [
  Tarefa(id: 1, texto: 'pagar boleto', dia: '2026-11-30', atrasada: true),
  Tarefa(id: 2, texto: 'ligar para o contador', dia: '2026-12-02', hora: '15:00', prioridade: 'alta',
      etiquetas: ['casa'], projeto: 'Festa'),
  Tarefa(id: 3, texto: 'trocar pneu', dia: '2026-12-02', coluna: 'em_espera', espera: 'esperando a oficina'),
  Tarefa(id: 4, texto: 'comprar pão', dia: '2026-12-02', coluna: 'feito', status: 'feita'),
]);

const desligada = PortaErro('desligada', 'A porta do motor está desligada.');

Future<void> abrir(WidgetTester tester, FonteFalsa fonte) async {
  tester.view.physicalSize = const Size(1280, 800);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  // sem o carrossel: aqui cada tela é testada sozinha (o carrossel tem testes próprios em carrossel_test.dart)
  await tester.pumpWidget(OrquestriaApp(
      fonte: fonte, atualizarACada: null, guarda: GuardaNaMemoria(const Preferencias(carrossel: false))));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('mostra as 3 colunas com as tarefas certas', (tester) async {
    await abrir(tester, FonteFalsa([quadro]));

    expect(find.text('A fazer'), findsOneWidget);
    expect(find.text('Em espera'), findsOneWidget);
    expect(find.text('Feito'), findsOneWidget);
    Finder naColuna(String coluna, String texto) =>
        find.descendant(of: find.byKey(ValueKey('coluna-$coluna')), matching: find.text(texto));
    expect(naColuna('a_fazer', 'pagar boleto'), findsOneWidget);
    expect(naColuna('a_fazer', 'ligar para o contador'), findsOneWidget);
    expect(naColuna('em_espera', 'trocar pneu'), findsOneWidget);
    expect(naColuna('feito', 'comprar pão'), findsOneWidget);
  });

  testWidgets('cartão mostra atrasada, hora, espera, etiqueta e projeto', (tester) async {
    await abrir(tester, FonteFalsa([quadro]));

    expect(find.text('atrasada · 30/11'), findsOneWidget);
    expect(find.text('hoje · 15:00'), findsOneWidget);
    expect(find.text('⏸ esperando a oficina'), findsOneWidget);
    expect(find.text('#casa'), findsOneWidget);
    expect(find.text('📁 Festa'), findsOneWidget);
    expect(find.byTooltip('prioridade alta'), findsOneWidget);
  });

  testWidgets('porta desligada: avisa e o botão tenta de novo', (tester) async {
    final fonte = FonteFalsa([desligada, quadro]);
    await abrir(tester, fonte);

    expect(find.text('A porta do motor está desligada.'), findsOneWidget);
    await tester.tap(find.text('Tentar de novo'));
    await tester.pumpAndSettle();
    expect(fonte.buscas, 2);
    expect(find.text('pagar boleto'), findsOneWidget);
  });

  testWidgets('se a porta cair depois, o quadro fica e aparece um aviso em cima', (tester) async {
    final fonte = FonteFalsa([quadro, desligada]);
    await abrir(tester, fonte);

    await tester.tap(find.byTooltip('Atualizar'));
    await tester.pumpAndSettle();
    expect(find.text('pagar boleto'), findsOneWidget);
    expect(find.text('A porta do motor está desligada.'), findsOneWidget);
  });

  testWidgets('coluna vazia diz "Nada aqui"', (tester) async {
    await abrir(tester, FonteFalsa([const Quadro(hoje: '2026-12-02', tarefas: [])]));
    expect(find.text('Nada aqui'), findsNWidgets(3));
  });

  testWidgets('tema segue o claro ou escuro do Windows', (tester) async {
    await abrir(tester, FonteFalsa([quadro]));
    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.themeMode, ThemeMode.system);
    expect(app.darkTheme?.brightness, Brightness.dark);
    expect(app.debugShowCheckedModeBanner, isFalse);
  });

  Finder naColuna(String coluna, String texto) =>
      find.descendant(of: find.byKey(ValueKey('coluna-$coluna')), matching: find.text(texto));

  // o quadro depois que o motor concluiu "pagar boleto" (id 1)
  final depois = Quadro(hoje: quadro.hoje, tarefas: [
    for (final t in quadro.tarefas) t.id == 1 ? t.naColuna('feito') : t,
  ]);

  testWidgets('menu ⋮: mover para "Feito" pede ao motor, mostra a frase e atualiza', (tester) async {
    final fonte = FonteFalsa([quadro, depois],
        aoMover: (id, c, m) => const ResultadoMover(ok: true, terminado: true, mensagem: 'Feito: pagar boleto. Faltam 1'));
    await abrir(tester, fonte);

    await tester.tap(find.byKey(const ValueKey('menu-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mover para "Feito"'));
    await tester.pumpAndSettle();

    expect(fonte.movidos, [(1, 'feito', '')]);
    expect(find.text('Feito: pagar boleto. Faltam 1'), findsOneWidget);
    expect(fonte.buscas, 2);
    expect(naColuna('feito', 'pagar boleto'), findsOneWidget);
  });

  testWidgets('menu do cartão feito não oferece "Em espera" (seriam dois pedidos)', (tester) async {
    await abrir(tester, FonteFalsa([quadro]));
    await tester.tap(find.byKey(const ValueKey('menu-4')));
    await tester.pumpAndSettle();
    expect(find.text('Mover para "A fazer"'), findsOneWidget);
    expect(find.text('Mover para "Em espera"'), findsNothing);
    expect(find.text('Mover para "Feito"'), findsNothing);
  });

  testWidgets('arrastar o cartão para outra coluna move de verdade', (tester) async {
    final fonte = FonteFalsa([quadro, depois]);
    await abrir(tester, fonte);

    final origem = tester.getCenter(find.text('pagar boleto'));
    final destino = tester.getCenter(find.byKey(const ValueKey('coluna-feito')));
    final gesto = await tester.startGesture(origem, kind: PointerDeviceKind.mouse);
    await tester.pump(const Duration(milliseconds: 50));
    for (var i = 1; i <= 10; i++) {
      await gesto.moveTo(Offset.lerp(origem, destino, i / 10)!);
      await tester.pump(const Duration(milliseconds: 16));
    }
    await gesto.up();
    await tester.pumpAndSettle();

    expect(fonte.movidos, [(1, 'feito', '')]);
    expect(naColuna('feito', 'pagar boleto'), findsOneWidget);
  });

  testWidgets('soltar na mesma coluna não faz nada', (tester) async {
    final fonte = FonteFalsa([quadro]);
    await abrir(tester, fonte);
    final origem = tester.getCenter(find.text('pagar boleto'));
    await tester.dragFrom(origem, const Offset(0, 120), kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle();
    expect(fonte.movidos, isEmpty);
  });

  testWidgets('pôr em espera pergunta o motivo e manda junto', (tester) async {
    final fonte = FonteFalsa([quadro]);
    await abrir(tester, fonte);

    await tester.tap(find.byKey(const ValueKey('menu-2')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mover para "Em espera"'));
    await tester.pumpAndSettle();
    expect(find.text('Esperando o quê? (opcional)'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('motivo-espera')), 'resposta do contador');
    await tester.tap(find.widgetWithText(FilledButton, 'Pôr em espera'));
    await tester.pumpAndSettle();

    expect(fonte.movidos, [(2, 'em_espera', 'resposta do contador')]);
  });

  testWidgets('cancelar o motivo não move nada', (tester) async {
    final fonte = FonteFalsa([quadro]);
    await abrir(tester, fonte);
    await tester.tap(find.byKey(const ValueKey('menu-2')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mover para "Em espera"'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancelar'));
    await tester.pumpAndSettle();
    expect(fonte.movidos, isEmpty);
    expect(naColuna('a_fazer', 'ligar para o contador'), findsOneWidget);
  });

  testWidgets('enquanto o motor trabalha, o cartão já aparece no destino, girando; atualizar não desfaz',
      (tester) async {
    final fonte = FonteFalsa([quadro, quadro, depois])..segurar = Completer<void>();
    await abrir(tester, fonte);

    await tester.tap(find.byKey(const ValueKey('menu-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mover para "Feito"'));
    await tester.pump();
    expect(naColuna('feito', 'pagar boleto'), findsOneWidget);
    expect(find.byKey(const ValueKey('movendo')), findsOneWidget);

    // o relógio de 30 s (ou o botão) atualiza no meio: o quadro velho não puxa o cartão de volta
    await tester.tap(find.byTooltip('Atualizar'));
    await tester.pump();
    await tester.pump();
    expect(naColuna('feito', 'pagar boleto'), findsOneWidget);

    fonte.segurar!.complete();
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('movendo')), findsNothing);
    expect(naColuna('feito', 'pagar boleto'), findsOneWidget);
  });

  testWidgets('motor recusa: o cartão volta e a frase aparece', (tester) async {
    final fonte = FonteFalsa([quadro],
        aoMover: (id, c, m) =>
            const ResultadoMover(ok: false, terminado: true, mensagem: '"pagar boleto" já não está aberto.'));
    await abrir(tester, fonte);
    await tester.tap(find.byKey(const ValueKey('menu-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mover para "Feito"'));
    await tester.pumpAndSettle();

    expect(find.text('"pagar boleto" já não está aberto.'), findsOneWidget);
    expect(naColuna('a_fazer', 'pagar boleto'), findsOneWidget);
  });

  testWidgets('motor desligado: a porta recusa, nada muda e a frase aparece', (tester) async {
    final fonte = FonteFalsa([quadro],
        aoMover: (id, c, m) => const PortaErro('recusado', 'O motor está desligado, então nada foi mexido.'));
    await abrir(tester, fonte);
    await tester.tap(find.byKey(const ValueKey('menu-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mover para "Feito"'));
    await tester.pumpAndSettle();

    expect(find.text('O motor está desligado, então nada foi mexido.'), findsOneWidget);
    expect(naColuna('a_fazer', 'pagar boleto'), findsOneWidget);
  });

  test('regra dos movimentos igual à da porta', () {
    expect(podeMover('a_fazer', 'feito'), isTrue);
    expect(podeMover('a_fazer', 'em_espera'), isTrue);
    expect(podeMover('em_espera', 'a_fazer'), isTrue);
    expect(podeMover('em_espera', 'feito'), isTrue);
    expect(podeMover('feito', 'a_fazer'), isTrue);
    expect(podeMover('feito', 'em_espera'), isFalse);
    expect(podeMover('feito', 'feito'), isFalse);
    expect(podeMover('a_fazer', 'lixo'), isFalse);
  });

  // ---------------------------------------------------------------- Humor (Fase 2)
  const humorComDados = Humor(hoje: '2026-12-02', media7: 3.5, media30: 3.2, registros: [
    RegistroHumor(id: 2, quando: '2026-12-02T09:30:00-03:00', dia: '2026-12-02', nota: 4, texto: 'cansado, mas bem'),
    RegistroHumor(id: 1, quando: '2026-12-01T21:00:00-03:00', dia: '2026-12-01', nota: 3),
  ]);

  Future<void> irParaHumor(WidgetTester tester) async {
    await tester.tap(find.text('Humor').first);
    await tester.pumpAndSettle();
  }

  testWidgets('aba Humor mostra médias do motor e o histórico', (tester) async {
    final fonte = FonteFalsa([quadro])..humores = [humorComDados];
    await abrir(tester, fonte);
    await irParaHumor(tester);

    expect(find.text('Como você está agora?'), findsOneWidget);
    expect(find.text('3,5'), findsOneWidget);
    expect(find.text('3,2'), findsOneWidget);
    expect(find.text('cansado, mas bem'), findsOneWidget);
    expect(find.text('hoje · 09:30 · 4/5'), findsOneWidget);
    expect(find.text('Mais ou menos'), findsOneWidget); // registro sem frase mostra o nome da nota
    expect(find.text('ontem · 21:00 · 3/5'), findsOneWidget);
  });

  testWidgets('registrar: escolhe a nota, escreve a frase, pede ao motor e atualiza', (tester) async {
    final fonte = FonteFalsa([quadro])
      ..humores = [const Humor(hoje: '2026-12-02'), humorComDados]
      ..respostaHumor = const ResultadoMover(ok: true, terminado: true, mensagem: 'Humor anotado: 🙂 4/5 (bem)');
    await abrir(tester, fonte);
    await irParaHumor(tester);

    final botao = find.widgetWithText(FilledButton, 'Registrar');
    expect(tester.widget<FilledButton>(botao).onPressed, isNull); // sem nota, não registra
    await tester.tap(find.byKey(const ValueKey('nota-4')));
    await tester.pump();
    await tester.enterText(find.byKey(const ValueKey('frase-humor')), 'cansado, mas bem');
    await tester.tap(botao);
    await tester.pumpAndSettle();

    expect(fonte.registrados, [(4, 'cansado, mas bem')]);
    expect(find.text('Humor anotado: 🙂 4/5 (bem)'), findsOneWidget);
    expect(find.text('3,5'), findsOneWidget);
    expect(tester.widget<FilledButton>(botao).onPressed, isNull); // limpou a escolha
  });

  testWidgets('pedido a caminho (celular): limpa a nota e busca de novo em 8 s e 20 s', (tester) async {
    final fonte = FonteFalsa([quadro])
      ..respostaHumor = const ResultadoMover(ok: false, terminado: false, mensagem: 'Mandei para o PC.');
    await abrir(tester, fonte);
    await irParaHumor(tester);
    await tester.tap(find.byKey(const ValueKey('nota-4')));
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, 'Registrar'));
    await tester.pumpAndSettle();
    final antes = fonte.buscasHumor;
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Registrar')).onPressed, isNull);
    await tester.pump(const Duration(seconds: 9));
    expect(fonte.buscasHumor, antes + 1);
    await tester.pump(const Duration(seconds: 12));
    expect(fonte.buscasHumor, antes + 2);
    await tester.pumpAndSettle();
  });

  testWidgets('humor com motor desligado: a frase aparece e nada some', (tester) async {
    final fonte = FonteFalsa([quadro])
      ..respostaHumor = const PortaErro('recusado', 'O motor está desligado, então nada foi mexido.');
    await abrir(tester, fonte);
    await irParaHumor(tester);
    await tester.tap(find.byKey(const ValueKey('nota-2')));
    await tester.pump();
    await tester.enterText(find.byKey(const ValueKey('frase-humor')), 'dormi mal');
    await tester.tap(find.widgetWithText(FilledButton, 'Registrar'));
    await tester.pumpAndSettle();

    expect(find.text('O motor está desligado, então nada foi mexido.'), findsOneWidget);
    expect(find.text('dormi mal'), findsOneWidget); // a frase continua no campo para tentar de novo
  });

  testWidgets('humor com a porta fora: aviso com tentar de novo', (tester) async {
    final fonte = FonteFalsa([quadro])..humores = [desligada, humorComDados];
    await abrir(tester, fonte);
    await irParaHumor(tester);
    expect(find.text('A porta do motor está desligada.'), findsOneWidget);
    await tester.tap(find.text('Tentar de novo'));
    await tester.pumpAndSettle();
    expect(find.text('cansado, mas bem'), findsOneWidget);
  });

  // ---------------------------------------------------------------- Metas (Fase 2)
  const metasComDados = Metas(hoje: '2026-12-02', metas: [
    Meta(id: 1, titulo: 'Ler livros', alvo: 12, unidade: 'livros', prazo: '2026-12-31', progresso: 3, percentual: 25,
        diasRestantes: 29, avancos: [AvancoMeta(quando: '2026-12-02T09:00:00-03:00', valor: 3, nota: 'bom ritmo')]),
    Meta(id: 2, titulo: 'Migrar para Ciência de Dados', prazo: '2027-12-31', diasRestantes: 394),
    Meta(id: 3, titulo: 'Juntar reserva', alvo: 5000, unidade: 'R\$', progresso: 1500.5, percentual: 30),
    Meta(id: 4, titulo: 'Correr 10 km', alvo: 10, unidade: 'km', situacao: 'concluida', progresso: 10,
        percentual: 100, atingida: true),
  ]);

  Future<void> irParaMetas(WidgetTester tester) async {
    await tester.tap(find.text('Metas').first);
    await tester.pumpAndSettle();
  }

  testWidgets('aba Metas mostra progresso, prazo e as encerradas separadas', (tester) async {
    await abrir(tester, FonteFalsa([quadro])..metas = [metasComDados]);
    await irParaMetas(tester);

    expect(find.text('Ler livros'), findsOneWidget);
    expect(find.text('3/12 livros · 25%'), findsOneWidget);
    expect(find.text('até 31/12/2026 · faltam 29 dias'), findsOneWidget);
    expect(find.text('Último: +3 · bom ritmo'), findsOneWidget);
    expect(find.text('R\$ 1.500,50 de 5.000 · 30%'), findsOneWidget);
    expect(find.byKey(const ValueKey('concluir-2')), findsOneWidget); // sem número: só concluir
    expect(find.byKey(const ValueKey('avancar-2')), findsNothing);
    expect(find.text('Correr 10 km'), findsNothing); // encerrada fica fechada embaixo
    await tester.tap(find.text('Concluídas e arquivadas (1)'));
    await tester.pumpAndSettle();
    expect(find.text('Correr 10 km'), findsOneWidget);
  });

  testWidgets('nova meta: a janela confere e pede ao motor', (tester) async {
    final fonte = FonteFalsa([quadro])
      ..metas = [const Metas(hoje: '2026-12-02'), metasComDados]
      ..respostaMeta = const ResultadoMover(ok: true, terminado: true, mensagem: '🎯 Meta criada: 1. Ler livros');
    await abrir(tester, fonte);
    await irParaMetas(tester);
    expect(find.text('Nenhuma meta ativa. Toque em "Nova meta" para começar.'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('nova-meta')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('titulo-meta')), 'Ler livros');
    await tester.enterText(find.byKey(const ValueKey('alvo-meta')), '1.5'); // ambíguo: recusado
    await tester.tap(find.byKey(const ValueKey('criar-meta')));
    await tester.pump();
    expect(find.textContaining('O alvo tem de ser'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('alvo-meta')), '12');
    await tester.enterText(find.byKey(const ValueKey('unidade-meta')), 'livros');
    await tester.enterText(find.byKey(const ValueKey('prazo-meta')), '31/12/2020'); // já passou
    await tester.tap(find.byKey(const ValueKey('criar-meta')));
    await tester.pump();
    expect(find.textContaining('Prazo inválido'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('prazo-meta')), '31/12/2026');
    await tester.tap(find.byKey(const ValueKey('criar-meta')));
    await tester.pumpAndSettle();

    expect(fonte.pedidosMeta, ['criar Ler livros|12.0|livros|2026-12-31']);
    expect(find.text('🎯 Meta criada: 1. Ler livros'), findsOneWidget);
    expect(find.text('3/12 livros · 25%'), findsOneWidget); // atualizou
  });

  testWidgets('meta de "feita ou não": sem alvo nem unidade', (tester) async {
    final fonte = FonteFalsa([quadro]);
    await abrir(tester, fonte);
    await irParaMetas(tester);
    await tester.tap(find.byKey(const ValueKey('nova-meta')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('titulo-meta')), 'Migrar para Ciência de Dados');
    await tester.tap(find.byKey(const ValueKey('com-numero')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('alvo-meta')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('criar-meta')));
    await tester.pumpAndSettle();
    expect(fonte.pedidosMeta, ['criar Migrar para Ciência de Dados|null||']);
  });

  testWidgets('somar, corrigir com negativo, concluir, arquivar e reabrir viram pedidos', (tester) async {
    final fonte = FonteFalsa([quadro])..metas = [metasComDados];
    await abrir(tester, fonte);
    await irParaMetas(tester);

    await tester.tap(find.byKey(const ValueKey('avancar-1')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('valor-avanco')), '0'); // zero não vale
    await tester.tap(find.byKey(const ValueKey('somar-avanco')));
    await tester.pump();
    expect(find.textContaining('diferente de zero'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('valor-avanco')), '-1');
    await tester.enterText(find.byKey(const ValueKey('nota-avanco')), 'lancei errado');
    await tester.tap(find.byKey(const ValueKey('somar-avanco')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('concluir-2')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('menu-meta-3')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Arquivar'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Concluídas e arquivadas (1)'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('reabrir-4')));
    await tester.pumpAndSettle();

    expect(fonte.pedidosMeta,
        ['avancar 1|-1.0|lancei errado', 'mudar 2|concluida', 'mudar 3|arquivada', 'mudar 4|ativa']);
  });

  testWidgets('meta com motor desligado: a frase aparece', (tester) async {
    final fonte = FonteFalsa([quadro])
      ..metas = [metasComDados]
      ..respostaMeta = const PortaErro('recusado', 'O motor está desligado, então nada foi mexido.');
    await abrir(tester, fonte);
    await irParaMetas(tester);
    await tester.tap(find.byKey(const ValueKey('concluir-2')));
    await tester.pumpAndSettle();
    expect(find.text('O motor está desligado, então nada foi mexido.'), findsOneWidget);
  });

  testWidgets('metas em tela estreita: 3 abas embaixo e cartões sem quebrar', (tester) async {
    tester.view.physicalSize = const Size(400, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(OrquestriaApp(fonte: FonteFalsa([quadro])..metas = [metasComDados], atualizarACada: null));
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsOneWidget);
    await irParaMetas(tester);
    expect(tester.takeException(), isNull);
    expect(find.text('Ler livros'), findsOneWidget);
  });

  test('números e datas no jeito brasileiro', () {
    expect(lerNumeroBr('3'), 3);
    expect(lerNumeroBr('+3'), 3);
    expect(lerNumeroBr('-2'), -2);
    expect(lerNumeroBr('1.500,50'), 1500.5);
    expect(lerNumeroBr('R\$ 2.000'), 2000);
    expect(lerNumeroBr('1.5'), isNull);
    expect(lerNumeroBr('1,500'), isNull);
    expect(lerNumeroBr('abc'), isNull);
    expect(numeroTexto(1500.5), '1.500,50');
    expect(numeroTexto(1234567), '1.234.567');
    expect(numeroTexto(12), '12');
  });

  testWidgets('tela estreita: colunas lado a lado com rolagem, sem quebrar', (tester) async {
    tester.view.physicalSize = const Size(400, 800);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(OrquestriaApp(fonte: FonteFalsa([quadro]), atualizarACada: null));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('A fazer'), findsOneWidget);
  });
}
