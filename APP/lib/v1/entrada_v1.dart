// F4, Tarefa 3: a entrada do modo nuvem. Só abre com --dart-define=ORQUESTRIA_API=<https://servidor | simulada>;
// sem isso, o app de hoje abre como sempre (porta local no PC, caixa da nuvem no celular).
// Login pelo Supabase Auth com a mesma tela e o mesmo guarda de sessão do app de hoje (lib/nuvem.dart).
import 'dart:async';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import '../avisos.dart';
import '../celular.dart' show CanalAndroid, TelaEntrar;
import '../nuvem.dart';
import '../preferencias.dart';
import 'cliente_v1.dart';
import 'maos_locais.dart';
import 'rotulo_versao.dart';
import 'simulada.dart';
import 'telas_v1.dart';
import 'versao_v1.dart';

const versaoDoApp = '1.0.0'; // a mesma do pubspec.yaml (o teste confere)

class ConfiguracaoV1 {
  const ConfiguracaoV1({required this.api, required this.nuvem});

  factory ConfiguracaoV1.doAmbiente() =>
      ConfiguracaoV1(api: const String.fromEnvironment('ORQUESTRIA_API'), nuvem: ConfigNuvem.doApk());

  final String api; // 'simulada' ou o endereço do servidor (https://...)
  final ConfigNuvem nuvem;

  bool get ligado => api.isNotEmpty;
  bool get simulada => api == 'simulada';

  /// O que falta para abrir ('' = nada).
  String get falta {
    if (!ligado || simulada) return '';
    final u = Uri.tryParse(api);
    final local = api.startsWith('http://127.0.0.1');
    if (u == null || !(u.scheme == 'https' || local) || u.host.isEmpty) {
      return 'O endereço do servidor precisa começar com https://.';
    }
    return nuvem.falta;
  }
}

/// Chamado pelo main.dart quando ORQUESTRIA_API está definido.
Future<void> iniciarModoNuvem() async {
  WidgetsFlutterBinding.ensureInitialized();
  final config = ConfiguracaoV1.doAmbiente();
  String pasta;
  if (Platform.isAndroid) {
    pasta = await CanalAndroid().pasta();
  } else {
    final casa = Platform.environment['USERPROFILE'] ?? Platform.environment['HOME'] ?? '.';
    pasta = '$casa${Platform.pathSeparator}.orquestria';
    await Directory(pasta).create(recursive: true);
  }
  runApp(AppNuvemV1(
    config: config,
    guardaSessao: GuardaSessaoNoArquivo('$pasta${Platform.pathSeparator}sessao_v1.json'),
    ehWindows: Platform.isWindows,
    avisos: Platform.isAndroid ? AvisosAndroid() : null,
  ));
}

class AppNuvemV1 extends StatefulWidget {
  const AppNuvemV1({
    super.key,
    required this.config,
    this.guardaSessao,
    this.transporte,
    this.ehWindows = false,
    this.avisos,
    this.simulada,
  });

  final ConfiguracaoV1 config;
  final GuardaSessao? guardaSessao;
  final http.Client? transporte; // nos testes, um falso
  final bool ehWindows;
  final AvisosCelular? avisos;
  final ApiSimulada? simulada;

  @override
  State<AppNuvemV1> createState() => _AppNuvemV1State();
}

class _AppNuvemV1State extends State<AppNuvemV1> {
  ClienteNuvem? _nuvem;
  ClienteApiV1? _api;
  bool _pronto = false;

  @override
  void initState() {
    super.initState();
    unawaited(Future.microtask(_iniciar)); // depois do initState: setState dentro dele é proibido
  }

  Future<void> _iniciar() async {
    final c = widget.config;
    if (c.falta.isNotEmpty) return; // o build já mostra o que falta
    if (c.simulada) {
      final sim = widget.simulada ?? ApiSimulada();
      _api = ClienteApiV1(
          base: Uri.parse('https://simulada.local'),
          transporte: sim.cliente(),
          passe: () async => 'simulado',
          renovarPasse: () async => 'simulado');
    } else {
      final nuvem = ClienteNuvem(c.nuvem, widget.guardaSessao ?? GuardaSessaoNaMemoria(), cliente: widget.transporte);
      await nuvem.carregar();
      nuvem.aoPerderSessao = () {
        if (mounted) setState(() {});
      };
      _nuvem = nuvem;
      _api = ClienteApiV1(
          base: Uri.parse(c.api),
          transporte: widget.transporte ?? http.Client(),
          passe: nuvem.passeValido,
          renovarPasse: nuvem.renovarAgora,
          aoPerderLogin: () async {
            await nuvem.sair();
            if (mounted) setState(() {});
          });
    }
    if (mounted) setState(() => _pronto = true);
  }

  Future<void> _sair() async {
    final api = _api, avisos = widget.avisos;
    if (api != null && avisos != null) {
      try {
        final token = await avisos.endereco();
        if (token != null) await api.descadastrarDispositivo(token);
      } catch (_) {
        // sair sempre funciona, mesmo sem internet
      }
    }
    await _nuvem?.sair();
    if (mounted) setState(() {});
  }

  Widget _app(Widget tela) => MaterialApp(
        title: 'OrquestrIA',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(colorSchemeSeed: const Preferencias().corBase),
        darkTheme: ThemeData(colorSchemeSeed: const Preferencias().corBase, brightness: Brightness.dark),
        home: tela,
      );

  @override
  Widget build(BuildContext context) {
    final falta = widget.config.falta;
    if (falta.isNotEmpty) {
      return _app(Scaffold(body: Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(falta)))));
    }
    final api = _api;
    if (!_pronto || api == null) {
      return _app(const Scaffold(body: Center(child: CircularProgressIndicator())));
    }
    final nuvem = _nuvem;
    if (nuvem != null && nuvem.sessao == null) {
      return _app(TelaEntrar(cliente: nuvem, aoEntrar: () => setState(() {})));
    }
    return _app(CascoNuvem(
      key: ValueKey('casco-${nuvem?.sessao?.dono ?? 'simulada'}'),
      api: api,
      ehWindows: widget.ehWindows,
      avisos: widget.avisos,
      verificador: widget.config.simulada
          ? null
          : VerificadorVersao(transporte: http.Client(), versaoAtual: versaoDoApp, agora: DateTime.now),
      maos: widget.ehWindows
          ? (pcId) => MaosLocais(api: api, pcId: pcId, executor: ExecutorWindows(), programas: const {})
          : null,
      aoSair: nuvem == null ? null : _sair,
      rotuloVersao: rotuloVersao(versaoDoApp),
    ));
  }
}
