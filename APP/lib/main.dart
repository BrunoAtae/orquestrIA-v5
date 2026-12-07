// App do OrquestrIA (P-56, Fase 1): o quadro (kanban) com as tarefas do Secretário, lidas da porta do motor
// (http://127.0.0.1:8766/tarefas). Mover o cartão (arrastando ou pelo menu ⋮) vira um pedido para o motor
// (POST /tarefas/{id}/mover): quem muda a lista é o motor, com permissão e prova; nunca o app direto no arquivo.
// Fase 2: aba Humor (1 a 5 e uma frase, POST /humor) e aba Metas (criar, somar, concluir; POST /metas...),
// que também viram pedido; e a tela Personalizar (cor, tema e blocos), guardada só neste aparelho.
// Fase 5: no celular (Android) o app lê o painel da nuvem (Supabase) e manda as notificações do banco: celular.dart.
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'avisos.dart';
import 'celular.dart';
import 'fundo.dart';
import 'inicio.dart';
import 'nuvem.dart';
import 'porta.dart';
import 'preferencias.dart';
import 'v1/entrada_v1.dart';
import 'v1/rotulo_versao.dart';

void main() {
  // F4 (04/12/2026): com --dart-define=ORQUESTRIA_API=<https://servidor | simulada>, abre o modo nuvem (API v1).
  // Sem isso, o app de sempre (abaixo) abre igual.
  if (const String.fromEnvironment('ORQUESTRIA_API').isNotEmpty) {
    iniciarModoNuvem();
    return;
  }
  // No PC, --dart-define=MODO=celular abre o app do celular numa janela (teste sem celular).
  const modoCelular = String.fromEnvironment('MODO') == 'celular';
  if (Platform.isAndroid || modoCelular) {
    WidgetsFlutterBinding.ensureInitialized();
    final casa = Platform.environment['USERPROFILE'] ?? Platform.environment['HOME'] ?? '.';
    final canal = Platform.isAndroid
        ? CanalAndroid()
        : CanalArquivo('$casa${Platform.pathSeparator}dev${Platform.pathSeparator}celular-teste');
    // aviso no celular (push): só no Android de verdade; na janela de teste do PC fica desligado
    runApp(AppCelular(config: ConfigNuvem.doApk(), canal: canal, avisos: Platform.isAndroid ? AvisosAndroid() : null));
    return;
  }
  // no PC: a área de trabalho do visual novo (lib/visual/area_trabalho.dart) com a janela larga
  // a versão da montagem num canto (scripts/gerar_app_windows.ps1), para saber qual .exe está aberto
  runApp(OrquestriaApp(
      fonte: PortaDoMotor(),
      guarda: GuardaNoArquivo(),
      areaDeTrabalho: true,
      envolver: (context, tela) => ComRotuloVersao(rotulo: rotuloVersao(versaoDoApp), child: tela)));
}

class OrquestriaApp extends StatefulWidget {
  const OrquestriaApp(
      {super.key,
      required this.fonte,
      this.atualizarACada = const Duration(seconds: 30),
      this.guarda,
      this.envolver,
      this.abrirAba,
      this.ferramentasFundo,
      this.areaDeTrabalho = false});

  final FonteTarefas fonte;
  final Duration? atualizarACada;

  /// Onde as preferências ficam. Sem guarda (testes), ficam só na memória.
  final GuardaPreferencias? guarda;

  /// Algo em volta de todas as telas (no celular, a faixa da conta e das notificações).
  final Widget Function(BuildContext context, Widget tela)? envolver;

  /// "Abra esta aba" vindo de fora (no celular: o toque no aviso abre a Conversa).
  final PedidoAba? abrirAba;

  /// Escolher, guardar e tirar a cor da imagem de fundo. Sem isso, usa a janela do aparelho e a guarda acima.
  final FerramentasFundo? ferramentasFundo;

  /// Visual novo do PC (a área de trabalho da imagem aprovada) quando a janela é larga. Desligado no celular
  /// e nos testes antigos, que continuam vendo o layout de sempre.
  final bool areaDeTrabalho;

  @override
  State<OrquestriaApp> createState() => _OrquestriaAppState();
}

class _OrquestriaAppState extends State<OrquestriaApp> {
  late final GuardaPreferencias _guarda = widget.guarda ?? GuardaNaMemoria();
  late final FerramentasFundo _fundo = widget.ferramentasFundo ?? FerramentasFundo.doAparelho(_guarda);
  Preferencias _prefs = const Preferencias();
  bool _leu = false; // só monta as telas depois de ler o guardado (o carrossel desligado não pisca)

  @override
  void initState() {
    super.initState();
    _guarda
        .ler()
        .then((p) {
          if (mounted) setState(() => _prefs = p);
        })
        .whenComplete(() {
          if (mounted) setState(() => _leu = true);
        });
  }

  Future<void> _mudar(Preferencias p) async {
    setState(() => _prefs = p);
    try {
      await _guarda.gravar(p);
    } catch (_) {
      // não gravou (disco?): vale até fechar o app, sem atrapalhar
    }
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'OrquestrIA',
      debugShowCheckedModeBanner: false,
      themeMode: _prefs.modoTema,
      theme: temaDoApp(_prefs, Brightness.light),
      darkTheme: temaDoApp(_prefs, Brightness.dark),
      builder: (context, tela) {
        final comFundo = FundoComImagem(preferencias: _prefs, child: tela!);
        return widget.envolver == null ? comFundo : widget.envolver!(context, comFundo);
      },
      home: !_leu
          ? const Scaffold()
          : TelaInicio(
              fonte: widget.fonte,
              atualizarACada: widget.atualizarACada,
              preferencias: _prefs,
              aoMudarPreferencias: _mudar,
              abrirAba: widget.abrirAba,
              ferramentasFundo: _fundo,
              areaDeTrabalho: widget.areaDeTrabalho,
            ),
    );
  }
}
