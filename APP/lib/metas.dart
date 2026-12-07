// Tela das metas (P-56, Fase 2): as ativas com barra de progresso e prazo; criar, somar, concluir, arquivar, reabrir.
// Toda mudança vira um PEDIDO para o motor (POST /metas...). Progresso, porcentagem e dias vêm do motor, nunca do app.
// Nada é apagado: concluir e arquivar têm volta ("Reabrir").
import 'package:material_ui/material_ui.dart';

import 'modelos.dart';
import 'porta.dart';

class TelaMetas extends StatefulWidget {
  const TelaMetas({super.key, required this.fonte, this.embutida = false, this.recarregar});

  final FonteTarefas fonte;

  /// Dentro de outra tela (Meu dia): sem a barra de título; o "Nova meta" vai para o cabeçalho da lista.
  final bool embutida;

  /// Quem está em volta pede para ler de novo (o botão Atualizar de Meu dia).
  final Listenable? recarregar;

  @override
  State<TelaMetas> createState() => _TelaMetasState();
}

class _TelaMetasState extends State<TelaMetas> {
  Metas? _metas;
  String? _erro;
  bool _enviando = false;

  @override
  void initState() {
    super.initState();
    widget.recarregar?.addListener(_atualizar);
    _atualizar();
  }

  @override
  void dispose() {
    widget.recarregar?.removeListener(_atualizar);
    super.dispose();
  }

  Future<void> _atualizar() async {
    try {
      final m = await widget.fonte.buscarMetas();
      if (!mounted) return;
      setState(() {
        _metas = m;
        _erro = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _erro = e is PortaErro ? e.mensagem : 'Não consegui buscar as metas ($e).');
    }
  }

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

  /// Manda o pedido, mostra a frase do motor e atualiza a tela.
  Future<void> _fazer(Future<ResultadoMover> Function() pedido) async {
    if (_enviando) return;
    setState(() => _enviando = true);
    try {
      final r = await pedido();
      _avisar(r.mensagem, erro: r.terminado && !r.ok);
      if (!r.terminado) atualizarDepois(this, _atualizar);
    } catch (e) {
      _avisar(e is PortaErro ? e.mensagem : 'Não consegui falar com o motor ($e).', erro: true);
    } finally {
      if (mounted) setState(() => _enviando = false);
      await _atualizar();
    }
  }

  Future<void> _novaMeta() async {
    final hoje = DateTime.tryParse(_metas?.hoje ?? '') ?? DateTime.now();
    final nova = await showDialog<NovaMetaDados>(context: context, builder: (_) => DialogoNovaMeta(hoje: hoje));
    if (nova == null) return;
    await _fazer(() => widget.fonte.criarMeta(nova.titulo, alvo: nova.alvo, unidade: nova.unidade, prazo: nova.prazo));
  }

  Future<void> _avancar(Meta m) async {
    final a = await showDialog<(double, String)>(context: context, builder: (_) => DialogoAvanco(meta: m));
    if (a == null) return;
    await _fazer(() => widget.fonte.avancarMeta(m.id, a.$1, nota: a.$2));
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final ms = _metas;
    final corpo = ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (widget.embutida)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Row(children: [
                      Expanded(child: Text('Metas', style: textos.titleLarge)),
                      FilledButton.tonalIcon(
                        key: const ValueKey('nova-meta'),
                        onPressed: _enviando || ms == null ? null : _novaMeta,
                        icon: const Icon(Icons.add),
                        label: const Text('Nova meta'),
                      ),
                    ]),
                  ),
                if (_enviando) const LinearProgressIndicator(),
                if (_erro != null)
                  Card(
                    color: cores.errorContainer,
                    child: ListTile(
                      leading: Icon(Icons.cloud_off, color: cores.onErrorContainer),
                      title: Text(_erro!, style: TextStyle(color: cores.onErrorContainer)),
                      trailing: TextButton(onPressed: _atualizar, child: const Text('Tentar de novo')),
                    ),
                  ),
                if (ms != null && ms.ativas.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 24),
                    child: Text('Nenhuma meta ativa. Toque em "Nova meta" para começar.',
                        textAlign: TextAlign.center, style: textos.bodyLarge?.copyWith(color: cores.onSurfaceVariant)),
                  ),
                if (ms != null)
                  for (final m in ms.ativas)
                    _CartaoMeta(
                      meta: m,
                      ocupado: _enviando,
                      aoAvancar: () => _avancar(m),
                      aoMudar: (s) => _fazer(() => widget.fonte.mudarMeta(m.id, s)),
                    ),
                if (ms != null && ms.encerradas.isNotEmpty)
                  ExpansionTile(
                    key: const ValueKey('encerradas'),
                    tilePadding: EdgeInsets.zero,
                    title: Text('Concluídas e arquivadas (${ms.encerradas.length})', style: textos.titleMedium),
                    children: [
                      for (final m in ms.encerradas)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: Icon(m.situacao == 'concluida' ? Icons.check_circle : Icons.inventory_2_outlined,
                              color: m.situacao == 'concluida' ? cores.primary : cores.onSurfaceVariant),
                          title: Text(m.titulo),
                          subtitle: Text([
                            nomeSituacao[m.situacao]!,
                            if (m.temAlvo) m.progressoTexto,
                            if (m.prazo.isNotEmpty) m.prazoTexto,
                          ].join(' · ')),
                          trailing: TextButton(
                            key: ValueKey('reabrir-${m.id}'),
                            onPressed: _enviando ? null : () => _fazer(() => widget.fonte.mudarMeta(m.id, 'ativa')),
                            child: const Text('Reabrir'),
                          ),
                        ),
                    ],
                  ),
              ]),
            ),
          ),
        ],
      );
    if (widget.embutida) return corpo;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Metas'),
        backgroundColor: cores.surfaceContainer,
        actions: [
          IconButton(tooltip: 'Atualizar metas', onPressed: _atualizar, icon: const Icon(Icons.refresh)),
          const SizedBox(width: 4),
          FilledButton.icon(
            key: const ValueKey('nova-meta'),
            onPressed: _enviando || ms == null ? null : _novaMeta,
            icon: const Icon(Icons.add),
            label: const Text('Nova meta'),
          ),
          const SizedBox(width: 12),
        ],
      ),
      body: corpo,
    );
  }
}

class _CartaoMeta extends StatelessWidget {
  const _CartaoMeta({required this.meta, required this.ocupado, required this.aoAvancar, required this.aoMudar});

  final Meta meta;
  final bool ocupado;
  final VoidCallback aoAvancar;
  final void Function(String situacao) aoMudar;

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final m = meta;
    final atrasada = (m.diasRestantes ?? 0) < 0;
    return Card(
      key: ValueKey('meta-${m.id}'),
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(m.titulo, style: textos.titleMedium)),
            if (m.atingida)
              Padding(
                padding: const EdgeInsets.only(right: 4),
                child: Chip(label: const Text('🎯 Atingida'), visualDensity: VisualDensity.compact),
              ),
            if (m.temAlvo)
              IconButton(
                key: ValueKey('avancar-${m.id}'),
                tooltip: 'Somar progresso',
                onPressed: ocupado ? null : aoAvancar,
                icon: const Icon(Icons.add_circle_outline),
              )
            else
              TextButton.icon(
                key: ValueKey('concluir-${m.id}'),
                onPressed: ocupado ? null : () => aoMudar('concluida'),
                icon: const Icon(Icons.check),
                label: const Text('Concluir'),
              ),
            PopupMenuButton<String>(
              key: ValueKey('menu-meta-${m.id}'),
              tooltip: 'Mais opções',
              enabled: !ocupado,
              onSelected: aoMudar,
              itemBuilder: (_) => [
                if (m.temAlvo) const PopupMenuItem(value: 'concluida', child: Text('Concluir')),
                const PopupMenuItem(value: 'arquivada', child: Text('Arquivar')),
              ],
            ),
          ]),
          if (m.temAlvo) ...[
            const SizedBox(height: 8),
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(4),
                // a barra enche até o valor do motor (e anda de um valor para o outro ao somar)
                child: TweenAnimationBuilder<double>(
                  tween: Tween(begin: 0, end: ((m.percentual ?? 0) / 100).clamp(0.0, 1.0)),
                  duration: const Duration(milliseconds: 700),
                  curve: Curves.easeOutCubic,
                  builder: (_, v, _) => LinearProgressIndicator(value: v, minHeight: 8),
                ),
              ),
            ),
            const SizedBox(height: 6),
            Text('${m.progressoTexto} · ${m.percentual ?? 0}%', style: textos.bodyMedium),
          ],
          if (m.prazo.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(m.prazoTexto,
                style: textos.bodySmall?.copyWith(color: atrasada ? cores.error : cores.onSurfaceVariant)),
          ],
          if (m.avancos.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              'Último: ${m.avancos.first.valor > 0 ? '+' : ''}${numeroTexto(m.avancos.first.valor)}'
              '${m.avancos.first.nota.isEmpty ? '' : ' · ${m.avancos.first.nota}'}',
              style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant),
            ),
          ],
        ]),
      ),
    );
  }
}

/// O que a janela "Nova meta" devolve.
class NovaMetaDados {
  const NovaMetaDados({required this.titulo, this.alvo, this.unidade = '', this.prazo = ''});

  final String titulo;
  final double? alvo;
  final String unidade;
  final String prazo; // AAAA-MM-DD ou ''
}

/// "31/12/2026" ou "31/12/26" -> "2026-12-31"; vazio -> ''; inválida ou passada -> null.
String? lerDataBr(String texto, DateTime hoje) {
  final t = texto.trim();
  if (t.isEmpty) return '';
  final m = RegExp(r'^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$').firstMatch(t);
  if (m == null) return null;
  final dia = int.parse(m.group(1)!), mes = int.parse(m.group(2)!);
  var ano = int.parse(m.group(3)!);
  if (ano < 100) ano += 2000;
  final d = DateTime(ano, mes, dia);
  if (d.day != dia || d.month != mes) return null; // 31/02 não existe
  if (d.isBefore(DateTime(hoje.year, hoje.month, hoje.day))) return null;
  return '${ano.toString().padLeft(4, '0')}-${mes.toString().padLeft(2, '0')}-${dia.toString().padLeft(2, '0')}';
}

class DialogoNovaMeta extends StatefulWidget {
  const DialogoNovaMeta({super.key, required this.hoje});

  final DateTime hoje;

  @override
  State<DialogoNovaMeta> createState() => _DialogoNovaMetaState();
}

class _DialogoNovaMetaState extends State<DialogoNovaMeta> {
  final _titulo = TextEditingController();
  final _alvo = TextEditingController();
  final _unidade = TextEditingController();
  final _prazo = TextEditingController();
  bool _comNumero = true;
  String? _erro;

  @override
  void dispose() {
    _titulo.dispose();
    _alvo.dispose();
    _unidade.dispose();
    _prazo.dispose();
    super.dispose();
  }

  void _criar() {
    final titulo = _titulo.text.trim();
    if (titulo.isEmpty) return setState(() => _erro = 'Dê um nome para a meta.');
    double? alvo;
    if (_comNumero) {
      alvo = lerNumeroBr(_alvo.text);
      if (alvo == null || alvo <= 0) {
        return setState(() => _erro = 'O alvo tem de ser um número maior que zero (ex.: 12 ou 5.000).');
      }
    }
    final prazo = lerDataBr(_prazo.text, widget.hoje);
    if (prazo == null) return setState(() => _erro = 'Prazo inválido ou que já passou. Use dia/mês/ano (ex.: 31/12/2026).');
    Navigator.of(context).pop(NovaMetaDados(
        titulo: titulo, alvo: alvo, unidade: _comNumero ? _unidade.text.trim() : '', prazo: prazo));
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Nova meta'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
              key: const ValueKey('titulo-meta'),
              controller: _titulo,
              autofocus: true,
              maxLength: 120,
              decoration: const InputDecoration(labelText: 'Nome da meta', hintText: 'ex.: Ler livros'),
            ),
            SwitchListTile(
              key: const ValueKey('com-numero'),
              contentPadding: EdgeInsets.zero,
              title: const Text('Tem um número para alcançar?'),
              subtitle: Text(_comNumero ? 'Você soma o progresso aos poucos' : 'É de "feita ou não": só conclui'),
              value: _comNumero,
              onChanged: (v) => setState(() => _comNumero = v),
            ),
            if (_comNumero)
              Row(children: [
                Expanded(
                  child: TextField(
                    key: const ValueKey('alvo-meta'),
                    controller: _alvo,
                    decoration: const InputDecoration(labelText: 'Alvo', hintText: 'ex.: 12'),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextField(
                    key: const ValueKey('unidade-meta'),
                    controller: _unidade,
                    maxLength: 20,
                    decoration: const InputDecoration(labelText: 'Unidade (opcional)', hintText: 'livros, km, R\$'),
                  ),
                ),
              ]),
            TextField(
              key: const ValueKey('prazo-meta'),
              controller: _prazo,
              decoration: const InputDecoration(labelText: 'Prazo (opcional)', hintText: 'dia/mês/ano, ex.: 31/12/2026'),
              onSubmitted: (_) => _criar(),
            ),
            if (_erro != null) ...[
              const SizedBox(height: 8),
              Text(_erro!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancelar')),
        FilledButton(key: const ValueKey('criar-meta'), onPressed: _criar, child: const Text('Criar')),
      ],
    );
  }
}

class DialogoAvanco extends StatefulWidget {
  const DialogoAvanco({super.key, required this.meta});

  final Meta meta;

  @override
  State<DialogoAvanco> createState() => _DialogoAvancoState();
}

class _DialogoAvancoState extends State<DialogoAvanco> {
  final _valor = TextEditingController(text: '1');
  final _nota = TextEditingController();
  String? _erro;

  @override
  void dispose() {
    _valor.dispose();
    _nota.dispose();
    super.dispose();
  }

  void _somar() {
    final v = lerNumeroBr(_valor.text);
    if (v == null || v == 0) {
      return setState(() => _erro = 'Escreva um número diferente de zero (ex.: 3, 1.500,50 ou -2 para corrigir).');
    }
    Navigator.of(context).pop((v, _nota.text.trim()));
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.meta;
    return AlertDialog(
      title: Text('Somar em "${m.titulo}"'),
      content: SizedBox(
        width: 380,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Agora: ${m.progressoTexto}'),
          const SizedBox(height: 8),
          TextField(
            key: const ValueKey('valor-avanco'),
            controller: _valor,
            autofocus: true,
            decoration: InputDecoration(
                labelText: 'Quanto somar${m.unidade.isEmpty ? '' : ' (${m.unidade})'}',
                helperText: 'Errou? Use um número negativo para corrigir.'),
            onSubmitted: (_) => _somar(),
          ),
          TextField(
            key: const ValueKey('nota-avanco'),
            controller: _nota,
            maxLength: 200,
            decoration: const InputDecoration(labelText: 'Observação (opcional)'),
            onSubmitted: (_) => _somar(),
          ),
          if (_erro != null) Text(_erro!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancelar')),
        FilledButton(key: const ValueKey('somar-avanco'), onPressed: _somar, child: const Text('Somar')),
      ],
    );
  }
}
