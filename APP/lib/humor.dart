// Tela do humor (P-56, Fase 2): "Como você está agora?" de 1 a 5, uma frase opcional e o histórico.
// Registrar vira um PEDIDO para o motor (POST /humor); as médias vêm calculadas do motor, nunca do app.
import 'package:material_ui/material_ui.dart';

import 'modelos.dart';
import 'porta.dart';

class TelaHumor extends StatefulWidget {
  const TelaHumor({super.key, required this.fonte, this.embutida = false, this.recarregar});

  final FonteTarefas fonte;

  /// Dentro de outra tela (Meu dia): sem a barra de título, só o conteúdo.
  final bool embutida;

  /// Quem está em volta pede para ler de novo (o botão Atualizar de Meu dia).
  final Listenable? recarregar;

  @override
  State<TelaHumor> createState() => _TelaHumorState();
}

class _TelaHumorState extends State<TelaHumor> {
  final _frase = TextEditingController();
  Humor? _humor;
  String? _erro;
  int? _nota;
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
    _frase.dispose();
    super.dispose();
  }

  Future<void> _atualizar() async {
    try {
      final h = await widget.fonte.buscarHumor();
      if (!mounted) return;
      setState(() {
        _humor = h;
        _erro = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _erro = e is PortaErro ? e.mensagem : 'Não consegui buscar o humor ($e).');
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

  Future<void> _registrar() async {
    final nota = _nota;
    if (nota == null || _enviando) return;
    setState(() => _enviando = true);
    try {
      final r = await widget.fonte.registrarHumor(nota, texto: _frase.text);
      _avisar(r.mensagem, erro: r.terminado && !r.ok);
      if (!r.terminado) atualizarDepois(this, _atualizar);
      if ((r.ok || !r.terminado) && mounted) { // aceito (feito ou a caminho): limpa para não mandar de novo
        setState(() => _nota = null);
        _frase.clear();
      }
    } catch (e) {
      _avisar(e is PortaErro ? e.mensagem : 'Não consegui registrar ($e).', erro: true);
    } finally {
      if (mounted) setState(() => _enviando = false);
      await _atualizar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final h = _humor;
    final corpo = ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text('Como você está agora?', style: textos.titleLarge),
                const SizedBox(height: 12),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final e in notasHumor.entries)
                    AnimatedScale(
                      // a escolhida cresce um pouco: dá para ver na hora o que foi marcado
                      scale: _nota == e.key ? 1.08 : 1.0,
                      duration: const Duration(milliseconds: 180),
                      curve: Curves.easeOutBack,
                      child: ChoiceChip(
                        key: ValueKey('nota-${e.key}'),
                        label: Text('${e.value.$1}  ${e.value.$2}'),
                        selected: _nota == e.key,
                        onSelected: _enviando ? null : (s) => setState(() => _nota = s ? e.key : null),
                      ),
                    ),
                ]),
                const SizedBox(height: 12),
                TextField(
                  key: const ValueKey('frase-humor'),
                  controller: _frase,
                  maxLength: 300,
                  enabled: !_enviando,
                  decoration: const InputDecoration(labelText: 'Quer contar o porquê? (opcional)'),
                  onSubmitted: (_) => _registrar(),
                ),
                Align(
                  alignment: Alignment.centerRight,
                  child: FilledButton.icon(
                    onPressed: _nota == null || _enviando ? null : _registrar,
                    icon: _enviando
                        ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.check),
                    label: const Text('Registrar'),
                  ),
                ),
                const SizedBox(height: 24),
                if (_erro != null)
                  Card(
                    color: cores.errorContainer,
                    child: ListTile(
                      leading: Icon(Icons.cloud_off, color: cores.onErrorContainer),
                      title: Text(_erro!, style: TextStyle(color: cores.onErrorContainer)),
                      trailing: TextButton(onPressed: _atualizar, child: const Text('Tentar de novo')),
                    ),
                  ),
                if (h != null) ..._historico(h, textos, cores),
              ]),
            ),
          ),
        ],
      );
    if (widget.embutida) return corpo;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Humor'),
        backgroundColor: cores.surfaceContainer,
        actions: [
          IconButton(tooltip: 'Atualizar humor', onPressed: _atualizar, icon: const Icon(Icons.refresh)),
          const SizedBox(width: 8),
        ],
      ),
      body: corpo,
    );
  }

  List<Widget> _historico(Humor h, TextTheme textos, ColorScheme cores) {
    return [
      Row(children: [
        Expanded(child: _Media(titulo: 'Média de 7 dias', media: h.media7)),
        const SizedBox(width: 12),
        Expanded(child: _Media(titulo: 'Média de 30 dias', media: h.media30)),
      ]),
      const SizedBox(height: 16),
      Text('Últimos registros', style: textos.titleMedium),
      const SizedBox(height: 4),
      if (h.registros.isEmpty)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Text('Nenhum registro nos últimos 30 dias.',
              style: textos.bodyMedium?.copyWith(color: cores.onSurfaceVariant)),
        ),
      for (final r in h.registros.take(widget.embutida ? 8 : 30))
        ListTile(
          key: ValueKey('registro-${r.id}'),
          contentPadding: EdgeInsets.zero,
          leading: Text(notasHumor[r.nota]!.$1, style: const TextStyle(fontSize: 26)),
          title: Text(r.texto.isEmpty ? notasHumor[r.nota]!.$2 : r.texto),
          subtitle: Text('${diaCurto(r.dia, h.hoje)} · ${r.hora} · ${r.nota}/5'),
        ),
    ];
  }
}

class _Media extends StatelessWidget {
  const _Media({required this.titulo, required this.media});

  final String titulo;
  final double? media; // vem calculada do motor; aqui só sobe de 0 até ela, para dar vida

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(color: cores.surfaceContainerLow, borderRadius: BorderRadius.circular(12)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(titulo, style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
        const SizedBox(height: 4),
        if (media == null)
          Text(mediaTexto(null), style: textos.headlineSmall)
        else
          TweenAnimationBuilder<double>(
            tween: Tween(begin: 0, end: media),
            duration: const Duration(milliseconds: 700),
            curve: Curves.easeOutCubic,
            // no fim da animação mostra exatamente o número do motor
            builder: (_, v, _) => Text(mediaTexto(v == media ? media : v), style: textos.headlineSmall),
          ),
      ]),
    );
  }
}
