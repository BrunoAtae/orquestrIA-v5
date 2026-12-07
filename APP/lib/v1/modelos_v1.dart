// F4 (planning/frentes/F4_APP.md): modelos da API v1 do servidor (F3). Os nomes de campo são os do contrato.
// PROVISÓRIO: o docs/api/CONTRATO.md da F3 ainda não existe; os campos seguem a tabela da Tarefa 1 do F3_SERVIDOR.md.
// Campo a mais vindo do servidor é ignorado; campo faltando vira o padrão (o app não quebra com servidor novo).

String _t(Object? v) => v is String ? v : (v == null ? '' : '$v');
int _i(Object? v) => v is int ? v : (v is num ? v.toInt() : 0);
bool _b(Object? v) => v == true;
Map<String, dynamic> _m(Object? v) => v is Map<String, dynamic> ? v : <String, dynamic>{};
List<dynamic> _l(Object? v) => v is List ? v : const [];

/// Erro da API já com a frase para a tela. `codigo`: entrada_invalida, sem_login, login_vencido, sem_permissao,
/// nao_existe, ja_decidido, devagar, ainda_nao, login_indisponivel, banco_indisponivel, sem_rede, resposta.
class ErroApiV1 implements Exception {
  const ErroApiV1(this.codigo, this.frase);

  final String codigo;
  final String frase;

  static const frases = {
    'entrada_invalida': 'O pedido veio com algum dado errado.',
    'sem_login': 'Entre na sua conta para continuar.',
    'login_vencido': 'O login venceu. Entre de novo.',
    'sem_permissao': 'Você não tem permissão para isso.',
    'nao_existe': 'Isso não existe (ou não é seu).',
    'ja_decidido': 'Este pedido já foi decidido.',
    'devagar': 'Muitos pedidos seguidos. Espere um pouco.',
    'ainda_nao': 'Em breve.',
    'login_indisponivel': 'O login está fora do ar agora. Tente em alguns minutos.',
    'banco_indisponivel': 'O servidor está com problema agora. Tente em alguns minutos.',
    'sem_rede': 'Sem internet agora. A tela tenta de novo sozinha.',
    'resposta': 'O servidor mandou uma resposta que eu não entendi.',
  };

  factory ErroApiV1.de(String codigo, [String? fraseDoServidor]) => ErroApiV1(
      codigo,
      (fraseDoServidor != null && fraseDoServidor.trim().isNotEmpty)
          ? fraseDoServidor.trim()
          : (frases[codigo] ?? 'O servidor respondeu com erro.'));

  @override
  String toString() => frase;
}

class Eu {
  const Eu({required this.usuarioId, required this.espacoPessoal, required this.admin});

  final String usuarioId;
  final String espacoPessoal;
  final bool admin;

  factory Eu.deJson(Map<String, dynamic> j) =>
      Eu(usuarioId: _t(j['usuario_id']), espacoPessoal: _t(j['espaco_pessoal']), admin: _b(j['admin']));
}

class PedidoResumo {
  const PedidoResumo({required this.requestId, required this.status, required this.tipo, required this.resumo,
      required this.criadoEm});

  final String requestId;
  final String status; // queued, running, awaiting_approval, completed, failed...
  final String tipo;
  final String resumo;
  final String criadoEm;

  bool get terminou => status == 'completed' || status == 'failed' || status == 'cancelled';
  bool get falhou => status == 'failed';
  bool get esperaOk => status == 'awaiting_approval';

  factory PedidoResumo.deJson(Map<String, dynamic> j) => PedidoResumo(
      requestId: _t(j['request_id']), status: _t(j['status']), tipo: _t(j['tipo']), resumo: _t(j['resumo']),
      criadoEm: _t(j['criado_em']));
}

/// Plano do Maestro e a cota (pedido da F4 à F3/F6). Ausentes = o app não mostra número nenhum.
class PlanoMaestro {
  const PlanoMaestro({required this.resumo, required this.passos});

  final String resumo;
  final List<String> passos;

  static PlanoMaestro? deJson(Object? j) {
    if (j is! Map<String, dynamic>) return null;
    return PlanoMaestro(resumo: _t(j['resumo']), passos: [for (final p in _l(j['passos'])) _t(p)]);
  }
}

class CotaPlano {
  const CotaPlano({required this.custoPct, required this.cabe, required this.opcoes});

  final int custoPct;
  final bool cabe;
  final List<String> opcoes;

  static CotaPlano? deJson(Object? j) {
    if (j is! Map<String, dynamic> || j['custo_pct'] is! num) return null;
    return CotaPlano(custoPct: _i(j['custo_pct']), cabe: _b(j['cabe']), opcoes: [for (final o in _l(j['opcoes'])) _t(o)]);
  }
}

class PedidoDetalhe {
  const PedidoDetalhe({required this.resumo, required this.resultado, required this.erro, this.plano, this.cota});

  final PedidoResumo resumo;
  final String resultado; // texto simples para a pessoa
  final String erro;
  final PlanoMaestro? plano;
  final CotaPlano? cota;

  factory PedidoDetalhe.deJson(Map<String, dynamic> j) => PedidoDetalhe(
      resumo: PedidoResumo.deJson(j),
      resultado: _t(j['resultado']),
      erro: _t(j['erro']),
      plano: PlanoMaestro.deJson(j['plano']),
      cota: CotaPlano.deJson(j['cota']));
}

class Atividade {
  const Atividade({required this.id, required this.opId, required this.tipo, required this.situacao,
      required this.resumo, required this.em});

  final int id;
  final String opId;
  final String tipo;
  final String situacao; // ok, falhou, andamento
  final String resumo;
  final String em;

  bool get falhou => situacao == 'falhou';

  factory Atividade.deJson(Map<String, dynamic> j) => Atividade(
      id: _i(j['id']), opId: _t(j['op_id']), tipo: _t(j['tipo']), situacao: _t(j['situacao']),
      resumo: _t(j['resumo']), em: _t(j['em']));
}

class AtividadeDetalhe {
  const AtividadeDetalhe({required this.atividade, required this.detalhes});

  final Atividade atividade;
  final Map<String, dynamic> detalhes;

  factory AtividadeDetalhe.deJson(Map<String, dynamic> j) =>
      AtividadeDetalhe(atividade: Atividade.deJson(j), detalhes: _m(j['detalhes']));
}

class PcCadastrado {
  const PcCadastrado({required this.pcId, required this.habilitado});

  final String pcId;
  final bool habilitado;

  factory PcCadastrado.deJson(Map<String, dynamic> j) =>
      PcCadastrado(pcId: _t(j['pc_id']), habilitado: _b(j['habilitado']) || _b(j['permitido']));
}

class TrabalhoPC {
  const TrabalhoPC({required this.id, required this.tipo, required this.payload});

  final int id;
  final String tipo;
  final Map<String, dynamic> payload;

  factory TrabalhoPC.deJson(Map<String, dynamic> j) =>
      TrabalhoPC(id: _i(j['id']), tipo: _t(j['tipo']), payload: _m(j['payload']));
}

/// Lembrete, conta ou compra (rotas da F5). Forma provisória: a F5 detalha no CONTRATO.md.
class ItemLista {
  const ItemLista({required this.id, required this.texto, required this.quando});

  final int id;
  final String texto;
  final String quando;

  factory ItemLista.deJson(Map<String, dynamic> j) => ItemLista(
      id: _i(j['id']),
      texto: _t(j['texto'] ?? j['descricao']),
      quando: _t(j['quando'] ?? j['vencimento']));
}

/// Uma conta ligada (Google ou Spotify). Nunca vem token: só o nome da conta e a situação.
class Conexao {
  const Conexao({required this.provedor, required this.conta, required this.conectadoEm, required this.situacao});

  final String provedor; // 'google' | 'spotify'
  final String conta; // e-mail ou nome que o serviço mostra
  final String conectadoEm;
  final String situacao; // 'ok' | 'reconectar'

  bool get precisaReconectar => situacao == 'reconectar';

  factory Conexao.deJson(Map<String, dynamic> j) => Conexao(
      provedor: _t(j['provedor']),
      conta: _t(j['conta_exibicao']),
      conectadoEm: _t(j['conectado_em']),
      situacao: _t(j['situacao']).isEmpty ? 'ok' : _t(j['situacao']));
}

/// Sugestão do aprendizado da noite (05/12/2026): um atalho (preset) ou uma iniciativa. A pessoa decide.
class Sugestao {
  const Sugestao({required this.id, required this.tipo, required this.resumo, required this.situacao});

  final int id;
  final String tipo; // 'preset' | 'iniciativa'
  final String resumo; // o que a pessoa lê (com o horário, quando a iniciativa tem)
  final String situacao; // 'pendente' | 'aprovada' | 'recusada'

  bool get ehIniciativa => tipo == 'iniciativa';

  factory Sugestao.deJson(Map<String, dynamic> j) =>
      Sugestao(id: _i(j['id']), tipo: _t(j['tipo']), resumo: _t(j['resumo']), situacao: _t(j['situacao']));
}

/// Atalho que vale: a frase passa a ser resolvida sem IA.
class Atalho {
  const Atalho({required this.id, required this.frase, required this.acao});

  final int id;
  final String frase;
  final String acao;

  factory Atalho.deJson(Map<String, dynamic> j) => Atalho(id: _i(j['id']), frase: _t(j['frase']), acao: _t(j['acao']));
}

/// Lição do Maestro, compartilhada entre todos (só o administrador vê e decide).
class Licao {
  const Licao({required this.id, required this.titulo, required this.texto});

  final int id;
  final String titulo;
  final String texto;

  factory Licao.deJson(Map<String, dynamic> j) => Licao(id: _i(j['id']), titulo: _t(j['titulo']), texto: _t(j['texto']));
}
