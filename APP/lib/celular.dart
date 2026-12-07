// O app no celular (P-56, Fase 5): entrar na conta, ver o painel da nuvem e mandar as notificações do banco.
// As telas (quadro, humor, metas) são as mesmas do PC; muda só a fonte (FonteNuvem) e a faixa de cima.
import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import 'avisos.dart';
import 'main.dart';
import 'nuvem.dart';
import 'porta.dart';
import 'preferencias.dart';

/// O que só o Android sabe fazer (código em android/app/src/main/kotlin). Nos testes, entra um falso.
abstract class CanalCelular {
  Future<String> pasta(); // pasta particular do app
  Future<bool> leituraLigada(); // o usuário deixou o app ler as notificações?
  Future<void> abrirAjuste(); // abre o ajuste do Android para ligar a leitura
  Future<List<String>> pendentes(); // notificações de banco guardadas, mais antiga primeiro
  Future<void> confirmar(int quantas); // tira da fila as que já foram para a nuvem
}

class CanalAndroid implements CanalCelular {
  static const _c = MethodChannel('orquestria/celular');

  @override
  Future<String> pasta() async => (await _c.invokeMethod<String>('pasta'))!;

  @override
  Future<bool> leituraLigada() async => (await _c.invokeMethod<bool>('leituraLigada')) ?? false;

  @override
  Future<void> abrirAjuste() => _c.invokeMethod('abrirAjuste');

  @override
  Future<List<String>> pendentes() async =>
      ((await _c.invokeMethod<List<Object?>>('pendentes')) ?? const []).whereType<String>().toList();

  @override
  Future<void> confirmar(int quantas) => _c.invokeMethod('confirmar', {'n': quantas});
}

/// Para testar o app do celular no PC (--dart-define=MODO=celular): a "fila de notificações" é um arquivo,
/// uma notificação por linha (mesmo formato que o Android guarda). A leitura conta como ligada.
class CanalArquivo implements CanalCelular {
  CanalArquivo(this._pasta);

  final String _pasta;
  File get _fila => File('$_pasta${Platform.pathSeparator}fila_notificacoes.jsonl');

  Future<List<String>> _linhas() async =>
      await _fila.exists() ? (await _fila.readAsLines()).where((l) => l.trim().isNotEmpty).toList() : <String>[];

  @override
  Future<String> pasta() async {
    await Directory(_pasta).create(recursive: true);
    return _pasta;
  }

  @override
  Future<bool> leituraLigada() async => true;

  @override
  Future<void> abrirAjuste() async {}

  @override
  Future<List<String>> pendentes() async => (await _linhas()).take(50).toList();

  @override
  Future<void> confirmar(int quantas) async {
    final resto = (await _linhas()).skip(quantas).toList();
    await _fila.writeAsString(resto.isEmpty ? '' : '${resto.join('\n')}\n');
  }
}

class AppCelular extends StatefulWidget {
  const AppCelular({
    super.key,
    required this.config,
    required this.canal,
    this.cliente,
    this.guardaSessao,
    this.guardaPreferencias,
    this.aCada = const Duration(seconds: 30),
    this.avisos,
  });

  final ConfigNuvem config;
  final CanalCelular canal;
  final AvisosCelular? avisos; // aviso no celular (push); null = desligado (Windows em MODO=celular)
  final http.Client? cliente; // testes
  final GuardaSessao? guardaSessao; // testes
  final GuardaPreferencias? guardaPreferencias; // testes
  final Duration? aCada; // null (testes) = sem relógio

  @override
  State<AppCelular> createState() => _AppCelularState();
}

class _AppCelularState extends State<AppCelular> with WidgetsBindingObserver {
  ClienteNuvem? _cliente;
  FonteNuvem? _fonte;
  EntregaNotificacoes? _entrega;
  GuardaPreferencias? _prefs;
  bool _leituraLigada = true; // até saber, não assusta com o aviso
  String? _avisoPc; // "o PC está sem dar notícia" (null = tudo bem ou ainda não sei)
  Timer? _relogio;
  String _erroInicio = '';
  final _pedidoAba = PedidoAba(); // tocar no aviso abre a Conversa
  String? _enderecoGravado; // o endereço do aviso já está na nuvem para esta conta
  bool _pediuPermissao = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _iniciar();
  }

  Future<void> _iniciar() async {
    try {
      final pasta = await widget.canal.pasta();
      final cliente = ClienteNuvem(widget.config, widget.guardaSessao ?? GuardaSessaoNoArquivo('$pasta/sessao.json'),
          cliente: widget.cliente);
      cliente.aoPerderSessao = () {
        if (mounted) setState(() {});
      };
      await cliente.carregar();
      _prefs = widget.guardaPreferencias ?? GuardaNoArquivo('$pasta/preferencias.json');
      _entrega = EntregaNotificacoes(cliente, widget.canal.pendentes, widget.canal.confirmar);
      if (!mounted) return;
      setState(() {
        _cliente = cliente;
        _fonte = FonteNuvem(cliente);
      });
      if (widget.aCada != null) _relogio = Timer.periodic(widget.aCada!, (_) => _rodada());
      unawaited(_rodada());
    } catch (e) {
      if (mounted) setState(() => _erroInicio = 'Não consegui abrir o app ($e).');
    }
  }

  /// Confere a leitura e manda o que o Android guardou. Roda ao abrir, a cada 30 s e ao voltar para o app.
  Future<void> _rodada() async {
    try {
      if (await widget.avisos?.tocou() ?? false) _pedidoAba.abrir('conversa'); // primeiro: é o que você vê
    } catch (_) {
      // sem resposta do Android: segue
    }
    try {
      final ligada = await widget.canal.leituraLigada();
      if (mounted && ligada != _leituraLigada) setState(() => _leituraLigada = ligada);
    } catch (_) {
      // sem resposta do Android: deixa como está
    }
    final fonte = _fonte;
    if (fonte != null && _cliente?.sessao != null) {
      final aviso = avisoDoPc(await fonte.batimento(), DateTime.now());
      if (mounted && aviso != _avisoPc) setState(() => _avisoPc = aviso);
    }
    final antes = (_entrega?.enviadas, _entrega?.erro);
    await _entrega?.rodar();
    if (mounted && antes != (_entrega?.enviadas, _entrega?.erro)) setState(() {});
    await _gravarEndereco();
  }

  /// Põe o endereço do aviso deste aparelho na nuvem (de novo só se mudou). Sem Firebase ou sem internet: nada
  /// muda na tela; tenta de novo na próxima rodada.
  Future<void> _gravarEndereco() async {
    final avisos = widget.avisos, cliente = _cliente;
    if (avisos == null || cliente == null || cliente.sessao == null) return;
    try {
      final endereco = await avisos.endereco();
      if (endereco == null || endereco.isEmpty) return; // .apk montado sem o google-services.json
      if (!_pediuPermissao) {
        _pediuPermissao = true;
        await avisos.pedirPermissao();
      }
      if (endereco == _enderecoGravado) return;
      await cliente.registrarAparelho(endereco);
      _enderecoGravado = endereco;
    } catch (_) {
      // fica para a próxima rodada
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) unawaited(_rodada());
  }

  @override
  void dispose() {
    _relogio?.cancel();
    _pedidoAba.dispose();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _sair() async {
    final endereco = _enderecoGravado;
    _enderecoGravado = null;
    if (endereco != null) {
      try {
        await _cliente?.esquecerAparelho(endereco); // este celular para de receber os avisos desta conta
      } catch (_) {
        // sem internet: sai do mesmo jeito
      }
    }
    await _cliente?.sair();
    if (mounted) setState(() {});
  }

  Widget _faixa(BuildContext context, Widget tela) {
    final esquema = Theme.of(context).colorScheme;
    final entrega = _entrega!;
    final String texto;
    Widget? acao;
    final alerta = _avisoPc != null || !_leituraLigada;
    if (!_leituraLigada) {
      acao = TextButton(
          key: const ValueKey('ligar-leitura'), onPressed: widget.canal.abrirAjuste, child: const Text('Ligar'));
    }
    if (_avisoPc != null) {
      texto = _avisoPc!; // o mais importante: sem o PC, nada anda
    } else if (!_leituraLigada) {
      texto = 'Ligue a leitura das notificações para os gastos do banco entrarem sozinhos.';
    } else if (entrega.erro.isNotEmpty) {
      texto = entrega.erro;
    } else {
      texto = entrega.enviadas == 0
          ? 'Lendo as notificações do banco.'
          : 'Notificações do banco enviadas: ${entrega.enviadas}.';
    }
    return Column(children: [
      Material(
        color: alerta ? esquema.errorContainer : esquema.surfaceContainerHighest,
        child: SafeArea(
          bottom: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 4, 4),
            child: Row(children: [
              Expanded(child: Text(texto, key: const ValueKey('faixa-celular'), style: const TextStyle(fontSize: 13))),
              ?acao,
              // fica fora da navegação do app (sem menu nem diálogo aqui): um botão simples
              TextButton(key: const ValueKey('sair'), onPressed: _sair, child: const Text('Sair')),
            ]),
          ),
        ),
      ),
      Expanded(child: MediaQuery.removePadding(context: context, removeTop: true, child: tela)),
    ]);
  }

  Widget _simples(Widget tela) => MaterialApp(
        title: 'OrquestrIA',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(colorSchemeSeed: const Preferencias().corBase),
        darkTheme: ThemeData(colorSchemeSeed: const Preferencias().corBase, brightness: Brightness.dark),
        home: tela,
      );

  @override
  Widget build(BuildContext context) {
    final falta = widget.config.falta;
    if (falta.isNotEmpty || _erroInicio.isNotEmpty) {
      return _simples(_Aviso(falta.isNotEmpty ? falta : _erroInicio));
    }
    final cliente = _cliente;
    if (cliente == null) return _simples(const Scaffold(body: Center(child: CircularProgressIndicator())));
    if (cliente.sessao == null) {
      return _simples(TelaEntrar(cliente: cliente, aoEntrar: () {
        _enderecoGravado = null; // conta nova: grava o endereço do aviso para ela
        setState(() => _fonte = FonteNuvem(cliente)); // nada guardado da conta anterior
        unawaited(_rodada());
      }));
    }
    return OrquestriaApp(
      key: ValueKey('app-${cliente.sessao!.dono}'),
      fonte: _fonte!,
      guarda: _prefs,
      atualizarACada: widget.aCada,
      envolver: _faixa,
      abrirAba: _pedidoAba,
    );
  }
}

class _Aviso extends StatelessWidget {
  const _Aviso(this.texto);

  final String texto;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: SafeArea(child: Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(texto)))),
      );
}

/// E-mail e senha da sua conta do Supabase. A senha vai só para o Supabase; o app guarda só o passe.
class TelaEntrar extends StatefulWidget {
  const TelaEntrar({super.key, required this.cliente, required this.aoEntrar});

  final ClienteNuvem cliente;
  final VoidCallback aoEntrar;

  @override
  State<TelaEntrar> createState() => _TelaEntrarState();
}

class _TelaEntrarState extends State<TelaEntrar> {
  final _email = TextEditingController();
  final _senha = TextEditingController();
  bool _indo = false;
  String _erro = '';

  @override
  void dispose() {
    _email.dispose();
    _senha.dispose();
    super.dispose();
  }

  Future<void> _entrar() async {
    if (_email.text.trim().isEmpty || _senha.text.isEmpty) {
      setState(() => _erro = 'Preencha o e-mail e a senha.');
      return;
    }
    setState(() {
      _indo = true;
      _erro = '';
    });
    try {
      await widget.cliente.entrar(_email.text, _senha.text);
      _senha.clear();
      widget.aoEntrar();
    } on PortaErro catch (e) {
      if (mounted) setState(() => _erro = e.mensagem);
    } finally {
      if (mounted) setState(() => _indo = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Text('OrquestrIA', style: Theme.of(context).textTheme.headlineMedium, textAlign: TextAlign.center),
                  const SizedBox(height: 8),
                  const Text('Entre com a sua conta da nuvem (a mesma do Supabase).', textAlign: TextAlign.center),
                  const SizedBox(height: 24),
                  TextField(
                    key: const ValueKey('entrar-email'),
                    controller: _email,
                    keyboardType: TextInputType.emailAddress,
                    autocorrect: false,
                    decoration: const InputDecoration(labelText: 'E-mail', border: OutlineInputBorder()),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    key: const ValueKey('entrar-senha'),
                    controller: _senha,
                    obscureText: true,
                    onSubmitted: (_) => _entrar(),
                    decoration: const InputDecoration(labelText: 'Senha', border: OutlineInputBorder()),
                  ),
                  const SizedBox(height: 16),
                  FilledButton(
                    key: const ValueKey('entrar-botao'),
                    onPressed: _indo ? null : _entrar,
                    child: Text(_indo ? 'Entrando…' : 'Entrar'),
                  ),
                  if (_erro.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    Text(_erro, key: const ValueKey('entrar-erro'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  ],
                ]),
              ),
            ),
          ),
        ),
      );
}
