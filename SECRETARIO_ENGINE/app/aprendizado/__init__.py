"""Aprendizado da noite (05/12/2026, decisão do usuário: "o Secretário aprende com o seu usuário").

Uma vez por noite, para cada pessoa que conversou pelo app no dia:
- `coletor`: o Python lê as conversas do dia (o que a pessoa disse, o que foi respondido, quem resolveu).
- `presets`: o Python CONTA pedidos repetidos (mesma frase, mesma ação, resolvidos pelo Haiku) e propõe que virem
  preset: depois do OK da pessoa, a frase é resolvida sem IA nenhuma (número por script, nunca pela IA).
- `aprendiz`: o Sonnet (pelo Gateway) lê o dia e devolve o perfil (jeito de falar e de ser atendida), fatos para a
  memória com RAG (F8), preferências da lista fechada e ideias de iniciativa. O Python confere tudo
  (lista fechada, tamanho, segredo e saúde ficam de fora) antes de gravar.
- `rodada`: o laço do servidor chama uma vez por minuto; ela só trabalha depois da hora marcada e uma vez por
  dia por pessoa.
O que muda o comportamento sozinho (perfil, fatos, preferência aprendida) nunca passa por cima do que a pessoa
disse. O que faz algo por ela (preset, iniciativa) fica PENDENTE até ela aprovar.
"""
