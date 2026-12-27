# KDE Plasma, KWin e Wayland

## O que o projeto verifica

- Sessão: `XDG_SESSION_TYPE`, `WAYLAND_DISPLAY`, `DISPLAY`,
  `XDG_CURRENT_DESKTOP`, `KDE_SESSION_VERSION`, presença de Gamescope e
  variáveis de ambiente gráficas conhecidas. O doctor mostra apenas pistas
  sanitizadas; a confirmação de backend/VRR/GPU ativa exige execução no jogo.
- O XeFG não altera `kwinrc`, composição, resolução, VRR, HDR, escala
  fracionária ou foco globalmente. Qualquer inibição de suspensão usada em
  benchmark deve ser temporária e restaurada.
- O runtime pode ajustar apenas o que pertence à swapchain do processo do
  jogo (por exemplo, preservar `minImageCount` do Streamline, criar hooks de
  apresentação, diagnosticar VRR/refresh quando disponível).

## Rotas e evidências

| Rota | Validação | Observação |
| --- | --- | --- |
| XWayland privado em tela cheia | Fase 1 (14 janelas/40.759 apresentações) e build `fe4f1b4cc999` (32 sessões válidas, 2×/3×/VRR) | VRR ativo, sem lacunas KMS; referência principal |
| Wayland nativo do Wine (`PROTON_ENABLE_WAYLAND=1`) | Comparativo histórico (3×/2×) | Alternância 2× persistiu; no build novo o jogo iniciou e gerou WSI, mas a automação de foco/teclado não foi confiável e a série não foi repetida |
| Gamescope aninhado com XWayland interno | Comparativo histórico | Sem sessão DRM direta; alternância também observada; não repetido no build novo |
| Janela XWayland (VRR desligado) | Build `fe4f1b4cc999`: 2 sessões 2× | KMS fixo em 180 Hz (desvio 0), WSI manteve desvio ~0,157 ms e X11 alternou (`lag1` ≈ −0,50); não resolve a assimetria |

- Em 2×, a entrada de Present fica regular e a conclusão GPU alterna; ver
  [FRAME_PACING.md](FRAME_PACING.md). Não atribua a alternância somente ao
  XWayland ou ao KWin.
- Em 3×, o limite de saída de 177 FPS era o melhor candidato histórico; a
  varredura do build `fe4f1b4cc999` em 180 Hz mostrou **179 FPS** com menor
  desvio/P99.9 (0,122 ms e ~7,06 ms em três sessões) que 177 (0,218 ms e
  ~7,54 ms), mas o valor não é aplicado automaticamente e precisa ser
  revalidado em outras cenas, cargas e taxas de atualização.

## Limitações e cuidados

- O KWin pode alterar intervalo de vblank, composição e scanout direto sem
  expor tudo ao processo do jogo. O projeto não mede fótons, latência de
  entrada ou descarte individual.
- Não force variáveis de WSI/modo de apresentação globalmente. Prefira
  opções por processo e reversíveis.
- Ao testar, use cópia isolada do jogo/prefixo e não interaja com janelas
  pessoais; preservos saves, perfis e atalhos do usuário.
