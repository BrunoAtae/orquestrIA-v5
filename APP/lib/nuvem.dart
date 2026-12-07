// App do celular (P-56, Fase 5, 03/12/2026): conversa com o Supabase, nunca com o PC direto.
//
//   Celular ──(login)──> Supabase Auth          e-mail e senha da SUA conta; fica guardado só o "passe" (token)
//   Celular <──────────── painel                 quadro, humor, metas e finanças que o PC publicou (só leitura)
//   Celular ────────────> caixa_entrada          notificação de banco; o PC busca, vira gasto e APAGA o texto
//
// A chave usada aqui é a PÚBLICA (sb_publishable_...): sozinha ela não abre nada, quem protege os dados é o login
// e as regras (RLS) das tabelas. A chave secreta continua só no PC.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import 'modelos.dart';
import 'porta.dart';

/// Endereço e chave pública, postos na hora de montar o .apk (--dart-define-from-file=nuvem.json).
class ConfigNuvem {
  const ConfigNuvem({required this.url, required this.chavePublica});

  factory ConfigNuvem.doApk() => const ConfigNuvem(
        url: String.fromEnvironment('SUPABASE_URL'),
        chavePublica: String.fromEnvironment('SUPABASE_CHAVE_PUBLICA'),
      );

  final String url;
  final String chavePublica;

  /// O que falta para funcionar ('' = nada).
  String get falta {
    if (!RegExp(r'^https://[a-z0-9]{20}\.supabase\.co$').hasMatch(url)) {
      return 'Este app foi montado sem o endereço da nuvem (SUPABASE_URL).';
    }
    if (chavePublica.isEmpty) return 'Este app foi montado sem a chave pública da nuvem.';
    if (chavePublica.startsWith('sb_secret_')) {
      return 'Este app foi montado com a chave SECRETA. Ela nunca vai no celular: troque pela pública.';
    }
    return '';
  }
}

/// O "passe" do login. A senha nunca é guardada.
class Sessao {
  const Sessao({required this.acesso, required this.renovar, required this.expiraEm, required this.dono, this.email = ''});

  final String acesso;
  final String renovar;
  final int expiraEm; // segundos desde 1970
  final String dono;
  final String email;

  Map<String, dynamic> json() =>
      {'acesso': acesso, 'renovar': renovar, 'expira_em': expiraEm, 'dono': dono, 'email': email};

  static Sessao? deJson(Object? j) {
    if (j is! Map) return null;
    final a = j['acesso'], r = j['renovar'], e = j['expira_em'], d = j['dono'];
    if (a is! String || r is! String || e is! int || d is! String || a.isEmpty || r.isEmpty) return null;
    return Sessao(acesso: a, renovar: r, expiraEm: e, dono: d, email: (j['email'] as String?) ?? '');
  }

  /// Resposta do Supabase Auth (/token) -> sessão.
  static Sessao? deAuth(Map<String, dynamic> j, int agora) {
    final a = j['access_token'], r = j['refresh_token'], user = j['user'];
    if (a is! String || r is! String || user is! Map || user['id'] is! String) return null;
    final expira = j['expires_at'] is int ? j['expires_at'] as int : agora + ((j['expires_in'] as int?) ?? 3600);
    return Sessao(acesso: a, renovar: r, expiraEm: expira, dono: user['id'] as String, email: (user['email'] as String?) ?? '');
  }
}

abstract class GuardaSessao {
  Future<Sessao?> ler();
  Future<void> gravar(Sessao? s); // null = apagar (sair)
}

class GuardaSessaoNaMemoria implements GuardaSessao {
  Sessao? s;

  @override
  Future<Sessao?> ler() async => s;

  @override
  Future<void> gravar(Sessao? nova) async => s = nova;
}

/// Na pasta particular do app (outros apps não leem).
class GuardaSessaoNoArquivo implements GuardaSessao {
  GuardaSessaoNoArquivo(this.arquivo);

  final String arquivo;

  @override
  Future<Sessao?> ler() async {
    try {
      return Sessao.deJson(jsonDecode(await File(arquivo).readAsString()));
    } catch (_) {
      return null;
    }
  }

  @override
  Future<void> gravar(Sessao? s) async {
    final f = File(arquivo);
    if (s == null) {
      if (await f.exists()) await f.delete();
      return;
    }
    final tmp = File('$arquivo.tmp');
    await tmp.writeAsString(jsonEncode(s.json()), flush: true);
    await tmp.rename(arquivo);
  }
}

/// Login, renovação do passe e as duas tabelas.
class ClienteNuvem {
  ClienteNuvem(this.config, this.guarda, {http.Client? cliente, int Function()? agora})
      : _http = cliente ?? http.Client(),
        _agora = agora ?? (() => DateTime.now().millisecondsSinceEpoch ~/ 1000);

  final ConfigNuvem config;
  final GuardaSessao guarda;
  final http.Client _http;
  final int Function() _agora;
  Sessao? _sessao;
  Future<Sessao>? _renovando;

  /// Chamado quando o passe não vale mais (precisa entrar de novo).
  void Function()? aoPerderSessao;

  Sessao? get sessao => _sessao;

  static const _semRede = PortaErro('desligada', 'Sem internet agora. A tela tenta de novo sozinha.');
  static const _perdeu = PortaErro('sessao', 'O login venceu. Entre de novo com seu e-mail e senha.');

  Future<Sessao?> carregar() async => _sessao = await guarda.ler();

  Future<http.Response> _enviar(Future<http.Response> Function() fazer) async {
    try {
      return await fazer().timeout(const Duration(seconds: 15));
    } on SocketException {
      throw _semRede;
    } on http.ClientException {
      throw _semRede;
    } on TimeoutException {
      throw _semRede;
    } on HandshakeException {
      throw _semRede;
    }
  }

  static Map<String, dynamic>? _json(http.Response r) {
    try {
      final j = jsonDecode(utf8.decode(r.bodyBytes));
      return j is Map<String, dynamic> ? j : null;
    } catch (_) {
      return null;
    }
  }

  Future<Sessao> _token(String tipo, Map<String, String> corpo) async {
    final r = await _enviar(() => _http.post(Uri.parse('${config.url}/auth/v1/token?grant_type=$tipo'),
        headers: {'apikey': config.chavePublica, 'Content-Type': 'application/json'}, body: jsonEncode(corpo)));
    final j = _json(r);
    if (r.statusCode == 200 && j != null) {
      final s = Sessao.deAuth(j, _agora());
      if (s != null) return s;
    }
    if (r.statusCode == 400 || r.statusCode == 401 || r.statusCode == 403) {
      throw PortaErro('recusado', tipo == 'password' ? 'E-mail ou senha não conferem.' : _perdeu.mensagem);
    }
    if (r.statusCode == 429) throw const PortaErro('recusado', 'Muitas tentativas. Espere um pouco e tente de novo.');
    throw PortaErro('resposta', 'A nuvem respondeu com erro (${r.statusCode}).');
  }

  /// Entra com e-mail e senha. A senha vai só para o Supabase e não fica guardada.
  Future<Sessao> entrar(String email, String senha) async {
    final s = await _token('password', {'email': email.trim(), 'password': senha});
    _sessao = s;
    await guarda.gravar(s);
    return s;
  }

  Future<void> sair() async {
    _sessao = null;
    await guarda.gravar(null);
  }

  /// O passe válido (renova sozinho perto de vencer; várias telas pedindo juntas = uma renovação só).
  Future<Sessao> _valida() async {
    final s = _sessao;
    if (s == null) throw _perdeu;
    if (s.expiraEm - _agora() > 60) return s;
    return _renovando ??= () async {
      try {
        final nova = await _token('refresh_token', {'refresh_token': s.renovar});
        _sessao = nova;
        await guarda.gravar(nova);
        return nova;
      } on PortaErro catch (e) {
        if (e.tipo == 'recusado') await _perdeuSessao();
        rethrow;
      } finally {
        _renovando = null;
      }
    }();
  }

  /// F4 (API v1 do servidor): o passe válido, para o `ClienteApiV1` usar. Renova sozinho perto de vencer.
  Future<String> passeValido() async => (await _valida()).acesso;

  /// F4: o servidor respondeu `login_vencido`: renova agora, uma vez (falhou → perde a sessão, como sempre).
  Future<String> renovarAgora() async {
    final s = _sessao;
    if (s == null) throw _perdeu;
    _sessao = Sessao(acesso: s.acesso, renovar: s.renovar, expiraEm: 0, dono: s.dono, email: s.email);
    return (await _valida()).acesso;
  }

  Future<void> _perdeuSessao() async {
    await sair();
    aoPerderSessao?.call();
  }

  Map<String, String> _cab(Sessao s) =>
      {'apikey': config.chavePublica, 'Authorization': 'Bearer ${s.acesso}', 'Content-Type': 'application/json'};

  Future<http.Response> _rest(Future<http.Response> Function(Sessao s) fazer) async {
    final r = await _enviar(() async => fazer(await _valida()));
    if (r.statusCode == 401) {
      await _perdeuSessao();
      throw _perdeu;
    }
    return r;
  }

  /// Os blocos do painel: chave -> (dados, quando o PC publicou).
  Future<Map<String, (Map<String, dynamic>, String)>> painel() async {
    final r = await _rest((s) =>
        _http.get(Uri.parse('${config.url}/rest/v1/painel?select=chave,dados,atualizado_em'), headers: _cab(s)));
    if (r.statusCode != 200) throw PortaErro('resposta', 'A nuvem respondeu com erro (${r.statusCode}).');
    final saida = <String, (Map<String, dynamic>, String)>{};
    try {
      for (final linha in jsonDecode(utf8.decode(r.bodyBytes)) as List) {
        final l = linha as Map<String, dynamic>;
        saida[l['chave'] as String] = (l['dados'] as Map<String, dynamic>, (l['atualizado_em'] as String?) ?? '');
      }
    } catch (_) {
      throw const PortaErro('resposta', 'A nuvem mandou um painel que eu não entendi.');
    }
    return saida;
  }

  /// O bloco `conversa` do painel. Com `desde`, só vem se mudou depois disso (senão null): o chat confere sempre
  /// sem baixar tudo de novo.
  Future<(Map<String, dynamic>, String)?> conversa({String desde = ''}) async {
    final uri = Uri.parse('${config.url}/rest/v1/painel').replace(queryParameters: {
      'select': 'dados,atualizado_em',
      'chave': 'eq.conversa',
      if (desde.isNotEmpty) 'atualizado_em': 'gt.$desde',
    });
    final r = await _rest((s) => _http.get(uri, headers: _cab(s)));
    if (r.statusCode != 200) throw PortaErro('resposta', 'A nuvem respondeu com erro (${r.statusCode}).');
    try {
      final linhas = jsonDecode(utf8.decode(r.bodyBytes)) as List;
      if (linhas.isEmpty) return null;
      final l = linhas.first as Map<String, dynamic>;
      return (l['dados'] as Map<String, dynamic>, (l['atualizado_em'] as String?) ?? '');
    } catch (_) {
      throw const PortaErro('resposta', 'A nuvem mandou uma conversa que eu não entendi.');
    }
  }

  /// Uma mensagem do chat para a caixa de entrada. O PC responde e apaga o texto da caixa.
  Future<void> enviarMensagem(String id, String texto) async {
    final r = await _rest((s) => _http.post(Uri.parse('${config.url}/rest/v1/caixa_entrada'),
        headers: {..._cab(s), 'Prefer': 'return=minimal'},
        body: jsonEncode({'tipo': 'mensagem', 'dados': {'id': id, 'texto': texto}})));
    if (r.statusCode != 201 && r.statusCode != 204) {
      throw PortaErro('resposta', 'A nuvem não aceitou a mensagem (${r.statusCode}).');
    }
  }

  /// Um botão das telas (mover cartão, humor, metas) para a caixa de entrada. O PC confere com as mesmas
  /// regras da porta e cria o pedido; se recusar, avisa na Conversa.
  Future<void> enviarAcao(String acao, int? id, Map<String, dynamic> corpo) async {
    final r = await _rest((s) => _http.post(Uri.parse('${config.url}/rest/v1/caixa_entrada'),
        headers: {..._cab(s), 'Prefer': 'return=minimal'},
        body: jsonEncode({'tipo': 'acao', 'dados': {'acao': acao, 'id': ?id, 'corpo': corpo}})));
    if (r.statusCode != 201 && r.statusCode != 204) {
      throw PortaErro('resposta', 'A nuvem não aceitou o pedido (${r.statusCode}).');
    }
  }

  /// Grava (ou renova) o endereço do aviso deste aparelho (tabela `dispositivos`, nuvem/005_dispositivos.sql).
  /// O PC lê esse endereço para mandar "O Secretário respondeu" pelo Firebase.
  Future<void> registrarAparelho(String token) async {
    final agora = DateTime.fromMillisecondsSinceEpoch(_agora() * 1000, isUtc: true).toIso8601String();
    final r = await _rest((s) => _http.post(Uri.parse('${config.url}/rest/v1/dispositivos?on_conflict=dono,token'),
        headers: {..._cab(s), 'Prefer': 'resolution=merge-duplicates,return=minimal'},
        body: jsonEncode({'token': token, 'atualizado_em': agora})));
    if (r.statusCode != 201 && r.statusCode != 204 && r.statusCode != 200) {
      throw PortaErro('resposta', 'A nuvem não aceitou o aviso deste celular (${r.statusCode}).');
    }
  }

  /// Ao sair da conta: este aparelho para de receber os avisos dela.
  Future<void> esquecerAparelho(String token) async {
    final uri = Uri.parse('${config.url}/rest/v1/dispositivos').replace(queryParameters: {'token': 'eq.$token'});
    await _rest((s) => _http.delete(uri, headers: {..._cab(s), 'Prefer': 'return=minimal'}));
  }

  /// Uma notificação de banco para a caixa de entrada. O PC busca, vira gasto e apaga o texto.
  Future<void> enviarNotificacao(Map<String, dynamic> dados) async {
    final r = await _rest((s) => _http.post(Uri.parse('${config.url}/rest/v1/caixa_entrada'),
        headers: {..._cab(s), 'Prefer': 'return=minimal'},
        body: jsonEncode({'tipo': 'notificacao_banco', 'dados': dados})));
    if (r.statusCode != 201 && r.statusCode != 204) {
      throw PortaErro('resposta', 'A nuvem não aceitou a notificação (${r.statusCode}).');
    }
  }
}

/// As telas de sempre, lendo o painel da nuvem em vez da porta do PC. Os botões viram pedidos na caixa de entrada.
class FonteNuvem implements FonteTarefas {
  FonteNuvem(this.cliente, {this.guardarPor = const Duration(seconds: 5)});

  final ClienteNuvem cliente;
  final Duration guardarPor; // várias telas abrindo juntas = uma busca só
  Future<Map<String, (Map<String, dynamic>, String)>>? _busca;
  DateTime _buscouEm = DateTime.fromMillisecondsSinceEpoch(0);

  static const _nomes = {'quadro': 'o quadro', 'humor': 'o humor', 'metas': 'as metas', 'financas': 'as finanças'};

  Future<Map<String, dynamic>> _bloco(String chave) async {
    final agora = DateTime.now();
    if (_busca == null || agora.difference(_buscouEm) > guardarPor) {
      _buscouEm = agora;
      _busca = cliente.painel();
    }
    final Map<String, (Map<String, dynamic>, String)> painel;
    try {
      painel = await _busca!;
    } catch (_) {
      _busca = null; // erro não fica guardado
      rethrow;
    }
    final b = painel[chave];
    if (b == null) {
      throw PortaErro('resposta',
          'O PC ainda não mandou ${_nomes[chave]} para a nuvem. Confira se o motor está ligado (e o módulo também).');
    }
    return b.$1;
  }

  T _ler<T>(Map<String, dynamic> j, T Function(Map<String, dynamic>) fazer) {
    try {
      return fazer(j);
    } catch (_) {
      throw const PortaErro('resposta', 'A nuvem mandou um bloco que eu não entendi.');
    }
  }

  /// Quando o PC disse "estou vivo" pela última vez (bloco `batimento`, a cada minuto). null = nunca disse.
  Future<DateTime?> batimento() async {
    try {
      return DateTime.tryParse(((await _bloco('batimento'))['agora'] ?? '') as String);
    } catch (_) {
      return null;
    }
  }

  @override
  Future<Quadro> buscar() async => _ler(await _bloco('quadro'), Quadro.deJson);

  @override
  Future<Humor> buscarHumor() async => _ler(await _bloco('humor'), Humor.deJson);

  @override
  Future<Metas> buscarMetas() async => _ler(await _bloco('metas'), Metas.deJson);

  Conversa _conversa = const Conversa();
  String _conversaEm = '';

  @override
  Future<Conversa> buscarConversa() async {
    final novo = await cliente.conversa(desde: _conversaEm);
    if (novo == null) return _conversa; // nada mudou (ou o PC ainda não mandou)
    _conversa = _ler(novo.$1, Conversa.deJson);
    _conversaEm = novo.$2;
    return _conversa;
  }

  /// Pelo chat dá para pedir tudo (o porteiro do PC decide; P2 pede o seu ✅, aqui ou no Telegram).
  @override
  Future<String> mandarMensagem(String texto, String id) async {
    await cliente.enviarMensagem(id, texto);
    return 'nuvem-$id';
  }

  /// O pedido vai para a caixa; o PC o pega na próxima rodada (uns segundos). Os campos são os MESMOS da porta.
  Future<ResultadoMover> _acao(String acao, int? id, Map<String, dynamic> corpo) async {
    await cliente.enviarAcao(acao, id, {...corpo, 'chave': novaChave()});
    _busca = null; // a próxima atualização busca de novo
    return const ResultadoMover(ok: false, terminado: false, mensagem: aviso);
  }

  static const aviso = 'Mandei para o PC. A tela se atualiza em alguns segundos; se o PC recusar, aviso na Conversa.';

  @override
  Future<ResultadoMover> mover(int id, String coluna, {String motivo = ''}) =>
      _acao('mover', id, {'coluna': coluna, if (motivo.trim().isNotEmpty) 'motivo': motivo.trim()});

  @override
  Future<ResultadoMover> registrarHumor(int nota, {String texto = ''}) =>
      _acao('humor', null, {'nota': nota, if (texto.trim().isNotEmpty) 'texto': texto.trim()});

  @override
  Future<ResultadoMover> criarMeta(String titulo, {double? alvo, String unidade = '', String prazo = ''}) =>
      _acao('meta_criar', null, {
        'titulo': titulo.trim(),
        'alvo': ?alvo,
        if (alvo != null && unidade.trim().isNotEmpty) 'unidade': unidade.trim(),
        if (prazo.isNotEmpty) 'prazo': prazo,
      });

  @override
  Future<ResultadoMover> avancarMeta(int id, double valor, {String nota = ''}) =>
      _acao('meta_avancar', id, {'valor': valor, if (nota.trim().isNotEmpty) 'nota': nota.trim()});

  @override
  Future<ResultadoMover> mudarMeta(int id, String situacao) => _acao('meta_situacao', id, {'situacao': situacao});
}

/// Leva as notificações de banco guardadas pelo Android até a caixa de entrada.
/// Só apaga da fila do celular DEPOIS que a nuvem aceitou (sem internet, fica para a próxima).
class EntregaNotificacoes {
  EntregaNotificacoes(this.cliente, this.pendentes, this.confirmar);

  final ClienteNuvem cliente;
  final Future<List<String>> Function() pendentes; // linhas JSON, da mais antiga para a mais nova
  final Future<void> Function(int quantas) confirmar;
  int enviadas = 0;
  String erro = '';
  bool _rodando = false;

  static const _campos = {'pacote', 'titulo', 'texto', 'postado_em'};

  Future<void> rodar() async {
    if (_rodando || cliente.sessao == null) return;
    _rodando = true;
    try {
      final linhas = await pendentes();
      var feitas = 0;
      try {
        for (final l in linhas) {
          Map<String, dynamic>? dados;
          try {
            final j = jsonDecode(l);
            if (j is Map<String, dynamic> && j.keys.toSet().containsAll(_campos) && j.length == _campos.length) {
              dados = j;
            }
          } catch (_) {
            // linha torta: descartada
          }
          if (dados != null) {
            await cliente.enviarNotificacao(dados);
            enviadas++;
          }
          feitas++;
        }
        erro = '';
      } on PortaErro catch (e) {
        erro = e.mensagem;
      } finally {
        if (feitas > 0) await confirmar(feitas);
      }
    } finally {
      _rodando = false;
    }
  }
}

/// O aviso da faixa de cima sobre o PC (null = tudo bem). O PC publica o batimento a cada minuto.
String? avisoDoPc(DateTime? batida, DateTime agora) {
  if (batida == null) return 'O PC ainda não deu sinal na nuvem. Ligue o motor; os pedidos esperam até lá.';
  final min = agora.difference(batida).inMinutes;
  if (min < 3) return null;
  final quanto = min < 60 ? '$min min' : (min < 48 * 60 ? '${min ~/ 60} h' : '${min ~/ (24 * 60)} dias');
  return 'O PC está sem dar notícia há $quanto (desligado ou sem internet). Seus pedidos esperam até ele voltar.';
}
