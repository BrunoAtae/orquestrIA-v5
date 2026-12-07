// Preferências do app (P-56, Fase 2, tela de personalizar): cor, tema e quais abas aparecem, em que ordem.
// Fundo com imagem (04/12/2026): uma imagem do aparelho vira o fundo, e a cor 'Imagem' tira o tema dela.
// É gosto deste aparelho, não dado da Biblioteca: fica em <casa>/.orquestria/app/preferencias.json (fora do Drive).
// O motor não participa: mudar a cor não é um pedido. Arquivo torto ou faltando = padrão, nunca erro na tela.
import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

/// Cores que dá para escolher (nome, cor). A primeira é a padrão.
const coresDoApp = <(String, Color)>[
  ('Azul', Color(0xFF3D5A80)),
  ('Verde', Color(0xFF2E7D5B)),
  ('Vinho', Color(0xFF7B2D3B)),
  ('Roxo', Color(0xFF5E4B8B)),
  ('Laranja', Color(0xFFB85C1E)),
  ('Grafite', Color(0xFF4A4F57)),
];

/// As abas (blocos) que existem. A tela de personalizar sempre aparece, no fim.
const abasDoApp = <String, String>{'quadro': 'Quadro', 'conversa': 'Conversa', 'humor': 'Humor', 'metas': 'Metas'};

/// Nome da cor que vem da imagem de fundo (só vale com corImagem guardada).
const corDaImagem = 'Imagem';

/// Véu sobre a imagem: quanto da cor de fundo do tema cobre a foto, para o texto continuar legível.
const veuMinimo = 0.0;
const veuMaximo = 0.9;

/// Fundos prontos da área de trabalho do PC (o visual novo), quando não há imagem. O primeiro é o padrão.
const fundosProntos = <String, String>{
  'noite': 'Noite',
  'aurora': 'Aurora',
  'oceano': 'Oceano',
  'brasa': 'Brasa',
  'grafite': 'Grafite',
};

const temasDoApp = <String, String>{'sistema': 'Igual ao aparelho', 'claro': 'Claro', 'escuro': 'Escuro'};

class Preferencias {
  const Preferencias({
    this.cor = 'Azul',
    this.tema = 'sistema',
    this.abas = const ['quadro', 'conversa', 'humor', 'metas'],
    this.carrossel = true,
    this.fundo = '',
    this.corImagem,
    this.veu = 0.6,
    this.fundoPronto = 'noite',
    this.foto = '',
  });

  final String cor;
  final String tema;
  final List<String> abas; // as visíveis, na ordem; nunca vazia
  final bool carrossel; // o resumo que passa no topo do Quadro
  final String fundo; // caminho da cópia da imagem de fundo; vazio = sem imagem
  final int? corImagem; // cor (ARGB) tirada da imagem; base do tema quando cor == 'Imagem'
  final double veu; // 0 = foto pura, 0,9 = quase só a cor do tema
  final String fundoPronto; // um de fundosProntos (vale no PC, quando não há imagem)
  final String foto; // caminho da cópia da foto de perfil; vazio = a letra do nome

  bool get temFundo => fundo.isNotEmpty;
  bool get temFoto => foto.isNotEmpty;

  Color get corBase => cor == corDaImagem && corImagem != null
      ? Color(corImagem!)
      : coresDoApp.firstWhere((c) => c.$1 == cor, orElse: () => coresDoApp.first).$2;

  ThemeMode get modoTema => switch (tema) {
        'claro' => ThemeMode.light,
        'escuro' => ThemeMode.dark,
        _ => ThemeMode.system,
      };

  /// As escondidas, na ordem padrão.
  List<String> get escondidas => [for (final a in abasDoApp.keys) if (!abas.contains(a)) a];

  Preferencias copiar(
          {String? cor,
          String? tema,
          List<String>? abas,
          bool? carrossel,
          String? fundo,
          int? corImagem,
          double? veu,
          String? fundoPronto,
          String? foto}) =>
      Preferencias(
          cor: cor ?? this.cor,
          tema: tema ?? this.tema,
          abas: abas ?? this.abas,
          carrossel: carrossel ?? this.carrossel,
          fundo: fundo ?? this.fundo,
          corImagem: corImagem ?? this.corImagem,
          veu: veu ?? this.veu,
          fundoPronto: fundoPronto ?? this.fundoPronto,
          foto: foto ?? this.foto);

  /// Tira a imagem: o fundo some e, se a cor vinha dela, volta a cor padrão.
  Preferencias semFundo() => Preferencias(
      cor: cor == corDaImagem ? const Preferencias().cor : cor,
      tema: tema,
      abas: abas,
      carrossel: carrossel,
      veu: veu,
      fundoPronto: fundoPronto,
      foto: foto);

  Map<String, dynamic> paraJson() => {
        'versao': 3,
        'cor': cor,
        'tema': tema,
        'abas': abas,
        'carrossel': carrossel,
        'fundo': fundo,
        'cor_imagem': corImagem,
        'veu': veu,
        'fundo_pronto': fundoPronto,
        'foto': foto,
      };

  /// Lê com cuidado: valor desconhecido vira o padrão; aba repetida ou que não existe sai; lista vazia = todas.
  factory Preferencias.deJson(Map<String, dynamic> j) {
    const padrao = Preferencias();
    final cor = j['cor'];
    final tema = j['tema'];
    final abas = <String>[];
    for (final a in (j['abas'] is List ? j['abas'] as List : const [])) {
      if (a is String && abasDoApp.containsKey(a) && !abas.contains(a)) abas.add(a);
    }
    // versão 1 (antes de 03/12/2026) não conhecia a Conversa: ela aparece, logo depois da primeira aba
    if ((j['versao'] is! int || (j['versao'] as int) < 2) && abas.isNotEmpty && !abas.contains('conversa')) {
      abas.insert(1, 'conversa');
    }
    final corImagem = j['cor_imagem'] is int ? j['cor_imagem'] as int : null;
    final fundo = j['fundo'] is String ? j['fundo'] as String : '';
    final veu = j['veu'] is num ? (j['veu'] as num).toDouble().clamp(veuMinimo, veuMaximo) : padrao.veu;
    final fundoPronto = fundosProntos.containsKey(j['fundo_pronto']) ? j['fundo_pronto'] as String : padrao.fundoPronto;
    final foto = j['foto'] is String ? j['foto'] as String : '';
    final corValida = coresDoApp.any((c) => c.$1 == cor) || (cor == corDaImagem && corImagem != null);
    return Preferencias(
      cor: corValida ? cor as String : padrao.cor,
      tema: temasDoApp.containsKey(tema) ? tema as String : padrao.tema,
      abas: abas.isEmpty ? padrao.abas : abas,
      carrossel: j['carrossel'] is bool ? j['carrossel'] as bool : padrao.carrossel,
      fundo: fundo,
      corImagem: corImagem,
      veu: veu,
      fundoPronto: fundoPronto,
      foto: foto,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is Preferencias &&
      other.cor == cor &&
      other.tema == tema &&
      other.abas.join(',') == abas.join(',') &&
      other.carrossel == carrossel &&
      other.fundo == fundo &&
      other.corImagem == corImagem &&
      other.veu == veu &&
      other.fundoPronto == fundoPronto &&
      other.foto == foto;

  @override
  int get hashCode => Object.hash(cor, tema, abas.join(','), carrossel, fundo, corImagem, veu, fundoPronto, foto);
}

/// Onde as preferências ficam guardadas. Nos testes, fica só na memória.
abstract class GuardaPreferencias {
  Future<Preferencias> ler();
  Future<void> gravar(Preferencias p);

  /// Guarda uma cópia da imagem escolhida (o original pode ser movido ou apagado) e devolve o caminho da cópia.
  Future<String> guardarFundo(String origem);

  /// Mesma ideia para a foto de perfil.
  Future<String> guardarFoto(String origem);
}

class GuardaNaMemoria implements GuardaPreferencias {
  GuardaNaMemoria([this.atual = const Preferencias()]);

  Preferencias atual;
  int gravacoes = 0;

  @override
  Future<Preferencias> ler() async => atual;

  @override
  Future<void> gravar(Preferencias p) async {
    atual = p;
    gravacoes++;
  }

  @override
  Future<String> guardarFundo(String origem) async => origem;

  @override
  Future<String> guardarFoto(String origem) async => origem;
}

String arquivoPreferenciasPadrao() {
  final casa = Platform.environment['USERPROFILE'] ?? Platform.environment['HOME'] ?? '.';
  final s = Platform.pathSeparator;
  return '$casa$s.orquestria${s}app${s}preferencias.json';
}

class GuardaNoArquivo implements GuardaPreferencias {
  GuardaNoArquivo([String? arquivo]) : arquivo = arquivo ?? arquivoPreferenciasPadrao();

  final String arquivo;

  @override
  Future<Preferencias> ler() async {
    try {
      final j = jsonDecode(await File(arquivo).readAsString());
      if (j is Map<String, dynamic>) return Preferencias.deJson(j);
    } catch (_) {
      // sem arquivo ou torto: fica o padrão
    }
    return const Preferencias();
  }

  /// Grava num arquivo ao lado e troca de nome: se o PC desligar no meio, o antigo continua inteiro.
  @override
  Future<void> gravar(Preferencias p) async {
    final f = File(arquivo);
    await f.parent.create(recursive: true);
    final tmp = File('$arquivo.tmp');
    await tmp.writeAsString(const JsonEncoder.withIndent('  ').convert(p.paraJson()), flush: true);
    await tmp.rename(arquivo);
  }

  /// Copia para a mesma pasta das preferências, com nome novo a cada troca (a tela não mostra a imagem velha
  /// guardada em cache) e apaga as cópias antigas.
  @override
  Future<String> guardarFundo(String origem) => _guardarCopia(origem, 'fundo_');

  @override
  Future<String> guardarFoto(String origem) => _guardarCopia(origem, 'foto_');

  Future<String> _guardarCopia(String origem, String prefixo) async {
    final pasta = File(arquivo).parent;
    await pasta.create(recursive: true);
    final ponto = origem.lastIndexOf('.');
    final ext = ponto > 0 && origem.length - ponto <= 5 ? origem.substring(ponto).toLowerCase() : '.img';
    final destino = '${pasta.path}${Platform.pathSeparator}$prefixo${DateTime.now().millisecondsSinceEpoch}$ext';
    await File(origem).copy(destino);
    await for (final f in pasta.list()) {
      final nome = f.uri.pathSegments.last;
      if (f is File && nome.startsWith(prefixo) && f.path != destino) {
        try {
          await f.delete();
        } catch (_) {
          // em uso ou sem permissão: fica, não atrapalha
        }
      }
    }
    return destino;
  }
}
