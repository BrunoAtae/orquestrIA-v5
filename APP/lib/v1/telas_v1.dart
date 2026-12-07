// F4, Tarefas 3 a 8: o modo nuvem do app (ao lado do app de hoje). Abas: Conversa, Atividades, Aprovações, Lista,
// Conexões (F7: Google e Spotify) e, no Windows, Este PC. No topo, a lâmpada abre "O que aprendi" (aprendizado_v1). Tudo fala só com a API v1 do servidor (F3). Falha aparece
// como falha (Etapa 7); o custo do Maestro aparece só em % da cota (Etapa 5); nenhuma regra de segurança fica no app.
import 'dart:async';
import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../avisos.dart';
import 'aprendizado_v1.dart';
import 'cliente_v1.dart';
import 'conexoes_v1.dart';
import 'maos_locais.dart';
import 'modelos_v1.dart';
import 'versao_v1.dart';

/// O casco com as abas. Recebe o cliente já com login.
class CascoNuvem extends StatefulWidget {
  const CascoNuvem({
    super.key,
    required this.api,
    this.ehWindows = false,
    this.avisos,
    this.verificador,
    this.maos,
    this.aoSair,
    this.abrirLink = abrirNoNavegador,
    this.rotuloVersao = '',
  });

  final ClienteApiV1 api;
  final AbrirLink abrirLink; // abre a página do Google/Spotify (nos testes, um falso)
  final bool ehWindows;
  final AvisosCelular? avisos;
  final VerificadorVersao? verificador;
  final MaosLocais? Function(String pcId)? maos; // como montar as mãos locais quando o PC estiver cadastrado
  final VoidCallback? aoSair;

  /// Qual montagem está aberta ("v1.0.0 · a1b2c3d · 05/12 14:32"), embaixo do título. Vazio = não mostra.
  final String rotuloVersao;

  @override
  State<CascoNuvem> createState() => _CascoNuvemState();
}

class _CascoNuvemState extends State<CascoNuvem> {
  int _aba = 0;
  VersaoNova? _versao;

  @override
  void initState() {
    super.initState();
    unawaited(_registrarAviso());
    final v = widget.verificador;
    if (v != null) {
      v.conferir().then((nova) {
        if (mounted && nova != null) setState(() => _versao = nova);
      });
    }
  }

  Future<void> _registrarAviso() async {
    final avisos = widget.avisos;
    if (avisos == null) return;
    try {
      final token = await avisos.endereco();
      if (token != null && token.isNotEmpty) await widget.api.cadastrarDispositivo(token);
    } catch (_) {
      // sem aviso no celular: o app segue (a tela atualiza sozinha)
    }
  }

  @override
  Widget build(BuildContext context) {
    final abas = <(String, IconData, Widget)>[
      ('Conversa', Icons.chat_bubble_outline, ConversaV1(api: widget.api)),
      ('Atividades', Icons.history, AtividadesV1(api: widget.api)),
      ('Aprovações', Icons.verified_outlined, AprovacoesV1(api: widget.api)),
      ('Lista', Icons.checklist, ListaV1(api: widget.api)),
      ('Conexões', Icons.link, ConexoesV1(api: widget.api, abrirLink: widget.abrirLink)),
      if (widget.ehWindows) ('Este PC', Icons.computer, EstePcV1(api: widget.api, maos: widget.maos)),
    ];
    final aba = _aba.clamp(0, abas.length - 1);
    final versao = _versao;
    return Scaffold(
      appBar: AppBar(
          title: widget.rotuloVersao.isEmpty
              ? Text(abas[aba].$1)
              : Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                  Text(abas[aba].$1),
                  // qual montagem está aberta, em letra pequena embaixo do título (encolhe com "…" no celular)
                  Text(widget.rotuloVersao,
                      key: const ValueKey('v1-rotulo-versao'),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.labelSmall
                          ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant)),
                ]),
          actions: [
        IconButton(key: const ValueKey('v1-aprendi'), tooltip: 'O que aprendi', icon: const Icon(Icons.lightbulb_outline),
            onPressed: () => abrirAprendizado(context, widget.api)),
        if (widget.aoSair != null)
          IconButton(key: const ValueKey('v1-sair'), tooltip: 'Sair', icon: const Icon(Icons.logout),
              onPressed: widget.aoSair),
      ]),
      body: Column(children: [
        if (versao != null)
          Container(
            key: const ValueKey('v1-versao-nova'),
            width: double.infinity,
            color: Theme.of(context).colorScheme.secondaryContainer,
            padding: const EdgeInsets.all(12),
            child: SelectableText('Versão nova disponível (${versao.versao}). Baixe em: ${versao.link}'),
          ),
        Expanded(child: abas[aba].$3),
      ]),
      bottomNavigationBar: NavigationBar(
        selectedIndex: aba,
        onDestinationSelected: (i) => setState(() => _aba = i),
        destinations: [for (final a in abas) NavigationDestination(icon: Icon(a.$2), label: a.$1)],
      ),
    );
  }
}

String _frase(Object e) => e is ErroApiV1 ? e.frase : 'Algo deu errado. Tente de novo.';

// ---- Conversa -----------------------------------------------------------------------------------------------------
class _Bolha {
  _Bolha(this.texto, {this.minha = false, this.esperando = false});

  String texto;
  final bool minha;
  bool falhou = false;
  bool esperando;
}

class ConversaV1 extends StatefulWidget {
  const ConversaV1(
      {super.key,
      required this.api,
      this.espera = const Duration(seconds: 2),
      this.tentativas = 30,
      this.esperaRapida = const Duration(milliseconds: 400),
      this.tentativasRapidas = 25});

  final ClienteApiV1 api;
  final Duration espera;
  final int tentativas;

  /// Nos primeiros ~10 s pergunta a cada 0,4 s (a maioria das respostas chega aí); depois, a cada [espera].
  final Duration esperaRapida;
  final int tentativasRapidas;

  @override
  State<ConversaV1> createState() => _ConversaV1State();
}

class _ConversaV1State extends State<ConversaV1> {
  final _bolhas = <_Bolha>[];
  final _texto = TextEditingController();

  @override
  void dispose() {
    _texto.dispose();
    super.dispose();
  }

  Future<void> _mandar() async {
    final texto = _texto.text.trim();
    if (texto.isEmpty) return;
    _texto.clear();
    final resposta = _Bolha('pensando…', esperando: true);
    setState(() => _bolhas.addAll([_Bolha(texto, minha: true), resposta]));
    try {
      final id = await widget.api.mandarMensagem(texto);
      for (var i = 0; i < widget.tentativasRapidas + widget.tentativas; i++) {
        final p = await widget.api.pedido(id);
        if (p.resumo.terminou) {
          resposta
            ..texto = p.resumo.falhou ? (p.erro.isNotEmpty ? p.erro : 'Não consegui fazer isso.') : p.resultado
            ..falhou = p.resumo.falhou
            ..esperando = false;
          break;
        }
        await Future<void>.delayed(i < widget.tentativasRapidas ? widget.esperaRapida : widget.espera);
      }
      if (resposta.esperando) {
        resposta
          ..texto = 'Ainda estou trabalhando nisso. Aviso quando terminar.'
          ..esperando = false;
      }
    } catch (e) {
      resposta
        ..texto = _frase(e)
        ..falhou = true
        ..esperando = false;
    }
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final cores = Theme.of(context).colorScheme;
    return Column(children: [
      Expanded(
        child: ListView(padding: const EdgeInsets.all(12), children: [
          for (final b in _bolhas)
            Align(
              alignment: b.minha ? Alignment.centerRight : Alignment.centerLeft,
              child: Container(
                margin: const EdgeInsets.symmetric(vertical: 4),
                padding: const EdgeInsets.all(10),
                constraints: const BoxConstraints(maxWidth: 520),
                decoration: BoxDecoration(
                  color: b.falhou
                      ? cores.errorContainer
                      : (b.minha ? cores.primaryContainer : cores.surfaceContainerHighest),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Text(b.falhou ? '⚠️ ${b.texto}' : b.texto),
              ),
            ),
        ]),
      ),
      SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Row(children: [
            Expanded(
              child: TextField(
                key: const ValueKey('v1-conversa-texto'),
                controller: _texto,
                onSubmitted: (_) => _mandar(),
                decoration: const InputDecoration(hintText: 'Fale com o Secretário', border: OutlineInputBorder()),
              ),
            ),
            const SizedBox(width: 8),
            IconButton.filled(
                key: const ValueKey('v1-conversa-mandar'), icon: const Icon(Icons.send), onPressed: _mandar),
          ]),
        ),
      ),
    ]);
  }
}

// ---- Central de Atividades ----------------------------------------------------------------------------------------
class AtividadesV1 extends StatefulWidget {
  const AtividadesV1({super.key, required this.api, this.porPagina = 30});

  final ClienteApiV1 api;
  final int porPagina;

  @override
  State<AtividadesV1> createState() => _AtividadesV1State();
}

class _AtividadesV1State extends State<AtividadesV1> {
  final _itens = <Atividade>[];
  String _erro = '';
  bool _fim = false;

  @override
  void initState() {
    super.initState();
    unawaited(_carregar());
  }

  Future<void> _carregar({bool mais = false}) async {
    try {
      final novos = await widget.api
          .atividades(limite: widget.porPagina, antesDeId: mais && _itens.isNotEmpty ? _itens.last.id : null);
      if (!mounted) return;
      setState(() {
        if (!mais) _itens.clear();
        _itens.addAll(novos);
        _fim = novos.length < widget.porPagina;
        _erro = '';
      });
    } catch (e) {
      if (mounted) setState(() => _erro = _frase(e));
    }
  }

  Future<void> _detalhes(Atividade a) async {
    String texto;
    try {
      final d = await widget.api.detalhesAtividade(a.id);
      texto = const JsonEncoder.withIndent('  ').convert(d.detalhes);
    } catch (e) {
      texto = _frase(e);
    }
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(a.resumo),
        content: SingleChildScrollView(child: SelectableText(texto, key: const ValueKey('v1-detalhes-texto'))),
        actions: [TextButton(onPressed: () => Navigator.of(c).pop(), child: const Text('Fechar'))],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_erro.isNotEmpty && _itens.isEmpty) return Center(child: Text(_erro));
    return RefreshIndicator(
      onRefresh: _carregar,
      child: ListView(children: [
        for (final a in _itens)
          ListTile(
            key: ValueKey('v1-atividade-${a.id}'),
            leading: Icon(a.falhou ? Icons.error_outline : (a.situacao == 'ok' ? Icons.check_circle : Icons.timelapse),
                color: a.falhou ? Theme.of(context).colorScheme.error : null),
            title: Text(a.resumo),
            subtitle: Text(a.falhou ? 'Falhou · ${a.em}' : a.em),
            trailing: TextButton(onPressed: () => _detalhes(a), child: const Text('ver detalhes')),
          ),
        if (!_fim && _itens.isNotEmpty)
          TextButton(key: const ValueKey('v1-atividades-mais'), onPressed: () => _carregar(mais: true),
              child: const Text('Ver mais')),
        if (_itens.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Nada por aqui ainda.')),
      ]),
    );
  }
}

// ---- Aprovações (planos do Maestro com % da cota) ------------------------------------------------------------------
class AprovacoesV1 extends StatefulWidget {
  const AprovacoesV1({super.key, required this.api});

  final ClienteApiV1 api;

  @override
  State<AprovacoesV1> createState() => _AprovacoesV1State();
}

class _AprovacoesV1State extends State<AprovacoesV1> {
  List<PedidoDetalhe> _pedidos = const [];
  String _erro = '';
  String _aviso = '';

  @override
  void initState() {
    super.initState();
    unawaited(_carregar());
  }

  Future<void> _carregar() async {
    try {
      final lista = await widget.api.pedidos(status: 'awaiting_approval');
      final detalhes = [for (final p in lista) await widget.api.pedido(p.requestId)];
      if (mounted) {
        setState(() {
          _pedidos = detalhes;
          _erro = '';
        });
      }
    } catch (e) {
      if (mounted) setState(() => _erro = _frase(e));
    }
  }

  Future<void> _decidir(PedidoDetalhe p, bool aprovar) async {
    try {
      if (aprovar) {
        await widget.api.aprovar(p.resumo.requestId);
      } else {
        await widget.api.recusar(p.resumo.requestId);
      }
      _aviso = aprovar ? 'Aprovado. O trabalho começou.' : 'Recusado.';
    } catch (e) {
      _aviso = _frase(e); // ja_decidido: a lista recarrega e mostra o que valeu
    }
    await _carregar();
  }

  @override
  Widget build(BuildContext context) {
    if (_erro.isNotEmpty && _pedidos.isEmpty) return Center(child: Text(_erro));
    return ListView(padding: const EdgeInsets.all(12), children: [
      if (_aviso.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(_aviso, key: const ValueKey('v1-aprovacao-aviso'))),
      if (_pedidos.isEmpty) const Text('Nenhum pedido esperando o seu OK.'),
      for (final p in _pedidos)
        Card(
          key: ValueKey('v1-aprovacao-${p.resumo.requestId}'),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(p.plano?.resumo ?? p.resumo.resumo, style: Theme.of(context).textTheme.titleMedium),
              if (p.plano != null)
                for (var i = 0; i < p.plano!.passos.length; i++) Text('${i + 1}. ${p.plano!.passos[i]}'),
              if (p.cota != null) ...[
                const SizedBox(height: 8),
                Text('Deve usar ~${p.cota!.custoPct}% da sua cota do mês.', key: const ValueKey('v1-cota')),
                if (!p.cota!.cabe) ...[
                  const Text('Não cabe no que sobrou da cota este mês.'),
                  for (final o in p.cota!.opcoes) Text('• $o'),
                ],
              ],
              const SizedBox(height: 8),
              Row(children: [
                if (p.cota == null || p.cota!.cabe)
                  FilledButton(key: ValueKey('v1-aprovar-${p.resumo.requestId}'), onPressed: () => _decidir(p, true),
                      child: const Text('Aprovar')),
                const SizedBox(width: 8),
                OutlinedButton(key: ValueKey('v1-recusar-${p.resumo.requestId}'), onPressed: () => _decidir(p, false),
                    child: const Text('Recusar')),
              ]),
            ]),
          ),
        ),
    ]);
  }
}

// ---- Lista (lembretes, contas, compras: rotas da F5) ----------------------------------------------------------------
class ListaV1 extends StatefulWidget {
  const ListaV1({super.key, required this.api});

  final ClienteApiV1 api;

  @override
  State<ListaV1> createState() => _ListaV1State();
}

class _ListaV1State extends State<ListaV1> {
  static const _quais = ['lembretes', 'contas', 'compras'];
  String _qual = 'lembretes';
  List<ItemLista> _itens = const [];
  String _mensagem = '';

  @override
  void initState() {
    super.initState();
    unawaited(_carregar());
  }

  Future<void> _carregar() async {
    try {
      final itens = await widget.api.lista(_qual);
      if (mounted) {
        setState(() {
          _itens = itens;
          _mensagem = itens.isEmpty ? 'Nada por aqui ainda.' : '';
        });
      }
    } on ErroApiV1 catch (e) {
      if (mounted) {
        setState(() {
          _itens = const [];
          _mensagem = e.codigo == 'ainda_nao' ? 'Em breve.' : e.frase;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.all(8),
          child: SegmentedButton<String>(
            segments: [for (final q in _quais) ButtonSegment(value: q, label: Text(q[0].toUpperCase() + q.substring(1)))],
            selected: {_qual},
            onSelectionChanged: (s) {
              setState(() => _qual = s.first);
              unawaited(_carregar());
            },
          ),
        ),
        if (_mensagem.isNotEmpty) Padding(padding: const EdgeInsets.all(24), child: Text(_mensagem, key: const ValueKey('v1-lista-mensagem'))),
        Expanded(
          child: ListView(children: [
            for (final i in _itens) ListTile(title: Text(i.texto), subtitle: i.quando.isEmpty ? null : Text(i.quando)),
          ]),
        ),
        const Padding(
          padding: EdgeInsets.all(12),
          child: Text('Para criar, fale na Conversa (ex.: "me lembra de pagar a luz dia 10").'),
        ),
      ]);
}

// ---- Este PC (Windows: mãos locais) --------------------------------------------------------------------------------
class EstePcV1 extends StatefulWidget {
  const EstePcV1({super.key, required this.api, this.maos, this.nomeDoPc = 'Meu PC'});

  final ClienteApiV1 api;
  final MaosLocais? Function(String pcId)? maos;
  final String nomeDoPc;

  @override
  State<EstePcV1> createState() => _EstePcV1State();
}

class _EstePcV1State extends State<EstePcV1> {
  PcCadastrado? _pc;
  MaosLocais? _maos;
  String _erro = '';

  @override
  void dispose() {
    _maos?.desligar();
    super.dispose();
  }

  Future<void> _cadastrar() async {
    try {
      final pc = await widget.api.cadastrarPC(widget.nomeDoPc);
      setState(() {
        _pc = pc;
        _maos = widget.maos?.call(pc.pcId);
        _erro = '';
      });
    } catch (e) {
      setState(() => _erro = _frase(e));
    }
  }

  Future<void> _permitir(bool sim) async {
    final pc = _pc;
    if (pc == null) return;
    try {
      final novo = await widget.api.permitirPC(pc.pcId, sim);
      final maos = _maos;
      if (maos != null) {
        maos.permitido = novo.habilitado;
        if (novo.habilitado) {
          maos.ligar();
        } else {
          maos.desligar();
        }
      }
      setState(() => _pc = novo);
    } catch (e) {
      setState(() => _erro = _frase(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final pc = _pc;
    return ListView(padding: const EdgeInsets.all(16), children: [
      const Text('Com a permissão ligada, o OrquestrIA pode abrir pastas e programas neste PC quando você pedir. '
          'Ele nunca apaga nem move arquivos por aqui.'),
      const SizedBox(height: 12),
      if (pc == null)
        FilledButton(key: const ValueKey('v1-pc-cadastrar'), onPressed: _cadastrar,
            child: const Text('Cadastrar este PC'))
      else
        SwitchListTile(
          key: const ValueKey('v1-pc-permitir'),
          title: const Text('Permitir que o OrquestrIA use este PC'),
          value: pc.habilitado,
          onChanged: _permitir,
        ),
      if (_erro.isNotEmpty) Text(_erro, style: TextStyle(color: Theme.of(context).colorScheme.error)),
    ]);
  }
}
