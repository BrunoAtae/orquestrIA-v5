// Meu dia (05/12/2026): Humor e Metas numa tela só, no visual novo do PC. Do lado esquerdo o humor (registrar,
// médias e últimos registros), do lado direito as metas. São as mesmas telas de sempre, sem a barra de título
// de cada uma; o "Atualizar" daqui lê as duas de novo. Nada novo no motor: os pedidos são os mesmos.
import 'package:material_ui/material_ui.dart';

import 'humor.dart';
import 'metas.dart';
import 'porta.dart';

class TelaMeuDia extends StatefulWidget {
  const TelaMeuDia({super.key, required this.fonte});

  final FonteTarefas fonte;

  @override
  State<TelaMeuDia> createState() => _TelaMeuDiaState();
}

class _TelaMeuDiaState extends State<TelaMeuDia> {
  final _recarregar = ValueNotifier<int>(0);

  @override
  void dispose() {
    _recarregar.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    final humor = TelaHumor(key: const ValueKey('meudia-humor'), fonte: widget.fonte, embutida: true, recarregar: _recarregar);
    final metas = TelaMetas(key: const ValueKey('meudia-metas'), fonte: widget.fonte, embutida: true, recarregar: _recarregar);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Meu dia'),
        backgroundColor: cores.surfaceContainer,
        actions: [
          IconButton(
            tooltip: 'Atualizar humor e metas',
            onPressed: () => _recarregar.value++,
            icon: const Icon(Icons.refresh),
          ),
          const SizedBox(width: 8),
        ],
      ),
      body: LayoutBuilder(builder: (context, c) {
        // largo: lado a lado; estreito: um embaixo do outro
        if (c.maxWidth >= 880) {
          return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Expanded(child: humor),
            VerticalDivider(width: 1, color: cores.outlineVariant.withValues(alpha: 0.5)),
            Expanded(child: metas),
          ]);
        }
        return Column(children: [
          Expanded(child: humor),
          Divider(height: 1, color: cores.outlineVariant.withValues(alpha: 0.5)),
          Expanded(child: metas),
        ]);
      }),
    );
  }
}
