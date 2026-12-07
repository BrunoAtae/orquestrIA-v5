// 06/12/2026: a tela Agenda do PC (Google + tarefas com hora + prazos de metas) e o caminho pela porta do motor.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/agenda.dart';
import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';

import 'widget_test.dart' show FonteFalsa, quadro;

final _hoje = DateTime(2026, 12, 2); // quarta-feira (o mesmo "hoje" do quadro dos outros testes)

Agenda _agenda(String de, String ate, {String google = 'ok', String aviso = ''}) => Agenda.deJson({
      'hoje': '2026-12-02',
      'de': de,
      'ate': ate,
      'google': {'situacao': google, 'frase': aviso},
      'itens': [
        {'origem': 'google', 'id': 'ev1', 'titulo': 'Reunião com o contador', 'dia': '2026-12-02', 'hora': '14:00',
         'ate': '15:00', 'dia_todo': false},
        {'origem': 'tarefa', 'id': '7', 'titulo': 'ligar para o banco', 'dia': '2026-12-03', 'hora': '09:30',
         'ate': '', 'dia_todo': false},
        {'origem': 'meta', 'id': '1', 'titulo': 'Prazo da meta: Ler 12 livros', 'dia': '2026-12-05', 'hora': '',
         'ate': '', 'dia_todo': true},
      ],
    });

class AgendaFalsa implements FonteAgenda {
  AgendaFalsa({this.google = 'ok', this.aviso = '', this.resposta});

  final String google;
  final String aviso;
  final Object? resposta; // ao criar: ResultadoMover ou erro; null = ok e terminado
  final buscas = <(String, int)>[];
  final criados = <(String, String, String)>[];

  @override
  Future<Agenda> buscarAgenda(String de, int dias) async {
    buscas.add((de, dias));
    return _agenda(de, de, google: google, aviso: aviso);
  }

  @override
  Future<ResultadoMover> criarCompromisso(String titulo, String dia, {String hora = ''}) async {
    criados.add((titulo, dia, hora));
    final r = resposta ?? const ResultadoMover(ok: true, terminado: true, mensagem: 'Anotei pra amanhã às 16:00');
    if (r is ResultadoMover) return r;
    throw r;
  }
}

/// A fonte do app inteiro com agenda (como a porta do motor do PC).
class FonteComAgenda extends FonteFalsa implements FonteAgenda {
  FonteComAgenda(super.respostas, this.agenda);

  final AgendaFalsa agenda;

  @override
  Future<Agenda> buscarAgenda(String de, int dias) => agenda.buscarAgenda(de, dias);

  @override
  Future<ResultadoMover> criarCompromisso(String titulo, String dia, {String hora = ''}) =>
      agenda.criarCompromisso(titulo, dia, hora: hora);
}

Future<void> _abrirTela(WidgetTester tester, AgendaFalsa fonte) async {
  tester.view.physicalSize = const Size(1200, 1400);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: TelaAgenda(fonte: fonte, hoje: _hoje)));
  await tester.pumpAndSettle();
}

http.Response _json(Object corpo, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), status,
    headers: {'content-type': 'application/json; charset=utf-8'});

void main() {
  // ---------------------------------------------------------------- modelos e datas
  test('Agenda.deJson lê itens, aviso do Google e campos que faltam', () {
    final a = _agenda('2026-11-30', '2026-12-06', google: 'desconectado', aviso: 'Conecte o Google.');
    expect(a.itens.map((i) => i.origem), ['google', 'tarefa', 'meta']);
    expect(a.itens[0].quando, '14:00 – 15:00');
    expect(a.itens[1].quando, '09:30');
    expect(a.itens[2].quando, 'Dia inteiro');
    expect([a.google, a.avisoGoogle], ['desconectado', 'Conecte o Google.']);
    expect(a.doDia('2026-12-03').single.titulo, 'ligar para o banco');
    final vazia = Agenda.deJson({});
    expect([vazia.itens, vazia.google], [isEmpty, 'ok']);
  });

  test('lerHora aceita os jeitos comuns e recusa o que não é hora', () {
    expect(lerHora(''), '');
    expect(lerHora('9'), '09:00');
    expect(lerHora('9h'), '09:00');
    expect(lerHora('14h30'), '14:30');
    expect(lerHora(' 7:05 '), '07:05');
    expect(lerHora('24:00'), isNull);
    expect(lerHora('9:7'), isNull);
    expect(lerHora('meio-dia'), isNull);
  });

  test('somarDias e segundaDa andam pelo calendário', () {
    expect(segundaDa(_hoje), DateTime(2026, 11, 30));
    expect(segundaDa(DateTime(2026, 12, 6)), DateTime(2026, 11, 30)); // domingo fica na semana que começou na seg
    expect(somarDias(DateTime(2026, 12, 31), 1), DateTime(2027, 1, 1));
    expect(isoDia(DateTime(2026, 3, 9)), '2026-03-09');
  });

  // ---------------------------------------------------------------- tela
  testWidgets('abre na semana de hoje (seg a dom) com os itens em cada dia', (tester) async {
    final fonte = AgendaFalsa();
    await _abrirTela(tester, fonte);
    expect(fonte.buscas, [('2026-11-30', 7)]);
    expect(find.text('30 de novembro a 6 de dezembro'), findsOneWidget);
    expect(find.text('Hoje, 2 de dezembro'), findsOneWidget);
    expect(find.text('Reunião com o contador'), findsOneWidget);
    expect(find.text('14:00 – 15:00'), findsOneWidget);
    expect(find.text('ligar para o banco'), findsOneWidget);
    expect(find.text('Prazo da meta: Ler 12 livros'), findsOneWidget);
    expect(find.text('Livre'), findsNWidgets(4)); // seg, ter, sáb, dom
    expect(find.byKey(const ValueKey('aviso-google')), findsNothing);
  });

  testWidgets('sem Google conectado, mostra o aviso e o resto', (tester) async {
    await _abrirTela(tester, AgendaFalsa(google: 'desconectado', aviso: 'O Google não está conectado neste PC.'));
    expect(find.text('O Google não está conectado neste PC.'), findsOneWidget);
    expect(find.text('ligar para o banco'), findsOneWidget);
  });

  testWidgets('setas andam de semana em semana e "Hoje" volta', (tester) async {
    final fonte = AgendaFalsa();
    await _abrirTela(tester, fonte);
    await tester.tap(find.byKey(const ValueKey('agenda-avancar')));
    await tester.pumpAndSettle();
    expect(fonte.buscas.last, ('2026-12-07', 7));
    expect(find.text('7 a 13 de dezembro'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('agenda-hoje')));
    await tester.pumpAndSettle();
    expect(fonte.buscas.last, ('2026-11-30', 7));
  });

  testWidgets('no Mês pede as 6 semanas da grade e tocar num dia mostra o dia', (tester) async {
    final fonte = AgendaFalsa();
    await _abrirTela(tester, fonte);
    await tester.tap(find.text('Mês'));
    await tester.pumpAndSettle();
    expect(fonte.buscas.last, ('2026-11-30', 42)); // 1º de dezembro é terça: a grade começa na seg 30/11
    expect(find.text('dezembro de 2026'), findsOneWidget);
    expect(find.byKey(const ValueKey('celula-2027-01-10')), findsOneWidget); // última célula da grade
    await tester.tap(find.byKey(const ValueKey('celula-2026-12-03')));
    await tester.pumpAndSettle();
    expect(find.text('Quinta, 3 de dezembro'), findsOneWidget);
    expect(find.text('ligar para o banco'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('agenda-avancar')));
    await tester.pumpAndSettle();
    expect(fonte.buscas.last, ('2026-12-28', 42)); // janeiro de 2027 começa numa sexta
  });

  testWidgets('novo compromisso: o diálogo confere e manda o pedido ao motor', (tester) async {
    final fonte = AgendaFalsa();
    await _abrirTela(tester, fonte);
    await tester.tap(find.byKey(const ValueKey('novo-compromisso')));
    await tester.pumpAndSettle();
    expect(find.text('02/12/2026'), findsOneWidget); // já vem com o dia escolhido

    await tester.tap(find.byKey(const ValueKey('marcar-compromisso')));
    await tester.pumpAndSettle();
    expect(find.text('Diga o que é o compromisso.'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('titulo-compromisso')), 'Dentista');
    await tester.enterText(find.byKey(const ValueKey('dia-compromisso')), '01/12/2026');
    await tester.tap(find.byKey(const ValueKey('marcar-compromisso')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Dia inválido ou que já passou'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('dia-compromisso')), '3/12/2026');
    await tester.enterText(find.byKey(const ValueKey('hora-compromisso')), '25h');
    await tester.tap(find.byKey(const ValueKey('marcar-compromisso')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Hora inválida'), findsOneWidget);

    await tester.enterText(find.byKey(const ValueKey('hora-compromisso')), '16h');
    await tester.tap(find.byKey(const ValueKey('marcar-compromisso')));
    await tester.pumpAndSettle();
    expect(fonte.criados, [('Dentista', '2026-12-03', '16:00')]);
    expect(find.text('Anotei pra amanhã às 16:00'), findsOneWidget); // a frase do motor
    expect(fonte.buscas.length, 2); // leu de novo depois de marcar
  });

  testWidgets('motor desligado ao marcar: a frase da porta aparece', (tester) async {
    final fonte = AgendaFalsa(resposta: const PortaErro('desligada', 'A porta do motor está desligada.'));
    await _abrirTela(tester, fonte);
    await tester.tap(find.byKey(const ValueKey('novo-compromisso')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('titulo-compromisso')), 'Dentista');
    await tester.tap(find.byKey(const ValueKey('marcar-compromisso')));
    await tester.pumpAndSettle();
    expect(find.text('A porta do motor está desligada.'), findsOneWidget);
  });

  // ---------------------------------------------------------------- na área de trabalho do PC
  Future<FonteComAgenda> abrirArea(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final fonte = FonteComAgenda([quadro], AgendaFalsa());
    await tester.pumpWidget(OrquestriaApp(
        fonte: fonte,
        atualizarACada: null,
        guarda: GuardaNaMemoria(const Preferencias(carrossel: false)),
        areaDeTrabalho: true));
    await tester.pumpAndSettle();
    return fonte;
  }

  testWidgets('com a porta do PC, a área ganha a aba Agenda e o cartão mostra o Google', (tester) async {
    final fonte = await abrirArea(tester);
    expect(find.byKey(const ValueKey('aba-agenda')), findsOneWidget);
    expect(fonte.agenda.buscas, contains(('2026-12-02', 7))); // cartão: 7 dias a partir do "hoje" do motor
    expect(find.text('Reunião com o contador'), findsOneWidget); // Próximos Eventos, do Google
    expect(find.text('1 compromisso'), findsOneWidget); // hoje: só a reunião

    await tester.tap(find.text('Ver agenda'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('tela-agenda')), findsOneWidget);
    expect(find.text('Hoje, 2 de dezembro'), findsOneWidget);
  });

  testWidgets('sem agenda na fonte (nuvem, testes antigos): sem aba e "Ver agenda" abre o quadro', (tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(OrquestriaApp(
        fonte: FonteFalsa([quadro]),
        atualizarACada: null,
        guarda: GuardaNaMemoria(const Preferencias(carrossel: false)),
        areaDeTrabalho: true));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('aba-agenda')), findsNothing);
    expect(find.text('ligar para o contador'), findsWidgets); // o cartão continua com as tarefas com hora
    await tester.tap(find.text('Ver agenda'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('tela-quadro')), findsOneWidget);
  });

  // ---------------------------------------------------------------- porta do motor
  group('PortaDoMotor', () {
    late Directory pasta;
    late String arquivoSenha;

    setUp(() {
      pasta = Directory.systemTemp.createTempSync('agenda_test');
      arquivoSenha = '${pasta.path}${Platform.pathSeparator}senha';
      File(arquivoSenha).writeAsStringSync('senha-certa\n');
    });
    tearDown(() => pasta.deleteSync(recursive: true));

    test('lê /agenda com a janela pedida e a senha', () async {
      late http.Request pedido;
      final FonteAgenda p = PortaDoMotor(
          cliente: MockClient((r) async {
            pedido = r;
            return _json({
              'hoje': '2026-12-02', 'de': '2026-11-30', 'ate': '2026-12-06',
              'google': {'situacao': 'ok', 'frase': ''},
              'itens': [
                {'origem': 'google', 'id': 'ev1', 'titulo': 'Reunião', 'dia': '2026-12-02', 'hora': '14:00',
                 'ate': '', 'dia_todo': false}
              ],
            });
          }),
          arquivoSenha: arquivoSenha);
      final a = await p.buscarAgenda('2026-11-30', 7);
      expect(pedido.method, 'GET');
      expect(pedido.url.path, '/agenda');
      expect(pedido.url.queryParameters, {'de': '2026-11-30', 'dias': '7'});
      expect(pedido.headers['Authorization'], 'Bearer senha-certa');
      expect(a.itens.single.titulo, 'Reunião');
    });

    test('marcar é POST /agenda em JSON com a chave do gesto', () async {
      late http.Request pedido;
      final FonteAgenda p = PortaDoMotor(
          cliente: MockClient((r) async {
            pedido = r;
            return _json({'ok': true, 'terminado': true, 'mensagem': 'Anotei'});
          }),
          arquivoSenha: arquivoSenha);
      final r = await p.criarCompromisso('Dentista', '2026-12-03', hora: '16:00');
      expect(r.ok, isTrue);
      expect(pedido.method, 'POST');
      expect(pedido.url.path, '/agenda');
      final corpo = jsonDecode(pedido.body) as Map<String, dynamic>;
      expect(corpo['titulo'], 'Dentista');
      expect(corpo['dia'], '2026-12-03');
      expect(corpo['hora'], '16:00');
      expect(corpo['chave'], matches(RegExp(r'^[0-9a-f]{32}$')));
    });

    test('porta antiga (sem a rota) pede para religar', () async {
      final FonteAgenda p = PortaDoMotor(
          cliente: MockClient((r) async => _json({'detail': 'Not Found'}, 404)), arquivoSenha: arquivoSenha);
      expect(() => p.buscarAgenda('2026-11-30', 7),
          throwsA(isA<PortaErro>().having((e) => e.tipo, 'tipo', 'desatualizada')));
    });
  });
}
