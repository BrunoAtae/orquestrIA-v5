// O quadro (kanban): as tarefas do Secretário em 3 colunas.
// Mover o cartão (arrastando ou pelo menu ⋮) vira um PEDIDO para o motor, que muda a lista com permissão e prova.
// Enquanto o motor trabalha, o cartão já aparece no lugar novo; se ele recusar, o cartão volta e a frase aparece.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'modelos.dart';
import 'porta.dart';

class TelaQuadro extends StatefulWidget {
  const TelaQuadro({super.key, required this.fonte, this.atualizarACada = const Duration(seconds: 30), this.topo});

  final FonteTarefas fonte;

  /// O que vai acima das colunas (o carrossel do resumo). null = nada.
  final Widget? topo;

  /// De quanto em quanto tempo o quadro se atualiza sozinho. null = só pelo botão.
  final Duration? atualizarACada;

  @override
  State<TelaQuadro> createState() => _TelaQuadroState();
}

class _TelaQuadroState extends State<TelaQuadro> {
  Quadro? _quadro;
  String? _erro;
  bool _buscando = false;
  bool _deNovo = false; // pediram atualizar no meio de uma busca: busca outra vez no fim
  Timer? _relogio;

  /// Cartões que o motor ainda está movendo: id -> coluna de destino.
  final Map<int, String> _movendo = {};

  /// No celular: a coluna que está à vista.
  String _colunaCelular = 'a_fazer';

  @override
  void initState() {
    super.initState();
    _atualizar();
    final a = widget.atualizarACada;
    if (a != null) _relogio = Timer.periodic(a, (_) => _atualizar());
  }

  @override
  void dispose() {
    _relogio?.cancel();
    super.dispose();
  }

  Future<void> _atualizar() async {
    if (_buscando) {
      _deNovo = true; // a busca em andamento pode ter saído antes do motor terminar
      return;
    }
    setState(() => _buscando = true);
    try {
      final q = await widget.fonte.buscar();
      if (!mounted) return;
      setState(() {
        _quadro = q;
        _erro = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _erro = e is PortaErro ? e.mensagem : 'Não consegui buscar as tarefas ($e).');
    } finally {
      if (mounted) setState(() => _buscando = false);
      if (_deNovo && mounted) {
        _deNovo = false;
        unawaited(_atualizar());
      }
    }
  }

  Future<String?> _perguntarMotivo(Tarefa t) =>
      showDialog<String>(context: context, builder: (_) => _DialogoEspera(tarefa: t));

  void _avisar(String texto, {bool erro = false}) {
    if (!mounted || texto.isEmpty) return;
    final cores = Theme.of(context).colorScheme;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(
        content: Text(texto, style: erro ? TextStyle(color: cores.onErrorContainer) : null),
        backgroundColor: erro ? cores.errorContainer : null,
        behavior: SnackBarBehavior.floating,
      ));
  }

  Future<void> _mover(Tarefa t, String para) async {
    if (_movendo.containsKey(t.id) || !podeMover(t.coluna, para)) return;
    var motivo = '';
    if (para == 'em_espera') {
      final m = await _perguntarMotivo(t);
      if (m == null || !mounted) return; // cancelou
      motivo = m;
    }
    setState(() => _movendo[t.id] = para);
    try {
      final r = await widget.fonte.mover(t.id, para, motivo: motivo);
      _avisar(r.mensagem, erro: r.terminado && !r.ok);
      if (!r.terminado) atualizarDepois(this, _atualizar);
    } catch (e) {
      _avisar(e is PortaErro ? e.mensagem : 'Não consegui mover a tarefa ($e).', erro: true);
    } finally {
      if (mounted) setState(() => _movendo.remove(t.id));
      if (mounted) await _atualizar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Text('OrquestrIA'),
        backgroundColor: cores.surfaceContainer,
        actions: [
          IconButton(
            tooltip: 'Atualizar',
            onPressed: _buscando ? null : _atualizar,
            icon: _buscando
                ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.refresh),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: Column(
        children: [
          ?widget.topo,
          if (_erro != null && _quadro != null) _Aviso(texto: _erro!, aoTentar: _atualizar, compacto: true),
          Expanded(child: _corpo()),
        ],
      ),
    );
  }

  Widget _corpo() {
    final q = _quadro;
    if (q == null) {
      if (_erro != null) return Center(child: _Aviso(texto: _erro!, aoTentar: _atualizar));
      return const Center(child: CircularProgressIndicator());
    }
    // o que o motor ainda está movendo já aparece no destino
    final tarefas = [for (final t in q.tarefas) _movendo.containsKey(t.id) ? t.naColuna(_movendo[t.id]!) : t];
    return LayoutBuilder(builder: (context, c) {
      final largas = c.maxWidth >= 720;
      final cols = [
        for (final e in colunas.entries)
          _Coluna(
            chave: e.key,
            titulo: e.value,
            tarefas: [for (final t in tarefas) if (t.coluna == e.key) t],
            hoje: q.hoje,
            movendo: _movendo.keys.toSet(),
            aoMover: _mover,
          ),
      ];
      if (largas) {
        return Padding(
          padding: const EdgeInsets.all(12),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final col in cols) Expanded(child: Padding(padding: const EdgeInsets.all(4), child: col)),
          ]),
        );
      }
      if (c.maxWidth < 600) {
        // celular: uma coluna por vez, escolhida nos botões de cima (mover pelo menu ⋮ do cartão)
        final chaves = colunas.keys.toList();
        final i = chaves.indexOf(_colunaCelular).clamp(0, chaves.length - 1);
        final cores = Theme.of(context).colorScheme;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Row(children: [
              for (final (j, e) in colunas.entries.indexed)
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    key: ValueKey('escolher-${e.key}'),
                    selected: j == i,
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _colunaCelular = e.key),
                    label: Row(mainAxisSize: MainAxisSize.min, children: [
                      Text(e.value),
                      const SizedBox(width: 6),
                      Text('${[for (final t in tarefas) if (t.coluna == e.key) t].length}',
                          style: TextStyle(color: cores.onSurfaceVariant, fontSize: 12)),
                    ]),
                  ),
                ),
            ]),
          ),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(8, 6, 8, 8),
              child: Align(alignment: Alignment.topCenter, child: cols[i].semCabecalho()),
            ),
          ),
        ]);
      }
      return ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.all(12),
        children: [for (final col in cols) SizedBox(width: 300, child: Padding(padding: const EdgeInsets.all(4), child: col))],
      );
    });
  }
}

/// "Esperando o quê?" ao pôr em espera. Devolve o texto (pode ser vazio) ou null se cancelou.
class _DialogoEspera extends StatefulWidget {
  const _DialogoEspera({required this.tarefa});

  final Tarefa tarefa;

  @override
  State<_DialogoEspera> createState() => _DialogoEsperaState();
}

class _DialogoEsperaState extends State<_DialogoEspera> {
  final _campo = TextEditingController();

  @override
  void dispose() {
    _campo.dispose(); // só quando a janela sai de vez (depois da animação de fechar)
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Pôr em espera'),
      content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(widget.tarefa.texto, style: Theme.of(context).textTheme.bodyMedium),
        const SizedBox(height: 12),
        TextField(
          key: const ValueKey('motivo-espera'),
          controller: _campo,
          autofocus: true,
          maxLength: 200,
          decoration: const InputDecoration(labelText: 'Esperando o quê? (opcional)'),
          onSubmitted: (v) => Navigator.of(context).pop(v),
        ),
      ]),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancelar')),
        FilledButton(onPressed: () => Navigator.of(context).pop(_campo.text), child: const Text('Pôr em espera')),
      ],
    );
  }
}

class _Aviso extends StatelessWidget {
  const _Aviso({required this.texto, required this.aoTentar, this.compacto = false});

  final String texto;
  final VoidCallback aoTentar;
  final bool compacto;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    if (compacto) {
      return Material(
        color: cores.errorContainer,
        child: ListTile(
          dense: true,
          leading: Icon(Icons.cloud_off, color: cores.onErrorContainer),
          title: Text(texto, style: TextStyle(color: cores.onErrorContainer)),
          trailing: TextButton(onPressed: aoTentar, child: const Text('Tentar de novo')),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Icon(Icons.cloud_off, size: 56, color: cores.error),
        const SizedBox(height: 12),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: Text(texto, textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodyLarge),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(onPressed: aoTentar, icon: const Icon(Icons.refresh), label: const Text('Tentar de novo')),
      ]),
    );
  }
}

typedef AoMover = void Function(Tarefa tarefa, String para);

class _Coluna extends StatelessWidget {
  const _Coluna({
    required this.chave,
    required this.titulo,
    required this.tarefas,
    required this.hoje,
    required this.movendo,
    required this.aoMover,
    this.cabecalho = true,
  });

  final String chave;
  final String titulo;
  final List<Tarefa> tarefas;
  final String hoje;
  final Set<int> movendo;
  final AoMover aoMover;
  final bool cabecalho; // no celular o nome e a contagem já estão nos botões de cima

  _Coluna semCabecalho() => _Coluna(
      chave: chave, titulo: titulo, tarefas: tarefas, hoje: hoje, movendo: movendo, aoMover: aoMover, cabecalho: false);

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    return DragTarget<Tarefa>(
      onWillAcceptWithDetails: (d) => !movendo.contains(d.data.id) && podeMover(d.data.coluna, chave),
      onAcceptWithDetails: (d) => aoMover(d.data, chave),
      builder: (context, candidatos, recusados) {
        final alvo = candidatos.isNotEmpty;
        return AnimatedContainer(
          key: ValueKey('coluna-$chave'),
          duration: const Duration(milliseconds: 120),
          decoration: BoxDecoration(
            color: alvo ? cores.primaryContainer : cores.surfaceContainerLow,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: alvo ? cores.primary : Colors.transparent, width: 2),
          ),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (!cabecalho) const SizedBox(height: 8),
            if (cabecalho) Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
              child: Row(children: [
                Expanded(child: Text(titulo, style: textos.titleMedium)),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(color: cores.secondaryContainer, borderRadius: BorderRadius.circular(10)),
                  child: Text('${tarefas.length}', style: textos.labelMedium),
                ),
              ]),
            ),
            Flexible(
              child: tarefas.isEmpty
                  ? Padding(
                      padding: const EdgeInsets.fromLTRB(14, 4, 14, 16),
                      child: Text(alvo ? 'Solte aqui' : 'Nada aqui',
                          style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
                    )
                  : ListView(
                      shrinkWrap: true,
                      padding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
                      children: [
                        for (final t in tarefas)
                          _Arrastavel(tarefa: t, hoje: hoje, movendo: movendo.contains(t.id), aoMover: aoMover),
                      ],
                    ),
            ),
          ]),
        );
      },
    );
  }
}

/// O cartão que se arrasta (com o mouse) para outra coluna. Enquanto o motor move, não arrasta.
class _Arrastavel extends StatelessWidget {
  const _Arrastavel({required this.tarefa, required this.hoje, required this.movendo, required this.aoMover});

  final Tarefa tarefa;
  final String hoje;
  final bool movendo;
  final AoMover aoMover;

  @override
  Widget build(BuildContext context) {
    final cartao = CartaoTarefa(tarefa: tarefa, hoje: hoje, movendo: movendo, aoMover: aoMover);
    if (movendo) return cartao;
    return LayoutBuilder(builder: (context, c) {
      return Draggable<Tarefa>(
        data: tarefa,
        feedback: Material(
          color: Colors.transparent,
          child: SizedBox(
            width: c.maxWidth,
            child: Opacity(opacity: 0.9, child: Card(elevation: 6, child: CartaoTarefa(tarefa: tarefa, hoje: hoje))),
          ),
        ),
        childWhenDragging: Opacity(opacity: 0.3, child: cartao),
        child: MouseRegion(cursor: SystemMouseCursors.grab, child: cartao),
      );
    });
  }
}

class CartaoTarefa extends StatelessWidget {
  const CartaoTarefa({super.key, required this.tarefa, required this.hoje, this.movendo = false, this.aoMover});

  final Tarefa tarefa;
  final String hoje;
  final bool movendo;
  final AoMover? aoMover;

  static const _corPrioridade = {'alta': Color(0xFFD64545), 'media': Color(0xFFE0A100), 'baixa': Color(0xFF3B9B5B)};

  @override
  Widget build(BuildContext context) {
    final t = tarefa;
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final feita = t.coluna == 'feito';
    final quando = [diaCurto(t.dia, hoje), if (t.hora.isNotEmpty) t.hora].where((s) => s.isNotEmpty).join(' · ');
    final corPrioridade = _corPrioridade[t.prioridade];
    final destinos = [for (final e in colunas.entries) if (podeMover(t.coluna, e.key)) e];
    return Card(
      key: ValueKey('tarefa-${t.id}'),
      elevation: 0,
      color: cores.surface,
      margin: const EdgeInsets.symmetric(vertical: 4),
      child: Opacity(
        opacity: movendo ? 0.6 : 1,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 4, 12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (corPrioridade != null)
                Padding(
                  padding: const EdgeInsets.only(top: 6, right: 8),
                  child: Tooltip(
                    message: 'prioridade ${t.prioridade}',
                    child: Container(width: 8, height: 8, decoration: BoxDecoration(color: corPrioridade, shape: BoxShape.circle)),
                  ),
                ),
              Expanded(
                child: Text(
                  t.texto,
                  style: textos.bodyLarge?.copyWith(
                    decoration: feita ? TextDecoration.lineThrough : null,
                    color: feita ? cores.onSurfaceVariant : null,
                  ),
                ),
              ),
              if (movendo)
                const Padding(
                  padding: EdgeInsets.all(8),
                  child: SizedBox.square(
                      dimension: 16, child: CircularProgressIndicator(key: ValueKey('movendo'), strokeWidth: 2)),
                )
              else if (aoMover != null && destinos.isNotEmpty)
                SizedBox.square(
                  dimension: 32,
                  child: PopupMenuButton<String>(
                    key: ValueKey('menu-${t.id}'),
                    tooltip: 'Mover',
                    padding: EdgeInsets.zero,
                    iconSize: 18,
                    icon: const Icon(Icons.more_vert),
                    onSelected: (para) => aoMover!(t, para),
                    itemBuilder: (_) => [
                      for (final d in destinos) PopupMenuItem(value: d.key, child: Text('Mover para "${d.value}"')),
                    ],
                  ),
                ),
            ]),
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                if (quando.isNotEmpty || t.atrasada) ...[
                  const SizedBox(height: 6),
                  Row(children: [
                    Icon(Icons.schedule, size: 14, color: t.atrasada ? cores.error : cores.onSurfaceVariant),
                    const SizedBox(width: 4),
                    Flexible(
                      child: Text(
                        t.atrasada ? 'atrasada · $quando' : quando,
                        overflow: TextOverflow.ellipsis,
                        style: textos.bodySmall?.copyWith(color: t.atrasada ? cores.error : cores.onSurfaceVariant),
                      ),
                    ),
                  ]),
                ],
                if (t.espera.isNotEmpty && !feita) ...[
                  const SizedBox(height: 4),
                  Text('⏸ ${t.espera}', style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
                ],
                if (t.projeto.isNotEmpty || t.etiquetas.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Wrap(spacing: 6, runSpacing: 4, children: [
                    if (t.projeto.isNotEmpty) _Selo(texto: '📁 ${t.projeto}'),
                    for (final e in t.etiquetas) _Selo(texto: '#$e'),
                  ]),
                ],
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

class _Selo extends StatelessWidget {
  const _Selo({required this.texto});

  final String texto;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: cores.secondaryContainer, borderRadius: BorderRadius.circular(8)),
      child: Text(texto, style: Theme.of(context).textTheme.labelSmall?.copyWith(color: cores.onSecondaryContainer)),
    );
  }
}
