# Como contribuir

*English summary: this is a closed portfolio project (development ended in Dec/2026). Issues and small pull requests
are welcome, but there is no guarantee of review or merge. Tests run with no real accounts. Never commit secrets
or real personal data.*

Obrigado pelo interesse! Antes de tudo, um aviso honesto: **o desenvolvimento do OrquestrIA foi encerrado em
dezembro de 2026** e o repositório fica como portfólio (ver o [README](README.md#-status-projeto-encerrado-dez2026)).
Issues e pull requests pequenos são bem-vindos, mas não há garantia de resposta, revisão ou merge.

## O que faz sentido enviar
- Correção de bug, de documentação ou de teste.
- Pergunta sobre uma decisão de arquitetura (abra uma issue do tipo "Pergunta").
- Melhoria pequena e autocontida, que não exija Supabase, Railway ou chaves novas para ser testada.

Para mudança grande, abra uma issue primeiro e descreva a ideia antes de escrever código.

## Regras do projeto (valem para pessoas e para agentes de IA)
- **A IA propõe; o Python decide, executa e prova.** Nenhuma ação nova sai da lista fechada de tipos sem contrato
  e teste.
- **Nada é concluído sem evidência.** Todo PR mostra como foi verificado.
- **Teste nunca toca serviço real.** Google, Spotify, IA e banco usam versões falsas ou um Postgres descartável.
- **Nada de segredo nem dado real.** `.env`, tokens, chaves, e-mails, telefones, CPF/CNPJ e nomes reais ficam fora
  do repositório. Use dados de exemplo.
- Textos, mensagens de commit e comentários em português do Brasil.

## Como rodar os testes
Os testes rodam sem nenhuma conta (serviços falsos).

**Motor e servidor (Python 3.12):**
```bash
cd SECRETARIO_ENGINE
python -m pip install -r requirements-nuvem.txt -r requirements.txt httpx
python -m pytest -q -rfE
```
Os testes de SQL e de concorrência só rodam com um Postgres (com pgvector) apontado pela variável
`ORQUESTRIA_PG_TESTE` (argumentos do `psql`, ex.: `-h localhost -p 5432 -U postgres`); sem ela, são pulados.

**App (Flutter 3.50.2):**
```bash
cd APP
flutter pub get
flutter analyze
flutter test
```

O CI (`.github/workflows/testes.yml`) roda tudo isso em Linux e Windows e monta a imagem Docker do servidor. Um PR
só é considerado pronto com o CI verde.

## Pull requests
1. Faça um fork e crie uma branch a partir do `main`.
2. Mantenha o PR pequeno e com um objetivo só.
3. Preencha o modelo de PR (o que muda, por quê, como foi testado).
4. Rode o [gitleaks](https://github.com/gitleaks/gitleaks) antes de enviar, se puder.

## Segurança
Vulnerabilidades **não** vão em issue pública: veja o [SECURITY.md](SECURITY.md).

Ao contribuir, você concorda que sua contribuição seja publicada sob a [Licença MIT](LICENSE).
