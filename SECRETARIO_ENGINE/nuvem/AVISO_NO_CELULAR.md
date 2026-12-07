# Aviso no celular (push) — como ligar

Quando o Secretário responde no chat ou um pedido precisa do seu OK, o **PC** manda um aviso para o celular
pelo Firebase, mesmo com o app fechado. O aviso diz só "O Secretário respondeu" ou "🔐 Um pedido precisa do
seu OK" (nunca o texto da conversa, porque aparece na tela de bloqueio). Tocar nele abre a aba Conversa.

Sem os passos abaixo, tudo continua funcionando, só sem o aviso. O `/nuvem` diz o que falta.

## 1. Criar o projeto no Firebase (você faz, com a sua conta Google)
1. Abra <https://console.firebase.google.com> e clique em **Criar projeto** (nome sugerido: `orquestria`).
   O Google Analytics pode ficar desligado.
2. No projeto, clique no ícone do **Android** ("Adicionar app"). Em "Nome do pacote", escreva exatamente:
   `br.orquestria.orquestria_app`. Clique em **Registrar app**.
3. Baixe o arquivo **`google-services.json`**. Pule os outros passos da tela (o código já está pronto).

## 2. Pôr o arquivo do app
- Copie o `google-services.json` para a pasta **`APP/android/app/`** (não é a pasta do `nuvem.json`, que fica
  em `APP/`). O caminho final é `APP/android/app/google-services.json`. Ele fica fora do Git.
  No lugar errado, o .apk monta igual, mas sem aviso (o `/nuvem` mostra "celulares cadastrados: 0").
- Monte o .apk de novo (`flutter build apk --release --dart-define-from-file=nuvem.json`) e instale no celular.
- Ao abrir, o app pede para mostrar avisos: toque em **Permitir**.

## 3. A chave do PC (conta de serviço)
1. No Firebase: engrenagem ⚙️ > **Configurações do projeto** > aba **Contas de serviço** >
   **Gerar nova chave privada** > **Gerar chave**. Baixa um `.json`.
2. Guarde esse arquivo **fora do Vault e do Google Drive**, por exemplo em
   `C:/Users/SeuUsuario/.orquestria/firebase-conta.json`. Ele é segredo, como a chave do Supabase.
3. No `.env` do motor (`C:/Users/SeuUsuario/.orquestria/.env`, onde já está a `SUPABASE_SECRET_KEY`), acrescente:
   `FIREBASE_CONTA_SERVICO=C:/Users/SeuUsuario/.orquestria/firebase-conta.json`
4. Reinicie o motor.

## 4. A tabela no Supabase
No Supabase: **SQL Editor** > **New query** > cole todo o `005_dispositivos.sql` > **Run**.
Pode rodar de novo sem estragar nada.

## 5. Conferir
- Abra o app no celular (já logado) uma vez. Depois mande `/nuvem` no Telegram: deve aparecer
  "Aviso no celular: ligado · celulares cadastrados: 1".
- Mande uma mensagem pelo app e **saia do app logo em seguida** (botão de início do celular): com o app aberto
  na tela, o Android não mostra o aviso (a conversa já está ali). Quando o Secretário responder, o aviso chega.
  Tocar nele abre a aba Conversa.
- Se aparecer "⚠️ Último erro do aviso", a frase diz o que houve (ex.: o Google recusou a conta de serviço =
  baixe uma chave nova).
