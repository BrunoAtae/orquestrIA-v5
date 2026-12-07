// F4, Tarefa 9: aviso de versão nova (pendência 8 do Plano Mestre). Proposta: a versão nova sai como Release do
// GitHub (o repositório é público), com o .apk e o .zip do Windows. O app consulta no máximo 1 vez por dia e só
// AVISA (com o link); não instala sozinho.
import 'dart:convert';

import 'package:http/http.dart' as http;

const urlUltimaVersao = 'https://api.github.com/repos/BrunoAtae/OrquestrIA-v3/releases/latest';

class VersaoNova {
  const VersaoNova(this.versao, this.link);

  final String versao;
  final String link;
}

/// "v1.2.3", "1.2.3+4" -> [1, 2, 3]. Inválida -> null.
List<int>? partesDaVersao(String v) {
  final m = RegExp(r'^v?(\d+)\.(\d+)\.(\d+)').firstMatch(v.trim());
  if (m == null) return null;
  return [for (var i = 1; i <= 3; i++) int.parse(m.group(i)!)];
}

bool ehMaior(String nova, String atual) {
  final a = partesDaVersao(nova), b = partesDaVersao(atual);
  if (a == null || b == null) return false;
  for (var i = 0; i < 3; i++) {
    if (a[i] != b[i]) return a[i] > b[i];
  }
  return false;
}

class VerificadorVersao {
  VerificadorVersao({required this.transporte, required this.versaoAtual, required this.agora});

  final http.Client transporte;
  final String versaoAtual;
  final DateTime Function() agora;
  DateTime? _ultimaConsulta;

  /// null = sem versão nova, já consultou hoje, ou sem internet (nunca quebra a tela).
  Future<VersaoNova?> conferir() async {
    final hoje = agora();
    final ultima = _ultimaConsulta;
    if (ultima != null && hoje.difference(ultima) < const Duration(days: 1)) return null;
    _ultimaConsulta = hoje;
    try {
      final r = await transporte
          .get(Uri.parse(urlUltimaVersao), headers: {'Accept': 'application/vnd.github+json'})
          .timeout(const Duration(seconds: 10));
      if (r.statusCode != 200) return null;
      final j = jsonDecode(utf8.decode(r.bodyBytes));
      if (j is! Map<String, dynamic>) return null;
      final tag = j['tag_name'], link = j['html_url'];
      if (tag is! String || link is! String) return null;
      return ehMaior(tag, versaoAtual) ? VersaoNova(tag, link) : null;
    } catch (_) {
      return null;
    }
  }
}
