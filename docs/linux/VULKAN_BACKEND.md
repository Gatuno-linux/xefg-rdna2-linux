# Backend Vulkan Linux-first

## Estado atual

O backend existente em `src/vulkan/` opera dentro do processo PE e usa o
dispositivo Vulkan criado pelo vkd3d-proton. O build real `fe4f1b4cc999`
desta árvore foi executado em FFXVI na RX 6950 XT; nesse jogo o caminho é
D3D12/vkd3d DP4a/Hybrid7 e o log registra que o `VulkanHost` pula a
instância/dispositivo DXVK/VKD3D da translation layer. Portanto os resultados
de jogo abaixo validam o runtime PE e o caminho D3D12/WMMA, não o
`PresentPacer` Vulkan nem um host Vulkan nativo.

### Reutilização do dispositivo e filas

- `Vkd3dInterop` consulta os handles Vulkan do dispositivo D3D12 existente
  (`GetVulkanHandles`) e a identidade física (`QueryAdapterIds`) sem criar
  instância ou dispositivo paralelo.
- `VulkanHost` instala hooks de instância/dispositivo/fila e mantém registros
  de swapchains e dispositivos. O interop pode ser desligado por ambiente
  (`XEFG_VKD3D_INTEROP`), mantendo fallback seguro.
- `D3D12VulkanWmma` registra batches na fila apropriada e usa fences/eventos
  para retorno seguro; falhas de `Queue::Wait` são tratadas sem deixar
  recursos pendurados.
- `VulkanRuntime` e `xvk_*` concentram criação de pipelines/recursos,
  descriptors, barreiras e apresentação. O código respeita o ciclo de vida dos
  objetos controlados pelo vkd3d-proton.

### Apresentação

- `VulkanHost::QueuePresentImpl` intercepta `vkQueuePresentKHR` e aplica o
  `PresentPacer` opcional antes de chamar a ICD/WSI.
- O pacer só atua em presents com geração de quadros, fora de V-Sync FIFO e
  com limites de tempo; em atraso, pausa ou hitch ele drena sem acumular
  dívida.
- A opção `XEFG_VK_GENERATED_BIAS_US` adiciona, apenas quando escolhida, um
  deslocamento de 0–4000 µs nos slots gerados, com clamp em metade do passo.
  No FFXVI o caminho D3D12/vkd3d não chama esse pacer: o teste real com 0,
  1000, 2000 e 3000 µs não gerou log do pacer nem mudou métricas (resultado
  negativo/inerte). Ver [FRAME_PACING.md](FRAME_PACING.md) para a hipótese,
  os testes de política e esse limite.
- Extensões de apresentação (`VK_KHR_present_id/wait`, metering, anti-lag)
  são opcionais, verificadas por capacidade e não forçam configurações do
  compositor.

## O que ainda não foi comprovado

- O build real `fe4f1b4cc999` foi medido em FFXVI, mas pelo caminho
  D3D12/vkd3d; não houve benchmark em jogo com host Vulkan nativo, onde o
  `PresentPacer` e os hooks de fila/swapchain Vulkan seriam exercitados.
- A tradução de cada chamada D3D12 ainda depende do vkd3d-proton instalado;
  não foi criado backend ELF separado porque não há evidência de ganho.
- `XEFG_VK_GENERATED_BIAS_US` permanece desligado; a promoção exige um título
  com host Vulkan que exercite o pacer, além de ABBA, verificação de imagem,
  sincronização e fallback Stock.

## Verificações Linux

```bash
python3 tools/check_source_tree.py
bash tools/audit-linux.sh quick
XEFG_SYNTAX_STUB_SHADERS=1 bash tests/vulkan_runtime/check_syntax.sh clang++ g++
```

A última verificação de sintaxe usa stubs de APIs Windows e não linka nem
executa shaders. O cross-build PE está descrito em
[BUILD.md](../rdna2/BUILD.md) e depende de clang-cl, lld-link, llvm-ml e uma
árvore MSVC/Windows SDK autorizada.
