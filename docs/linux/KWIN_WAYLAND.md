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

| Rota | Validação histórica | Observação |
| --- | --- | --- |
| XWayland privado em tela cheia | 14 janelas/40.759 apresentações na fase 1 | VRR ativo, sem lacunas KMS; usado como referência principal |
| Wayland nativo do Wine (`PROTON_ENABLE_WAYLAND=1`) | Comparativo com 3×/2× | Alternância 2× persistiu; não isolar como causa exclusiva |
| Gamescope aninhado com XWayland interno | Comparativo | Sem sessão DRM direta; alternância também observada |
| Janela XWayland | Controles com VRR desligado | KMS fixo em 5,56 ms; P99 de X Present 12–16,7 ms |

- Em 2×, a entrada de Present fica regular e a conclusão GPU alterna; ver
  [FRAME_PACING.md](FRAME_PACING.md). Não atribua a alternância somente ao
  XWayland ou ao KWin.
- Em 3×, o limite de saída de 177 FPS foi o melhor candidato na cena de
  referência, mas não é aplicado automaticamente e precisa ser revalidado em
  outras cenas e cargas.

## Limitações e cuidados

- O KWin pode alterar intervalo de vblank, composição e scanout direto sem
  expor tudo ao processo do jogo. O projeto não mede fótons, latência de
  entrada ou descarte individual.
- Não force variáveis de WSI/modo de apresentação globalmente. Prefira
  opções por processo e reversíveis.
- Ao testar, use cópia isolada do jogo/prefixo e não interaja com janelas
  pessoais; preservos saves, perfis e atalhos do usuário.
