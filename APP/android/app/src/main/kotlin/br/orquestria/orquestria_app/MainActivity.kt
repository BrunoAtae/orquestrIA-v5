package br.orquestria.orquestria_app

import android.Manifest
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

// O canal "orquestria/celular" (lib/celular.dart, CanalAndroid): pasta do app, leitura ligada, ajuste e a fila.
// Aviso no celular (03/12/2026, lib/avisos.dart): o "endereço" do aviso (token do Firebase), a permissão de
// mostrar avisos e se o app abriu por um toque no aviso. Sem o google-services.json o Firebase não liga e o
// endereço volta vazio: o resto do app segue igual.
class MainActivity : FlutterActivity() {
    private var tocouAviso = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        marcarToque(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        marcarToque(intent)
    }

    // O aviso do PC traz "abrir" = "conversa": tocar nele abre o app aqui (fechado ou em segundo plano).
    private fun marcarToque(i: Intent?) {
        if (i?.getStringExtra("abrir") == "conversa") {
            tocouAviso = true
            i.removeExtra("abrir")
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "orquestria/celular").setMethodCallHandler { call, result ->
            when (call.method) {
                "pasta" -> result.success(filesDir.absolutePath)
                "leituraLigada" -> {
                    val eu = ComponentName(this, LeitorNotificacoes::class.java).flattenToString()
                    val ligados = Settings.Secure.getString(contentResolver, "enabled_notification_listeners").orEmpty()
                    result.success(ligados.split(":").contains(eu))
                }
                "abrirAjuste" -> {
                    startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                    result.success(null)
                }
                "pendentes" -> result.success(Fila.ler(this, 50))
                "confirmar" -> {
                    Fila.tirar(this, call.argument<Int>("n") ?: 0)
                    result.success(null)
                }
                "avisoToken" -> {
                    if (FirebaseApp.getApps(this).isEmpty()) {
                        result.success(null) // montado sem o google-services.json: aviso desligado
                    } else {
                        try {
                            FirebaseMessaging.getInstance().token.addOnCompleteListener { t ->
                                result.success(if (t.isSuccessful) t.result else null)
                            }
                        } catch (e: Exception) {
                            result.success(null)
                        }
                    }
                }
                "avisoPermissao" -> {
                    if (Build.VERSION.SDK_INT >= 33 &&
                        checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                        requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 7)
                    }
                    result.success(null)
                }
                "avisoTocou" -> {
                    result.success(tocouAviso)
                    tocouAviso = false
                }
                else -> result.notImplemented()
            }
        }
    }
}
