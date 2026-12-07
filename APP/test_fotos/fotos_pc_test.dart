// Fotos do visual do PC (1600 x 1000) para o README, com dados de EXEMPLO neutros (nenhum nome real de empresa,
// cliente ou agenda). Não é teste do dia a dia (a conferência do GitHub não roda esta pasta). Rodar:
//   flutter test test_fotos/fotos_pc_test.dart --update-goldens
// As fotos saem em docs/img/app/ (essas vão para o Git: são as do README).
// Fontes: Roboto e os ícones vêm do próprio Flutter (bin/cache/artifacts/material_fonts); emoji, do Noto Color Emoji
// do sistema, se houver (sem ele, os emojis viram quadradinhos só na foto).
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/agenda.dart';
import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/modelos.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';

const hoje = '2026-12-09'; // quarta-feira

Map<String, dynamic> _tarefa(int id, String texto, String coluna,
        {String dia = hoje, String hora = '', bool atrasada = false, String prioridade = '', String espera = '',
        List<String> etiquetas = const [], String projeto = ''}) =>
    {
      'id': id, 'texto': texto, 'dia': dia, 'hora': hora, 'status': coluna == 'feito' ? 'feita' : 'aberta',
      'coluna': coluna, 'atrasada': atrasada, 'prioridade': prioridade, 'espera': espera, 'etiquetas': etiquetas,
      'projeto': projeto, 'feita_em': coluna == 'feito' ? '${hoje}T09:00:00-03:00' : '',
    };

final _quadro = Quadro.deJson({
  'hoje': hoje,
  'tarefas': [
    _tarefa(1, 'Pagar a conta de luz', 'a_fazer', dia: '2026-12-07', atrasada: true, prioridade: 'alta',
        etiquetas: ['casa']),
    _tarefa(2, 'Revisar a proposta do cliente', 'a_fazer', hora: '16:00', prioridade: 'alta', etiquetas: ['trabalho']),
    _tarefa(3, 'Montar o relatório semanal de vendas', 'a_fazer', projeto: 'Relatórios', etiquetas: ['trabalho']),
    _tarefa(4, 'Agendar a revisão do carro', 'a_fazer', dia: '2026-12-10', prioridade: 'baixa'),
    _tarefa(5, 'Renovar o seguro', 'em_espera', espera: 'esperando a cotação'),
    _tarefa(6, 'Responder os e-mails da manhã', 'feito'),
    _tarefa(7, 'Comprar presente de aniversário', 'feito', etiquetas: ['casa']),
  ],
});

final _humor = Humor.deJson({
  'hoje': hoje,
  'media_7': 3.9,
  'media_30': 3.6,
  'registros': [
    {'id': 4, 'quando': '${hoje}T08:10:00-03:00', 'dia': hoje, 'nota': 4, 'texto': 'dormi bem, dia produtivo'},
    {'id': 3, 'quando': '2026-12-08T21:30:00-03:00', 'dia': '2026-12-08', 'nota': 3, 'texto': ''},
    {'id': 2, 'quando': '2026-12-07T20:00:00-03:00', 'dia': '2026-12-07', 'nota': 5, 'texto': 'fechei a meta do mês'},
    {'id': 1, 'quando': '2026-12-06T19:00:00-03:00', 'dia': '2026-12-06', 'nota': 3, 'texto': ''},
  ],
});

final _metas = Metas.deJson({
  'hoje': hoje,
  'metas': [
    {'id': 1, 'titulo': 'Ler 12 livros', 'alvo': 12, 'unidade': 'livros', 'prazo': '2026-12-31', 'situacao': 'ativa',
      'progresso': 10, 'percentual': 83, 'dias_restantes': 22,
      'avancos': [{'quando': '2026-12-08T10:00:00-03:00', 'valor': 1, 'nota': 'terminei mais um'}]},
    {'id': 2, 'titulo': 'Guardar R\$ 5.000 de reserva', 'alvo': 5000, 'unidade': 'R\$', 'prazo': '2026-12-20',
      'situacao': 'ativa', 'progresso': 3200, 'percentual': 64, 'dias_restantes': 11, 'avancos': []},
    {'id': 3, 'titulo': 'Correr 100 km no mês', 'alvo': 100, 'unidade': 'km', 'situacao': 'ativa',
      'progresso': 42, 'percentual': 42, 'avancos': []},
  ],
});

final _conversa = Conversa.deJson({
  'pensando': false,
  'mensagens': [
    {'de': 'voce', 'texto': 'me lembra de revisar a proposta do cliente hoje às 16h', 'quando': '${hoje}T09:58:00-03:00'},
    {'de': 'maestro', 'texto': '✅ Anotei pra hoje às 16:00: revisar a proposta do cliente. Pus alarme no celular (Google Agenda).',
      'quando': '${hoje}T09:58:04-03:00'},
    {'de': 'voce', 'texto': 'quanto gastei este mês?', 'quando': '${hoje}T10:01:00-03:00', 'via': 'celular'},
    {'de': 'maestro', 'texto': 'Dezembro até agora: R\$ 1.234,56 em 18 lançamentos. O maior foi mercado (R\$ 412,30).',
      'quando': '${hoje}T10:01:03-03:00'},
    {'de': 'voce', 'texto': 'apaga os arquivos velhos da pasta de downloads', 'quando': '${hoje}T10:05:00-03:00'},
    {'de': 'maestro', 'texto': '🔐 Este pedido apaga arquivos, então precisa do seu OK. São 37 arquivos (1,2 GB) com mais de 90 dias.',
      'quando': '${hoje}T10:05:02-03:00'},
  ],
});

Map<String, dynamic> _item(String origem, String id, String titulo, String dia,
        {String hora = '', String ate = ''}) =>
    {'origem': origem, 'id': id, 'titulo': titulo, 'dia': dia, 'hora': hora, 'ate': ate, 'dia_todo': hora.isEmpty};

final _itensAgenda = [
  _item('google', 'e1', 'Reunião de planejamento', '2026-12-07', hora: '09:00', ate: '10:00'),
  _item('google', 'e2', 'Almoço com o time', '2026-12-08', hora: '12:30', ate: '14:00'),
  _item('tarefa', '2', 'Revisar a proposta do cliente', hoje, hora: '16:00'),
  _item('google', 'e3', 'Dentista', hoje, hora: '18:30', ate: '19:15'),
  _item('google', 'e4', 'Call com fornecedor', '2026-12-10', hora: '10:00', ate: '10:30'),
  _item('google', 'e5', 'Treino', '2026-12-10', hora: '19:00', ate: '20:00'),
  _item('google', 'e6', 'Viagem de trabalho', '2026-12-12'),
  _item('google', 'e6', 'Viagem de trabalho', '2026-12-13'),
  _item('google', 'e7', 'Apresentação do resultado do mês', '2026-12-15', hora: '15:00', ate: '16:00'),
  _item('meta', '2', 'Prazo da meta: Guardar R\$ 5.000 de reserva', '2026-12-20'),
  _item('google', 'e8', 'Confraternização', '2026-12-18', hora: '20:00'),
  _item('meta', '1', 'Prazo da meta: Ler 12 livros', '2026-12-31'),
];

class FonteDeExemplo implements FonteTarefas, FontePlayer, FonteAgenda {
  static const _ok = ResultadoMover(ok: true, terminado: true, mensagem: 'Feito.');

  @override
  Future<Quadro> buscar() async => _quadro;
  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) async => _ok;
  @override
  Future<Humor> buscarHumor() async => _humor;
  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) async => _ok;
  @override
  Future<Metas> buscarMetas() async => _metas;
  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) async => _ok;
  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) async => _ok;
  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) async => _ok;
  @override
  Future<Conversa> buscarConversa() async => _conversa;
  @override
  Future<String> mandarMensagem(String texto, String id) async => id;

  @override
  Future<AgoraNoSpotify> agoraNoSpotify() async =>
      const AgoraNoSpotify(estado: 'tocando', musica: 'Clair de Lune', artista: 'Claude Debussy');
  @override
  Future<AgoraNoSpotify> apertarTecla(String tecla) => agoraNoSpotify();

  @override
  Future<Agenda> buscarAgenda(String de, int dias) async {
    final ate = isoDia(somarDias(DateTime.parse(de), dias));
    return Agenda.deJson({
      'hoje': hoje,
      'de': de,
      'ate': ate,
      'google': {'situacao': 'ok', 'frase': ''},
      'itens': [for (final i in _itensAgenda) if ((i['dia'] as String).compareTo(de) >= 0 && (i['dia'] as String).compareTo(ate) < 0) i],
    });
  }

  @override
  Future<ResultadoMover> criarCompromisso(String titulo, String dia, {String hora = ''}) async => _ok;
}

Future<void> _carregarFontes() async {
  final flutter = Platform.environment['FLUTTER_ROOT'] ?? ''; // o flutter test sempre define
  final mf = '$flutter/bin/cache/artifacts/material_fonts';
  Future<void> carregar(String familia, List<String> arquivos) async {
    final l = FontLoader(familia);
    for (final a in arquivos.where((a) => File(a).existsSync())) {
      l.addFont(Future.value(ByteData.sublistView(File(a).readAsBytesSync())));
    }
    await l.load();
  }

  const emoji = '/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf';
  await carregar('Roboto', ['$mf/Roboto-Regular.ttf', '$mf/Roboto-Medium.ttf', '$mf/Roboto-Bold.ttf']);
  await carregar('MaterialIcons', ['$mf/MaterialIcons-Regular.otf']);
  await carregar('Noto Color Emoji', [emoji]);
}

Future<void> foto(WidgetTester t, String nome, {String? aba, Future<void> Function()? depois}) async {
  await t.runAsync(_carregarFontes);
  t.view.physicalSize = const Size(1600, 1000);
  t.view.devicePixelRatio = 1.0;
  addTearDown(t.view.reset);
  await t.pumpWidget(OrquestriaApp(
      fonte: FonteDeExemplo(),
      atualizarACada: null,
      guarda: GuardaNaMemoria(const Preferencias(carrossel: false)),
      areaDeTrabalho: true));
  await t.pumpAndSettle();
  if (aba != null) {
    await t.tap(find.byKey(ValueKey('aba-$aba')));
    await t.pumpAndSettle();
  }
  if (depois != null) await depois();
  await expectLater(find.byType(OrquestriaApp), matchesGoldenFile('../../docs/img/app/$nome.png'));
}

void main() {
  testWidgets('01 início', (t) => foto(t, '01_inicio'));
  testWidgets('02 agenda (semana)', (t) => foto(t, '02_agenda_semana', aba: 'agenda'));
  testWidgets('03 agenda (mês)', (t) async {
    await foto(t, '03_agenda_mes', aba: 'agenda', depois: () async {
      await t.tap(find.text('Mês'));
      await t.pumpAndSettle();
    });
  });
  testWidgets('04 tarefas', (t) => foto(t, '04_tarefas', aba: 'quadro'));
  testWidgets('05 meu dia', (t) => foto(t, '05_meu_dia', aba: 'meudia'));
  testWidgets('06 conversa', (t) => foto(t, '06_conversa', aba: 'conversa'));
}
