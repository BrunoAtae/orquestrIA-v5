// A moldura do app: escolher entre as telas. Tela larga = barra na lateral; estreita = embaixo.
// Quais abas aparecem e em que ordem vem das preferências (tela Personalizar, sempre a última).
// As telas ficam vivas ao trocar (o quadro continua se atualizando sozinho), mesmo quando a ordem muda.
// Visual novo (04/12/2026): com a janela bem larga (PC), entra a área de trabalho da imagem aprovada
// (lib/visual/area_trabalho.dart), que abre no painel do Maestro ('inicio') e mostra as mesmas telas no meio.
// Meu dia (05/12/2026): na área de trabalho, Humor e Metas (quando as duas estão visíveis) viram uma aba só.
// Agenda (06/12/2026): só na área de trabalho e só com a porta do motor do PC (FonteAgenda), logo depois do quadro.
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'agenda.dart';
import 'avisos.dart';
import 'carrossel.dart';
import 'conversa.dart';
import 'fundo.dart';
import 'humor.dart';
import 'kanban.dart';
import 'metas.dart';
import 'meu_dia.dart';
import 'personalizar.dart';
import 'porta.dart';
import 'preferencias.dart';
import 'visual/area_trabalho.dart';

const _icones = <String, (IconData, IconData)>{
  'conversa': (Icons.chat_bubble_outline, Icons.chat_bubble),
  'quadro': (Icons.view_kanban_outlined, Icons.view_kanban),
  'humor': (Icons.mood_outlined, Icons.mood),
  'metas': (Icons.flag_outlined, Icons.flag),
  'personalizar': (Icons.palette_outlined, Icons.palette),
};

class TelaInicio extends StatefulWidget {
  const TelaInicio({
    super.key,
    required this.fonte,
    this.atualizarACada = const Duration(seconds: 30),
    this.preferencias = const Preferencias(),
    this.aoMudarPreferencias,
    this.abrirAba,
    this.ferramentasFundo,
    this.areaDeTrabalho = false,
  });

  final FonteTarefas fonte;
  final Duration? atualizarACada;
  final Preferencias preferencias;
  final ValueChanged<Preferencias>? aoMudarPreferencias;
  final PedidoAba? abrirAba; // tocar no aviso do celular abre a Conversa
  final FerramentasFundo? ferramentasFundo; // sem isso, a parte da imagem de fundo não aparece em Personalizar
  final bool areaDeTrabalho; // visual novo do PC com a janela larga (lib/visual/area_trabalho.dart)

  @override
  State<TelaInicio> createState() => _TelaInicioState();
}

class _TelaInicioState extends State<TelaInicio> {
  String _aba = '';

  /// A última montagem foi a área de trabalho (o visual novo do PC)? Lá Humor e Metas viram 'meudia'.
  bool _naArea = false;

  /// O que foi escrito na caixa do painel do Maestro e vai para a Conversa.
  final _paraConversa = ValueNotifier<String>('');

  @override
  void initState() {
    super.initState();
    widget.abrirAba?.addListener(_pedido);
    final pendente = widget.abrirAba?.pegar() ?? ''; // o app abriu pelo aviso antes desta tela existir
    if (_ordem.contains(pendente)) _aba = pendente;
  }

  @override
  void didUpdateWidget(TelaInicio antigo) {
    super.didUpdateWidget(antigo);
    if (antigo.abrirAba != widget.abrirAba) {
      antigo.abrirAba?.removeListener(_pedido);
      widget.abrirAba?.addListener(_pedido);
    }
  }

  @override
  void dispose() {
    widget.abrirAba?.removeListener(_pedido);
    _paraConversa.dispose();
    super.dispose();
  }

  void _pedido() {
    final aba = widget.abrirAba?.pegar() ?? '';
    if (aba.isNotEmpty && mounted) _abrir(aba); // a aba escondida em Personalizar não abre
  }

  List<String> get _ordem => [...widget.preferencias.abas, 'personalizar'];

  /// Humor e Metas juntos em 'meudia' (no lugar da primeira das duas), só na área de trabalho. A Agenda entra logo
  /// depois do quadro (ou no começo, com o quadro escondido) quando a fonte é a porta do motor do PC.
  List<String> get _ordemDaArea {
    final o = [..._ordem];
    if (widget.fonte is FonteAgenda) o.insert(o.contains('quadro') ? o.indexOf('quadro') + 1 : 0, 'agenda');
    if (!o.contains('humor') || !o.contains('metas')) return o;
    final i = math.min(o.indexOf('humor'), o.indexOf('metas'));
    final junta = [for (final a in o) if (a != 'humor' && a != 'metas') a]..insert(i, 'meudia');
    return junta;
  }

  /// Na área de trabalho, pedir Humor ou Metas (carrossel, cartão da direita) abre Meu dia.
  String _naAreaVira(String aba) =>
      _naArea && (aba == 'humor' || aba == 'metas') && _ordemDaArea.contains('meudia') ? 'meudia' : aba;

  Widget _tela(String nome) => switch (nome) {
        'quadro' => TelaQuadro(
            key: const ValueKey('tela-quadro'),
            fonte: widget.fonte,
            atualizarACada: widget.atualizarACada,
            topo: widget.preferencias.carrossel
                ? CarrosselResumo(
                    key: const ValueKey('carrossel-resumo'),
                    fonte: widget.fonte,
                    atualizarACada: widget.atualizarACada,
                    // sem relógio (testes), também não passa sozinho
                    girarACada: widget.atualizarACada == null ? null : const Duration(seconds: 8),
                    aoAbrir: _abrir,
                  )
                : null,
          ),
        'conversa' => TelaConversa(
            key: const ValueKey('tela-conversa'),
            fonte: widget.fonte,
            atualizarACada: widget.atualizarACada == null ? null : const Duration(seconds: 15),
            pedidoDeFora: _paraConversa,
          ),
        'humor' => TelaHumor(key: const ValueKey('tela-humor'), fonte: widget.fonte),
        'metas' => TelaMetas(key: const ValueKey('tela-metas'), fonte: widget.fonte),
        'meudia' => TelaMeuDia(key: const ValueKey('tela-meudia'), fonte: widget.fonte),
        'agenda' => TelaAgenda(key: const ValueKey('tela-agenda'), fonte: widget.fonte as FonteAgenda),
        _ => TelaPersonalizar(
            key: const ValueKey('tela-personalizar'),
            preferencias: widget.preferencias,
            aoMudar: (p) => widget.aoMudarPreferencias?.call(p),
            ferramentasFundo: widget.ferramentasFundo,
            visualDoPC: widget.areaDeTrabalho,
          ),
      };

  /// Tocar num cartão do carrossel: abre a aba, se ela estiver visível.
  void _abrir(String aba) {
    final a = _naAreaVira(aba);
    if (a == 'inicio' || (_naArea ? _ordemDaArea : _ordem).contains(a)) setState(() => _aba = a);
  }

  /// A bolinha do canto: escolher a foto de perfil (guarda uma cópia, como a imagem de fundo).
  Future<void> _trocarFoto() async {
    final aviso = ScaffoldMessenger.of(context);
    try {
      final caminho = await widget.ferramentasFundo?.trocarFoto();
      if (caminho == null) return; // desistiu
      widget.aoMudarPreferencias?.call(widget.preferencias.copiar(foto: caminho));
    } catch (_) {
      aviso.showSnackBar(const SnackBar(content: Text('Não consegui abrir essa foto. Tente outra (JPG ou PNG).')));
    }
  }

  /// A caixa do painel do Maestro: abre a Conversa e manda por lá (com a Conversa escondida, manda direto).
  Future<void> _falarComMaestro(String texto) async {
    if (_ordem.contains('conversa')) {
      setState(() => _aba = 'conversa');
      _paraConversa.value = texto;
      return;
    }
    final aviso = ScaffoldMessenger.of(context);
    try {
      await widget.fonte.mandarMensagem(texto, novaChave());
      aviso.showSnackBar(const SnackBar(content: Text('Mensagem enviada ao Maestro.')));
    } on PortaErro catch (e) {
      aviso.showSnackBar(SnackBar(content: Text(e.mensagem)));
    }
  }

  String _nome(String aba) =>
      abasDoApp[aba] ?? switch (aba) { 'meudia' => 'Meu dia', 'agenda' => 'Agenda', _ => 'Personalizar' };

  /// Na barra de baixo (celular) cabem só nomes curtos: "Personalizar" quebrava em duas linhas.
  String _nomeCurto(String aba) => abasDoApp[aba] ?? 'Ajustes';

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, c) {
      _naArea = widget.areaDeTrabalho && c.maxWidth >= larguraAreaDeTrabalho;
      if (_naArea) {
        final ordem = _ordemDaArea;
        final aba = _naAreaVira(_aba);
        final noInicio = aba == 'inicio' || !ordem.contains(aba);
        final telas = IndexedStack(
            index: noInicio ? 0 : ordem.indexOf(aba), children: [for (final a in ordem) _tela(a)]);
        final podeFoto = widget.ferramentasFundo?.escolherFoto != null && widget.aoMudarPreferencias != null;
        return AreaDeTrabalho(
          fonte: widget.fonte,
          atualizarACada: widget.atualizarACada,
          abas: ordem,
          atual: noInicio ? 'inicio' : aba,
          aoEscolher: _abrir,
          telas: telas,
          aoFalarComMaestro: _falarComMaestro,
          nomeDaAba: _nome,
          preferencias: widget.preferencias,
          aoTrocarFoto: podeFoto ? _trocarFoto : null,
          aoTirarFoto: podeFoto ? () => widget.aoMudarPreferencias!(widget.preferencias.copiar(foto: '')) : null,
        );
      }
      final ordem = _ordem;
      // aba escondida (ou a primeira vez): vai para a primeira da lista; Meu dia (da área) volta para Humor
      final pedida = _aba == 'meudia' ? 'humor' : _aba;
      final atual = ordem.contains(pedida) ? pedida : ordem.first;
      final indice = ordem.indexOf(atual);
      void escolher(int i) => setState(() => _aba = ordem[i]);
      final telas = IndexedStack(index: indice, children: [for (final a in ordem) _tela(a)]);
      if (c.maxWidth >= 720) {
        return Scaffold(
          body: Row(children: [
            NavigationRail(
              selectedIndex: indice,
              onDestinationSelected: escolher,
              labelType: NavigationRailLabelType.all,
              destinations: [
                for (final a in ordem)
                  NavigationRailDestination(
                      icon: Icon(_icones[a]!.$1), selectedIcon: Icon(_icones[a]!.$2), label: Text(_nome(a))),
              ],
            ),
            const VerticalDivider(width: 1),
            Expanded(child: telas),
          ]),
        );
      }
      return Scaffold(
        body: telas,
        bottomNavigationBar: NavigationBar(
          selectedIndex: indice,
          onDestinationSelected: escolher,
          destinations: [
            for (final a in ordem)
              NavigationDestination(
                  icon: Icon(_icones[a]!.$1),
                  selectedIcon: Icon(_icones[a]!.$2),
                  label: _nomeCurto(a),
                  tooltip: _nome(a)),
          ],
        ),
      );
    });
  }
}
