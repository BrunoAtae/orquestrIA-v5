# OrquestrIA v3: Secretário e Maestro com IA

## O que é
Um assistente para a vida e o trabalho, usado pelo **app** (Android e Windows). Coisas do dia a dia (tarefas,
lembretes, metas, humor, compras, contas, música) o **Secretário** resolve na hora. Trabalhos grandes (relatório,
planilha, site) vão para o **Maestro**, que planeja, mostra o custo, espera o seu OK e entrega com revisão.

Tudo roda **na nuvem**: servidor no Railway, banco e login no Supabase. Cada pessoa da família tem a própria conta.

## Em que ponto estamos (06/12/2026)
**Projeto encerrado; fica como portfólio.** Foi usado pela família na fase alfa. As 8 frentes do plano multiusuário (F1 a F8) estão entregues. O que falta está em
`docs/TECNICO.md`, seção "O que falta". O plano completo está em `planning/PLANO_MESTRE.md`.

O jeito antigo (motor no PC, Telegram e Vault do Obsidian) ainda existe no código, mas o Telegram foi cancelado.

## O que há nesta pasta
| Item | Para que serve |
|---|---|
| `README.md` | Vitrine do projeto, com fotos (em inglês: `README.en.md`) |
| `docs/TECNICO.md` | Documento técnico completo: arquitetura, segurança, testes, o que falta |
| `CLAUDE.md` | Primeira instrução que o Maestro (Claude Code) lê |
| `SECRETARIO_ENGINE/` | Servidor e motor Python (vai para o Railway) |
| `APP/` | O app (Android e Windows). Como gerar: `APP/GERAR_APK_E_EXE.md` |
| `planning/` | O plano, etapa por etapa |
| `docs/` | Guias: publicar no Railway, conectar Google e Spotify |
| `scripts/` | Scripts do Windows |

## Regras que não mudam
- Nada é inventado: o que falta vira pendência.
- Pagar, enviar e-mail, apagar algo importante e mexer em senhas só com o seu OK.
- Senhas e tokens nunca vão para o GitHub: ficam nas variáveis do Railway ou no cofre cifrado.
- Os números vêm de script, não de cabeça.
