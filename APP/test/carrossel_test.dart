// Carrossel do resumo (P-56, Fase 2): cartões montados com o que a porta manda, tocar abre a aba,
// desliga em Personalizar, e a porta fora numa parte não derruba as outras.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/carrossel.dart';
import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';

const hoje = '2026-12-02';

const quadro = Quadro(hoje: hoje, tarefas: [
  Tarefa(id: 1, texto: 'pagar boleto', dia: '2026-12-01', atrasada: true),
  Tarefa(id: 2, texto: 'ligar para o contador', dia: hoje, hora: '15:00'),
  Tarefa(id: 5, texto: 'reunião', dia: hoje, hora: '09:30'),
  Tarefa(id: 3, texto: 'trocar pneu', dia: hoje, coluna: 'em_espera', espera: 'esperando a oficina'),
  Tarefa(id: 4, texto: 'comprar pão', dia: hoje, coluna: 'feito', status: 'feita'),
]);

const humor = Humor(hoje: hoje, media7: 3.5, media30: 3.2, registros: [
  RegistroHumor(id: 9, quando: '2026-12-02T10:15:00-03:00', dia: hoje, nota: 4),
  RegistroHumor(id: 8, quando: '2026-12-01T20:00:00-03:00', dia: '2026-12-01', nota: 2),
]);

const metas = Metas(hoje: hoje, metas: [
  Meta(id: 1, titulo: 'Ler livros', alvo: 12, unidade: 'livros', progresso: 3),
  Meta(id: 2, titulo: 'Guardar dinheiro', alvo: 5000, unidade: r'R$', progresso: 1500, prazo: '2026-12-31',
      diasRestantes: 29),
  Meta(id: 3, titulo: 'Velha', situacao: 'concluida'),
]);

const _ok = ResultadoMover(ok: true, terminado: true, mensagem: '');

class FonteFixa implements FonteTarefas {
  FonteFixa({this.erroQuadro = false});

  final bool erroQuadro;

  @override
  Future<Quadro> buscar() async {
    if (erroQuadro) throw const PortaErro('desligada', 'A porta do motor está desligada.');
    return quadro;
  }

  @override
  Future<Humor> buscarHumor() async => humor;
  @override
  Future<Metas> buscarMetas() async => metas;
  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) async => _ok;
  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) async => _ok;
  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) async =>
      _ok;
  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) async => _ok;
  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) async => _ok;

  @override
  Future<Conversa> buscarConversa() async => const Conversa();

  @override
  Future<String> mandarMensagem(String texto, String id) async => id;
}

Future<GuardaNaMemoria> abrir(WidgetTester tester, FonteTarefas fonte, {Size tela = const Size(1280, 800)}) async {
  tester.view.physicalSize = tela;
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  final guarda = GuardaNaMemoria();
  await tester.pumpWidget(OrquestriaApp(fonte: fonte, atualizarACada: null, guarda: guarda));
  await tester.pumpAndSettle();
  return guarda;
}

Finder noCarrossel(Finder f) => find.descendant(of: find.byKey(const ValueKey('carrossel')), matching: f);

void main() {
  test('cartões: hoje, em espera, humor e metas com as frases certas', () {
    final c = montarCartoes(quadro: quadro, humor: humor, metas: metas);
    expect([for (final x in c) x.chave], ['hoje', 'espera', 'humor', 'metas']);
    expect(c[0].destaque, '3 tarefas a fazer');
    expect(c[0].detalhe, '⚠️ 1 atrasada   Próxima: 09:30 · reunião   ✓ 1 feita');
    expect(c[1].destaque, '1 tarefa esperando');
    expect(c[1].detalhe, 'trocar pneu (esperando a oficina)');
    expect(c[2].destaque, 'Média de 7 dias: 3,5');
    expect(c[2].detalhe, 'Hoje às 10:15: 🙂 Bem');
    expect(c[3].destaque, '2 metas ativas');
    // a de prazo mais perto vem primeiro; a sem prazo fica para trás
    expect(c[3].detalhe, r'Guardar dinheiro · R$ 1.500 de 5.000 · até 31/12/2026 · faltam 29 dias');
  });

  test('cartões vazios: frases de "nada ainda" e sem cartão de espera', () {
    final c = montarCartoes(
      quadro: const Quadro(hoje: hoje, tarefas: []),
      humor: const Humor(hoje: hoje),
      metas: const Metas(hoje: hoje),
    );
    expect([for (final x in c) x.chave], ['hoje', 'humor', 'metas']);
    expect(c[0].destaque, 'Nada a fazer');
    expect(c[0].detalhe, 'Tudo em dia.');
    expect(c[1].destaque, 'Sem registros');
    expect(c[1].detalhe, 'Ainda sem registro hoje. Toque para registrar.');
    expect(c[2].destaque, 'Nenhuma ativa');
  });

  test('parte que não veio da porta não vira cartão', () {
    expect([for (final x in montarCartoes(humor: humor)) x.chave], ['humor']);
    expect(montarCartoes(), isEmpty);
  });

  testWidgets('aparece no topo do Quadro e as setas passam os cartões', (tester) async {
    await abrir(tester, FonteFixa());
    expect(noCarrossel(find.text('3 tarefas a fazer')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('carrossel-proximo')));
    await tester.pumpAndSettle();
    expect(noCarrossel(find.text('1 tarefa esperando')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('carrossel-anterior')));
    await tester.pumpAndSettle();
    expect(noCarrossel(find.text('3 tarefas a fazer')), findsOneWidget);
    // do primeiro para trás vai para o último
    await tester.tap(find.byKey(const ValueKey('carrossel-anterior')));
    await tester.pumpAndSettle();
    expect(noCarrossel(find.text('2 metas ativas')), findsOneWidget);
  });

  testWidgets('tocar no cartão de humor abre a aba Humor', (tester) async {
    await abrir(tester, FonteFixa());
    await tester.tap(find.byKey(const ValueKey('ponto-humor')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('cartao-humor')));
    await tester.pumpAndSettle();
    expect(tester.widget<NavigationRail>(find.byType(NavigationRail)).selectedIndex, 2); // Quadro, Conversa, Humor
  });

  testWidgets('porta fora no quadro: o carrossel mostra humor e metas mesmo assim', (tester) async {
    await abrir(tester, FonteFixa(erroQuadro: true));
    expect(find.byKey(const ValueKey('cartao-hoje')), findsNothing);
    expect(noCarrossel(find.text('Média de 7 dias: 3,5')), findsOneWidget);
  });

  testWidgets('desligar em Personalizar esconde o carrossel e fica guardado', (tester) async {
    final guarda = await abrir(tester, FonteFixa());
    expect(find.byKey(const ValueKey('carrossel')), findsOneWidget);
    await tester.tap(find.descendant(of: find.byType(NavigationRail), matching: find.text('Personalizar')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('ver-carrossel'))); // o fundo (PR #48) empurrou para baixo
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('ver-carrossel')));
    await tester.pumpAndSettle();
    expect(guarda.atual.carrossel, isFalse);
    expect(find.byKey(const ValueKey('carrossel')), findsNothing);
  });

  testWidgets('tela estreita: o carrossel cabe sem quebrar', (tester) async {
    await abrir(tester, FonteFixa(), tela: const Size(380, 760));
    expect(tester.takeException(), isNull);
    expect(noCarrossel(find.text('3 tarefas a fazer')), findsOneWidget);
  });

  test('preferência: arquivo antigo sem "carrossel" liga; falso volta igual', () {
    expect(Preferencias.deJson({'cor': 'Verde'}).carrossel, isTrue);
    final p = const Preferencias().copiar(carrossel: false);
    expect(Preferencias.deJson(p.paraJson()), p);
    expect(p == const Preferencias(), isFalse);
  });
}
