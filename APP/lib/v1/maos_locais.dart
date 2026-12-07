// F4, Tarefa 8: o app Windows como "mãos locais" (Etapa 9). A nuvem nunca chama o PC: o PC busca trabalho a cada
// 15 s, só com o botão "permitir que o OrquestrIA use este PC" ligado, e só executa tipos de uma LISTA FECHADA.
// Apagar ou mover arquivos NÃO entra nesta frente (quando entrar: Lixeira, pastas protegidas, limite e OK no servidor).
import 'dart:async';
import 'dart:io';

import 'cliente_v1.dart';
import 'modelos_v1.dart';

/// Resultado de uma ação local: ok + frase curta (vai para a Central de Atividades).
typedef ResultadoLocal = ({bool ok, String resumo});

/// Quem de fato abre a pasta ou o programa (nos testes, um falso).
abstract class ExecutorLocal {
  Future<ResultadoLocal> abrirPasta(String caminho);
  Future<ResultadoLocal> abrirPrograma(String caminhoDoExe);
}

class ExecutorWindows implements ExecutorLocal {
  @override
  Future<ResultadoLocal> abrirPasta(String caminho) async {
    if (!Directory(caminho).existsSync()) return (ok: false, resumo: 'A pasta não existe neste PC.');
    await Process.start('explorer.exe', [caminho], mode: ProcessStartMode.detached);
    return (ok: true, resumo: 'Abri a pasta no seu PC.');
  }

  @override
  Future<ResultadoLocal> abrirPrograma(String caminhoDoExe) async {
    if (!File(caminhoDoExe).existsSync()) return (ok: false, resumo: 'O programa não foi achado neste PC.');
    await Process.start(caminhoDoExe, const [], mode: ProcessStartMode.detached);
    return (ok: true, resumo: 'Abri o programa no seu PC.');
  }
}

class MaosLocais {
  MaosLocais({
    required this.api,
    required this.pcId,
    required this.executor,
    required this.programas, // nome que o usuário cadastrou no app -> caminho do .exe
    this.intervalo = const Duration(seconds: 15),
  });

  final ClienteApiV1 api;
  final String pcId;
  final ExecutorLocal executor;
  final Map<String, String> programas;
  final Duration intervalo;
  bool permitido = false;
  Timer? _timer;
  bool _ocupado = false;

  static const tipos = {'abrir_pasta', 'abrir_programa'};

  void ligar() {
    _timer?.cancel();
    _timer = Timer.periodic(intervalo, (_) => umaVolta());
  }

  void desligar() {
    _timer?.cancel();
    _timer = null;
  }

  /// Busca um trabalho e faz. Com o botão desligado, nem pergunta ao servidor.
  Future<bool> umaVolta() async {
    if (!permitido || _ocupado) return false;
    _ocupado = true;
    try {
      TrabalhoPC? t;
      try {
        t = await api.buscarTrabalho(pcId);
      } on ErroApiV1 {
        return false; // sem rede ou servidor fora: tenta na próxima volta
      }
      if (t == null) return false;
      final r = await executar(t);
      await api.devolverResultado(pcId, t.id, ok: r.ok, resumo: r.resumo);
      return true;
    } finally {
      _ocupado = false;
    }
  }

  Future<ResultadoLocal> executar(TrabalhoPC t) async {
    if (!tipos.contains(t.tipo)) return (ok: false, resumo: 'Este app ainda não sabe fazer isso.');
    try {
      if (t.tipo == 'abrir_pasta') {
        final caminho = t.payload['caminho'];
        if (caminho is! String || caminho.isEmpty) return (ok: false, resumo: 'Faltou dizer qual pasta.');
        return await executor.abrirPasta(caminho);
      }
      final nome = t.payload['nome'];
      final exe = nome is String ? programas[nome] : null;
      if (exe == null) {
        return (ok: false, resumo: 'Esse programa não está na lista que você cadastrou neste PC.');
      }
      return await executor.abrirPrograma(exe);
    } catch (_) {
      return (ok: false, resumo: 'Não consegui fazer isso no seu PC.');
    }
  }
}
