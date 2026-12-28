# Matriz de compatibilidade

Detalhes e regras de identidade em
[COMPATIBILITY.md](../rdna2/COMPATIBILITY.md).

| GPU / ambiente | Linux + Proton/Steam/Linux | Windows nativo | Estado de evidência |
| --- | --- | --- | --- |
| RX 6950 XT (`1002:73a5`) | Hybrid7 automático com WMMA e fallback Stock | Validado em FFXVI 3× na configuração de referência (build público `fa83858f7f87`) | Linux: jogo real em 2×/3×/Stock/VRR com o build `fe4f1b4cc999` + laboratório; Windows: jogo |
| Outras RX 6000 listadas (`73af`, `73bf`, `73df`, `73e0`, `73ef`, `73ff`, `7424`, `743f`) | Hybrid7 experimental automático sob Wine/Proton | Stock | Apenas política/simulação; sem validação física |
| Outras RDNA 2 / APUs | Stock | Stock | Política; compatibilidade não prometida |
| RDNA 3/4, NVIDIA, Intel | Fora do foco desta auditoria | Fora do foco | Não validadas nesta auditoria |

Rotas Linux cobertas por evidência: XWayland privado em tela cheia e em
janela (VRR ligado/desligado) no build `fe4f1b4cc999`; Wayland nativo do Wine
e Gamescope aninhado por comparação histórica. A alternância 2× aparece nas
rotas históricas e foi reproduzida em XWayland no build novo; ver
[FRAME_PACING.md](FRAME_PACING.md). O suporte a RADV é o alvo documentado;
AMDVLK e outros ICDs não foram validados fisicamente.

A [matriz dinâmica da rodada 6](RELEASE_READINESS.md) cobre a RX 6950 XT em XWayland privado com VRR. Não extrapolar para as demais GPUs.

## Atualização da rodada 7 (`a49395349936`)

| Backend isolado | Evidência positiva | Estado |
| --- | --- | --- |
| XWayland privado (`:79`, tela cheia, VRR ativo, 2560×1440@180 Hz) | `winex11.so`, `vrr=True`, `gaps=0`, 20/20 pares 30 s + 30 min contínuos (`ENDURANCE_R7`) | Validado em jogo real |
| XWayland privado em janela | `winex11.so`, VRR off, KMS fixo 180 Hz, WSI 144,95 Hz (std 0,152 ms) | Validado em triagem curta |
| Wayland nativo (`kwin_wayland --virtual`, `PROTON_ENABLE_WAYLAND=1`, `DISPLAY` ausente) | `winewayland.so`, `winewayland.drv`, `libwayland-client.so`, `VK_KHR_wayland_surface`, sem `winex11.so`, `Hybrid7` armado | Carregamento confirmado; saída virtual ~60 Hz (sem CRTC/VRR físico 180 Hz) |
| Gamescope headless (`--backend headless -W 2560 -H 1440 -r 180`, sem `PROTON_ENABLE_WAYLAND`) | `VK_KHR_xcb/xlib_surface`, 4.948 presents (168,73 Hz), `Hybrid7` armado | Validado em sonda curta (XWayland interno) |
| Gamescope headless (`--expose-wayland` + `PROTON_ENABLE_WAYLAND=1`) | Falha da layer WSI ao conectar em `gamescope-0` no timeout de 45 s | Bloqueado neste ambiente isolado |

## Atualização da rodada 8 (Wayland nativo físico)

| Backend | Evidência positiva | Estado |
| --- | --- | --- |
| Wayland nativo físico (`KWin 6.8.4`, `/run/user/1000/wayland-1`, `card1-DP-2` 2560×1440@180 Hz) | `winewayland.so`/`drv` (zero `winex11.so`), `vkCreateWaylandSurfaceKHR` → `vkCreateSwapchainKHR` (`2560×1440`, FIFO) → 313/315 `vkQueuePresentKHR` (175,95 Hz), DRM `vrr_enabled: 0 → 1` (311/2.697 vblanks, 179,78 Hz), `Hybrid7` armado | **Apresentação física confirmada**; gameplay FG pendente de etapa manual |
