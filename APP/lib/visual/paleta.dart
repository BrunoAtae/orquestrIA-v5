// Visual novo do app (04/12/2026): as cores e o tema da direção visual aprovada
// (imagem de direção visual de 04/12/2026, fora do repositório público). Fundo azul-marinho bem escuro, brilhos em violeta e azul,
// destaques em verde-água, amarelo e coral. Só aparência: nada aqui fala com o motor.
import 'package:material_ui/material_ui.dart';

import '../fundo.dart' show fontesDeEmoji;

/// As cores da imagem de referência.
abstract final class Paleta {
  static const fundo = Color(0xFF060B1C); // o fundo da janela
  static const fundo2 = Color(0xFF0A1230); // o fundo dos cartões
  static const cartao = Color(0xFF0D1733);
  static const cartaoClaro = Color(0xFF14204A);
  static const borda = Color(0xFF233A78); // a linha azul em volta dos cartões
  static const bordaForte = Color(0xFF3B5BDB);
  static const texto = Color(0xFFEEF3FF);
  static const textoFraco = Color(0xFF93A4C8);
  static const azul = Color(0xFF3D8BFF);
  static const azulClaro = Color(0xFF6FB6FF);
  static const violeta = Color(0xFF8B5CFF);
  static const violetaClaro = Color(0xFFB794FF);
  static const lilas = Color(0xFFC08BFF); // o "Alex!" do título
  static const verde = Color(0xFF2FD6A6);
  static const amarelo = Color(0xFFFFC94D);
  static const laranja = Color(0xFFFFA53D);
  static const coral = Color(0xFFFF5D7A);
  static const vermelhoFundo = Color(0xFF5A1E33); // fundo do selo "Hoje" urgente
  static const azulFundo = Color(0xFF16346A); // fundo do selo "Hoje" comum

  /// O degradê do botão ativo, do botão de enviar e das bolinhas.
  static const degradeAtivo = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF3A63FF), Color(0xFF8B4DFF)],
  );

  /// O degradê do logo (círculo com a onda de som).
  static const degradeLogo = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [Color(0xFF16C3FF), Color(0xFF5B4BFF), Color(0xFFB04DFF)],
  );
}

/// O tema escuro da área de trabalho. As telas de sempre (Quadro, Metas...) herdam estas cores
/// quando aparecem dentro dela; o fundo delas fica transparente para o cartão escuro aparecer.
ThemeData temaOrquestria() {
  final esquema = ColorScheme.fromSeed(seedColor: Paleta.violeta, brightness: Brightness.dark).copyWith(
    primary: Paleta.violetaClaro,
    secondary: Paleta.azulClaro,
    tertiary: Paleta.verde,
    surface: Paleta.cartao,
    onSurface: Paleta.texto,
    outline: Paleta.textoFraco,
    outlineVariant: Paleta.borda,
    error: Paleta.coral,
  );
  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    fontFamilyFallback: fontesDeEmoji,
    colorScheme: esquema,
    scaffoldBackgroundColor: Colors.transparent,
    canvasColor: Paleta.cartao,
    dividerColor: Paleta.borda,
  );
}

/// Uma mancha de luz do fundo: onde fica, o tamanho (raio do degradê) e a cor.
typedef Mancha = (Alignment onde, double raio, Color cor);

/// Os fundos prontos da área de trabalho (Personalizar > Fundo): uma cor de base e manchas de luz suaves por cima,
/// para o fundo não ficar chapado. As chaves são as de fundosProntos (preferencias.dart).
const desenhoDosFundos = <String, (Color base, List<Mancha> manchas)>{
  'noite': (Paleta.fundo, [
    (Alignment(0.1, -1.2), 1.3, Color(0xFF122650)),
    (Alignment(1.0, 0.9), 0.9, Color(0x552A1A6E)),
  ]),
  'aurora': (Color(0xFF070A1A), [
    (Alignment(-0.9, -1.0), 1.1, Color(0xAA3B1F8F)),
    (Alignment(0.9, -0.6), 0.9, Color(0x8814806E)),
    (Alignment(0.2, 1.2), 1.0, Color(0x661F3FA8)),
  ]),
  'oceano': (Color(0xFF04121C), [
    (Alignment(-0.6, -1.1), 1.2, Color(0xAA0B4A6E)),
    (Alignment(1.0, 0.8), 1.0, Color(0x8812707A)),
  ]),
  'brasa': (Color(0xFF120914), [
    (Alignment(-1.0, 1.1), 1.1, Color(0xAA7A2A1E)),
    (Alignment(0.8, -1.0), 1.0, Color(0x884A1F7A)),
    (Alignment(1.1, 0.9), 0.7, Color(0x55A8561F)),
  ]),
  'grafite': (Color(0xFF0E1013), [
    (Alignment(0.0, -1.2), 1.3, Color(0xFF262A31)),
    (Alignment(1.0, 1.0), 0.9, Color(0x33586078)),
  ]),
};
