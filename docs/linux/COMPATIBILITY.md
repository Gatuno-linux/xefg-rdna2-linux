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
