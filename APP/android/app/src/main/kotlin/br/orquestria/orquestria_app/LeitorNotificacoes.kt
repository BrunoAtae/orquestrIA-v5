package br.orquestria.orquestria_app

// P-56, Fase 5 (03/12/2026): lê as notificações e guarda SÓ as dos bancos da lista (igual à BANCOS do motor,
// SECRETARIO_ENGINE/app/financas/notificacao.py; o teste test_financas confere que as duas listas batem).
// Nada sai daqui sozinho: o app, quando aberto, pega a fila e manda para a caixa de entrada da nuvem.

import android.app.Notification
import android.content.Context
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONObject
import java.io.File

val BANCOS = setOf(
    "com.nu.production",
    "com.itau",
    "com.itau.iti",
    "com.bradesco",
    "br.com.bb.android",
    "br.com.gabba.Caixa",
    "com.santander.app",
    "br.com.intermedium",
    "com.c6bank.app",
    "com.picpay",
    "com.mercadopago.wallet",
    "br.com.original.bank",
    "com.btg.pactual.banking",
    "br.com.sicredi.app",
    "br.com.sicoob.app",
)

class LeitorNotificacoes : NotificationListenerService() {
    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName !in BANCOS) return
        val n = sbn.notification ?: return
        if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return // o resumo do grupo repete as outras
        val extras = n.extras ?: return
        val titulo = extras.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        val texto = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT)
            ?: extras.getCharSequence(Notification.EXTRA_TEXT))?.toString().orEmpty()
        if (titulo.isBlank() && texto.isBlank()) return
        val item = JSONObject()
            .put("pacote", sbn.packageName)
            .put("titulo", titulo.take(200))
            .put("texto", texto.take(1000))
            .put("postado_em", sbn.postTime)
        Fila.guardar(this, item.toString())
    }
}

/** A fila no celular: um arquivo na pasta particular do app, uma notificação por linha. */
object Fila {
    private const val MAXIMO = 500 // celular muito tempo sem internet: ficam as 500 mais novas
    private val trava = Any()

    private fun arquivo(ctx: Context) = File(ctx.filesDir, "fila_notificacoes.jsonl")

    private fun linhas(ctx: Context): List<String> {
        val f = arquivo(ctx)
        return if (f.exists()) f.readLines(Charsets.UTF_8).filter { it.isNotBlank() } else emptyList()
    }

    private fun escrever(ctx: Context, linhas: List<String>) {
        val f = arquivo(ctx)
        val tmp = File(f.path + ".tmp")
        tmp.writeText(if (linhas.isEmpty()) "" else linhas.joinToString("\n", postfix = "\n"), Charsets.UTF_8)
        if (!tmp.renameTo(f)) {
            f.delete()
            tmp.renameTo(f)
        }
    }

    fun guardar(ctx: Context, linha: String) = synchronized(trava) {
        val todas = linhas(ctx)
        if (linha in todas) return@synchronized // a mesma notificação atualizada não entra duas vezes
        escrever(ctx, (todas + linha).takeLast(MAXIMO))
    }

    fun ler(ctx: Context, quantas: Int): List<String> = synchronized(trava) { linhas(ctx).take(quantas) }

    fun tirar(ctx: Context, quantas: Int) = synchronized(trava) {
        if (quantas > 0) escrever(ctx, linhas(ctx).drop(quantas))
    }
}
