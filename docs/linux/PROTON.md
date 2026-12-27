# Proton, Wine e OptiScaler

## Detecção

- `WineCompat` identifica Wine/Proton em tempo de execução; caminhos não são
  fixados no código.
- A identidade da GPU vem de DXCore/D3DKMT/DXGI e, quando disponível, do
  dispositivo físico consultado pelo interop do vkd3d-proton. O nome textual
  da GPU não é prova de identidade.
- O instalador e o doctor consultam XDG (`XDG_DATA_HOME`, `XDG_CONFIG_HOME`),
  Steam nativo, Steam Flatpak, bibliotecas adicionais em
  `steamapps/libraryfolders.vdf`, Faugus, Heroic, Lutris e prefixos Proton
  conhecidos. A busca é limitada e não percorre saves nem a árvore pessoal
  inteira.

## Execução com OptiScaler/NvngxFG

1. O jogo deve usar D3D12 com OptiScaler carregado e provedor DLSS-G
   substituível; o provedor XeFG fica em `custom/XeMFG XMX/dlssg/`.
2. No OptiScaler, selecione **XeMFG XMX** e **WMMA**; para Stock explícito,
   use `XEFG_RDNA2_PROFILE=stock` somente no ambiente do jogo.
3. Logs e sinais de sucesso estão em [LAUNCHER.md](../rdna2/LAUNCHER.md) e
   [RUNTIME.md](RUNTIME.md).
4. O script `tools/rdna2.py` aceita o comando após `--`, preserva argumentos
   com espaços/hífens e atua apenas no processo filho. Num Steam já aberto,
   prefira `%command%`; `steam -applaunch` pode retornar antes do jogo.

## Limites conhecidos

- `sl.dlss_g.dll` é proprietário e controla o pacer da fase 1; o XeFG não o
  altera. Ver [FRAME_PACING.md](FRAME_PACING.md).
- Prefixos, saves, perfis Faugus/Steam e instalações originais não devem ser
  modificados por testes automatizados. Use cópias CoW/reflink, HOME e
  XDG_RUNTIME_DIR isolados e, quando possível, sem rede.
- A validação de identidade em múltiplos adaptadores/iGPU é política e
  sintética; confirme `wmma_adapter_probe` no log do jogo antes de atribuir
  Hybrid7 a uma placa experimental.
