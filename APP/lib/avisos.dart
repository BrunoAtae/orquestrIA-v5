// Aviso no celular (push, 03/12/2026): quando o Secretário responde no chat ou um pedido precisa do seu OK, o PC
// manda um aviso pelo Firebase, mesmo com o app fechado. Tocar no aviso abre a aba Conversa.
//
//   Celular ──> dispositivos (Supabase): o "endereço" deste aparelho para o aviso (token do Firebase)
//   PC ──> Firebase ──> celular: "O Secretário respondeu" ou "🔐 Um pedido precisa do seu OK" (nunca o texto)
//
// O Firebase fica só na parte Android (android/app, Kotlin), para o app de Windows não levar nada disso.
// Sem o google-services.json na montagem, o endereço volta vazio e o aviso fica desligado (o resto funciona).
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// O que o Android sabe fazer para o aviso. Nos testes, entra um falso; no Windows (MODO=celular), nenhum.
abstract class AvisosCelular {
  Future<String?> endereco(); // token do Firebase (null = aviso desligado neste .apk)
  Future<void> pedirPermissao(); // Android 13+: "permitir que o OrquestrIA mostre avisos?"
  Future<bool> tocou(); // o app abriu por um toque no aviso? (responde uma vez só)
}

class AvisosAndroid implements AvisosCelular {
  static const _c = MethodChannel('orquestria/celular');

  @override
  Future<String?> endereco() => _c.invokeMethod<String>('avisoToken');

  @override
  Future<void> pedirPermissao() => _c.invokeMethod('avisoPermissao');

  @override
  Future<bool> tocou() async => (await _c.invokeMethod<bool>('avisoTocou')) ?? false;
}

/// "Abra esta aba", vindo de fora das telas (o toque no aviso). Fica guardado até a tela de abas existir.
class PedidoAba extends ChangeNotifier {
  String aba = '';

  void abrir(String nome) {
    aba = nome;
    notifyListeners();
  }

  /// Quem atende pega o pedido e o limpa.
  String pegar() {
    final a = aba;
    aba = '';
    return a;
  }
}
