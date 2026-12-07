// Versão na tela (05/12/2026): mostra QUAL montagem do app está aberta, para nunca testar o .exe errado.
// O script scripts/gerar_app_windows.ps1 passa o código (commit) e a hora da montagem por --dart-define.
// Montado sem o script (flutter run, testes), aparece "v1.0.0 · teste".
import 'package:material_ui/material_ui.dart';

const commitDaMontagem = String.fromEnvironment('VERSAO_COMMIT');
const dataDaMontagem = String.fromEnvironment('VERSAO_DATA');

/// "v1.0.0 · a1b2c3d · 05/12 14:32" ou, sem os dados da montagem, "v1.0.0 · teste".
String rotuloVersao(String versao, {String commit = commitDaMontagem, String data = dataDaMontagem}) {
  final c = commit.trim();
  if (c.isEmpty) return 'v$versao · teste';
  final d = data.trim();
  return d.isEmpty ? 'v$versao · $c' : 'v$versao · $c · $d';
}

/// O rótulo num canto da tela (visual do PC), por cima de tudo, sem pegar clique nem mexer no layout.
class ComRotuloVersao extends StatelessWidget {
  const ComRotuloVersao({super.key, required this.rotulo, required this.child});

  final String rotulo;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (rotulo.isEmpty) return child;
    return Stack(children: [
      child,
      Positioned(
        right: 8,
        bottom: 4,
        child: IgnorePointer(
          child: Material(
            type: MaterialType.transparency,
            child: Text(rotulo,
                key: const ValueKey('pc-rotulo-versao'),
                style: TextStyle(fontSize: 10, color: Theme.of(context).colorScheme.onSurfaceVariant.withValues(alpha: 0.7))),
          ),
        ),
      ),
    ]);
  }
}
