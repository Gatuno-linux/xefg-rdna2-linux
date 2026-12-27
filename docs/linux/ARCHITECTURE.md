# Arquitetura Linux-first

## Mapa de execução

```text
Jogo Windows (D3D12)
  -> Steam / Faugus / UMU / Proton
  -> OptiScaler (NvngxFG, hook de swapchain/Present)
  -> dlssg_to_xefg_intel_is_better.dll (PE x64)
       -> FrameGenerator (avaliação NGX, batches de interpolação)
       -> WMMA/D3D12 -> Vulkan host bridge (D3D12VulkanWmma + Vkd3dInterop)
       -> shaders/recursos compartilhados com o dispositivo existente
       -> VulkanHost (hooks de instância/dispositivo/fila/present)
  -> vkd3d-proton
  -> RADV / Mesa
  -> AMDGPU / DRM / KWin Wayland (ou XWayland/Gamescope)
  -> RX 6950 XT (Navi 21, gfx1030)
```

O nome público do provedor, os exports PE, o layout de instalação e a
compatibilidade com OptiScaler são preservados. Não há biblioteca ELF
intermediária nem segundo `VkDevice` criado pelo XeFG: o backend reutiliza o
dispositivo e os handles fornecidos pelo vkd3d-proton quando o interop está
disponível.

## Componentes

- **Detecção e política:** `src/WineCompat.h`, `src/MfgPort/AdapterIdentity.h`,
  `src/RealVendor*`, `src/Timing/AbPolicy.h`, `src/MfgPort/Wmma/wmma_route.cpp`.
  Identificam Wine/Proton, vendor/device PCI, adaptador físico e capacidades
  antes de habilitar Hybrid7 ou WMMA.
- **Runtime de geração:** `src/FrameGenerator.cpp`, `src/MfgKernels.cpp`,
  `src/VulkanRuntime.cpp`, `src/D3D12VulkanWmma.*`. Mantêm Stock como
  fallback e o perfil Hybrid7 oficial.
- **Backend Vulkan:** `src/vulkan/` (`xvk_*`, `D3D12VulkanWmma`,
  `Vkd3dInterop`, `VulkanHost`, `VulkanPolicy`). Contém o adaptador de
  recursos, hooks de fila/apresentação, política de pacing e segurança de
  dispositivos.
- **Pacing e host:** `src/pacing/`, `src/host/`, `src/Timing/`. O host D3D12
  e a camada Vulkan têm caminhos de espera distintos; ambos são opt-in ou
  automáticos apenas nas condições documentadas.
- **Ferramentas Linux:** `tools/install.py` e `tools/verify_install.py`
  (instalação transacional), `tools/rdna2.py` (launcher A/B), `tools/install.sh`
  e `tools/audit-linux.sh`, além do laboratório isolado `tools/present/`.
- **Validação:** `tests/` cobre política C++, launcher, distribuição,
  inventário, pacote e sintaxe com stubs Linux; testes de jogo ficam fora do
  repositório.

## Limites de fronteira

- `sl.dlss_g.dll`, OptiScaler, `libxess_fg.dll` e drivers são componentes
  externos; o projeto não os redistribui nem modifica instalações do usuário.
- O Streamline controla a thread `thread.pacer` e o prazo anterior ao Present;
  o XeFG pode atuar apenas no caminho Vulkan que recebe a chamada.
- A camada de apresentação não mede pixels nem latência física; os dados de
  KMS/VRR são do driver e do CRTC.
- Detalhes de cada área estão em [RUNTIME.md](RUNTIME.md),
  [VULKAN_BACKEND.md](VULKAN_BACKEND.md), [PROTON.md](PROTON.md),
  [KWIN_WAYLAND.md](KWIN_WAYLAND.md), [MEMORY.md](MEMORY.md) e
  [SYNCHRONIZATION.md](SYNCHRONIZATION.md).
