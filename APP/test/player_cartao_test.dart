// 05/12/2026: o cartão "Tocando agora" (player do Spotify do PC) na coluna da direita.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'package:orquestria_app/main.dart';
import 'package:orquestria_app/porta.dart';
import 'package:orquestria_app/preferencias.dart';
import 'package:orquestria_app/visual/area_trabalho.dart';

import 'widget_test.dart' show FonteFalsa, quadro;

const _tocando = AgoraNoSpotify(estado: 'tocando', musica: 'Tempo Perdido', artista: 'Legião Urbana');

/// Cada leitura usa a próxima resposta (AgoraNoSpotify ou erro); a última se repete.
class PlayerFalso implements FontePlayer {
  PlayerFalso(this.respostas, {this.depoisDaTecla = _tocando});

  final List<Object> respostas;
  final AgoraNoSpotify depoisDaTecla;
  final teclas = <String>[];
  int leituras = 0;

  @override
  Future<AgoraNoSpotify> agoraNoSpotify() async {
    final r = respostas[leituras < respostas.length ? leituras : respostas.length - 1];
    leituras++;
    if (r is AgoraNoSpotify) return r;
    throw r;
  }

  @override
  Future<AgoraNoSpotify> apertarTecla(String tecla) async {
    teclas.add(tecla);
    return depoisDaTecla;
  }
}

class FonteComPlayer extends FonteFalsa implements FontePlayer {
  FonteComPlayer(super.respostas, this.player);

  final PlayerFalso player;

  @override
  Future<AgoraNoSpotify> agoraNoSpotify() => player.agoraNoSpotify();

  @override
  Future<AgoraNoSpotify> apertarTecla(String tecla) => player.apertarTecla(tecla);
}

Future<void> abrir(WidgetTester tester, PlayerFalso p) async {
  await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: SizedBox(width: 360, child: CartaoPlayer(player: p, aCada: const Duration(seconds: 1))))));
  await tester.pump();
  addTearDown(() => tester.pumpWidget(const SizedBox())); // para o relógio
}

IconData? _icone(WidgetTester tester, String chave) =>
    ((tester.widget(find.byKey(ValueKey(chave))) as IconButton).icon as Icon).icon;

bool _ligado(WidgetTester tester, String chave) => (tester.widget(find.byKey(ValueKey(chave))) as IconButton).onPressed != null;

void main() {
  testWidgets('tocando: mostra música e artista e o botão de pausar', (tester) async {
    await abrir(tester, PlayerFalso([_tocando]));
    expect(find.text('Tempo Perdido'), findsOneWidget);
    expect(find.text('Legião Urbana'), findsOneWidget);
    expect(_icone(tester, 'player-play'), Icons.pause_rounded);
  });

  testWidgets('pausado: mostra a última música lida com "pausado" e o botão de tocar', (tester) async {
    await abrir(tester, PlayerFalso([_tocando, const AgoraNoSpotify(estado: 'parado')]));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump();
    expect(find.text('Tempo Perdido'), findsOneWidget);
    expect(find.textContaining('pausado'), findsOneWidget);
    expect(_icone(tester, 'player-play'), Icons.play_arrow_rounded);
  });

  testWidgets('fechado: "Spotify fechado" e botões apagados', (tester) async {
    await abrir(tester, PlayerFalso([const AgoraNoSpotify(estado: 'fechado')]));
    expect(find.text('Spotify fechado'), findsOneWidget);
    for (final k in ['player-anterior', 'player-play', 'player-proxima']) {
      expect(_ligado(tester, k), isFalse);
    }
  });

  testWidgets('porta fora do ar: "Player indisponível", e volta sozinho', (tester) async {
    final p = PlayerFalso([const PortaErro('desligada', 'caiu'), _tocando]);
    await abrir(tester, p);
    expect(find.text('Player indisponível'), findsOneWidget);
    expect(find.text('Tempo Perdido'), findsNothing);
    await tester.pump(const Duration(seconds: 1));
    await tester.pump();
    expect(find.text('Tempo Perdido'), findsOneWidget);
    expect(find.text('Player indisponível'), findsNothing);
  });

  testWidgets('porta desatualizada: mostra a frase da porta (religar), não "não respondeu"', (tester) async {
    await abrir(tester, PlayerFalso([const PortaErro('desatualizada', 'Religue a porta ("main.py porta").')]));
    expect(find.text('Player indisponível'), findsOneWidget);
    expect(find.text('Religue a porta ("main.py porta").'), findsOneWidget);
  });

  testWidgets('próxima aperta a tecla e mostra na hora a música nova', (tester) async {
    final p = PlayerFalso([_tocando],
        depoisDaTecla: const AgoraNoSpotify(estado: 'tocando', musica: 'Bohemian Rhapsody', artista: 'Queen'));
    await abrir(tester, p);
    await tester.tap(find.byKey(const ValueKey('player-proxima')));
    await tester.pump();
    expect(p.teclas, ['proxima']);
    expect(find.text('Bohemian Rhapsody'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('player-anterior')));
    await tester.tap(find.byKey(const ValueKey('player-play')));
    await tester.pump();
    expect(p.teclas, ['proxima', 'anterior', 'play_pause']);
  });

  Future<void> abrirArea(WidgetTester tester, FonteFalsa fonte) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(OrquestriaApp(
        fonte: fonte,
        atualizarACada: null,
        guarda: GuardaNaMemoria(const Preferencias(carrossel: false)),
        areaDeTrabalho: true));
    await tester.pumpAndSettle();
  }

  testWidgets('na área de trabalho: cartão abaixo de Agentes só com a porta do motor', (tester) async {
    await abrirArea(tester, FonteComPlayer([quadro], PlayerFalso([_tocando])));
    expect(find.byKey(const ValueKey('cartao-player')), findsOneWidget);
    expect(find.text('Tempo Perdido'), findsOneWidget);
    final agentes = tester.getTopLeft(find.text('Agentes em Atividade')).dy;
    expect(tester.getTopLeft(find.byKey(const ValueKey('cartao-player'))).dy, greaterThan(agentes));
  });

  testWidgets('fonte sem player (nuvem, testes): sem cartão', (tester) async {
    await abrirArea(tester, FonteFalsa([quadro]));
    expect(find.byKey(const ValueKey('cartao-player')), findsNothing);
  });
}
