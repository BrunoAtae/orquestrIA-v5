// Aba Conversa (P-56, 03/12/2026): o chat com o Secretário, a MESMA conversa do Telegram.
// No PC vai pela porta do motor; no celular, pela nuvem (o PC busca, responde e devolve). Comandos (/tarefa, /gasto)
// e conversa livre. Pedido que precisa do seu OK mostra ✅/❌ aqui (só no celular, com login) e no Telegram.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'modelos.dart';
import 'porta.dart';

class _Enviando {
  _Enviando(this.id, this.texto);

  final String id; // o id com que a mensagem vai aparecer na conversa
  final String texto;
}

class TelaConversa extends StatefulWidget {
  const TelaConversa(
      {super.key, required this.fonte, this.atualizarACada = const Duration(seconds: 15), this.pedidoDeFora});

  final FonteTarefas fonte;

  /// Texto escrito fora desta tela (a caixa do painel do Maestro, no PC): quando muda, vai como mensagem sua.
  final ValueNotifier<String>? pedidoDeFora;

  /// De quanto em quanto tempo confere se chegou resposta (logo depois de mandar, confere a cada 2 s).
  /// null (testes) = sem relógio.
  final Duration? atualizarACada;

  @override
  State<TelaConversa> createState() => _TelaConversaState();
}

class _TelaConversaState extends State<TelaConversa> {
  final _campo = TextEditingController();
  final _foco = FocusNode();
  Conversa _conversa = const Conversa();
  final _enviando = <_Enviando>[];
  String _erro = '';
  bool _carregou = false;
  Timer? _relogio;
  DateTime _rapidoAte = DateTime.fromMillisecondsSinceEpoch(0);
  DateTime _ultima = DateTime.fromMillisecondsSinceEpoch(0);
  bool _buscando = false;

  @override
  void initState() {
    super.initState();
    _buscar();
    widget.pedidoDeFora?.addListener(_deFora);
    if (widget.atualizarACada != null) {
      _relogio = Timer.periodic(const Duration(seconds: 2), (_) => _talvezBuscar());
    }
  }

  @override
  void dispose() {
    widget.pedidoDeFora?.removeListener(_deFora);
    _relogio?.cancel();
    _campo.dispose();
    _foco.dispose();
    super.dispose();
  }

  void _deFora() {
    final pedido = widget.pedidoDeFora;
    if (pedido == null || pedido.value.trim().isEmpty) return;
    final texto = pedido.value;
    pedido.value = ''; // já pegou: não manda de novo
    _mandar(texto);
  }

  void _talvezBuscar() {
    final agora = DateTime.now();
    final intervalo = agora.isBefore(_rapidoAte) ? const Duration(seconds: 2) : widget.atualizarACada!;
    if (agora.difference(_ultima) >= intervalo) _buscar();
  }

  Future<void> _buscar() async {
    if (_buscando) return;
    _buscando = true;
    _ultima = DateTime.now();
    try {
      final c = await widget.fonte.buscarConversa();
      if (!mounted) return;
      setState(() {
        _conversa = c;
        _carregou = true;
        final vistos = {for (final m in c.mensagens) m.id};
        _enviando.removeWhere((e) => vistos.contains(e.id)); // chegou: sai do "enviando…"
        if (_erro.isNotEmpty && _enviando.isEmpty) _erro = '';
      });
    } on PortaErro catch (e) {
      if (mounted) setState(() => _erro = e.mensagem);
    } finally {
      _buscando = false;
    }
  }

  Future<void> _mandar(String texto, {String? mostrar}) async {
    texto = texto.trim();
    if (texto.isEmpty) return;
    final chave = novaChave();
    final provisoria = _Enviando(chave, mostrar ?? texto);
    setState(() {
      _enviando.add(provisoria);
      _erro = '';
    });
    try {
      final id = await widget.fonte.mandarMensagem(texto, chave);
      if (!mounted) return;
      setState(() {
        final i = _enviando.indexOf(provisoria);
        if (i >= 0) _enviando[i] = _Enviando(id, provisoria.texto);
      });
      _rapidoAte = DateTime.now().add(const Duration(seconds: 90)); // confere a cada 2 s até a resposta chegar
      await _buscar();
    } on PortaErro catch (e) {
      if (!mounted) return;
      setState(() {
        _enviando.remove(provisoria);
        _erro = e.mensagem;
      });
      if (mostrar == null && _campo.text.isEmpty) _campo.text = texto; // não perde o que você escreveu
    }
  }

  void _enviarCampo() {
    final t = _campo.text;
    if (t.trim().isEmpty) return;
    _campo.clear();
    _mandar(t);
    _foco.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final itens = <Widget>[
      for (final m in _conversa.mensagens) _Balao(m, aoTocarOpcao: (o) => _mandar(o.texto, mostrar: o.rotulo)),
      for (final e in _enviando)
        _Balao(MensagemChat(de: 'voce', texto: e.texto, id: e.id), enviando: true),
      if (_conversa.pensando)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
          child: Text('O Secretário está pensando…',
              key: const ValueKey('pensando'), style: TextStyle(color: esquema.outline, fontStyle: FontStyle.italic)),
        ),
    ];
    return Scaffold(
      appBar: AppBar(title: const Text('Conversa'), toolbarHeight: 48),
      body: SafeArea(
        top: false,
        child: Column(children: [
          Expanded(
            child: !_carregou && _erro.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : itens.isEmpty
                    ? const Center(
                        child: Padding(
                          padding: EdgeInsets.all(24),
                          child: Text('Mande uma mensagem do seu jeito ("anota ligar para o contador amanhã") ou um '
                              'comando (/ajuda). É a mesma conversa do Telegram.', textAlign: TextAlign.center),
                        ),
                      )
                    : ListView(
                        key: const ValueKey('lista-conversa'),
                        reverse: true, // a mais nova embaixo, já à vista
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        children: itens.reversed.toList(),
                      ),
          ),
          if (_erro.isNotEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
              child: Text(_erro, key: const ValueKey('erro-conversa'), style: TextStyle(color: esquema.error)),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(8, 6, 8, 8),
            child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
              Expanded(
                child: TextField(
                  key: const ValueKey('campo-mensagem'),
                  controller: _campo,
                  focusNode: _foco,
                  minLines: 1,
                  maxLines: 5,
                  maxLength: 2000,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => _enviarCampo(),
                  decoration: const InputDecoration(
                    hintText: 'Escreva para o Secretário',
                    border: OutlineInputBorder(),
                    counterText: '',
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 6),
              IconButton.filled(
                key: const ValueKey('enviar-mensagem'),
                tooltip: 'Enviar',
                onPressed: _enviarCampo,
                icon: const Icon(Icons.send),
              ),
            ]),
          ),
        ]),
      ),
    );
  }
}

const _nomeVia = {'telegram': 'pelo Telegram', 'celular': 'pelo celular', 'voz': 'por voz'};

class _Balao extends StatelessWidget {
  const _Balao(this.m, {this.enviando = false, this.aoTocarOpcao});

  final MensagemChat m;
  final bool enviando;
  final void Function(OpcaoChat)? aoTocarOpcao;

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    final minha = m.minha;
    final rodape = [
      if (enviando) 'enviando…' else horaCurta(m.quando),
      if (!enviando && _nomeVia[m.via] != null) _nomeVia[m.via]!,
    ].where((s) => s.isNotEmpty).join(' · ');
    return LayoutBuilder(builder: (context, c) {
      return Align(
        alignment: minha ? Alignment.centerRight : Alignment.centerLeft,
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: c.maxWidth * (c.maxWidth < 600 ? 0.85 : 0.7)),
          child: Container(
            margin: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 6),
            decoration: BoxDecoration(
              color: minha ? esquema.primaryContainer : esquema.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(14),
            ),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              SelectableText(m.texto,
                  style: TextStyle(color: minha ? esquema.onPrimaryContainer : esquema.onSurface,
                      fontStyle: enviando ? FontStyle.italic : FontStyle.normal)),
              if (m.opcoes.isNotEmpty) ...[
                const SizedBox(height: 6),
                Wrap(spacing: 6, runSpacing: 6, children: [
                  for (final o in m.opcoes)
                    FilledButton.tonal(
                      key: ValueKey('opcao-${o.rotulo}'),
                      onPressed: aoTocarOpcao == null ? null : () => aoTocarOpcao!(o),
                      child: Text(o.rotulo),
                    ),
                ]),
              ],
              if (rodape.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(rodape, style: TextStyle(fontSize: 11, color: esquema.outline)),
                ),
            ]),
          ),
        ),
      );
    });
  }
}
