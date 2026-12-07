// Fundo com imagem (04/12/2026): a imagem escolhida em Personalizar fica atrás de todas as telas, com um véu
// da cor de fundo do tema por cima (claro no tema claro, escuro no escuro) para o texto continuar legível.
// Também tira da imagem a cor que vira a base do tema (botões, barra, destaques).
// Tudo aqui é do aparelho: o motor não participa e nada vai para o servidor.
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import 'preferencias.dart';

/// Fontes de emoji de cada sistema, como reserva: o texto usa a fonte normal e só o emoji cai nelas
/// (Windows, Android/Linux, Mac). No Windows e no Android o sistema já faz isso; aqui fica garantido.
const fontesDeEmoji = ['Segoe UI Emoji', 'Noto Color Emoji', 'Apple Color Emoji'];

/// Tema do app a partir das preferências. Com imagem, o fundo das telas fica transparente para ela aparecer.
ThemeData temaDoApp(Preferencias p, Brightness brilho) {
  final base = ThemeData(colorSchemeSeed: p.corBase, brightness: brilho, fontFamilyFallback: fontesDeEmoji);
  if (!p.temFundo) return base;
  return base.copyWith(scaffoldBackgroundColor: Colors.transparent);
}

/// Coloca a imagem e o véu atrás da tela. Imagem que sumiu do disco = fundo normal, sem erro na tela.
class FundoComImagem extends StatelessWidget {
  const FundoComImagem({super.key, required this.preferencias, required this.child});

  final Preferencias preferencias;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final p = preferencias;
    final superficie = Theme.of(context).colorScheme.surface;
    if (!p.temFundo) return child;
    return Stack(fit: StackFit.expand, children: [
      ColoredBox(color: superficie),
      Image.file(
        File(p.fundo),
        key: const ValueKey('imagem-fundo'),
        fit: BoxFit.cover,
        gaplessPlayback: true,
        errorBuilder: (_, _, _) => const SizedBox.shrink(),
      ),
      ColoredBox(key: const ValueKey('veu-fundo'), color: superficie.withValues(alpha: p.veu)),
      child,
    ]);
  }
}

/// Tira da imagem a cor principal (a mesma conta que o Android usa no "Material You").
Future<Color> corPrincipalDaImagem(String caminho) async {
  final esquema = await ColorScheme.fromImageProvider(provider: FileImage(File(caminho)));
  return esquema.primary;
}

/// O que a tela Personalizar usa para trocar a imagem. Nos testes, entra uma versão de mentira.
class FerramentasFundo {
  const FerramentasFundo(
      {required this.escolher, required this.guardar, required this.corDaImagem, this.escolherFoto, this.guardarFoto});

  /// Abre a janela do aparelho para escolher a imagem; null = a pessoa desistiu.
  final Future<String?> Function() escolher;

  /// Guarda uma cópia (GuardaPreferencias.guardarFundo) e devolve o caminho dela.
  final Future<String> Function(String origem) guardar;

  final Future<Color> Function(String caminho) corDaImagem;

  /// Foto de perfil (a bolinha do canto, no PC): escolher e guardar uma cópia. null = sem foto de perfil.
  final Future<String?> Function()? escolherFoto;
  final Future<String> Function(String origem)? guardarFoto;

  factory FerramentasFundo.doAparelho(GuardaPreferencias guarda) => FerramentasFundo(
      escolher: escolherImagemDoAparelho,
      guardar: guarda.guardarFundo,
      corDaImagem: corPrincipalDaImagem,
      escolherFoto: escolherFotoDoAparelho,
      guardarFoto: guarda.guardarFoto);

  /// Abre a janela, guarda a cópia e devolve o caminho dela; null = desistiu ou não dá para ter foto aqui.
  Future<String?> trocarFoto() async {
    final escolher = escolherFoto, guardar = guardarFoto;
    if (escolher == null || guardar == null) return null;
    final origem = await escolher();
    if (origem == null || origem.isEmpty) return null;
    return guardar(origem);
  }
}

Future<String?> escolherImagemDoAparelho() async {
  final r = await FilePicker.platform.pickFiles(type: FileType.image, dialogTitle: 'Escolha a imagem de fundo');
  return r?.files.single.path;
}

Future<String?> escolherFotoDoAparelho() async {
  final r = await FilePicker.platform.pickFiles(type: FileType.image, dialogTitle: 'Escolha sua foto de perfil');
  return r?.files.single.path;
}
