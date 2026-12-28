# Limitações observadas (rodadas 6, 7 e 8)

## Rodada 8

- **Wayland nativo físico (gameplay pendente):** a apresentação direta no KWin físico (2560×1440@180 Hz, `vrr_enabled: 0 → 1`, 313/315 presents na swapchain Wayland) foi **confirmada**, mas sem automação segura restrita ao processo no KWin real o gameplay com FG ativo requer execução manual pelo usuário (`run_manual_wayland_phys.sh`).
- **Otimização de shaders Hybrid7 vs alternância 2×:** mesmo reduzindo LDS em até 68% (`efbe3788`: 25.600 → 8.192 B), SPIR-V em −76% e elevando ocupação (`efbe3788`: 4→6 w/S; `Flow`: 8→10 w/S), a alternância residual 2× `aftercapture` permaneceu (1,434 → 1,417 ms vs 1,101 ms do `Stock`) por causa da disputa FIFO na `VkQueue` gráfica única (`queueCount=1`).
- **Gamescope `gamescope-0`:** a layer `VK_LAYER_FROG_gamescope_wsi_x86_64` procura `$XDG_RUNTIME_DIR/$GAMESCOPE_WAYLAND_DISPLAY` e é específica de *XWayland Bypass* (não necessária sob `PROTON_ENABLE_WAYLAND=1`).
- **Sonda offline SPIR-V (resolvida):** o segfault da rodada 7 era causado por `VkPipelineLayout` vazio; os `.spv` externos são válidos (`spirv-val` `rc=0`) e exigem 2–6 descritores + push constants.

## Rodada 7

- **Wayland nativo (`kwin_wayland --virtual`):** carregamento nativo confirmado positivamente (`winewayland.so`, `winewayland.drv`, `VK_KHR_wayland_surface`, sem `winex11.so`), porém a saída virtual opera fixa em ~60 Hz e não valida CRTC/VRR físico a 180 Hz.
- **Gamescope headless (`--expose-wayland` + `PROTON_ENABLE_WAYLAND=1`):** a layer `VK_LAYER_FROG_gamescope_wsi_x86_64` registrou falha ao conectar em `gamescope-0` e não gerou `wsi-*.csv` no timeout de 45 s. Sem `PROTON_ENABLE_WAYLAND`, rodou via XWayland interno (168,73 Hz).
- **2× `aftercapture` em movimento:** `Stock` manteve desvio KMS menor que `Hybrid7` nos 5/5 pares AB/BA (1,101 vs 1,491 ms), com FPS base praticamente empatado (69,965 vs 69,849 FPS).
- **Combate / vídeo temporal:** nas capturas visuais separadas da Rodada 7 (`contact_r7.jpg`), Clive saca a espada e movimenta-se, mas não há inimigo confirmado na cena nem gravação de vídeo contínuo para inspecionar ghosting/cintilação.
- **Controle FG desligado (`T3_fg_off`):** sem `timing.tsv` para aguardar o carregamento completo do save, a coleta ficou na tela inicial (~48,7% GPU) e não serve como baseline de gameplay.
- **Instrumentação RADV/ACO offline:** `vkCreateComputePipelines` sem reflexão de descritores dos `.spv` externos resultou em segfault no driver; estatísticas por kernel (VGPR/SGPR/LDS/spills) seguem pendentes.
- **Aviso menor em Qt6/QML:** `Dialog: Binding loop detected for property "implicitHeight"` no backend offscreen/Fusion; não bloqueia os smoke tests (`1.0`, `1.25`, `1.5`).

## Rodada 6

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
