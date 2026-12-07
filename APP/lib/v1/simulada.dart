// F4, Tarefa 1: API simulada. Responde as rotas da API v1 com JSON de exemplo e guarda o que foi pedido.
// Usada nos testes e no desenvolvimento (--dart-define=ORQUESTRIA_API=simulada) até o servidor da F3 existir.
// As rotas da F5 respondem 501 "ainda_nao"; as conexões da F7 (/v1/integracoes) respondem de mentira.
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class ApiSimulada {
  ApiSimulada({this.admin = false});

  final bool admin;
  final List<Map<String, dynamic>> pedidos = [];
  final List<Map<String, dynamic>> atividades = [];
  final List<Map<String, dynamic>> recebidos = []; // {metodo, caminho, corpo, cabecalhos}
  final Map<String, bool> pcs = {};
  final List<Map<String, dynamic>> trabalhosPc = [];
  final List<Map<String, dynamic>> resultadosPc = [];
  final Map<String, Map<String, dynamic>> conexoes = {}; // provedor -> como o servidor devolve
  final Set<String> integracoesDesligadas = {}; // provedores sem as variáveis no servidor
  String? tokenPush;
  int _seq = 0;
  // aprendizado da noite: {id, tipo, resumo, situacao}; presets {id, frase, acao}; lições {id, titulo, texto, situacao}
  final List<Map<String, dynamic>> propostas = [];
  final List<Map<String, dynamic>> presets = [];
  final List<Map<String, dynamic>> licoes = [];
  String? perfil;
  bool aprendizadoDesligado = false;

  static const usuario = '11111111-2222-4333-8444-555555555555';
  static const espaco = '66666666-7777-4888-9999-000000000000';

  http.Response _json(Object? corpo, [int status = 200]) => http.Response.bytes(
      utf8.encode(jsonEncode(corpo)), status, headers: {'content-type': 'application/json; charset=utf-8'});

  http.Response _erro(int status, String codigo, String frase) => _json({'erro': frase, 'codigo': codigo}, status);

  /// Um plano do Maestro esperando o OK, com a % da cota (o que a F6 grava e a F3 expõe).
  void criarPlanoMaestro({int custoPct = 15, bool cabe = true}) {
    _seq++;
    pedidos.add({
      'request_id': 'REQ-20261204-${_seq.toString().padLeft(4, '0')}', 'status': 'awaiting_approval',
      'tipo': 'maestro_executar', 'resumo': 'Relatório de vendas do mês', 'criado_em': '2026-12-04T10:00:00-03:00',
      'resultado': '', 'erro': '',
      'plano': {'resumo': 'Vou calcular as vendas por região e escrever um relatório curto.',
        'passos': ['Calcular as vendas por região', 'Escrever o relatório']},
      'cota': {'custo_pct': custoPct, 'cabe': cabe, 'opcoes': cabe ? <String>[] : ['Esperar o próximo mês.']},
    });
  }

  http.Client cliente() => MockClient((r) async {
        final corpo = r.body.isEmpty ? null : jsonDecode(r.body);
        recebidos.add({'metodo': r.method, 'caminho': r.url.path, 'corpo': corpo, 'cabecalhos': r.headers});
        final p = r.url.path;
        if (p == '/vivo') return _json({'ok': true, 'versao': 'simulada'});
        if (!(r.headers['Authorization'] ?? '').startsWith('Bearer ')) {
          return _erro(401, 'sem_login', 'Entre na sua conta.');
        }
        if (corpo is Map && (corpo.containsKey('dono') || corpo.containsKey('espaco'))) {
          return _erro(400, 'entrada_invalida', 'O dono vem do login.');
        }
        if (p == '/v1/eu') return _json({'usuario_id': usuario, 'espaco_pessoal': espaco, 'admin': admin});
        if (p == '/v1/mensagens' && r.method == 'POST') {
          _seq++;
          final id = 'REQ-20261204-${_seq.toString().padLeft(4, '0')}';
          pedidos.add({'request_id': id, 'status': 'completed', 'tipo': 'conversa', 'resumo': 'Conversa',
            'criado_em': '2026-12-04T10:00:00-03:00', 'resultado': 'Oi! Anotei: ${(corpo as Map)['texto']}',
            'erro': ''});
          atividades.insert(0, {'id': atividades.length + 1, 'op_id': id, 'tipo': 'conversa', 'situacao': 'ok',
            'resumo': 'Respondi sua mensagem', 'em': '2026-12-04T10:00:00-03:00'});
          return _json({'request_id': id}, 202);
        }
        if (p == '/v1/pedidos' && r.method == 'GET') {
          final status = r.url.queryParameters['status'];
          return _json([for (final x in pedidos) if (status == null || x['status'] == status) x]);
        }
        final mPedido = RegExp(r'^/v1/pedidos/([^/]+)(/(aprovar|recusar))?$').firstMatch(p);
        if (mPedido != null) {
          final x = pedidos.where((e) => e['request_id'] == mPedido.group(1)).firstOrNull;
          if (x == null) return _erro(404, 'nao_existe', 'Isso não existe.');
          if (mPedido.group(3) == null) return _json(x);
          if (x['status'] != 'awaiting_approval') return _erro(409, 'ja_decidido', 'Este pedido já foi decidido.');
          x['status'] = mPedido.group(3) == 'aprovar' ? 'queued' : 'cancelled';
          return _json(x);
        }
        if (p == '/v1/atividades') {
          final antes = int.tryParse(r.url.queryParameters['antes_de_id'] ?? '');
          final limite = int.tryParse(r.url.queryParameters['limite'] ?? '') ?? 50;
          return _json([for (final a in atividades) if (antes == null || (a['id'] as int) < antes) a].take(limite).toList());
        }
        final mDet = RegExp(r'^/v1/atividades/(\d+)/detalhes$').firstMatch(p);
        if (mDet != null) {
          final a = atividades.where((e) => '${e['id']}' == mDet.group(1)).firstOrNull;
          if (a == null) return _erro(404, 'nao_existe', 'Isso não existe.');
          return _json({...a, 'detalhes': {'etapas': ['recebido', 'concluído'], 'tempo_s': 2}});
        }
        if (p == '/v1/dispositivos') {
          tokenPush = r.method == 'PUT' ? (corpo as Map)['token'] as String : null;
          return http.Response('', 204);
        }
        if (p == '/v1/pcs' && r.method == 'POST') {
          final id = 'pc-${pcs.length + 1}';
          pcs[id] = false;
          return _json({'pc_id': id, 'habilitado': false});
        }
        final mPc = RegExp(r'^/v1/pcs/([^/]+)/(permissao|trabalho)(/(\d+)/resultado)?$').firstMatch(p);
        if (mPc != null) {
          final id = mPc.group(1)!;
          if (!pcs.containsKey(id)) return _erro(404, 'nao_existe', 'Este PC não existe.');
          if (mPc.group(2) == 'permissao') {
            pcs[id] = (corpo as Map)['permitido'] == true;
            return _json({'pc_id': id, 'habilitado': pcs[id]});
          }
          if (mPc.group(4) != null) {
            resultadosPc.add({'id': int.parse(mPc.group(4)!), ...(corpo as Map<String, dynamic>)});
            return http.Response('', 204);
          }
          if (pcs[id] != true || trabalhosPc.isEmpty) return http.Response('', 204);
          return _json(trabalhosPc.removeAt(0));
        }
        if (p == '/v1/integracoes' && r.method == 'GET') {
          return _json([for (final c in conexoes.values) c]);
        }
        final mInt = RegExp(r'^/v1/integracoes/(google|spotify)(/conectar)?$').firstMatch(p);
        if (mInt != null) {
          final prov = mInt.group(1)!;
          if (mInt.group(2) != null && r.method == 'POST') {
            if (integracoesDesligadas.contains(prov)) {
              return _erro(503, 'integracao_desligada', 'Ainda não foi configurado no servidor.');
            }
            return _json({'url': 'https://contas.$prov.simulada/autorizar?state=x'});
          }
          if (mInt.group(2) == null && r.method == 'DELETE') {
            conexoes.remove(prov);
            return http.Response('', 204);
          }
        }
        if (p.startsWith('/v1/aprendizado')) return _aprendizado(r.method, p, r.url.queryParameters, corpo);
        if (RegExp(r'^/v1/(lembretes|contas|compras|aniversarios|rotinas|notas)').hasMatch(p)) {
          return _erro(501, 'ainda_nao', 'Em breve.');
        }
        return _erro(404, 'nao_existe', 'Rota desconhecida.');
      });

  http.Response _aprendizado(String metodo, String p, Map<String, String> q, Object? corpo) {
    if (aprendizadoDesligado) return _erro(503, 'aprendizado_indisponivel', 'Falta rodar o 018 no Supabase.');
    if (p == '/v1/aprendizado' && metodo == 'GET') {
      final sit = q['situacao'] ?? 'pendente';
      return _json({'propostas': [for (final x in propostas) if (x['situacao'] == sit) x]});
    }
    if (p == '/v1/aprendizado/perfil') {
      if (metodo == 'DELETE') {
        final tinha = perfil != null;
        perfil = null;
        return _json({'apagado': tinha});
      }
      return _json({'perfil': perfil});
    }
    if (p == '/v1/aprendizado/presets') return _json({'presets': presets});
    final mPreset = RegExp(r'^/v1/aprendizado/presets/(\d+)$').firstMatch(p);
    if (mPreset != null && metodo == 'DELETE') {
      final antes = presets.length;
      presets.removeWhere((x) => '${x['id']}' == mPreset.group(1));
      return presets.length < antes ? _json({'apagado': true}) : _erro(404, 'nao_encontrado', 'Não achei esse atalho.');
    }
    if (p.startsWith('/v1/aprendizado/licoes')) {
      if (!admin) return _erro(403, 'sem_permissao', 'Só o administrador pode ver isso.');
      if (metodo == 'GET') {
        final sit = q['situacao'] ?? 'pendente';
        return _json({'licoes': [for (final x in licoes) if (x['situacao'] == sit) x]});
      }
      final id = p.split('/').last;
      final l = licoes.where((x) => '${x['id']}' == id).firstOrNull;
      if (l == null) return _erro(404, 'nao_encontrada', 'Não achei essa lição.');
      if (l['situacao'] != 'pendente') return _erro(409, 'ja_decidida', 'Essa lição já foi decidida.');
      l['situacao'] = (corpo as Map)['aprovar'] == true ? 'aprovada' : 'recusada';
      return _json({'id': l['id'], 'situacao': l['situacao']});
    }
    final m = RegExp(r'^/v1/aprendizado/(\d+)(/parar)?$').firstMatch(p);
    if (m != null && metodo == 'POST') {
      final x = propostas.where((e) => '${e['id']}' == m.group(1)).firstOrNull;
      if (m.group(2) != null) {
        if (x == null || x['tipo'] != 'iniciativa' || x['situacao'] != 'aprovada') {
          return _erro(404, 'nao_encontrada', 'Não achei essa iniciativa ligada.');
        }
        x['situacao'] = 'recusada';
        return _json({'id': x['id'], 'tipo': 'iniciativa', 'situacao': 'recusada'});
      }
      if (x == null) return _erro(404, 'nao_encontrada', 'Não achei essa sugestão.');
      if (x['situacao'] != 'pendente') return _erro(409, 'ja_decidida', 'Essa sugestão já foi decidida.');
      x['situacao'] = (corpo as Map)['aprovar'] == true ? 'aprovada' : 'recusada';
      if (x['situacao'] == 'aprovada' && x['tipo'] == 'preset') {
        presets.add({'id': presets.length + 1, 'frase': x['frase'] ?? x['resumo'], 'acao': 'sec_ver'});
      }
      return _json({'id': x['id'], 'tipo': x['tipo'], 'situacao': x['situacao']});
    }
    return _erro(404, 'nao_existe', 'Rota desconhecida.');
  }
}
