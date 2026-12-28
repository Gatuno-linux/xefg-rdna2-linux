# Limitações observadas na rodada 6

- Em 2×, a alternância reaparece com movimento mesmo no controle GE.
  V2 entra em recuperação com frequência. Reduzir o cooldown de 512 para
  96 aumentou os timeouts por sessão. Não habilitar por padrão.
- O teste automatizado envia movimentos e ataques. O percurso varia e
  não garante dano a inimigos ou equivalência de cena entre execuções.
- Screenshots não validam ghosting temporal ou latência física.
- O cache PSOL deve permanecer intacto. Não usar invalidação permanente
  para tentar reproduzir o comportamento da primeira inicialização.
- A troca e recuperação de PSOs em resize, reset e mudança de multiplicador
  precisam de testes antes de ativar a seleção restrita por padrão.
