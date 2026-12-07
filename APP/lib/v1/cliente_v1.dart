// F4, Tarefa 2: o cliente da API v1 do servidor (F3). O app é só tela: nenhuma regra de segurança fica aqui.
// - Toda rota (menos /vivo) leva "Authorization: Bearer <passe do login>".
// - 401 login_vencido: renova o passe UMA vez e repete com o mesmo corpo e a mesma Idempotency-Key.
// - Nunca manda "dono" nem "espaco": o servidor tira o dono do login.
// - Erro vira ErroApiV1 com a frase do servidor ({"erro": frase, "codigo": slug}) ou a frase pronta do app.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:http/http.dart' as http;

import 'modelos_v1.dart';

final _sorteio = Random.secure();

/// Uma chave nova por gesto (o servidor faz uma vez só se o mesmo pedido chegar duas vezes).
String chaveNova() => [for (var i = 0; i < 16; i++) _sorteio.nextInt(256).toRadixString(16).padLeft(2, '0')].join();

class ClienteApiV1 {
  ClienteApiV1({
    required this.base,
    required this.transporte,
    required this.passe,
    required this.renovarPasse,
    this.aoPerderLogin,
  });

  final Uri base; // ex.: https://SEU-SERVIDOR.up.railway.app (sem /v1)
  final http.Client transporte;
  final Future<String> Function() passe;
  final Future<String> Function() renovarPasse;
  final void Function()? aoPerderLogin;

  Uri _url(String caminho, [Map<String, String>? consulta]) {
    final b = base.toString().endsWith('/') ? base.toString().substring(0, base.toString().length - 1) : '$base';
    final u = Uri.parse('$b/v1$caminho');
    return consulta == null || consulta.isEmpty ? u : u.replace(queryParameters: consulta);
  }

  static Object? _json(http.Response r) {
    try {
      return r.bodyBytes.isEmpty ? null : jsonDecode(utf8.decode(r.bodyBytes));
    } catch (_) {
      return null;
    }
  }

  ErroApiV1 _erro(http.Response r) {
    final j = _json(r);
    String? codigo, frase;
    if (j is Map<String, dynamic>) {
      codigo = j['codigo'] is String ? j['codigo'] as String : null;
      frase = j['erro'] is String ? j['erro'] as String : null;
    }
    codigo ??= switch (r.statusCode) {
      400 => 'entrada_invalida',
      401 => 'sem_login',
      403 => 'sem_permissao',
      404 => 'nao_existe',
      409 => 'ja_decidido',
      429 => 'devagar',
      501 => 'ainda_nao',
      503 => 'banco_indisponivel',
      _ => 'resposta',
    };
    return ErroApiV1.de(codigo, frase);
  }

  Future<http.Response> _enviar(String metodo, Uri url, {Object? corpo, String? chave, bool repetiu = false}) async {
    final passeAtual = repetiu ? await renovarPasse() : await passe();
    final cab = <String, String>{'Authorization': 'Bearer $passeAtual'};
    if (corpo != null) cab['Content-Type'] = 'application/json';
    if (chave != null) cab['Idempotency-Key'] = chave;
    final http.Response r;
    try {
      final req = http.Request(metodo, url)..headers.addAll(cab);
      if (corpo != null) req.body = jsonEncode(corpo);
      r = await http.Response.fromStream(await transporte.send(req)).timeout(const Duration(seconds: 20));
    } on SocketException {
      throw ErroApiV1.de('sem_rede');
    } on http.ClientException {
      throw ErroApiV1.de('sem_rede');
    } on TimeoutException {
      throw ErroApiV1.de('sem_rede');
    } on HandshakeException {
      throw ErroApiV1.de('sem_rede');
    }
    if (r.statusCode == 401) {
      final e = _erro(r);
      if (e.codigo == 'login_vencido' && !repetiu) {
        return _enviar(metodo, url, corpo: corpo, chave: chave, repetiu: true);
      }
      aoPerderLogin?.call();
      throw e;
    }
    return r;
  }

  Future<Object?> _pedir(String metodo, String caminho,
      {Object? corpo, String? chave, Map<String, String>? consulta, Set<int> ok = const {200}}) async {
    final r = await _enviar(metodo, _url(caminho, consulta), corpo: corpo, chave: chave);
    if (!ok.contains(r.statusCode)) throw _erro(r);
    return _json(r);
  }

  Map<String, dynamic> _mapa(Object? j) => j is Map<String, dynamic> ? j : throw ErroApiV1.de('resposta');
  List<Map<String, dynamic>> _lista(Object? j) =>
      j is List ? [for (final x in j) if (x is Map<String, dynamic>) x] : throw ErroApiV1.de('resposta');

  Future<Eu> eu() async => Eu.deJson(_mapa(await _pedir('GET', '/eu')));

  /// Fala com o Secretário. `chave` vazia = gesto novo; repetição automática usa a mesma.
  Future<String> mandarMensagem(String texto, {String? chave}) async {
    final j = _mapa(await _pedir('POST', '/mensagens', corpo: {'texto': texto}, chave: chave ?? chaveNova(),
        ok: const {200, 202}));
    final id = j['request_id'];
    if (id is! String || id.isEmpty) throw ErroApiV1.de('resposta');
    return id;
  }

  Future<List<PedidoResumo>> pedidos({String? status, int limite = 50}) async => [
        for (final x in _lista(await _pedir('GET', '/pedidos',
            consulta: {'status': ?status, 'limite': '${limite.clamp(1, 100)}'})))
          PedidoResumo.deJson(x)
      ];

  Future<PedidoDetalhe> pedido(String id) async =>
      PedidoDetalhe.deJson(_mapa(await _pedir('GET', '/pedidos/${Uri.encodeComponent(id)}')));

  Future<PedidoResumo> aprovar(String id) async =>
      PedidoResumo.deJson(_mapa(await _pedir('POST', '/pedidos/${Uri.encodeComponent(id)}/aprovar', corpo: {})));

  Future<PedidoResumo> recusar(String id, {String motivo = ''}) async => PedidoResumo.deJson(_mapa(await _pedir(
      'POST', '/pedidos/${Uri.encodeComponent(id)}/recusar',
      corpo: {if (motivo.trim().isNotEmpty) 'motivo': motivo.trim().substring(0, min(300, motivo.trim().length))})));

  Future<List<Atividade>> atividades({int limite = 50, int? antesDeId}) async => [
        for (final x in _lista(await _pedir('GET', '/atividades',
            consulta: {'limite': '${limite.clamp(1, 100)}', if (antesDeId != null) 'antes_de_id': '$antesDeId'})))
          Atividade.deJson(x)
      ];

  Future<AtividadeDetalhe> detalhesAtividade(int id) async =>
      AtividadeDetalhe.deJson(_mapa(await _pedir('GET', '/atividades/$id/detalhes')));

  Future<void> cadastrarDispositivo(String token) async {
    await _pedir('PUT', '/dispositivos', corpo: {'token': token}, ok: const {200, 204});
  }

  Future<void> descadastrarDispositivo(String token) async {
    await _pedir('DELETE', '/dispositivos', corpo: {'token': token}, ok: const {200, 204});
  }

  Future<PcCadastrado> cadastrarPC(String nome) async => PcCadastrado.deJson(
      _mapa(await _pedir('POST', '/pcs', corpo: {'nome': nome.substring(0, min(60, nome.length))})));

  Future<PcCadastrado> permitirPC(String pcId, bool permitido) async => PcCadastrado.deJson(_mapa(
      await _pedir('PUT', '/pcs/${Uri.encodeComponent(pcId)}/permissao', corpo: {'permitido': permitido})));

  /// null = nada para fazer agora.
  Future<TrabalhoPC?> buscarTrabalho(String pcId) async {
    final j = await _pedir('GET', '/pcs/${Uri.encodeComponent(pcId)}/trabalho', ok: const {200, 204});
    return j is Map<String, dynamic> ? TrabalhoPC.deJson(j) : null;
  }

  Future<void> devolverResultado(String pcId, int id, {required bool ok, required String resumo}) async {
    await _pedir('POST', '/pcs/${Uri.encodeComponent(pcId)}/trabalho/$id/resultado',
        corpo: {'ok': ok, 'resumo': resumo.substring(0, min(500, resumo.length)), 'detalhes': <String, dynamic>{}},
        ok: const {200, 204});
  }

  /// F7: as contas Google e Spotify ligadas a este usuário (sem token nenhum).
  Future<List<Conexao>> conexoes() async =>
      [for (final x in _lista(await _pedir('GET', '/integracoes'))) Conexao.deJson(x)];

  /// F7: o link da página do Google/Spotify onde a pessoa autoriza. Abre no navegador.
  Future<Uri> linkParaConectar(String provedor) async {
    final j = _mapa(await _pedir('POST', '/integracoes/${Uri.encodeComponent(provedor)}/conectar', corpo: {}));
    final u = Uri.tryParse(j['url'] is String ? j['url'] as String : '');
    if (u == null || u.scheme != 'https') throw ErroApiV1.de('resposta');
    return u;
  }

  Future<void> desconectar(String provedor) async {
    await _pedir('DELETE', '/integracoes/${Uri.encodeComponent(provedor)}', ok: const {200, 204});
  }

  /// Rotas da F5 (lembretes, contas, compras). 501 = "Em breve".
  Future<List<ItemLista>> lista(String qual) async =>
      [for (final x in _lista(await _pedir('GET', '/$qual'))) ItemLista.deJson(x)];

  // ---- Aprendizado da noite (05/12/2026). 503 aprendizado_indisponivel = o servidor ainda não ligou.
  List<Map<String, dynamic>> _campo(Object? j, String nome) => _lista(_mapa(j)[nome]);

  Future<List<Sugestao>> sugestoes({String situacao = 'pendente'}) async => [
        for (final x in _campo(await _pedir('GET', '/aprendizado', consulta: {'situacao': situacao}), 'propostas'))
          Sugestao.deJson(x)
      ];

  Future<void> decidirSugestao(int id, {required bool aprovar}) async {
    await _pedir('POST', '/aprendizado/$id', corpo: {'aprovar': aprovar});
  }

  /// Desliga uma iniciativa que a pessoa tinha aprovado.
  Future<void> pararIniciativa(int id) async {
    await _pedir('POST', '/aprendizado/$id/parar', corpo: {});
  }

  /// O que o sistema entendeu do jeito da pessoa. null = nada ainda.
  Future<String?> perfilAprendido() async {
    final p = _mapa(await _pedir('GET', '/aprendizado/perfil'))['perfil'];
    return p is String && p.trim().isNotEmpty ? p : null;
  }

  Future<void> esquecerPerfil() async {
    await _pedir('DELETE', '/aprendizado/perfil');
  }

  Future<List<Atalho>> atalhos() async =>
      [for (final x in _campo(await _pedir('GET', '/aprendizado/presets'), 'presets')) Atalho.deJson(x)];

  Future<void> tirarAtalho(int id) async {
    await _pedir('DELETE', '/aprendizado/presets/$id');
  }

  /// Só o administrador (os outros recebem 403 sem_permissao).
  Future<List<Licao>> licoes({String situacao = 'pendente'}) async => [
        for (final x in _campo(await _pedir('GET', '/aprendizado/licoes', consulta: {'situacao': situacao}), 'licoes'))
          Licao.deJson(x)
      ];

  Future<void> decidirLicao(int id, {required bool aprovar}) async {
    await _pedir('POST', '/aprendizado/licoes/$id', corpo: {'aprovar': aprovar});
  }
}
