// Visual novo do app (04/12/2026), seguindo a imagem aprovada (imagem de direção visual de 04/12/2026, fora do repositório público):
// barra de ícones à esquerda, faixa de indicadores no topo, o painel do Maestro com o robô e a caixa de conversa
// no meio, e na direita Minhas Tarefas, Meu Humor, Próximos Eventos e Agentes em Atividade.
// Aparece no PC com a janela larga (ver inicio.dart). Tudo o que mostra vem da porta do motor (tarefas, humor,
// metas); nada é inventado: o que o motor não tem aparece como "nenhum", nunca com número de enfeite.
// Concluir uma tarefa ou mandar uma mensagem vira pedido para o motor, como no resto do app.
import 'dart:async';
import 'dart:io';
import 'dart:math' as math;
import 'dart:ui' show ImageFilter;

import 'package:material_ui/material_ui.dart';

import '../agenda.dart';
import '../modelos.dart';
import '../porta.dart';
import '../preferencias.dart';
import 'paleta.dart';
import 'robo.dart';

/// Largura mínima da janela para a área de trabalho (abaixo disso, o app usa o layout compacto de sempre).
const larguraAreaDeTrabalho = 1000.0;

/// Abaixo desta largura a área de trabalho aperta: coluna da direita mais fina, topo sem o subtítulo.
const larguraConfortavel = 1400.0;

/// Nome usado na saudação do painel ("Bom dia, Alex!").
const nomeDoDono = 'Alex';

/// Ícone de cada aba na barra da esquerda.
const iconesDaBarra = <String, IconData>{
  'inicio': Icons.home_outlined,
  'conversa': Icons.chat_bubble_outline,
  'quadro': Icons.check_box_outlined,
  'agenda': Icons.calendar_month_outlined,
  'humor': Icons.mood_outlined,
  'metas': Icons.flag_outlined,
  'meudia': Icons.favorite_border_rounded,
  'personalizar': Icons.settings_outlined,
};

/// A área de trabalho inteira. A aba 'inicio' é o painel do Maestro; as outras mostram as telas de sempre
/// ([telas], que ficam vivas por baixo), dentro do cartão do meio.
class AreaDeTrabalho extends StatefulWidget {
  const AreaDeTrabalho({
    super.key,
    required this.fonte,
    required this.abas,
    required this.atual,
    required this.aoEscolher,
    required this.telas,
    required this.aoFalarComMaestro,
    required this.nomeDaAba,
    this.atualizarACada = const Duration(seconds: 30),
    this.preferencias = const Preferencias(),
    this.aoTrocarFoto,
    this.aoTirarFoto,
  });

  final FonteTarefas fonte;

  /// Fundo (imagem ou fundo pronto) e foto de perfil vêm daqui.
  final Preferencias preferencias;

  /// Tocar na bolinha do canto: escolher outra foto / voltar para a letra. null = sem essas opções.
  final Future<void> Function()? aoTrocarFoto;
  final VoidCallback? aoTirarFoto;

  /// As abas da barra, na ordem (sem a 'inicio', que é sempre a primeira).
  final List<String> abas;
  final String atual;
  final ValueChanged<String> aoEscolher;
  final Widget telas;

  /// Mandar um texto ao Maestro (vai para a Conversa).
  final ValueChanged<String> aoFalarComMaestro;
  final String Function(String aba) nomeDaAba;

  /// De quanto em quanto tempo os números se atualizam. null (testes) = sem relógio.
  final Duration? atualizarACada;

  @override
  State<AreaDeTrabalho> createState() => _AreaDeTrabalhoState();
}

/// O que a área de trabalho leu do motor.
/// Um compromisso do cartão "Próximos Eventos" (da agenda do PC ou, sem ela, das tarefas com hora).
class _Compromisso {
  const _Compromisso(this.texto, this.dia, this.hora);

  final String texto;
  final String dia; // AAAA-MM-DD
  final String hora; // vazio = dia inteiro
}

class _Dados {
  const _Dados({this.quadro, this.humor, this.metas, this.agenda, this.online = false, this.leu = false});

  final Quadro? quadro;
  final Humor? humor;
  final Metas? metas;
  final Agenda? agenda; // só com a porta do motor do PC (Google + tarefas com hora + prazos de metas)
  final bool online; // a porta do motor respondeu na última leitura
  final bool leu;

  List<Tarefa> get aFazer => quadro?.daColuna('a_fazer') ?? const [];
  int get pendentes => aFazer.length + (quadro?.daColuna('em_espera').length ?? 0);
  int get atrasadas => [for (final t in aFazer) if (t.atrasada) t].length;

  String get hoje => agenda?.hoje ?? quadro?.hoje ?? '';

  /// De hoje em diante, do mais perto para o mais longe: a agenda do PC (já ordenada pela porta) ou, sem ela, as
  /// tarefas a fazer com hora marcada.
  List<_Compromisso> get compromissos {
    final a = agenda;
    if (a != null) {
      return [for (final i in a.itens) if (i.dia.compareTo(a.hoje) >= 0) _Compromisso(i.titulo, i.dia, i.diaTodo ? '' : i.hora)];
    }
    final hoje = quadro?.hoje ?? '';
    final lista = [for (final t in aFazer) if (t.hora.isNotEmpty && t.dia.compareTo(hoje) >= 0) t]
      ..sort((a, b) => '${a.dia} ${a.hora}'.compareTo('${b.dia} ${b.hora}'));
    return [for (final t in lista) _Compromisso(t.texto, t.dia, t.hora)];
  }

  int get compromissosHoje => [for (final c in compromissos) if (c.dia == hoje) c].length;

  /// O registro de humor mais novo de hoje (o motor manda o mais novo primeiro).
  RegistroHumor? get humorDeHoje {
    final h = humor;
    if (h == null) return null;
    for (final r in h.registros) {
      if (r.dia == h.hoje) return r;
    }
    return null;
  }
}

class _AreaDeTrabalhoState extends State<AreaDeTrabalho> {
  _Dados _dados = const _Dados();
  Timer? _relogio;
  bool _lendo = false;

  @override
  void initState() {
    super.initState();
    _ler();
    final a = widget.atualizarACada;
    if (a != null) _relogio = Timer.periodic(a, (_) => _ler());
  }

  @override
  void dispose() {
    _relogio?.cancel();
    super.dispose();
  }

  Future<void> _ler() async {
    if (_lendo) return;
    _lendo = true;
    Quadro? quadro;
    Humor? humor;
    Metas? metas;
    var online = false;
    try {
      quadro = await widget.fonte.buscar();
      online = true;
    } catch (_) {
      // porta desligada: os cartões mostram que o motor está fora
    }
    try {
      humor = await widget.fonte.buscarHumor();
    } catch (_) {
      // sem humor: o cartão pede o registro
    }
    try {
      metas = await widget.fonte.buscarMetas();
    } catch (_) {
      // sem metas: o topo mostra que não leu
    }
    Agenda? agenda;
    final fonte = widget.fonte;
    if (online && fonte is FonteAgenda) {
      final h = DateTime.now();
      try {
        agenda = await (fonte as FonteAgenda).buscarAgenda(quadro?.hoje ?? isoDia(DateTime(h.year, h.month, h.day)), 7);
      } catch (_) {
        // porta antiga ou agenda fora: o cartão volta às tarefas com hora
      }
    }
    _lendo = false;
    if (!mounted) return;
    setState(() =>
        _dados = _Dados(quadro: quadro, humor: humor, metas: metas, agenda: agenda, online: online, leu: true));
  }

  /// Pedir a Agenda sem a aba (fonte sem agenda, como a da nuvem) abre o quadro, como antes.
  void _escolher(String aba) =>
      widget.aoEscolher(aba == 'agenda' && !widget.abas.contains('agenda') ? 'quadro' : aba);

  void _avisar(String texto) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(texto)));
  }

  /// Tocar no círculo da tarefa: pede ao motor para mover para "Feito" e mostra a frase dele.
  Future<void> _concluir(Tarefa t) async {
    try {
      final r = await widget.fonte.mover(t.id, 'feito');
      if (!mounted) return;
      _avisar(r.mensagem.isEmpty ? (r.ok ? 'Tarefa concluída.' : 'O motor não concluiu a tarefa.') : r.mensagem);
    } on PortaErro catch (e) {
      if (mounted) _avisar(e.mensagem);
    }
    await _ler();
  }

  void _buscar(String texto) {
    final q = texto.trim().toLowerCase();
    if (q.isEmpty) return;
    final achadas = [for (final t in _dados.quadro?.tarefas ?? const <Tarefa>[]) if (t.texto.toLowerCase().contains(q)) t];
    if (achadas.isEmpty) {
      _avisar('Nada encontrado para "$texto".');
      return;
    }
    widget.aoEscolher('quadro');
    _avisar(achadas.length == 1 ? 'Achei 1 tarefa: ${achadas.first.texto}' : 'Achei ${achadas.length} tarefas com "$texto".');
  }

  @override
  Widget build(BuildContext context) {
    final noInicio = widget.atual == 'inicio';
    final compacto = MediaQuery.sizeOf(context).width < larguraConfortavel;
    return Theme(
      data: temaOrquestria(),
      child: Scaffold(
        backgroundColor: Colors.transparent,
        body: Stack(fit: StackFit.expand, children: [
          FundoDaArea(preferencias: widget.preferencias, animar: widget.atualizarACada != null),
          Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            _BarraDeIcones(
              abas: ['inicio', ...widget.abas],
              atual: widget.atual,
              aoEscolher: widget.aoEscolher,
              nome: (a) => a == 'inicio' ? 'Início' : widget.nomeDaAba(a),
            ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(8, 14, 22, 18),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  _BarraDoTopo(
                      dados: _dados,
                      aoEscolher: _escolher,
                      aoBuscar: _buscar,
                      avisar: _avisar,
                      compacto: compacto,
                      foto: widget.preferencias.foto,
                      aoTrocarFoto: widget.aoTrocarFoto,
                      aoTirarFoto: widget.preferencias.temFoto ? widget.aoTirarFoto : null),
                  const SizedBox(height: 18),
                  Expanded(
                    child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      Expanded(
                        child: Stack(fit: StackFit.expand, children: [
                          // as telas de sempre ficam vivas por baixo (o quadro continua se atualizando)
                          Offstage(
                            offstage: noInicio,
                            child: TickerMode(enabled: !noInicio, child: _Cartao(semPreenchimento: true, child: widget.telas)),
                          ),
                          if (noInicio)
                            _PainelMaestro(
                              key: const ValueKey('painel-maestro'),
                              online: _dados.online || !_dados.leu,
                              aoEnviar: widget.aoFalarComMaestro,
                              avisar: _avisar,
                            ),
                        ]),
                      ),
                      SizedBox(width: compacto ? 14 : 20),
                      SizedBox(
                        width: compacto ? 290 : 340,
                        child: _ColunaDireita(
                          dados: _dados,
                          aoEscolher: _escolher,
                          aoConcluir: _concluir,
                          // só a porta do motor do PC tem o player; sem relógio (testes), lê uma vez
                          player: widget.fonte is FontePlayer ? widget.fonte as FontePlayer : null,
                          aCadaPlayer: widget.atualizarACada == null ? null : const Duration(seconds: 1),
                        ),
                      ),
                    ]),
                  ),
                ]),
              ),
            ),
          ]),
        ]),
      ),
    );
  }
}

// ---- peças comuns -------------------------------------------------------------------------------------------------

/// O cartão escuro com a borda azul fina, do jeito da imagem.
class _Cartao extends StatelessWidget {
  const _Cartao({required this.child, this.semPreenchimento = false, this.brilho = false});

  final Widget child;
  final bool semPreenchimento;
  final bool brilho;

  @override
  Widget build(BuildContext context) {
    final raio = BorderRadius.circular(semPreenchimento ? 26 : 20);
    // vidro: o fundo (imagem ou fundo pronto) aparece borrado por trás do cartão
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: raio,
        boxShadow: [
          BoxShadow(color: Paleta.azul.withValues(alpha: brilho ? 0.22 : 0.10), blurRadius: 26, spreadRadius: 1),
        ],
      ),
      child: ClipRRect(
        borderRadius: raio,
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 18, sigmaY: 18),
          child: Container(
            padding: semPreenchimento ? EdgeInsets.zero : const EdgeInsets.fromLTRB(18, 16, 18, 16),
            decoration: BoxDecoration(
              borderRadius: raio,
              border: Border.all(color: Paleta.borda.withValues(alpha: brilho ? 1 : 0.7), width: 1.2),
              gradient: const LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [Color(0xB30E1938), Color(0xA6080F26)],
              ),
            ),
            child: child,
          ),
        ),
      ),
    );
  }
}

/// Quadradinho colorido com um ícone (os ícones dos títulos dos cartões e da faixa do topo).
class _Selo extends StatelessWidget {
  const _Selo({required this.icone, required this.cor, this.cheio = false});

  final IconData icone;
  final Color cor;
  final double tamanho = 30;
  final bool cheio; // círculo cheio (o "✓" verde do topo)

  @override
  Widget build(BuildContext context) => Container(
        width: tamanho,
        height: tamanho,
        decoration: BoxDecoration(
          color: cheio ? cor : cor.withValues(alpha: 0.18),
          shape: cheio ? BoxShape.circle : BoxShape.rectangle,
          borderRadius: cheio ? null : BorderRadius.circular(tamanho * 0.3),
          boxShadow: cheio ? [BoxShadow(color: cor.withValues(alpha: 0.5), blurRadius: 12)] : null,
        ),
        child: Icon(icone, size: tamanho * 0.62, color: cheio ? Paleta.fundo : cor),
      );
}

/// O título de um cartão da direita: ícone, nome e o link à direita ("Ver todas →").
class _TituloCartao extends StatelessWidget {
  const _TituloCartao({required this.icone, required this.cor, required this.titulo, this.direita});

  final IconData icone;
  final Color cor;
  final String titulo;
  final Widget? direita;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Row(children: [
          Icon(icone, color: cor, size: 26),
          const SizedBox(width: 10),
          Expanded(
            child: Text(titulo,
                style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: Paleta.texto),
                overflow: TextOverflow.ellipsis),
          ),
          ?direita,
        ]),
      );
}

class _Link extends StatelessWidget {
  const _Link(this.texto, this.aoTocar, {super.key});

  final String texto;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) => InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: aoTocar,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 2),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            Text(texto, style: const TextStyle(color: Paleta.azulClaro, fontSize: 14, fontWeight: FontWeight.w500)),
            const SizedBox(width: 4),
            const Icon(Icons.arrow_forward_rounded, size: 16, color: Paleta.azulClaro),
          ]),
        ),
      );
}

/// Botão redondo escuro com borda (sol, sino, clipe, microfone).
class _BotaoRedondo extends StatelessWidget {
  const _BotaoRedondo({super.key, required this.icone, required this.dica, required this.aoTocar, this.tamanho = 48, this.selo = 0});

  final IconData icone;
  final String dica;
  final VoidCallback aoTocar;
  final double tamanho;
  final int selo; // número no canto (0 = sem número)

  @override
  Widget build(BuildContext context) => Tooltip(
        message: dica,
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: aoTocar,
          child: Stack(clipBehavior: Clip.none, children: [
            Container(
              width: tamanho,
              height: tamanho,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: Paleta.cartao,
                border: Border.all(color: Paleta.borda, width: 1.2),
              ),
              child: Icon(icone, color: Paleta.texto.withValues(alpha: 0.9), size: tamanho * 0.5),
            ),
            if (selo > 0)
              Positioned(
                right: -2,
                top: -4,
                child: Container(
                  constraints: const BoxConstraints(minWidth: 20, minHeight: 20),
                  padding: const EdgeInsets.symmetric(horizontal: 5),
                  decoration: BoxDecoration(
                    color: Paleta.coral,
                    borderRadius: BorderRadius.circular(10),
                    boxShadow: [BoxShadow(color: Paleta.coral.withValues(alpha: 0.6), blurRadius: 8)],
                  ),
                  alignment: Alignment.center,
                  child: Text('${selo > 9 ? '9+' : selo}',
                      style: const TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.w700)),
                ),
              ),
          ]),
        ),
      );
}

// ---- barra de ícones (esquerda) -----------------------------------------------------------------------------------

class _BarraDeIcones extends StatelessWidget {
  const _BarraDeIcones({required this.abas, required this.atual, required this.aoEscolher, required this.nome});

  final List<String> abas;
  final String atual;
  final ValueChanged<String> aoEscolher;
  final String Function(String) nome;

  Widget _botao(String a) {
    final ativo = a == atual;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 9),
      child: Tooltip(
        message: nome(a),
        child: InkWell(
          key: ValueKey('aba-$a'),
          borderRadius: BorderRadius.circular(18),
          onTap: () => aoEscolher(a),
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 200),
            width: 64,
            height: 64,
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(18),
              gradient: ativo
                  ? const LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: [Color(0xFF2A3FA8), Color(0xFF3B2A8F)],
                    )
                  : null,
              border: Border.all(color: ativo ? Paleta.violeta : Colors.transparent, width: 1.6),
              boxShadow: ativo ? [BoxShadow(color: Paleta.violeta.withValues(alpha: 0.55), blurRadius: 18)] : null,
            ),
            child: Icon(iconesDaBarra[a] ?? Icons.circle_outlined,
                size: 32, color: ativo ? Colors.white : Paleta.textoFraco.withValues(alpha: 0.95)),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final principais = [for (final a in abas) if (a != 'personalizar') a];
    return Container(
      width: 96,
      margin: const EdgeInsets.fromLTRB(12, 12, 8, 12),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(24),
        color: const Color(0xCC070D22),
        border: Border.all(color: Paleta.borda.withValues(alpha: 0.6)),
      ),
      child: Column(children: [
        const SizedBox(height: 18),
        const LogoOnda(tamanho: 56, redondo: false),
        const SizedBox(height: 40),
        Expanded(
          child: SingleChildScrollView(
            child: Column(children: [for (final a in principais) _botao(a)]),
          ),
        ),
        if (abas.contains('personalizar')) _botao('personalizar'),
        const SizedBox(height: 18),
      ]),
    );
  }
}

// ---- barra do topo ------------------------------------------------------------------------------------------------

String _plural(int n, String um, String varios) => '$n ${n == 1 ? um : varios}';

class _BarraDoTopo extends StatelessWidget {
  const _BarraDoTopo(
      {required this.dados,
      required this.aoEscolher,
      required this.aoBuscar,
      required this.avisar,
      this.compacto = false,
      this.foto = '',
      this.aoTrocarFoto,
      this.aoTirarFoto});

  final String foto; // foto de perfil; vazio = a letra do nome
  final Future<void> Function()? aoTrocarFoto;
  final VoidCallback? aoTirarFoto;

  final bool compacto; // janela mais estreita: sem o subtítulo e com a busca menor
  final _Dados dados;
  final ValueChanged<String> aoEscolher;
  final ValueChanged<String> aoBuscar;
  final ValueChanged<String> avisar;

  @override
  Widget build(BuildContext context) {
    final humor = dados.humorDeHoje;
    final metasAtivas = dados.metas?.ativas.length;
    final nada = dados.leu ? 'motor desligado' : '…';
    return SizedBox(
      height: 76,
      child: Row(children: [
        const LogoOnda(tamanho: 52),
        const SizedBox(width: 14),
        if (compacto)
          const Text.rich(TextSpan(children: [
            TextSpan(text: 'OrquestrIA ', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: Paleta.texto)),
            TextSpan(text: 'v3', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: Paleta.azulClaro)),
          ]))
        else
        const Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text.rich(TextSpan(children: [
            TextSpan(text: 'OrquestrIA ', style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700, color: Paleta.texto)),
            TextSpan(text: 'v3', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w600, color: Paleta.azulClaro)),
          ])),
          SizedBox(height: 2),
          Text('Seu Assistente Pessoal Inteligente', style: TextStyle(fontSize: 13, color: Paleta.textoFraco)),
        ]),
        SizedBox(width: compacto ? 14 : 26),
        Flexible(
          child: Container(
            height: 70,
            padding: const EdgeInsets.symmetric(horizontal: 10),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(22),
              border: Border.all(color: Paleta.bordaForte.withValues(alpha: 0.55), width: 1.2),
              gradient: const LinearGradient(colors: [Color(0xDD101B3D), Color(0xBB0D1632)]),
              boxShadow: [BoxShadow(color: Paleta.azul.withValues(alpha: 0.10), blurRadius: 24)],
            ),
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(children: [
                _PilulaHoje(aoTocar: () => aoEscolher('quadro')),
                const SizedBox(width: 10),
                _Indicador(
                  selo: const _Selo(icone: Icons.calendar_month_outlined, cor: Paleta.azul),
                  titulo: 'Agenda',
                  detalhe: dados.online ? _plural(dados.compromissosHoje, 'compromisso', 'compromissos') : nada,
                  aoTocar: () => aoEscolher('agenda'),
                ),
                _Indicador(
                  selo: const _Selo(icone: Icons.check_rounded, cor: Paleta.verde, cheio: true),
                  titulo: 'Tarefas',
                  detalhe: dados.online ? _plural(dados.pendentes, 'pendente', 'pendentes') : nada,
                  aoTocar: () => aoEscolher('quadro'),
                ),
                _Indicador(
                  selo: const _Selo(icone: Icons.bar_chart_rounded, cor: Paleta.azulClaro),
                  titulo: 'Projetos',
                  detalhe: metasAtivas == null ? nada : _plural(metasAtivas, 'ativo', 'ativos'),
                  aoTocar: () => aoEscolher('metas'),
                ),
                _Indicador(
                  selo: SizedBox(
                    width: 30,
                    child: Text(humor == null ? '🙂' : notasHumor[humor.nota]?.$1 ?? '🙂',
                        textAlign: TextAlign.center, style: const TextStyle(fontSize: 24)),
                  ),
                  titulo: 'Humor',
                  detalhe: humor == null ? 'Como você está?' : notasHumor[humor.nota]?.$2 ?? '',
                  aoTocar: () => aoEscolher('humor'),
                ),
              ]),
            ),
          ),
        ),
        SizedBox(width: compacto ? 12 : 22),
        _CaixaDeBusca(aoBuscar: aoBuscar, largura: compacto ? 150 : 210),
        const SizedBox(width: 12),
        _BotaoRedondo(
          key: const ValueKey('topo-personalizar'),
          icone: Icons.wb_sunny_outlined,
          dica: 'Personalizar',
          aoTocar: () => aoEscolher('personalizar'),
        ),
        const SizedBox(width: 12),
        _BotaoRedondo(
          key: const ValueKey('topo-avisos'),
          icone: Icons.notifications_none_rounded,
          dica: 'Avisos',
          selo: dados.atrasadas,
          aoTocar: () {
            if (dados.atrasadas > 0) {
              aoEscolher('quadro');
              avisar(_plural(dados.atrasadas, 'tarefa atrasada', 'tarefas atrasadas'));
            } else {
              avisar('Nenhum aviso agora.');
            }
          },
        ),
        const SizedBox(width: 12),
        _Avatar(
          foto: foto,
          aoPersonalizar: () => aoEscolher('personalizar'),
          aoTrocarFoto: aoTrocarFoto,
          aoTirarFoto: aoTirarFoto,
        ),
      ]),
    );
  }
}

/// A bolinha do canto: a foto de perfil (ou a letra do nome). Tocar abre um menu curto.
class _Avatar extends StatelessWidget {
  const _Avatar({required this.foto, required this.aoPersonalizar, this.aoTrocarFoto, this.aoTirarFoto});

  final String foto;
  final VoidCallback aoPersonalizar;
  final Future<void> Function()? aoTrocarFoto;
  final VoidCallback? aoTirarFoto;

  @override
  Widget build(BuildContext context) {
    final letra = Center(
      child: Text(nomeDoDono.substring(0, 1),
          style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w700, color: Colors.white)),
    );
    final bolinha = Container(
      width: 52,
      height: 52,
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: Paleta.degradeAtivo,
        border: Border.all(color: Paleta.violetaClaro, width: 2),
      ),
      child: foto.isEmpty
          ? letra
          : Image.file(File(foto),
              key: const ValueKey('foto-perfil'),
              fit: BoxFit.cover,
              gaplessPlayback: true,
              errorBuilder: (_, _, _) => letra), // foto que sumiu do disco = a letra, sem erro
    );
    if (aoTrocarFoto == null) {
      return Tooltip(
        message: 'Personalizar',
        child: InkWell(customBorder: const CircleBorder(), onTap: aoPersonalizar, child: bolinha),
      );
    }
    return PopupMenuButton<String>(
      key: const ValueKey('topo-avatar'),
      tooltip: 'Perfil',
      offset: const Offset(0, 60),
      color: Paleta.cartaoClaro,
      onSelected: (o) {
        if (o == 'foto') aoTrocarFoto!();
        if (o == 'tirar') aoTirarFoto?.call();
        if (o == 'personalizar') aoPersonalizar();
      },
      itemBuilder: (_) => [
        PopupMenuItem(value: 'foto', child: Text(foto.isEmpty ? 'Colocar foto' : 'Trocar foto')),
        if (aoTirarFoto != null) const PopupMenuItem(value: 'tirar', child: Text('Tirar foto')),
        const PopupMenuItem(value: 'personalizar', child: Text('Personalizar')),
      ],
      child: bolinha,
    );
  }
}

/// O fundo da área de trabalho: a imagem escolhida (com um véu escuro) ou um fundo pronto, com manchas de luz
/// que andam bem devagar. Nos testes (animar = false) fica parado.
class FundoDaArea extends StatefulWidget {
  const FundoDaArea({super.key, required this.preferencias, this.animar = true});

  final Preferencias preferencias;
  final bool animar;

  @override
  State<FundoDaArea> createState() => _FundoDaAreaState();
}

class _FundoDaAreaState extends State<FundoDaArea> with SingleTickerProviderStateMixin {
  late final AnimationController _ciclo =
      AnimationController(vsync: this, duration: const Duration(seconds: 24));

  @override
  void initState() {
    super.initState();
    if (widget.animar) _ciclo.repeat(reverse: true);
  }

  @override
  void dispose() {
    _ciclo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.preferencias;
    final (base, manchas) = desenhoDosFundos[p.fundoPronto] ?? desenhoDosFundos['noite']!;
    final luzes = AnimatedBuilder(
      animation: _ciclo,
      builder: (_, _) {
        final t = Curves.easeInOut.transform(_ciclo.value);
        return Stack(fit: StackFit.expand, children: [
          for (final (i, (onde, raio, cor)) in manchas.indexed)
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: RadialGradient(
                  // cada mancha anda um pouquinho, para um lado diferente
                  center: onde + Alignment(0.18 * (i.isEven ? t : -t), 0.12 * (i.isEven ? -t : t)),
                  radius: raio,
                  colors: [cor, cor.withValues(alpha: 0)],
                ),
              ),
            ),
        ]);
      },
    );
    return Stack(fit: StackFit.expand, children: [
      ColoredBox(color: base),
      if (p.temFundo) ...[
        Image.file(
          File(p.fundo),
          key: const ValueKey('area-imagem-fundo'),
          fit: BoxFit.cover,
          gaplessPlayback: true,
          errorBuilder: (_, _, _) => luzes, // imagem que sumiu = fundo pronto
        ),
        // véu escuro: o mesmo ajuste de Personalizar, sem deixar a foto sumir de vez nem o texto ilegível
        ColoredBox(color: Paleta.fundo.withValues(alpha: p.veu.clamp(0.25, 0.85))),
      ] else
        luzes,
    ]);
  }
}

class _PilulaHoje extends StatelessWidget {
  const _PilulaHoje({required this.aoTocar});

  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) => InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: aoTocar,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          decoration: BoxDecoration(
            color: Paleta.cartaoClaro,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: Paleta.borda.withValues(alpha: 0.7)),
          ),
          child: const Row(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.calendar_today_outlined, size: 20, color: Paleta.texto),
            SizedBox(width: 8),
            Text('Hoje', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: Paleta.texto)),
            SizedBox(width: 6),
            Icon(Icons.keyboard_arrow_down_rounded, size: 20, color: Paleta.texto),
          ]),
        ),
      );
}

class _Indicador extends StatelessWidget {
  const _Indicador({required this.selo, required this.titulo, required this.detalhe, required this.aoTocar});

  final Widget selo;
  final String titulo;
  final String detalhe;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) => InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: aoTocar,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            selo,
            const SizedBox(width: 10),
            Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(titulo, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600, color: Paleta.texto)),
              const SizedBox(height: 2),
              Text(detalhe, style: const TextStyle(fontSize: 13, color: Paleta.textoFraco)),
            ]),
          ]),
        ),
      );
}

class _CaixaDeBusca extends StatefulWidget {
  const _CaixaDeBusca({required this.aoBuscar, this.largura = 210});

  final ValueChanged<String> aoBuscar;
  final double largura;

  @override
  State<_CaixaDeBusca> createState() => _CaixaDeBuscaState();
}

class _CaixaDeBuscaState extends State<_CaixaDeBusca> {
  final _campo = TextEditingController();

  @override
  void dispose() {
    _campo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Container(
        width: widget.largura,
        height: 52,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(26),
          color: Paleta.cartao,
          border: Border.all(color: Paleta.borda, width: 1.2),
        ),
        child: Row(children: [
          const Icon(Icons.search, color: Paleta.textoFraco, size: 24),
          const SizedBox(width: 10),
          Expanded(
            child: TextField(
              key: const ValueKey('topo-busca'),
              controller: _campo,
              style: const TextStyle(color: Paleta.texto, fontSize: 15),
              cursorColor: Paleta.azulClaro,
              decoration: const InputDecoration(
                isDense: true,
                border: InputBorder.none,
                hintText: 'Buscar...',
                hintStyle: TextStyle(color: Paleta.textoFraco, fontSize: 16),
              ),
              onSubmitted: widget.aoBuscar,
            ),
          ),
        ]),
      );
}

// ---- painel do Maestro (meio) -------------------------------------------------------------------------------------

/// Os quatro atalhos do lado do robô: (ícone, cor, rótulo, pedido que vai para a caixa de conversa).
const _atalhos = <(IconData, Color, String, String)>[
  (Icons.bolt, Paleta.violetaClaro, 'Resumir meus e-mails', 'Resuma meus e-mails e destaque o que exige minha atenção.'),
  (Icons.check_circle_outline, Paleta.verde, 'Criar tarefa de trabalho', 'Quero criar uma nova tarefa de trabalho: '),
  (Icons.calendar_month_outlined, Paleta.amarelo, 'Ver minha agenda', 'Mostre meus próximos compromissos.'),
  (Icons.folder_rounded, Paleta.violetaClaro, 'Acessar projetos', 'Vamos revisar meus projetos ativos.'),
];

/// As sugestões embaixo da caixa: (rótulo, pedido). As três primeiras ficam à mostra; o resto vai no "Mais".
const _sugestoes = <(String, String)>[
  ('Planejar meu dia', 'Planeje meu dia considerando minhas tarefas e agenda.'),
  ('Analisar documentos', 'Ajude-me a analisar este documento: '),
  ('Criar um projeto', 'Quero estruturar um novo projeto: '),
  ('Resumo da semana', 'Faça um resumo da minha semana.'),
  ('Como estão minhas metas?', 'Como estão minhas metas?'),
  ('Tarefas atrasadas', 'Quais tarefas estão atrasadas?'),
];

String saudacao(DateTime agora) => agora.hour < 12 ? 'Bom dia' : (agora.hour < 18 ? 'Boa tarde' : 'Boa noite');

class _PainelMaestro extends StatefulWidget {
  const _PainelMaestro({super.key, required this.online, required this.aoEnviar, required this.avisar});

  final bool online;
  final ValueChanged<String> aoEnviar;
  final ValueChanged<String> avisar;

  @override
  State<_PainelMaestro> createState() => _PainelMaestroState();
}

class _PainelMaestroState extends State<_PainelMaestro> {
  final _campo = TextEditingController();
  final _foco = FocusNode();

  @override
  void dispose() {
    _campo.dispose();
    _foco.dispose();
    super.dispose();
  }

  void _escrever(String pedido) {
    _campo.text = pedido;
    _campo.selection = TextSelection.collapsed(offset: pedido.length);
    _foco.requestFocus();
  }

  void _enviar() {
    final t = _campo.text.trim();
    if (t.isEmpty) {
      _foco.requestFocus();
      return;
    }
    _campo.clear();
    widget.aoEnviar(t);
  }

  @override
  Widget build(BuildContext context) => _Cartao(
        semPreenchimento: true,
        brilho: true,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(child: LayoutBuilder(builder: (context, c) => _heroi(c.maxWidth, c.maxHeight))),
          Padding(padding: const EdgeInsets.fromLTRB(22, 8, 22, 0), child: _caixa()),
          Padding(padding: const EdgeInsets.fromLTRB(22, 12, 22, 18), child: _linhaSugestoes()),
        ]),
      );

  Widget _heroi(double w, double h) {
    final atalhos = w >= 560; // cartão estreito: só o robô, no meio
    final larguraAtalho = math.min(300.0, w * 0.38);
    final robo = math.max(200.0, math.min(h * 0.88, w * (atalhos ? 0.46 : 0.70)));
    final topoAtalhos = math.max(120.0, math.min(h * 0.40, h - 316));
    final centroRobo = atalhos ? w * 0.30 : w * 0.5;
    return Stack(clipBehavior: Clip.hardEdge, children: [
      const Positioned.fill(child: OndasDeLuz()),
      // o robô, à esquerda do meio, saindo de baixo
      Positioned(left: centroRobo - robo * 0.47, bottom: -robo * 0.18, child: RoboMaestro(tamanho: robo)),
      // saudação
      Positioned(
        left: 40,
        top: 30,
        right: 40,
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _chipMaestro(),
          const SizedBox(height: 18),
          Text.rich(
            TextSpan(children: [
              TextSpan(text: '${saudacao(DateTime.now())}, '),
              TextSpan(
                text: '$nomeDoDono!',
                style: TextStyle(
                  foreground: Paint()
                    ..shader = const LinearGradient(colors: [Paleta.lilas, Color(0xFF8E7BFF)])
                        .createShader(const Rect.fromLTWH(0, 0, 640, 60)),
                ),
              ),
              const TextSpan(text: ' 👋'),
            ]),
            key: const ValueKey('maestro-saudacao'),
            style: TextStyle(
                fontSize: (w * 0.052).clamp(34.0, 56.0), fontWeight: FontWeight.w800, color: Colors.white, height: 1.1),
          ),
          const SizedBox(height: 8),
          Text('Como posso ajudar você hoje?',
              style: TextStyle(fontSize: (w * 0.026).clamp(18.0, 28.0), color: const Color(0xFFDCE6FF))),
        ]),
      ),
      // atalhos à direita
      if (atalhos)
        Positioned(
        right: w * 0.09,
        top: topoAtalhos,
        child: Column(children: [
          for (final a in _atalhos)
            Padding(
              padding: const EdgeInsets.only(bottom: 14),
              child: _Atalho(
                  icone: a.$1, cor: a.$2, rotulo: a.$3, largura: larguraAtalho, aoTocar: () => _escrever(a.$4)),
            ),
        ]),
      ),
      // as bolinhas embaixo, à esquerda
      Positioned(
        left: 34,
        bottom: 14,
        child: Row(children: [
          for (var i = 0; i < 4; i++)
            Container(
              width: 9,
              height: 9,
              margin: const EdgeInsets.only(right: 8),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: i == 0 ? Paleta.azulClaro : Paleta.textoFraco.withValues(alpha: 0.5),
                boxShadow: i == 0 ? [BoxShadow(color: Paleta.azulClaro.withValues(alpha: 0.8), blurRadius: 8)] : null,
              ),
            ),
        ]),
      ),
    ]);
  }

  Widget _chipMaestro() => Row(mainAxisSize: MainAxisSize.min, children: [
        Container(
          padding: const EdgeInsets.fromLTRB(8, 6, 14, 6),
          decoration: BoxDecoration(color: const Color(0xFF1B2552), borderRadius: BorderRadius.circular(22)),
          child: const Row(mainAxisSize: MainAxisSize.min, children: [
            LogoOnda(tamanho: 26),
            SizedBox(width: 8),
            Text('MAESTRO', style: TextStyle(fontWeight: FontWeight.w700, letterSpacing: 0.4, color: Paleta.texto)),
          ]),
        ),
        const SizedBox(width: 14),
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: widget.online ? Paleta.verde : Paleta.coral,
            boxShadow: [BoxShadow(color: (widget.online ? Paleta.verde : Paleta.coral).withValues(alpha: 0.8), blurRadius: 8)],
          ),
        ),
        const SizedBox(width: 7),
        Text(widget.online ? 'Online' : 'Desligado',
            key: const ValueKey('maestro-situacao'),
            style: TextStyle(color: widget.online ? Paleta.amarelo : Paleta.coral, fontSize: 15)),
      ]);

  Widget _caixa() => Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(26),
          color: const Color(0xCC0A1330),
          border: Border.all(color: Paleta.borda.withValues(alpha: 0.8)),
        ),
        child: Row(children: [
          _BotaoRedondo(
            icone: Icons.attach_file_rounded,
            dica: 'Anexar arquivo',
            tamanho: 58,
            aoTocar: () => widget.avisar('Anexar arquivo ainda não está ligado ao motor.'),
          ),
          const SizedBox(width: 12),
          _BotaoRedondo(
            icone: Icons.mic_none_rounded,
            dica: 'Falar',
            tamanho: 58,
            aoTocar: () => widget.avisar('Falar com o Maestro pelo app ainda não está ligado.'),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: TextField(
              key: const ValueKey('maestro-campo'),
              controller: _campo,
              focusNode: _foco,
              style: const TextStyle(color: Paleta.texto, fontSize: 17),
              cursorColor: Paleta.azulClaro,
              textInputAction: TextInputAction.send,
              onSubmitted: (_) => _enviar(),
              decoration: InputDecoration(
                hintText: 'Digite sua solicitação para o Maestro...',
                hintStyle: const TextStyle(color: Paleta.textoFraco, fontSize: 17),
                filled: true,
                fillColor: const Color(0xFF0B1638),
                contentPadding: const EdgeInsets.symmetric(horizontal: 24, vertical: 20),
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(32),
                  borderSide: BorderSide(color: Paleta.borda.withValues(alpha: 0.9)),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(32),
                  borderSide: const BorderSide(color: Paleta.violeta, width: 1.4),
                ),
              ),
            ),
          ),
          const SizedBox(width: 14),
          Tooltip(
            message: 'Enviar',
            child: InkWell(
              key: const ValueKey('maestro-enviar'),
              customBorder: const CircleBorder(),
              onTap: _enviar,
              child: Container(
                width: 64,
                height: 64,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: Paleta.degradeAtivo,
                  boxShadow: [BoxShadow(color: Paleta.violeta.withValues(alpha: 0.6), blurRadius: 20)],
                ),
                child: const Icon(Icons.send_rounded, color: Colors.white, size: 30),
              ),
            ),
          ),
        ]),
      );

  Widget _linhaSugestoes() => Wrap(
        spacing: 12,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          const Row(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.lightbulb_outline, color: Paleta.texto, size: 20),
            SizedBox(width: 6),
            Text('Sugestões:', style: TextStyle(color: Paleta.texto, fontSize: 15)),
          ]),
          for (var i = 0; i < 3; i++)
            _ChipSugestao(rotulo: _sugestoes[i].$1, verde: i == 2, aoTocar: () => _escrever(_sugestoes[i].$2)),
          PopupMenuButton<String>(
            tooltip: 'Mais sugestões',
            color: Paleta.cartaoClaro,
            onSelected: _escrever,
            itemBuilder: (_) => [
              for (final s in _sugestoes.skip(3)) PopupMenuItem<String>(value: s.$2, child: Text(s.$1)),
            ],
            child: const _ChipSugestao(rotulo: 'Mais', seta: true),
          ),
        ],
      );
}

class _Atalho extends StatelessWidget {
  const _Atalho(
      {required this.icone, required this.cor, required this.rotulo, required this.aoTocar, this.largura = 300});

  final double largura;
  final IconData icone;
  final Color cor;
  final String rotulo;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) => InkWell(
        borderRadius: BorderRadius.circular(32),
        onTap: aoTocar,
        child: Container(
          width: largura,
          height: 62,
          padding: const EdgeInsets.symmetric(horizontal: 10),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(32),
            gradient: const LinearGradient(colors: [Color(0xE6141E4A), Color(0xE60E1636)]),
            border: Border.all(color: cor.withValues(alpha: 0.45), width: 1.2),
            boxShadow: [BoxShadow(color: Colors.black.withValues(alpha: 0.3), blurRadius: 14, offset: const Offset(0, 6))],
          ),
          child: Row(children: [
            Container(
              width: 42,
              height: 42,
              decoration: BoxDecoration(shape: BoxShape.circle, color: cor.withValues(alpha: 0.18)),
              child: Icon(icone, color: cor, size: 24),
            ),
            const SizedBox(width: 16),
            Expanded(
              child: Text(rotulo,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: largura < 280 ? 15 : 18, fontWeight: FontWeight.w500, color: Paleta.texto)),
            ),
          ]),
        ),
      );
}

class _ChipSugestao extends StatelessWidget {
  const _ChipSugestao({required this.rotulo, this.aoTocar, this.verde = false, this.seta = false});

  final String rotulo;
  final VoidCallback? aoTocar; // null = quem toca é o "Mais" (menu)
  final bool verde;
  final bool seta;

  @override
  Widget build(BuildContext context) {
    final cor = verde ? Paleta.verde : Paleta.violeta;
    final corpo = Container(
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 10),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(22),
        color: cor.withValues(alpha: 0.10),
        border: Border.all(color: cor.withValues(alpha: 0.35)),
      ),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (verde) ...[
          const Icon(Icons.check_circle, color: Paleta.verde, size: 16),
          const SizedBox(width: 6),
        ],
        Text(rotulo, style: const TextStyle(color: Paleta.texto, fontSize: 15)),
        if (seta) ...[
          const SizedBox(width: 4),
          const Icon(Icons.keyboard_arrow_down_rounded, color: Paleta.texto, size: 18),
        ],
      ]),
    );
    final toque = aoTocar;
    if (toque == null) return corpo;
    return InkWell(borderRadius: BorderRadius.circular(22), onTap: toque, child: corpo);
  }
}

// ---- coluna da direita --------------------------------------------------------------------------------------------

class _ColunaDireita extends StatelessWidget {
  const _ColunaDireita(
      {required this.dados, required this.aoEscolher, required this.aoConcluir, this.player, this.aCadaPlayer});

  final _Dados dados;
  final ValueChanged<String> aoEscolher;
  final ValueChanged<Tarefa> aoConcluir;
  final FontePlayer? player;
  final Duration? aCadaPlayer;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _CartaoTarefas(dados: dados, aoEscolher: aoEscolher, aoConcluir: aoConcluir),
          const SizedBox(height: 16),
          _CartaoHumor(dados: dados, aoAbrir: () => aoEscolher('humor')),
          const SizedBox(height: 16),
          _CartaoEventos(dados: dados, aoAbrir: () => aoEscolher('agenda')),
          const SizedBox(height: 16),
          _CartaoAgentes(online: dados.online, leu: dados.leu, aoAbrir: () => aoEscolher('conversa')),
          if (player != null) ...[
            const SizedBox(height: 16),
            CartaoPlayer(key: const ValueKey('cartao-player'), player: player!, aCada: aCadaPlayer),
          ],
        ]),
      );
}

/// "Hoje" vermelho (atrasada ou prioridade alta), "Hoje" azul, "Amanhã" ou a data com o calendariozinho.
Widget _seloPrazo(Tarefa t, String hoje) {
  final amanha = DateTime.tryParse(hoje)?.add(const Duration(days: 1));
  final ehAmanha = amanha != null && t.dia == amanha.toIso8601String().substring(0, 10);
  final urgente = t.atrasada || (t.dia == hoje && t.prioridade == 'alta');
  final String texto;
  Color fundo = Paleta.cartaoClaro;
  Color cor = Paleta.texto;
  var calendario = false;
  if (t.atrasada) {
    texto = 'Atrasada';
  } else if (t.dia == hoje) {
    texto = 'Hoje';
  } else if (ehAmanha) {
    texto = 'Amanhã';
  } else if (t.dia.isEmpty) {
    return const SizedBox.shrink();
  } else {
    texto = diaCurto(t.dia, hoje);
    calendario = true;
  }
  if (urgente) {
    fundo = Paleta.vermelhoFundo;
    cor = const Color(0xFFFF8FA5);
  } else if (texto == 'Hoje') {
    fundo = Paleta.azulFundo;
    cor = Paleta.azulClaro;
  }
  return Container(
    padding: EdgeInsets.symmetric(horizontal: calendario ? 6 : 10, vertical: 5),
    decoration: BoxDecoration(color: calendario ? Colors.transparent : fundo, borderRadius: BorderRadius.circular(10)),
    child: Row(mainAxisSize: MainAxisSize.min, children: [
      if (calendario) ...[
        const Icon(Icons.calendar_month_outlined, size: 16, color: Paleta.textoFraco),
        const SizedBox(width: 5),
      ],
      Text(texto, style: TextStyle(color: cor, fontSize: 13, fontWeight: FontWeight.w600)),
    ]),
  );
}

class _CartaoTarefas extends StatelessWidget {
  const _CartaoTarefas({required this.dados, required this.aoEscolher, required this.aoConcluir});

  final _Dados dados;
  final ValueChanged<String> aoEscolher;
  final ValueChanged<Tarefa> aoConcluir;

  @override
  Widget build(BuildContext context) {
    final hoje = dados.quadro?.hoje ?? '';
    // atrasadas primeiro, depois por dia (sem dia no fim) e hora
    final lista = [...dados.aFazer]..sort((a, b) {
        if (a.atrasada != b.atrasada) return a.atrasada ? -1 : 1;
        final da = a.dia.isEmpty ? '9999' : a.dia, db = b.dia.isEmpty ? '9999' : b.dia;
        return '$da ${a.hora}'.compareTo('$db ${b.hora}');
      });
    return _Cartao(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _TituloCartao(
          icone: Icons.check_box_outlined,
          cor: Paleta.verde,
          titulo: 'Minhas Tarefas',
          direita: _Link('Ver todas', () => aoEscolher('quadro'), key: const ValueKey('tarefas-ver-todas')),
        ),
        if (!dados.online)
          _Vazio(dados.leu ? 'O motor está desligado. As tarefas voltam quando ele ligar.' : 'Carregando…')
        else if (lista.isEmpty)
          const _Vazio('Nenhuma tarefa a fazer. Tudo em dia!')
        else
          for (final t in lista.take(4))
            Padding(
              key: ValueKey('tarefa-${t.id}'),
              padding: const EdgeInsets.symmetric(vertical: 7),
              child: Row(children: [
                Tooltip(
                  message: 'Concluir',
                  child: InkWell(
                    key: ValueKey('concluir-${t.id}'),
                    customBorder: const CircleBorder(),
                    onTap: () => aoConcluir(t),
                    child: Container(
                      width: 26,
                      height: 26,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        border: Border.all(color: Paleta.azulClaro.withValues(alpha: 0.75), width: 1.8),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Text(t.texto,
                      overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 15, color: Paleta.texto)),
                ),
                const SizedBox(width: 8),
                _seloPrazo(t, hoje),
              ]),
            ),
      ]),
    );
  }
}

class _Vazio extends StatelessWidget {
  const _Vazio(this.texto);

  final String texto;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Text(texto, style: const TextStyle(color: Paleta.textoFraco, fontSize: 14)),
      );
}

class _CartaoHumor extends StatelessWidget {
  const _CartaoHumor({required this.dados, required this.aoAbrir});

  final _Dados dados;
  final VoidCallback aoAbrir;

  @override
  Widget build(BuildContext context) {
    final r = dados.humorDeHoje;
    final nota = r == null ? null : notasHumor[r.nota];
    // barrinhas: as últimas notas (até 5), da mais velha para a mais nova
    final notas = [for (final x in (dados.humor?.registros ?? const <RegistroHumor>[]).take(5)) x.nota].reversed.toList();
    final String detalhe;
    if (r == null) {
      detalhe = 'Ainda sem registro hoje. Toque para contar como está.';
    } else if (r.texto.isNotEmpty) {
      detalhe = r.texto;
    } else {
      detalhe = 'Registrado hoje às ${r.hora}.';
    }
    return InkWell(
      key: const ValueKey('cartao-humor'),
      borderRadius: BorderRadius.circular(20),
      onTap: aoAbrir,
      child: _Cartao(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _TituloCartao(
            icone: Icons.mood_outlined,
            cor: Paleta.amarelo,
            titulo: 'Meu Humor',
            direita: _Barrinhas(notas),
          ),
          Row(children: [
            Container(
              width: 84,
              height: 84,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(colors: [Paleta.laranja.withValues(alpha: 0.45), Colors.transparent]),
              ),
              child: Text(nota?.$1 ?? '🙂', style: const TextStyle(fontSize: 52)),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(nota == null ? 'Como você está?' : '${nota.$2}!',
                    style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                        color: nota == null ? Paleta.amarelo : Paleta.verde)),
                const SizedBox(height: 4),
                Text(detalhe,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 14, color: Paleta.texto)),
              ]),
            ),
          ]),
        ]),
      ),
    );
  }
}

/// As barrinhas do canto do cartão de humor (as últimas notas, de 1 a 5).
class _Barrinhas extends StatelessWidget {
  const _Barrinhas(this.notas);

  final List<int> notas;

  @override
  Widget build(BuildContext context) {
    final lista = notas.isEmpty ? const [1, 2, 1, 2, 1] : notas;
    return Row(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.end, children: [
      for (final n in lista)
        Container(
          width: 6,
          height: 6.0 + 5.0 * n.clamp(1, 5),
          margin: const EdgeInsets.only(left: 5),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(3),
            gradient: LinearGradient(
              begin: Alignment.bottomCenter,
              end: Alignment.topCenter,
              colors: notas.isEmpty
                  ? [Paleta.textoFraco.withValues(alpha: 0.3), Paleta.textoFraco.withValues(alpha: 0.3)]
                  : const [Paleta.azul, Paleta.violeta],
            ),
          ),
        ),
    ]);
  }
}

class _CartaoEventos extends StatelessWidget {
  const _CartaoEventos({required this.dados, required this.aoAbrir});

  final _Dados dados;
  final VoidCallback aoAbrir;

  @override
  Widget build(BuildContext context) {
    final hoje = dados.hoje;
    const cores = [Paleta.violeta, Paleta.verde, Paleta.azul];
    final lista = dados.compromissos.take(3).toList();
    return _Cartao(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _TituloCartao(
          icone: Icons.calendar_month_outlined,
          cor: Paleta.azulClaro,
          titulo: 'Próximos Eventos',
          direita: _Link('Ver agenda', aoAbrir),
        ),
        if (!dados.online)
          _Vazio(dados.leu ? 'O motor está desligado.' : 'Carregando…')
        else if (lista.isEmpty)
          _Vazio(dados.agenda != null ? 'Nada na agenda nos próximos 7 dias.' : 'Nenhum compromisso com hora marcada.')
        else
          for (var i = 0; i < lista.length; i++)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 7),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Container(
                  width: 14,
                  height: 14,
                  margin: const EdgeInsets.only(top: 3, right: 16, left: 4),
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: cores[i % cores.length],
                    boxShadow: [BoxShadow(color: cores[i % cores.length].withValues(alpha: 0.6), blurRadius: 8)],
                  ),
                ),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(lista[i].texto,
                        overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 15, color: Paleta.texto)),
                    const SizedBox(height: 3),
                    Text(_quandoNoCartao(lista[i], hoje),
                        style: const TextStyle(fontSize: 13, color: Paleta.textoFraco)),
                  ]),
                ),
              ]),
            ),
      ]),
    );
  }
}

String _quandoNoCartao(_Compromisso c, String hoje) {
  final hora = c.hora.isEmpty ? 'Dia inteiro' : c.hora;
  return c.dia == hoje ? hora : '$hora · ${diaCurto(c.dia, hoje)}';
}

class _CartaoAgentes extends StatelessWidget {
  const _CartaoAgentes({required this.online, required this.leu, required this.aoAbrir});

  final bool online;
  final bool leu;
  final VoidCallback aoAbrir;

  @override
  Widget build(BuildContext context) {
    final desligado = leu && !online;
    String situacao(String ligado) => desligado ? 'Desligado' : (leu ? ligado : '…');
    return _Cartao(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _TituloCartao(
          icone: Icons.graphic_eq,
          cor: Paleta.violetaClaro,
          titulo: 'Agentes em Atividade',
          direita: _Link('Ver detalhes', aoAbrir),
        ),
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: _Agente(
                nome: 'Maestro', situacao: situacao('Online'), cor: Paleta.violeta, icone: Icons.graphic_eq, desligado: desligado),
          ),
          Expanded(
            child: _Agente(
                nome: 'Pesquisa', situacao: situacao('Disponível'), cor: Paleta.azul, icone: Icons.travel_explore, desligado: desligado),
          ),
          Expanded(
            child: _Agente(
                nome: 'Análises', situacao: situacao('Disponível'), cor: Paleta.laranja, icone: Icons.insights, desligado: desligado),
          ),
        ]),
      ]),
    );
  }
}

/// "Tocando agora" (05/12/2026): o Spotify DESTE PC, pelo título da janela, com ⏮ ⏯ ⏭ (teclas de mídia, na hora).
/// Pergunta à porta a cada [aCada] só com o app na frente; minimizado, para. Nada inventado: sem leitura, diz que não
/// sabe.
class CartaoPlayer extends StatefulWidget {
  const CartaoPlayer({super.key, required this.player, this.aCada = const Duration(seconds: 1)});

  final FontePlayer player;

  /// null (testes) = lê uma vez, sem relógio.
  final Duration? aCada;

  @override
  State<CartaoPlayer> createState() => _CartaoPlayerState();
}

class _CartaoPlayerState extends State<CartaoPlayer> {
  AgoraNoSpotify? _agora; // a última leitura boa
  AgoraNoSpotify? _ultimaTocando; // para mostrar a música com "pausado"
  bool _falhou = false;
  String _motivo = ''; // a frase da porta quando falha (ex.: "religue a porta")
  bool _lendo = false;
  int _gesto = 0; // leitura que começou antes de um botão não apaga o que o botão trouxe
  Timer? _relogio;
  AppLifecycleListener? _vida;

  @override
  void initState() {
    super.initState();
    _ler();
    _ligarRelogio();
    _vida = AppLifecycleListener(onHide: _pararRelogio, onShow: () {
      _ler();
      _ligarRelogio();
    });
  }

  @override
  void dispose() {
    _pararRelogio();
    _vida?.dispose();
    super.dispose();
  }

  void _ligarRelogio() {
    final a = widget.aCada;
    if (a == null || _relogio != null) return;
    _relogio = Timer.periodic(a, (_) => _ler());
  }

  void _pararRelogio() {
    _relogio?.cancel();
    _relogio = null;
  }

  void _guardar(AgoraNoSpotify a) {
    _agora = a;
    _falhou = false;
    if (a.estado == 'tocando' && a.musica.isNotEmpty) _ultimaTocando = a;
  }

  Future<void> _ler() async {
    if (_lendo) return;
    _lendo = true;
    final gesto = _gesto;
    try {
      final a = await widget.player.agoraNoSpotify();
      if (mounted && gesto == _gesto) setState(() => _guardar(a));
    } catch (e) {
      if (mounted && gesto == _gesto) setState(() => _falhar(e));
    } finally {
      _lendo = false;
    }
  }

  Future<void> _apertar(String tecla) async {
    _gesto++;
    try {
      final a = await widget.player.apertarTecla(tecla);
      if (mounted) setState(() => _guardar(a));
    } catch (e) {
      if (mounted) setState(() => _falhar(e));
    }
  }

  void _falhar(Object e) {
    _falhou = true;
    _motivo = e is PortaErro ? e.mensagem : '';
  }

  @override
  Widget build(BuildContext context) {
    final a = _agora;
    final estado = _falhou ? 'falhou' : (a?.estado ?? 'lendo');
    final tocando = estado == 'tocando';
    final mostrar = tocando ? a : (estado == 'parado' ? _ultimaTocando : null);
    final ligado = estado == 'tocando' || estado == 'parado' || estado == 'desconhecido';
    final String linha1;
    final String linha2;
    if (_falhou) {
      (linha1, linha2) = ('Player indisponível', _motivo.isNotEmpty ? _motivo : 'A porta do motor não respondeu.');
    } else if (estado == 'fechado') {
      (linha1, linha2) = ('Spotify fechado', 'Abra o Spotify neste PC.');
    } else if (mostrar != null) {
      linha1 = mostrar.musica;
      linha2 = [if (mostrar.artista.isNotEmpty) mostrar.artista, if (!tocando) 'pausado'].join(' · ');
    } else if (estado == 'parado') {
      (linha1, linha2) = ('Nada tocando', 'pausado');
    } else {
      (linha1, linha2) = (estado == 'lendo' ? '…' : 'Não consegui ler o Spotify', '');
    }
    Widget botao(String chave, IconData icone, String tecla, String dica, {bool grande = false}) => IconButton(
          key: ValueKey(chave),
          tooltip: dica,
          iconSize: grande ? 34 : 26,
          color: Paleta.texto,
          disabledColor: Paleta.textoFraco.withValues(alpha: 0.4),
          onPressed: ligado ? () => _apertar(tecla) : null,
          icon: Icon(icone),
        );
    return _Cartao(
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const _TituloCartao(icone: Icons.music_note_rounded, cor: Paleta.verde, titulo: 'Tocando agora'),
        Text(linha1,
            key: const ValueKey('player-musica'),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(color: Paleta.texto, fontSize: 16, fontWeight: FontWeight.w700)),
        if (linha2.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(linha2,
                maxLines: _falhou ? 3 : 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(color: Paleta.textoFraco, fontSize: 13)),
          ),
        const SizedBox(height: 8),
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          botao('player-anterior', Icons.skip_previous_rounded, 'anterior', 'Anterior'),
          const SizedBox(width: 12),
          botao('player-play', tocando ? Icons.pause_rounded : Icons.play_arrow_rounded, 'play_pause',
              tocando ? 'Pausar' : 'Tocar',
              grande: true),
          const SizedBox(width: 12),
          botao('player-proxima', Icons.skip_next_rounded, 'proxima', 'Próxima'),
        ]),
      ]),
    );
  }
}

class _Agente extends StatelessWidget {
  const _Agente({required this.nome, required this.situacao, required this.cor, required this.icone, required this.desligado});

  final String nome;
  final String situacao;
  final Color cor;
  final IconData icone;
  final bool desligado;

  @override
  Widget build(BuildContext context) => Column(children: [
        Stack(clipBehavior: Clip.none, children: [
          Container(
            width: 58,
            height: 58,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              gradient: RadialGradient(center: const Alignment(-0.3, -0.4), colors: [cor, const Color(0xFF0E1640)]),
              border: Border.all(color: cor, width: 2.4),
              boxShadow: [BoxShadow(color: cor.withValues(alpha: 0.55), blurRadius: 14)],
            ),
            child: Icon(icone, color: Colors.white, size: 28),
          ),
          Positioned(
            right: -1,
            bottom: 0,
            child: Container(
              width: 15,
              height: 15,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: desligado ? Paleta.coral : Paleta.verde,
                border: Border.all(color: Paleta.cartao, width: 2),
              ),
            ),
          ),
        ]),
        const SizedBox(height: 8),
        Text(nome,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w500, color: Paleta.texto)),
        const SizedBox(height: 2),
        Text(situacao,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 13, color: desligado ? Paleta.coral : Paleta.amarelo)),
      ]);
}
