// Fotos das telas no tamanho de celular (360 x 780), com a fonte do Android (Roboto) e dados de exemplo.
// Não é teste do dia a dia: serve para OLHAR as telas. Rodar:
//   flutter test test_fotos --update-goldens      (as fotos saem em test_fotos/fotos/, fora do Git)
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/celular.dart';
import 'package:orquestria_app/nuvem.dart';
import 'package:orquestria_app/preferencias.dart';

const url = 'https://abcdefghijklmnopqrst.supabase.co';
const dono = '11111111-2222-3333-4444-555555555555';

Map<String, dynamic> tarefa(int id, String texto, String coluna,
        {String dia = '2026-12-03', String hora = '', bool atrasada = false, String prioridade = '',
        String espera = '', List<String> etiquetas = const [], String projeto = ''}) =>
    {
      'id': id, 'texto': texto, 'dia': dia, 'hora': hora, 'status': coluna == 'feito' ? 'feita' : 'aberta',
      'coluna': coluna, 'atrasada': atrasada, 'prioridade': prioridade, 'espera': espera, 'etiquetas': etiquetas,
      'projeto': projeto, 'feita_em': coluna == 'feito' ? '2026-12-03T09:00:00-03:00' : '',
    };

final painel = <String, Object>{
  'batimento': {'agora': DateTime.now().toUtc().toIso8601String()},
  'quadro': {
    'hoje': '2026-12-03',
    'tarefas': [
      tarefa(1, 'Pagar o boleto da fábrica', 'a_fazer', dia: '2026-12-01', atrasada: true, prioridade: 'alta',
          etiquetas: ['vitale']),
      tarefa(2, 'Ligar para o contador sobre o fechamento do mês', 'a_fazer', hora: '15:00', etiquetas: ['casa']),
      tarefa(3, 'Revisar a rota dos vendedores', 'a_fazer', projeto: 'Vitale'),
      tarefa(4, 'Trocar o pneu do caminhão', 'em_espera', espera: 'esperando a oficina'),
      tarefa(5, 'Comprar pão', 'feito'),
    ],
  },
  'humor': {
    'hoje': '2026-12-03',
    'media_7': 3.6,
    'media_30': 3.4,
    'registros': [
      {'id': 3, 'quando': '2026-12-03T08:10:00-03:00', 'dia': '2026-12-03', 'nota': 4, 'texto': 'dormi bem'},
      {'id': 2, 'quando': '2026-12-02T21:30:00-03:00', 'dia': '2026-12-02', 'nota': 3, 'texto': ''},
      {'id': 1, 'quando': '2026-12-01T20:00:00-03:00', 'dia': '2026-12-01', 'nota': 2,
        'texto': 'dia puxado, muita coisa da Vitale ao mesmo tempo'},
    ],
  },
  'metas': {
    'hoje': '2026-12-03',
    'metas': [
      {'id': 1, 'titulo': 'Ler 12 livros', 'alvo': 12, 'unidade': 'livros', 'prazo': '2026-12-31',
        'situacao': 'ativa', 'progresso': 9, 'percentual': 75, 'dias_restantes': 28,
        'avancos': [{'quando': '2026-12-02T10:00:00-03:00', 'valor': 1, 'nota': 'terminei o terceiro'}]},
      {'id': 2, 'titulo': 'Guardar R\$ 5.000 de reserva', 'alvo': 5000, 'unidade': 'R\$', 'situacao': 'ativa',
        'progresso': 1500, 'percentual': 30},
      {'id': 3, 'titulo': 'Registrar a marca Brisa no INPI', 'situacao': 'ativa'},
    ],
  },
  'conversa': {
    'pensando': true,
    'mensagens': [
      {'de': 'voce', 'id': 'a', 'texto': 'anota ligar para o contador amanhã às 15h', 'quando': '2026-12-03T09:58:00-03:00',
        'via': 'celular'},
      {'de': 'maestro', 'texto': '✅ Anotado: ligar para o contador, amanhã 15:00.', 'quando': '2026-12-03T09:58:05-03:00'},
      {'de': 'voce', 'texto': 'quanto gastei esse mês?', 'quando': '2026-12-03T10:01:00-03:00', 'via': 'telegram'},
      {'de': 'maestro', 'texto': 'Dezembro até agora: R\$ 1.234,56 em 18 lançamentos. O maior foi mercado (R\$ 412,30).',
        'quando': '2026-12-03T10:01:04-03:00', 'via': 'telegram'},
      {'de': 'voce', 'id': 'b', 'texto': 'apaga os arquivos velhos da pasta de downloads', 'quando': '2026-12-03T10:05:00-03:00',
        'via': 'celular'},
      {'de': 'maestro', 'texto': '🔐 Este pedido precisa do seu OK. Aprove aqui ou no Telegram.',
        'quando': '2026-12-03T10:05:03-03:00', 'opcoes': [
          {'rotulo': '✅ Aprovar', 'texto': '/decidir a:REQ-20261203-0001:1:abcd1234'},
          {'rotulo': '❌ Negar', 'texto': '/decidir n:REQ-20261203-0001:1:abcd1234'},
        ]},
    ],
  },
};

http.Client nuvem() => MockClient((r) async {
      http.Response json(Object j, [int s = 200]) => http.Response.bytes(utf8.encode(jsonEncode(j)), s);
      if (r.url.path == '/auth/v1/token') {
        return json({'access_token': 'a', 'refresh_token': 'r', 'expires_in': 3600,
          'user': {'id': dono, 'email': 'alex@exemplo.com'}});
      }
      if (r.url.path == '/rest/v1/painel') {
        final so = r.url.queryParameters['chave'];
        return json([
          for (final e in painel.entries)
            if (so == null || so == 'eq.${e.key}') {'chave': e.key, 'dados': e.value, 'atualizado_em': '2026-12-03T13:00:00+00:00'},
        ]);
      }
      return http.Response('', 201);
    });

class Canal implements CanalCelular {
  Canal({this.ligada = true});

  final bool ligada;

  @override
  Future<String> pasta() async => '/nao-usada';
  @override
  Future<bool> leituraLigada() async => ligada;
  @override
  Future<void> abrirAjuste() async {}
  @override
  Future<List<String>> pendentes() async => const [];
  @override
  Future<void> confirmar(int quantas) async {}
}

Future<void> carregarFontes() async {
  final pasta = '${Platform.environment['FLUTTER_ROOT'] ?? r'C:\Users\SeuUsuario\dev\flutter'}'
      r'\bin\cache\artifacts\material_fonts';
  Future<ByteData> ler(String nome) async => ByteData.sublistView(await File('$pasta\\$nome').readAsBytes());
  await (FontLoader('Roboto')
        ..addFont(ler('roboto-regular.ttf'))
        ..addFont(ler('roboto-medium.ttf'))
        ..addFont(ler('roboto-bold.ttf'))
        ..addFont(ler('roboto-italic.ttf')))
      .load();
  await (FontLoader('MaterialIcons')..addFont(ler('materialicons-regular.otf'))).load();
}

Future<void> abrir(WidgetTester t, {bool logado = true, bool leitura = true, Size tamanho = const Size(360, 780)}) async {
  t.view.physicalSize = tamanho * 2;
  t.view.devicePixelRatio = 2;
  addTearDown(t.view.reset);
  final guarda = GuardaSessaoNaMemoria();
  if (logado) {
    guarda.s = const Sessao(acesso: 'a', renovar: 'r', expiraEm: 99999999999, dono: dono, email: 'alex@exemplo.com');
  }
  await t.pumpWidget(AppCelular(
    config: const ConfigNuvem(url: url, chavePublica: 'sb_publishable_x'),
    canal: Canal(ligada: leitura),
    cliente: nuvem(),
    guardaSessao: guarda,
    guardaPreferencias: GuardaNaMemoria(),
    aCada: null,
  ));
  await t.pumpAndSettle();
}

Future<void> aba(WidgetTester t, String nome) async {
  await t.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text(nome)));
  await t.pumpAndSettle();
}

Future<void> foto(WidgetTester t, String nome) async {
  expect(t.takeException(), isNull, reason: 'a tela $nome quebrou');
  await expectLater(find.byType(MaterialApp).first, matchesGoldenFile('fotos/$nome.png'));
}

void main() {
  setUpAll(carregarFontes);

  testWidgets('01 entrar', (t) async {
    await abrir(t, logado: false);
    await foto(t, '01_entrar');
  });

  testWidgets('02 quadro', (t) async {
    await abrir(t, leitura: false);
    await foto(t, '02_quadro');
    await t.tap(find.byKey(const ValueKey('escolher-em_espera')));
    await t.pumpAndSettle();
    await foto(t, '03_quadro_em_espera');
  });

  testWidgets('04 conversa', (t) async {
    await abrir(t);
    await aba(t, 'Conversa');
    await foto(t, '04_conversa');
  });

  testWidgets('05 humor', (t) async {
    await abrir(t);
    await aba(t, 'Humor');
    await foto(t, '05_humor');
  });

  testWidgets('06 metas', (t) async {
    await abrir(t);
    await aba(t, 'Metas');
    await foto(t, '06_metas');
  });

  testWidgets('07 personalizar', (t) async {
    await abrir(t);
    await aba(t, 'Ajustes');
    await foto(t, '07_personalizar');
  });

  testWidgets('08 celular pequeno (320 x 640)', (t) async {
    await abrir(t, tamanho: const Size(320, 640));
    await foto(t, '08_pequeno_quadro');
    await aba(t, 'Conversa');
    await foto(t, '09_pequeno_conversa');
  });
}
