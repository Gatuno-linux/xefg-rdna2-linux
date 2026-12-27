# RADV, Mesa e drivers

## Estado observado

- Driver de referência: RADV/Mesa em CachyOS com a RX 6950 XT; DXVK/vkd3d
  ficam a cargo do prefixo Proton usado pelo jogo.
- O runtime consulta propriedades e extensões do dispositivo existente;
  `VkPhysicalDeviceProperties`, `calibrated_timestamps`, recursos de fila e
  formatos são verificados em tempo de execução.
- Não há suposição de `card1`, CRTC, conector ou versão fixa de Mesa. Os
  valores históricos (`DP-2`, `CRTC 531`) são apenas registros de laboratório.

## Apresentação e WSI

- O caminho oficial usa a swapchain do jogo/vkd3d-proton e pode instalar hooks
  de `vkCreateSwapchainKHR`, `vkQueuePresentKHR` e `vkAcquireNextImageKHR`
  para diagnóstico e pacing.
- O `PresentPacer` é opcional e não deve ser confundido com um controlador do
  compositor. V-Sync FIFO desativa o pacer; atraso, pausa e hitch drenam sem
  dívida.
- Experimentos históricos mostraram alternância em XWayland, Wayland nativo e
  Gamescope; a associação entre conclusão GPU e cadência KMS está em
  [FRAME_PACING.md](FRAME_PACING.md).
- O `VK_EXT_calibrated_timestamps` foi usado apenas no laboratório para
  correlacionar relógios; o runtime de produção não depende dele.

## Armadilhas de validação

- KMS mede vblank, não pixels nem latência física.
- `do_select` é um estado de espera do kernel; não nomeia sozinho a API
  Windows.
- Não use `amdgpu`/overclock/undervolt, `ppfeaturemask`, BIOS ou limites como
  variável de teste. O ambiente de referência tem LACT e `amdgpu` em padrão
  conservador; preserve as configurações pessoais.
- Em testes de desempenho, registre kernel, Mesa/RADV, Proton, extensões
  relevantes e estado de VRR; não execute validações pesadas em paralelo.
