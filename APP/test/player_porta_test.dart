// 05/12/2026: o player do Spotify do PC pela porta do motor (título da janela + tecla de mídia).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:orquestria_app/porta.dart';

http.Response _json(Object corpo, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), status,
    headers: {'content-type': 'application/json; charset=utf-8'});

void main() {
  late Directory pasta;
  late String arquivoSenha;

  setUp(() {
    pasta = Directory.systemTemp.createTempSync('player_test');
    arquivoSenha = '${pasta.path}${Platform.pathSeparator}senha';
    File(arquivoSenha).writeAsStringSync('senha-certa\n');
  });
  tearDown(() => pasta.deleteSync(recursive: true));

  PortaDoMotor porta(MockClient c) => PortaDoMotor(cliente: c, arquivoSenha: arquivoSenha);

  test('AgoraNoSpotify.deJson com e sem campos', () {
    final a = AgoraNoSpotify.deJson({'estado': 'tocando', 'musica': 'Tempo Perdido', 'artista': 'Legião Urbana'});
    expect([a.estado, a.musica, a.artista], ['tocando', 'Tempo Perdido', 'Legião Urbana']);
    final b = AgoraNoSpotify.deJson({});
    expect([b.estado, b.musica, b.artista], ['desconhecido', '', '']);
  });

  test('a PortaDoMotor é um FontePlayer e lê /spotify/agora com a senha', () async {
    late http.Request pedido;
    final FontePlayer p = porta(MockClient((r) async {
      pedido = r;
      return _json({'estado': 'tocando', 'musica': 'Evidências', 'artista': 'Chitãozinho & Xororó'});
    }));
    final a = await p.agoraNoSpotify();
    expect(pedido.method, 'GET');
    expect(pedido.url.toString(), 'http://127.0.0.1:8766/spotify/agora');
    expect(pedido.headers['Authorization'], 'Bearer senha-certa');
    expect(a.musica, 'Evidências');
  });

  test('apertarTecla manda POST /spotify/tecla só com a tecla e devolve o agora', () async {
    late http.Request pedido;
    final a = await porta(MockClient((r) async {
      pedido = r;
      return _json({'estado': 'tocando', 'musica': 'Bohemian Rhapsody', 'artista': 'Queen'});
    })).apertarTecla('proxima');
    expect(pedido.method, 'POST');
    expect(pedido.url.path, '/spotify/tecla');
    expect(pedido.headers['Authorization'], 'Bearer senha-certa');
    expect(jsonDecode(pedido.body), {'tecla': 'proxima'});
    expect(a.artista, 'Queen');
  });

  test('erro da porta vira PortaErro', () async {
    expect(porta(MockClient((r) async => _json({'detail': 'x'}, 500))).apertarTecla('proxima'),
        throwsA(isA<PortaErro>()));
    expect(porta(MockClient((r) async => throw const SocketException('caiu'))).agoraNoSpotify(),
        throwsA(isA<PortaErro>()));
  });
}
