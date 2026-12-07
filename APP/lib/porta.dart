// Conversa com a porta do motor (main.py porta), só neste PC.
// A senha muda toda vez que a porta liga, então é lida do arquivo a cada busca (nunca fica guardada no app).
// Ler é GET; toda mudança (mover cartão, registrar humor, metas) é um POST que vira PEDIDO para o motor.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter/widgets.dart' show State;
import 'package:http/http.dart' as http;

import 'agenda.dart';
import 'modelos.dart';

/// Erro já com a frase para mostrar na tela.
class PortaErro implements Exception {
  const PortaErro(this.tipo, this.mensagem);

  final String tipo; // desligada, sem_senha, senha, resposta, recusado, desatualizada
  final String mensagem;

  @override
  String toString() => mensagem;
}

/// O que o Spotify deste PC está tocando (lido do título da janela pela porta do motor).
class AgoraNoSpotify {
  const AgoraNoSpotify({this.estado = 'desconhecido', this.musica = '', this.artista = ''});

  factory AgoraNoSpotify.deJson(Map<String, dynamic> j) => AgoraNoSpotify(
      estado: j['estado'] is String && (j['estado'] as String).isNotEmpty ? j['estado'] as String : 'desconhecido',
      musica: j['musica'] is String ? j['musica'] as String : '',
      artista: j['artista'] is String ? j['artista'] as String : '');

  final String estado; // tocando, parado, fechado, desconhecido
  final String musica;
  final String artista;
}

/// O player do cartão "Tocando agora" (05/12/2026). Só a porta do motor do PC tem: a fonte da nuvem e os falsos dos
/// testes não implementam, e aí o cartão não aparece.
abstract class FontePlayer {
  Future<AgoraNoSpotify> agoraNoSpotify();

  /// 'play_pause', 'proxima' ou 'anterior'. Devolve o que ficou tocando logo depois.
  Future<AgoraNoSpotify> apertarTecla(String tecla);
}

/// De onde os dados vêm. Nos testes, entra uma fonte falsa.
abstract class FonteTarefas {
  Future<Quadro> buscar();

  /// Pede ao motor para levar a tarefa para outra coluna. Quem muda a lista é o motor (pedido, permissão, prova).
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''});

  /// O humor dos últimos 30 dias, com as médias calculadas pelo motor.
  Future<Humor> buscarHumor();

  /// Pede ao motor para registrar o humor (1 a 5) com uma frase opcional.
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''});

  /// As metas, com progresso e prazo calculados pelo motor.
  Future<Metas> buscarMetas();

  /// Pede ao motor para criar uma meta. Sem alvo = meta de "feita ou não"; prazo em AAAA-MM-DD ou vazio.
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''});

  /// Pede ao motor para somar (ou, com valor negativo, corrigir) o progresso de uma meta.
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''});

  /// Pede ao motor para concluir, arquivar ou reabrir (situacao = 'ativa') uma meta. Nada é apagado.
  Future<ResultadoMover> mudarMeta(int id, String situacao);

  /// O chat (a mesma conversa do Telegram): as últimas 25 trocas.
  Future<Conversa> buscarConversa();

  /// Manda uma mensagem ao Secretário. `id` é do app: a mensagem aparece "enviando…" até voltar com a resposta.
  /// Devolve o id com que ela vai aparecer na conversa.
  Future<String> mandarMensagem(String texto, String id);
}

final _sorteio = Random.secure();

/// Uma chave nova a cada gesto: se o mesmo pedido chegar duas vezes, o motor faz uma vez só.
String novaChave() => [for (var i = 0; i < 16; i++) _sorteio.nextInt(256).toRadixString(16).padLeft(2, '0')].join();

String arquivoSenhaPadrao() {
  final casa = Platform.environment['USERPROFILE'] ?? Platform.environment['HOME'] ?? '.';
  return '$casa${Platform.pathSeparator}.orquestria${Platform.pathSeparator}api${Platform.pathSeparator}senha';
}

class PortaDoMotor implements FonteTarefas, FontePlayer, FonteAgenda {
  PortaDoMotor({http.Client? cliente, String? arquivoSenha, this.endereco = 'http://127.0.0.1:8766'})
      : _cliente = cliente ?? http.Client(),
        _arquivoSenha = arquivoSenha ?? arquivoSenhaPadrao();

  final http.Client _cliente;
  final String _arquivoSenha;
  final String endereco;

  static const _desligada = PortaErro('desligada',
      'A porta do motor está desligada. Ligue com "main.py porta" na pasta SECRETARIO_ENGINE e tente de novo.');
  static const _senhaRecusada =
      PortaErro('senha', 'A porta recusou a senha. Se ela acabou de religar, tente de novo.');
  static const _desatualizada = PortaErro('desatualizada',
      'A porta do motor está desatualizada e ainda não conhece esta função. Religue a porta ("main.py porta").');

  Future<String> _senha() async {
    try {
      final s = (await File(_arquivoSenha).readAsString()).trim();
      if (s.isNotEmpty) return s;
    } on FileSystemException {
      // cai no erro abaixo
    }
    throw const PortaErro('sem_senha', 'Não achei a senha da porta. Ligue a porta do motor ("main.py porta") uma vez.');
  }

  static Map<String, dynamic>? _json(http.Response r) {
    try {
      return jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
    } catch (_) {
      return null;
    }
  }

  /// Porta antiga (sem a rota): o FastAPI responde em inglês.
  static bool _rotaNaoExiste(http.Response r, Map<String, dynamic>? corpo) =>
      r.statusCode == 405 || (r.statusCode == 404 && corpo?['detail'] == 'Not Found');

  Future<Map<String, dynamic>> _ler(String caminho) async {
    final senha = await _senha();
    final http.Response r;
    try {
      r = await _cliente
          .get(Uri.parse('$endereco$caminho'), headers: {'Authorization': 'Bearer $senha'})
          .timeout(const Duration(seconds: 5));
    } on SocketException {
      throw _desligada;
    } on http.ClientException {
      throw _desligada;
    } on TimeoutException {
      throw _desligada;
    }
    final corpo = _json(r);
    if (r.statusCode == 401) throw _senhaRecusada;
    if (_rotaNaoExiste(r, corpo)) throw _desatualizada;
    if (r.statusCode != 200) {
      final d = corpo?['detail'];
      if (d is String && d.isNotEmpty) throw PortaErro('recusado', d);
      throw PortaErro('resposta', 'A porta respondeu com erro (${r.statusCode}).');
    }
    if (corpo == null) throw const PortaErro('resposta', 'A porta mandou uma resposta que eu não entendi.');
    return corpo;
  }

  Future<ResultadoMover> _pedir(String caminho, Map<String, dynamic> dados) async {
    final senha = await _senha();
    final http.Response r;
    try {
      r = await _cliente
          .post(Uri.parse('$endereco$caminho'),
              headers: {'Authorization': 'Bearer $senha', 'Content-Type': 'application/json'},
              body: jsonEncode({...dados, 'chave': novaChave()}))
          .timeout(const Duration(seconds: 20)); // a porta espera o motor até 10 s
    } on SocketException {
      throw _desligada;
    } on http.ClientException {
      throw _desligada;
    } on TimeoutException {
      throw const PortaErro('desligada', 'O motor demorou para responder. A tela vai se atualizar sozinha.');
    }
    final corpo = _json(r);
    if (r.statusCode == 401) throw _senhaRecusada;
    if (r.statusCode == 200 && corpo != null) return ResultadoMover.deJson(corpo);
    if (_rotaNaoExiste(r, corpo)) throw _desatualizada;
    final motivoDaPorta = corpo?['detail'];
    if (motivoDaPorta is String && motivoDaPorta.isNotEmpty) throw PortaErro('recusado', motivoDaPorta);
    throw PortaErro('resposta', 'A porta respondeu com erro (${r.statusCode}).');
  }

  @override
  Future<AgoraNoSpotify> agoraNoSpotify() async => AgoraNoSpotify.deJson(await _ler('/spotify/agora'));

  /// A tecla vai direto (sem pedido na fila, sem chave): a porta recusa campo a mais.
  @override
  Future<AgoraNoSpotify> apertarTecla(String tecla) async {
    final senha = await _senha();
    final http.Response r;
    try {
      r = await _cliente
          .post(Uri.parse('$endereco/spotify/tecla'),
              headers: {'Authorization': 'Bearer $senha', 'Content-Type': 'application/json'},
              body: jsonEncode({'tecla': tecla}))
          .timeout(const Duration(seconds: 3));
    } on SocketException {
      throw _desligada;
    } on http.ClientException {
      throw _desligada;
    } on TimeoutException {
      throw _desligada;
    }
    final corpo = _json(r);
    if (r.statusCode == 401) throw _senhaRecusada;
    if (r.statusCode == 200 && corpo != null) return AgoraNoSpotify.deJson(corpo);
    if (_rotaNaoExiste(r, corpo)) throw _desatualizada;
    throw PortaErro('resposta', 'A porta respondeu com erro (${r.statusCode}).');
  }

  @override
  Future<Agenda> buscarAgenda(String de, int dias) async {
    final j = await _ler('/agenda?de=${Uri.encodeQueryComponent(de)}&dias=$dias');
    try {
      return Agenda.deJson(j);
    } catch (_) {
      throw const PortaErro('resposta', 'A porta mandou uma resposta que eu não entendi.');
    }
  }

  @override
  Future<ResultadoMover> criarCompromisso(String titulo, String dia, {String hora = ''}) =>
      _pedir('/agenda', {'titulo': titulo, 'dia': dia, 'hora': hora});

  @override
  Future<Quadro> buscar() async {
    final j = await _ler('/tarefas');
    try {
      return Quadro.deJson(j);
    } catch (_) {
      throw const PortaErro('resposta', 'A porta mandou uma resposta que eu não entendi.');
    }
  }

  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) =>
      _pedir('/tarefas/$id/mover', {'coluna': coluna, if (motivo.trim().isNotEmpty) 'motivo': motivo.trim()});

  @override
  Future<Humor> buscarHumor() async {
    final j = await _ler('/humor');
    try {
      return Humor.deJson(j);
    } catch (_) {
      throw const PortaErro('resposta', 'A porta mandou uma resposta que eu não entendi.');
    }
  }

  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) =>
      _pedir('/humor', {'nota': nota, if (texto.trim().isNotEmpty) 'texto': texto.trim()});

  @override
  Future<Metas> buscarMetas() async {
    final j = await _ler('/metas');
    try {
      return Metas.deJson(j);
    } catch (_) {
      throw const PortaErro('resposta', 'A porta mandou uma resposta que eu não entendi.');
    }
  }

  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) =>
      _pedir('/metas', {
        'titulo': titulo.trim(),
        'alvo': ?alvo,
        if (alvo != null && unidade.trim().isNotEmpty) 'unidade': unidade.trim(),
        if (prazo.isNotEmpty) 'prazo': prazo,
      });

  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) =>
      _pedir('/metas/$id/avancar', {'valor': valor, if (nota.trim().isNotEmpty) 'nota': nota.trim()});

  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) => _pedir('/metas/$id/situacao', {'situacao': situacao});

  @override
  Future<Conversa> buscarConversa() async {
    final j = await _ler('/conversa');
    try {
      return Conversa.deJson(j);
    } catch (_) {
      throw const PortaErro('resposta', 'A porta mandou uma resposta que eu não entendi.');
    }
  }

  @override
  Future<String> mandarMensagem(String texto, String id) async {
    final senha = await _senha();
    final http.Response r;
    try {
      r = await _cliente
          .post(Uri.parse('$endereco/conversa'),
              headers: {'Authorization': 'Bearer $senha', 'Content-Type': 'application/json'},
              body: jsonEncode({'texto': texto, 'chave': id}))
          .timeout(const Duration(seconds: 10));
    } on SocketException {
      throw _desligada;
    } on http.ClientException {
      throw _desligada;
    } on TimeoutException {
      throw _desligada;
    }
    final corpo = _json(r);
    if (r.statusCode == 401) throw _senhaRecusada;
    if (r.statusCode == 200) return id;
    if (_rotaNaoExiste(r, corpo)) throw _desatualizada;
    final d = corpo?['detail'];
    if (d is String && d.isNotEmpty) throw PortaErro('recusado', d);
    throw PortaErro('resposta', 'A porta respondeu com erro (${r.statusCode}).');
  }
}

/// Pedido aceito mas ainda a caminho (motor ocupado ou, no celular, esperando o PC buscar na nuvem):
/// a tela busca de novo daqui a 8 s e 20 s, em vez de esperar a rodada normal de 30 s.
void atualizarDepois(State tela, Future<void> Function() atualizar) {
  for (final s in const [8, 20]) {
    Timer(Duration(seconds: s), () {
      if (tela.mounted) atualizar();
    });
  }
}
