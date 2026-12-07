// O que a porta do motor manda em GET /tarefas (ver SECRETARIO_ENGINE/app/api/porta.py).

/// As colunas do quadro, na ordem da tela. A chave é a mesma que o motor usa.
const colunas = <String, String>{
  'a_fazer': 'A fazer',
  'em_espera': 'Em espera',
  'feito': 'Feito',
};

class Tarefa {
  const Tarefa({
    required this.id,
    required this.texto,
    required this.dia,
    this.hora = '',
    this.status = 'aberta',
    this.coluna = 'a_fazer',
    this.atrasada = false,
    this.prioridade = '',
    this.espera = '',
    this.etiquetas = const [],
    this.projeto = '',
    this.feitaEm = '',
  });

  final int id;
  final String texto;
  final String dia; // AAAA-MM-DD
  final String hora; // HH:MM ou vazio
  final String status;
  final String coluna;
  final bool atrasada;
  final String prioridade; // alta, media, baixa ou vazio
  final String espera; // motivo; vazio = não está em espera
  final List<String> etiquetas;
  final String projeto;
  final String feitaEm;

  factory Tarefa.deJson(Map<String, dynamic> j) => Tarefa(
        id: (j['id'] as num).toInt(),
        texto: (j['texto'] ?? '') as String,
        dia: (j['dia'] ?? '') as String,
        hora: (j['hora'] ?? '') as String,
        status: (j['status'] ?? 'aberta') as String,
        coluna: colunas.containsKey(j['coluna']) ? j['coluna'] as String : 'a_fazer',
        atrasada: j['atrasada'] == true,
        prioridade: (j['prioridade'] ?? '') as String,
        espera: (j['espera'] ?? '') as String,
        etiquetas: [for (final e in (j['etiquetas'] as List? ?? const [])) e.toString()],
        projeto: (j['projeto'] ?? '') as String,
        feitaEm: (j['feita_em'] ?? '') as String,
      );

  /// A mesma tarefa mostrada em outra coluna (enquanto o motor ainda está movendo).
  Tarefa naColuna(String outra) => Tarefa(
        id: id,
        texto: texto,
        dia: dia,
        hora: hora,
        status: status,
        coluna: outra,
        atrasada: atrasada,
        prioridade: prioridade,
        espera: espera,
        etiquetas: etiquetas,
        projeto: projeto,
        feitaEm: feitaEm,
      );
}

/// Os movimentos que o motor aceita (igual a pedido_de_mover, em SECRETARIO_ENGINE/app/api/porta.py).
/// De "Feito" para "Em espera" não vale: seriam dois pedidos; primeiro volta para "A fazer".
bool podeMover(String de, String para) =>
    de != para && colunas.containsKey(para) && !(de == 'feito' && para == 'em_espera');

/// As 5 notas do humor: carinha e nome (iguais às do motor, app/humor/registro.py).
const notasHumor = <int, (String, String)>{
  1: ('😞', 'Muito mal'),
  2: ('🙁', 'Mal'),
  3: ('😐', 'Mais ou menos'),
  4: ('🙂', 'Bem'),
  5: ('😄', 'Muito bem'),
};

class RegistroHumor {
  const RegistroHumor({required this.id, required this.quando, required this.dia, required this.nota, this.texto = ''});

  final int id;
  final String quando; // ISO com fuso
  final String dia; // AAAA-MM-DD
  final int nota; // 1 a 5
  final String texto;

  /// "09:30" tirado do ISO.
  String get hora => quando.length >= 16 ? quando.substring(11, 16) : '';

  factory RegistroHumor.deJson(Map<String, dynamic> j) => RegistroHumor(
        id: (j['id'] as num).toInt(),
        quando: (j['quando'] ?? '') as String,
        dia: (j['dia'] ?? '') as String,
        nota: (j['nota'] as num).toInt().clamp(1, 5),
        texto: (j['texto'] ?? '') as String,
      );
}

/// O que a porta manda em GET /humor: os últimos 30 dias (mais novo primeiro) e as médias (do motor).
class Humor {
  const Humor({required this.hoje, this.media7, this.media30, this.registros = const []});

  final String hoje;
  final double? media7;
  final double? media30;
  final List<RegistroHumor> registros;

  factory Humor.deJson(Map<String, dynamic> j) => Humor(
        hoje: (j['hoje'] ?? '') as String,
        media7: (j['media_7'] as num?)?.toDouble(),
        media30: (j['media_30'] as num?)?.toDouble(),
        registros: [for (final r in (j['registros'] as List? ?? const [])) RegistroHumor.deJson(r as Map<String, dynamic>)],
      );
}

/// 3.5 -> "3,5"; sem registros -> "—".
String mediaTexto(double? m) => m == null ? '—' : m.toStringAsFixed(1).replaceAll('.', ',');

/// Um avanço de meta (o motor manda os 5 mais novos).
class AvancoMeta {
  const AvancoMeta({required this.quando, required this.valor, this.nota = ''});

  final String quando;
  final double valor;
  final String nota;

  factory AvancoMeta.deJson(Map<String, dynamic> j) => AvancoMeta(
        quando: (j['quando'] ?? '') as String,
        valor: (j['valor'] as num).toDouble(),
        nota: (j['nota'] ?? '') as String,
      );

  String get dia => quando.length >= 10 ? quando.substring(0, 10) : quando;
}

/// Uma meta, com progresso, porcentagem e dias que faltam já calculados pelo motor.
class Meta {
  const Meta({
    required this.id,
    required this.titulo,
    this.alvo,
    this.unidade = '',
    this.prazo = '',
    this.situacao = 'ativa',
    this.progresso = 0,
    this.percentual,
    this.atingida = false,
    this.diasRestantes,
    this.avancos = const [],
  });

  final int id;
  final String titulo;
  final double? alvo; // null = meta de "feita ou não"
  final String unidade;
  final String prazo; // AAAA-MM-DD ou ''
  final String situacao; // ativa, concluida, arquivada
  final double progresso;
  final int? percentual;
  final bool atingida;
  final int? diasRestantes;
  final List<AvancoMeta> avancos;

  bool get ativa => situacao == 'ativa';
  bool get temAlvo => alvo != null;

  factory Meta.deJson(Map<String, dynamic> j) => Meta(
        id: (j['id'] as num).toInt(),
        titulo: (j['titulo'] ?? '') as String,
        alvo: (j['alvo'] as num?)?.toDouble(),
        unidade: (j['unidade'] ?? '') as String,
        prazo: (j['prazo'] ?? '') as String,
        situacao: const {'ativa', 'concluida', 'arquivada'}.contains(j['situacao']) ? j['situacao'] as String : 'ativa',
        progresso: (j['progresso'] as num? ?? 0).toDouble(),
        percentual: (j['percentual'] as num?)?.toInt().clamp(0, 100),
        atingida: j['atingida'] == true,
        diasRestantes: (j['dias_restantes'] as num?)?.toInt(),
        avancos: [for (final a in (j['avancos'] as List? ?? const [])) AvancoMeta.deJson(a as Map<String, dynamic>)],
      );

  /// "3/12 livros" ou "R$ 1.500/5.000".
  String get progressoTexto {
    if (alvo == null) return '';
    if (unidade == 'R\$') return 'R\$ ${numeroTexto(progresso)} de ${numeroTexto(alvo!)}';
    return '${numeroTexto(progresso)}/${numeroTexto(alvo!)}${unidade.isEmpty ? '' : ' $unidade'}';
  }

  /// "até 31/12/2026 · faltam 29 dias", "prazo hoje", "prazo passou há 2 dias".
  String get prazoTexto {
    if (prazo.isEmpty) return '';
    final p = prazo.split('-');
    final data = p.length == 3 ? '${p[2]}/${p[1]}/${p[0]}' : prazo;
    final d = diasRestantes;
    if (!ativa || d == null) return 'prazo $data';
    if (d < 0) return 'prazo $data · passou há ${-d} dia${d < -1 ? 's' : ''}';
    if (d == 0) return 'prazo hoje';
    return 'até $data · falta${d > 1 ? 'm' : ''} $d dia${d > 1 ? 's' : ''}';
  }
}

const nomeSituacao = {'ativa': 'Ativa', 'concluida': 'Concluída', 'arquivada': 'Arquivada'};

/// O que a porta manda em GET /metas: ativas primeiro, depois as encerradas.
class Metas {
  const Metas({required this.hoje, this.metas = const []});

  final String hoje;
  final List<Meta> metas;

  factory Metas.deJson(Map<String, dynamic> j) => Metas(
        hoje: (j['hoje'] ?? '') as String,
        metas: [for (final m in (j['metas'] as List? ?? const [])) Meta.deJson(m as Map<String, dynamic>)],
      );

  List<Meta> get ativas => [for (final m in metas) if (m.ativa) m];
  List<Meta> get encerradas => [for (final m in metas) if (!m.ativa) m];
}

/// 1500.5 -> "1.500,50"; 12 -> "12". Do jeito brasileiro.
String numeroTexto(double v) {
  final inteiro = v == v.roundToDouble();
  final s = v.abs().toStringAsFixed(inteiro ? 0 : 2);
  final partes = s.split('.');
  final grupos = partes[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => '.');
  return '${v < 0 ? '-' : ''}$grupos${partes.length > 1 ? ',${partes[1]}' : ''}';
}

/// "3", "+3", "-2", "1.500", "1.500,50", "2,5" -> número. Ambíguo ("1.5", "1,500") -> null.
double? lerNumeroBr(String texto) {
  final t = texto.trim().replaceAll(RegExp(r'^R\$\s*'), '');
  final m = RegExp(r'^([+-])?\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?$').firstMatch(t);
  if (m == null) return null;
  var v = double.parse(m.group(2)!.replaceAll('.', ''));
  if (m.group(3) != null) v += int.parse(m.group(3)!.padRight(2, '0')) / 100;
  return m.group(1) == '-' ? -v : v;
}

/// O que a porta responde quando o app pede algo ao motor (mover cartão, registrar humor, metas).
class ResultadoMover {
  const ResultadoMover({required this.ok, required this.terminado, required this.mensagem});

  final bool ok; // o motor fez e conferiu
  final bool terminado; // false = o motor ainda está fazendo
  final String mensagem;

  factory ResultadoMover.deJson(Map<String, dynamic> j) => ResultadoMover(
        ok: j['ok'] == true,
        terminado: j['terminado'] == true,
        mensagem: (j['mensagem'] ?? '') as String,
      );
}

class Quadro {
  const Quadro({required this.hoje, required this.tarefas});

  final String hoje; // AAAA-MM-DD, pelo relógio do motor
  final List<Tarefa> tarefas;

  factory Quadro.deJson(Map<String, dynamic> j) => Quadro(
        hoje: (j['hoje'] ?? '') as String,
        tarefas: [for (final t in (j['tarefas'] as List? ?? const [])) Tarefa.deJson(t as Map<String, dynamic>)],
      );

  /// As tarefas de uma coluna, na ordem que o motor mandou.
  List<Tarefa> daColuna(String coluna) => [for (final t in tarefas) if (t.coluna == coluna) t];
}

/// "2026-12-02" vira "02/12"; "hoje" e "ontem" por extenso.
String diaCurto(String dia, String hoje) {
  if (dia.isEmpty) return '';
  if (dia == hoje) return 'hoje';
  final d = DateTime.tryParse(dia);
  final h = DateTime.tryParse(hoje);
  if (d != null && h != null && h.difference(d).inDays == 1) return 'ontem';
  final p = dia.split('-');
  return p.length == 3 ? '${p[2]}/${p[1]}' : dia;
}

/// Um botão numa mensagem do Maestro (ex.: ✅ Aprovar). Tocar = mandar o `texto` como se fosse uma mensagem sua.
class OpcaoChat {
  const OpcaoChat({required this.rotulo, required this.texto});

  final String rotulo;
  final String texto;
}

/// Uma mensagem do chat (mesma conversa do Telegram).
class MensagemChat {
  const MensagemChat({required this.de, required this.texto, this.id = '', this.quando = '', this.via = '',
      this.opcoes = const []});

  final String de; // 'voce' ou 'maestro'
  final String texto;
  final String id;
  final String quando; // ISO, hora do motor
  final String via; // 'telegram', 'celular'... ('' = app do PC)
  final List<OpcaoChat> opcoes;

  bool get minha => de == 'voce';

  factory MensagemChat.deJson(Map<String, dynamic> j) => MensagemChat(
        de: (j['de'] ?? '') as String,
        texto: (j['texto'] ?? '') as String,
        id: (j['id'] ?? '') as String,
        quando: (j['quando'] ?? '') as String,
        via: (j['via'] ?? '') as String,
        opcoes: [
          for (final o in (j['opcoes'] as List? ?? const []))
            if (o is Map && o['rotulo'] is String && o['texto'] is String)
              OpcaoChat(rotulo: o['rotulo'] as String, texto: o['texto'] as String),
        ],
      );
}

/// O chat: as últimas 25 trocas e se o Maestro ainda está pensando.
class Conversa {
  const Conversa({this.mensagens = const [], this.pensando = false});

  final List<MensagemChat> mensagens;
  final bool pensando;

  factory Conversa.deJson(Map<String, dynamic> j) => Conversa(
        mensagens: [for (final m in (j['mensagens'] as List? ?? const [])) MensagemChat.deJson(m as Map<String, dynamic>)],
        pensando: j['pensando'] == true,
      );
}

/// "2026-12-03T14:05:00-03:00" -> "14:05".
String horaCurta(String quando) => quando.length >= 16 ? quando.substring(11, 16) : '';