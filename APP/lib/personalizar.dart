// Tela de personalizar (P-56, Fase 2): cor do app, tema e quais blocos (abas) aparecem, em que ordem.
// Cada toque já vale e fica guardado neste aparelho (preferencias.dart). Pelo menos um bloco fica visível.
// Fundo (04/12/2026): escolher uma imagem do aparelho, usar as cores dela no app e ajustar o véu.
// Visual do PC (05/12/2026): fundos prontos com luz (quando não há imagem) e a foto de perfil.
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'fundo.dart';
import 'preferencias.dart';
import 'visual/area_trabalho.dart' show nomeDoDono;

class TelaPersonalizar extends StatelessWidget {
  const TelaPersonalizar(
      {super.key, required this.preferencias, required this.aoMudar, this.ferramentasFundo, this.visualDoPC = false});

  final Preferencias preferencias;
  final ValueChanged<Preferencias> aoMudar;
  final FerramentasFundo? ferramentasFundo;

  /// O app tem o visual novo do PC: aparecem os fundos prontos e a foto de perfil.
  final bool visualDoPC;

  void _trocarOrdem(int de, int para) {
    final abas = [...preferencias.abas];
    final a = abas.removeAt(de);
    abas.insert(para, a);
    aoMudar(preferencias.copiar(abas: abas));
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final p = preferencias;
    final visiveis = p.abas;
    return Scaffold(
      appBar: AppBar(title: const Text('Personalizar'), backgroundColor: cores.surfaceContainer),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (visualDoPC) ...[
                Text('Fundo do PC', style: textos.titleMedium),
                Text(p.temFundo ? 'Vale quando não há imagem de fundo.' : 'Cores com luz suave, sem ficar chapado.',
                    style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final e in fundosProntos.entries)
                    ChoiceChip(
                      key: ValueKey('fundo-pronto-${e.key}'),
                      label: Text(e.value),
                      selected: p.fundoPronto == e.key,
                      onSelected: (_) => aoMudar(p.copiar(fundoPronto: e.key)),
                    ),
                ]),
                const SizedBox(height: 24),
                if (ferramentasFundo?.escolherFoto != null) ...[
                  SecaoFoto(preferencias: p, aoMudar: aoMudar, ferramentas: ferramentasFundo!),
                  const SizedBox(height: 24),
                ],
              ],
              if (ferramentasFundo != null) ...[
                SecaoFundo(preferencias: p, aoMudar: aoMudar, ferramentas: ferramentasFundo!),
                const SizedBox(height: 24),
              ],
              Text('Cor', style: textos.titleMedium),
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 8, children: [
                if (p.corImagem != null)
                  ChoiceChip(
                    key: const ValueKey('cor-$corDaImagem'),
                    avatar: CircleAvatar(backgroundColor: Color(p.corImagem!), radius: 8),
                    label: const Text('Da imagem'),
                    selected: p.cor == corDaImagem,
                    onSelected: (_) => aoMudar(p.copiar(cor: corDaImagem)),
                  ),
                for (final (nome, cor) in coresDoApp)
                  ChoiceChip(
                    key: ValueKey('cor-$nome'),
                    avatar: CircleAvatar(backgroundColor: cor, radius: 8),
                    label: Text(nome),
                    selected: p.cor == nome,
                    onSelected: (_) => aoMudar(p.copiar(cor: nome)),
                  ),
              ]),
              const SizedBox(height: 24),
              Text('Tema', style: textos.titleMedium),
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 8, children: [
                for (final e in temasDoApp.entries)
                  ChoiceChip(
                    key: ValueKey('tema-${e.key}'),
                    label: Text(e.value),
                    selected: p.tema == e.key,
                    onSelected: (_) => aoMudar(p.copiar(tema: e.key)),
                  ),
              ]),
              const SizedBox(height: 24),
              Text('Blocos', style: textos.titleMedium),
              Text('Escolha o que aparece na barra e a ordem. Personalizar fica sempre por último.',
                  style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
              const SizedBox(height: 8),
              for (final (i, a) in visiveis.indexed)
                ListTile(
                  key: ValueKey('bloco-$a'),
                  contentPadding: EdgeInsets.zero,
                  leading: Checkbox(
                    key: ValueKey('ver-$a'),
                    value: true,
                    // o último visível não sai: o app precisa de pelo menos um bloco
                    onChanged: visiveis.length == 1
                        ? null
                        : (_) => aoMudar(p.copiar(abas: [for (final x in visiveis) if (x != a) x])),
                  ),
                  title: Text(abasDoApp[a]!),
                  trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                    IconButton(
                      key: ValueKey('subir-$a'),
                      tooltip: 'Subir',
                      onPressed: i == 0 ? null : () => _trocarOrdem(i, i - 1),
                      icon: const Icon(Icons.arrow_upward),
                    ),
                    IconButton(
                      key: ValueKey('descer-$a'),
                      tooltip: 'Descer',
                      onPressed: i == visiveis.length - 1 ? null : () => _trocarOrdem(i, i + 1),
                      icon: const Icon(Icons.arrow_downward),
                    ),
                  ]),
                ),
              for (final a in p.escondidas)
                ListTile(
                  key: ValueKey('bloco-$a'),
                  contentPadding: EdgeInsets.zero,
                  leading: Checkbox(
                    key: ValueKey('ver-$a'),
                    value: false,
                    onChanged: (_) => aoMudar(p.copiar(abas: [...visiveis, a])),
                  ),
                  title: Text(abasDoApp[a]!, style: TextStyle(color: cores.onSurfaceVariant)),
                  subtitle: const Text('Escondido'),
                ),
              const SizedBox(height: 24),
              Text('Carrossel', style: textos.titleMedium),
              SwitchListTile(
                key: const ValueKey('ver-carrossel'),
                contentPadding: EdgeInsets.zero,
                title: const Text('Mostrar o resumo no topo do Quadro'),
                subtitle: const Text('Cartões de Hoje, Em espera, Humor e Metas que passam sozinhos.'),
                value: p.carrossel,
                onChanged: (v) => aoMudar(p.copiar(carrossel: v)),
              ),
              const SizedBox(height: 16),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  key: const ValueKey('voltar-padrao'),
                  onPressed: p == const Preferencias() ? null : () => aoMudar(const Preferencias()),
                  icon: const Icon(Icons.restart_alt),
                  label: const Text('Voltar ao padrão'),
                ),
              ),
            ]),
          ),
        ),
      ]),
    );
  }
}

/// Parte "Imagem de fundo": escolher, trocar, tirar e o véu. Enquanto lê a imagem, mostra que está trabalhando.
class SecaoFundo extends StatefulWidget {
  const SecaoFundo({super.key, required this.preferencias, required this.aoMudar, required this.ferramentas});

  final Preferencias preferencias;
  final ValueChanged<Preferencias> aoMudar;
  final FerramentasFundo ferramentas;

  @override
  State<SecaoFundo> createState() => _SecaoFundoState();
}

class _SecaoFundoState extends State<SecaoFundo> {
  bool _lendo = false;
  String _erro = '';

  Future<void> _escolher() async {
    setState(() {
      _lendo = true;
      _erro = '';
    });
    try {
      final origem = await widget.ferramentas.escolher();
      if (origem == null || origem.isEmpty) return; // desistiu: nada muda
      final copia = await widget.ferramentas.guardar(origem);
      final cor = await widget.ferramentas.corDaImagem(copia);
      // a imagem nova já traz as cores dela; quem preferir uma cor fixa troca logo abaixo
      widget.aoMudar(widget.preferencias.copiar(fundo: copia, corImagem: cor.toARGB32(), cor: corDaImagem));
    } catch (_) {
      if (mounted) setState(() => _erro = 'Não consegui abrir essa imagem. Tente outra (JPG ou PNG).');
    } finally {
      if (mounted) setState(() => _lendo = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final p = widget.preferencias;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Imagem de fundo', style: textos.titleMedium),
      Text('A imagem fica atrás das telas e as cores do app passam a combinar com ela.',
          style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        FilledButton.tonalIcon(
          key: const ValueKey('escolher-fundo'),
          onPressed: _lendo ? null : _escolher,
          icon: _lendo
              ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.image_outlined),
          label: Text(p.temFundo ? 'Trocar imagem' : 'Escolher imagem'),
        ),
        if (p.temFundo)
          TextButton.icon(
            key: const ValueKey('tirar-fundo'),
            onPressed: _lendo ? null : () => widget.aoMudar(p.semFundo()),
            icon: const Icon(Icons.hide_image_outlined),
            label: const Text('Tirar imagem'),
          ),
      ]),
      if (_erro.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(_erro, key: const ValueKey('erro-fundo'), style: TextStyle(color: cores.error)),
        ),
      if (p.temFundo) ...[
        const SizedBox(height: 12),
        Text('Véu sobre a imagem', style: textos.labelLarge),
        Text('Mais véu deixa o texto mais fácil de ler; menos véu mostra mais a foto.',
            style: textos.bodySmall?.copyWith(color: cores.onSurfaceVariant)),
        Slider(
          key: const ValueKey('ajuste-veu'),
          value: p.veu,
          min: veuMinimo,
          max: veuMaximo,
          divisions: 9,
          label: '${(p.veu * 100).round()}%',
          onChanged: (v) => widget.aoMudar(p.copiar(veu: v)),
        ),
      ],
    ]);
  }
}

/// Parte "Foto de perfil" (PC): a bolinha do canto mostra a foto em vez da letra do nome.
class SecaoFoto extends StatefulWidget {
  const SecaoFoto({super.key, required this.preferencias, required this.aoMudar, required this.ferramentas});

  final Preferencias preferencias;
  final ValueChanged<Preferencias> aoMudar;
  final FerramentasFundo ferramentas;

  @override
  State<SecaoFoto> createState() => _SecaoFotoState();
}

class _SecaoFotoState extends State<SecaoFoto> {
  bool _lendo = false;
  String _erro = '';

  Future<void> _escolher() async {
    setState(() {
      _lendo = true;
      _erro = '';
    });
    try {
      final caminho = await widget.ferramentas.trocarFoto();
      if (caminho != null) widget.aoMudar(widget.preferencias.copiar(foto: caminho));
    } catch (_) {
      if (mounted) setState(() => _erro = 'Não consegui abrir essa foto. Tente outra (JPG ou PNG).');
    } finally {
      if (mounted) setState(() => _lendo = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final textos = Theme.of(context).textTheme;
    final p = widget.preferencias;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Foto de perfil', style: textos.titleMedium),
      const SizedBox(height: 8),
      Row(children: [
        CircleAvatar(
          radius: 24,
          backgroundColor: cores.primaryContainer,
          foregroundImage: p.temFoto ? FileImage(File(p.foto)) : null,
          onForegroundImageError: p.temFoto ? (_, _) {} : null, // foto que sumiu = a letra
          child: Text(nomeDoDono.substring(0, 1)),
        ),
        const SizedBox(width: 12),
        FilledButton.tonalIcon(
          key: const ValueKey('escolher-foto'),
          onPressed: _lendo ? null : _escolher,
          icon: _lendo
              ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.account_circle_outlined),
          label: Text(p.temFoto ? 'Trocar foto' : 'Escolher foto'),
        ),
        if (p.temFoto) ...[
          const SizedBox(width: 8),
          TextButton(
            key: const ValueKey('tirar-foto'),
            onPressed: _lendo ? null : () => widget.aoMudar(p.copiar(foto: '')),
            child: const Text('Tirar foto'),
          ),
        ],
      ]),
      if (_erro.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(_erro, key: const ValueKey('erro-foto'), style: TextStyle(color: cores.error)),
        ),
    ]);
  }
}
