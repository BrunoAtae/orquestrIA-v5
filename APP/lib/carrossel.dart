// Carrossel do resumo (P-56, Fase 2): cartões no topo do Quadro que passam sozinhos.
// Hoje (a fazer, atrasadas, próxima com hora, feitas), Em espera, Humor (média de 7 dias, do motor) e Metas
// (a de prazo mais perto). Só lê da porta (GET); não pede nada ao motor. Tocar no cartão abre a aba dele.
// Padrão do Maestro (02/12/2026); o usuário troca o que aparece quando quiser (desliga em Personalizar).
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'modelos.dart';
import 'porta.dart';

/// Um cartão do carrossel, já com as frases prontas.
class CartaoResumo {
  const CartaoResumo({required this.chave, required this.icone, required this.titulo, required this.destaque,
      this.detalhe = '', this.aba = ''});

  final String chave; // hoje, espera, humor, metas
  final IconData icone;
  final String titulo;
  final String destaque;
  final String detalhe;
  final String aba; // qual aba abrir ao tocar ('' = nenhuma)
}

String _plural(int n, String um, String varios) => '$n ${n == 1 ? um : varios}';

/// Monta os cartões com o que veio da porta. O que não veio (porta fora) simplesmente não vira cartão.
List<CartaoResumo> montarCartoes({Quadro? quadro, Humor? humor, Metas? metas}) {
  final cartoes = <CartaoResumo>[];
  final q = quadro;
  if (q != null) {
    final aFazer = q.daColuna('a_fazer');
    final atrasadas = [for (final t in aFazer) if (t.atrasada) t];
    final feitas = q.daColuna('feito');
    final comHora = [for (final t in aFazer) if (t.hora.isNotEmpty && t.dia == q.hoje && !t.atrasada) t]
      ..sort((a, b) => a.hora.compareTo(b.hora));
    final partes = [
      if (atrasadas.isNotEmpty) '⚠️ ${_plural(atrasadas.length, 'atrasada', 'atrasadas')}',
      if (comHora.isNotEmpty) 'Próxima: ${comHora.first.hora} · ${comHora.first.texto}',
      if (feitas.isNotEmpty) '✓ ${_plural(feitas.length, 'feita', 'feitas')}',
    ];
    cartoes.add(CartaoResumo(
      chave: 'hoje',
      icone: Icons.today,
      titulo: 'Hoje',
      destaque: aFazer.isEmpty ? 'Nada a fazer' : _plural(aFazer.length, 'tarefa a fazer', 'tarefas a fazer'),
      detalhe: partes.isEmpty ? 'Tudo em dia.' : partes.join('   '),
      aba: 'quadro',
    ));
    final espera = q.daColuna('em_espera');
    if (espera.isNotEmpty) {
      final motivo = espera.first.espera.isEmpty ? espera.first.texto : '${espera.first.texto} (${espera.first.espera})';
      cartoes.add(CartaoResumo(
        chave: 'espera',
        icone: Icons.hourglass_top,
        titulo: 'Em espera',
        destaque: _plural(espera.length, 'tarefa esperando', 'tarefas esperando'),
        detalhe: espera.length == 1 ? motivo : '$motivo e mais ${espera.length - 1}',
        aba: 'quadro',
      ));
    }
  }
  final h = humor;
  if (h != null) {
    final deHoje = [for (final r in h.registros) if (r.dia == h.hoje) r];
    final ultimo = deHoje.isEmpty ? null : deHoje.first; // o motor manda o mais novo primeiro
    cartoes.add(CartaoResumo(
      chave: 'humor',
      icone: Icons.mood,
      titulo: 'Humor',
      destaque: h.media7 == null ? 'Sem registros' : 'Média de 7 dias: ${mediaTexto(h.media7)}',
      detalhe: ultimo == null
          ? 'Ainda sem registro hoje. Toque para registrar.'
          : 'Hoje às ${ultimo.hora}: ${notasHumor[ultimo.nota]!.$1} ${notasHumor[ultimo.nota]!.$2}',
      aba: 'humor',
    ));
  }
  final m = metas;
  if (m != null) {
    final ativas = m.ativas;
    // a de prazo mais perto; sem prazo vai para o fim
    final ordem = [...ativas]..sort((a, b) => (a.diasRestantes ?? 1 << 30).compareTo(b.diasRestantes ?? 1 << 30));
    final foco = ordem.isEmpty ? null : ordem.first;
    final linha = foco == null
        ? 'Nenhuma meta ativa. Toque para criar.'
        : [
            foco.titulo,
            if (foco.progressoTexto.isNotEmpty) foco.progressoTexto,
            if (foco.prazoTexto.isNotEmpty) foco.prazoTexto,
          ].join(' · ');
    cartoes.add(CartaoResumo(
      chave: 'metas',
      icone: Icons.flag,
      titulo: 'Metas',
      destaque: ativas.isEmpty ? 'Nenhuma ativa' : _plural(ativas.length, 'meta ativa', 'metas ativas'),
      detalhe: linha,
      aba: 'metas',
    ));
  }
  return cartoes;
}

class CarrosselResumo extends StatefulWidget {
  const CarrosselResumo({
    super.key,
    required this.fonte,
    this.atualizarACada = const Duration(seconds: 30),
    this.girarACada = const Duration(seconds: 8),
    this.aoAbrir,
  });

  final FonteTarefas fonte;
  final Duration? atualizarACada; // null = só busca ao abrir e no botão (testes)
  final Duration? girarACada; // null = não passa sozinho
  final ValueChanged<String>? aoAbrir;

  @override
  State<CarrosselResumo> createState() => _CarrosselResumoState();
}

class _CarrosselResumoState extends State<CarrosselResumo> {
  final _paginas = PageController();
  List<CartaoResumo> _cartoes = const [];
  int _atual = 0;
  bool _mouseEmCima = false;
  Timer? _busca;
  Timer? _giro;

  @override
  void initState() {
    super.initState();
    _atualizar();
    final a = widget.atualizarACada;
    if (a != null) _busca = Timer.periodic(a, (_) => _atualizar());
    final g = widget.girarACada;
    if (g != null) _giro = Timer.periodic(g, (_) => _girar());
  }

  @override
  void dispose() {
    _busca?.cancel();
    _giro?.cancel();
    _paginas.dispose();
    super.dispose();
  }

  /// Cada parte busca sozinha: se uma falhar, as outras continuam aparecendo.
  Future<T?> _tentar<T>(Future<T> Function() f) async {
    try {
      return await f();
    } catch (_) {
      return null;
    }
  }

  Future<void> _atualizar() async {
    final r = await Future.wait([
      _tentar(widget.fonte.buscar),
      _tentar(widget.fonte.buscarHumor),
      _tentar(widget.fonte.buscarMetas),
    ]);
    if (!mounted) return;
    setState(() {
      _cartoes = montarCartoes(quadro: r[0] as Quadro?, humor: r[1] as Humor?, metas: r[2] as Metas?);
      if (_atual >= _cartoes.length) _atual = 0;
    });
  }

  void _irPara(int i) {
    if (_cartoes.isEmpty || !_paginas.hasClients) return;
    final alvo = i % _cartoes.length;
    _paginas.animateToPage(alvo, duration: const Duration(milliseconds: 350), curve: Curves.easeOut);
  }

  void _girar() {
    if (_mouseEmCima || _cartoes.length < 2) return;
    _irPara(_atual + 1);
  }

  @override
  Widget build(BuildContext context) {
    if (_cartoes.isEmpty) return const SizedBox.shrink();
    final cores = Theme.of(context).colorScheme;
    final varios = _cartoes.length > 1;
    return MouseRegion(
      onEnter: (_) => _mouseEmCima = true,
      onExit: (_) => _mouseEmCima = false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          SizedBox(
            height: 96,
            child: Row(children: [
              if (varios)
                IconButton(
                  key: const ValueKey('carrossel-anterior'),
                  tooltip: 'Anterior',
                  onPressed: () => _irPara(_atual - 1 + _cartoes.length),
                  icon: const Icon(Icons.chevron_left),
                ),
              Expanded(
                child: PageView(
                  key: const ValueKey('carrossel'),
                  controller: _paginas,
                  onPageChanged: (i) => setState(() => _atual = i),
                  children: [for (final c in _cartoes) _Cartao(cartao: c, aoTocar: widget.aoAbrir)],
                ),
              ),
              if (varios)
                IconButton(
                  key: const ValueKey('carrossel-proximo'),
                  tooltip: 'Próximo',
                  onPressed: () => _irPara(_atual + 1),
                  icon: const Icon(Icons.chevron_right),
                ),
            ]),
          ),
          if (varios)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                for (final (i, c) in _cartoes.indexed)
                  GestureDetector(
                    key: ValueKey('ponto-${c.chave}'),
                    onTap: () => _irPara(i),
                    child: Container(
                      width: i == _atual ? 18 : 8,
                      height: 8,
                      margin: const EdgeInsets.symmetric(horizontal: 3),
                      decoration: BoxDecoration(
                        color: i == _atual ? cores.primary : cores.outlineVariant,
                        borderRadius: BorderRadius.circular(4),
                      ),
                    ),
                  ),
              ]),
            ),
        ]),
      ),
    );
  }
}

class _Cartao extends StatelessWidget {
  const _Cartao({required this.cartao, this.aoTocar});

  final CartaoResumo cartao;
  final ValueChanged<String>? aoTocar;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final c = cartao;
    return Card(
      key: ValueKey('cartao-${c.chave}'),
      margin: const EdgeInsets.symmetric(horizontal: 4),
      color: cores.secondaryContainer,
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: c.aba.isEmpty || aoTocar == null ? null : () => aoTocar!(c.aba),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
          child: Row(children: [
            Icon(c.icone, size: 32, color: cores.onSecondaryContainer),
            const SizedBox(width: 16),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisAlignment: MainAxisAlignment.center, children: [
                Text(c.titulo, style: textos.labelMedium?.copyWith(color: cores.onSecondaryContainer)),
                Text(c.destaque,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: textos.titleLarge?.copyWith(color: cores.onSecondaryContainer)),
                if (c.detalhe.isNotEmpty)
                  Text(c.detalhe,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: textos.bodyMedium?.copyWith(color: cores.onSecondaryContainer)),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}
