# Benchmarks e histórico de evidências

## Escopo

Os números abaixo vêm de medições históricas em FFXVI (Três Juncos), RX
6950 XT, RADV, CachyOS, KWin Wayland com XWayland privado, 2560×1440 a 180 Hz,
GE-Proton11-19 e Hybrid7 `0x1C238`. Foram coletados em cópias isoladas; não
são resultados de um build PE novo desta árvore. Nenhum valor deve ser lido
como promessa universal para outras cenas, resoluções ou GPUs.

## Fase 1 — 14 janelas centrais de 20 s

Resumo: 40.759 apresentações, 18.035 grupos completos, VRR ativo nas amostras
centrais, sem lacunas de sequência KMS e sem falhas de runtime nas sessões
válidas. A ordem das capturas foi A, B, C, D, R, Q, F, G, H, E, I, T, J e U.
`A/F/U` são controles 2× automáticos; `C/H` 3× a 174 FPS; `D/G` 3× a 177 FPS;
`R` com `VKD3D_FRAME_RATE=128`; `Q/T` com fila única; `E/J` com
`ForceReflex=1`; `B/I` com limitador simples (`LowLatencyOutput=7`).

| Caso | Modo | Hz KMS | Desvio ms | P99 ms | Mediana antes LocalPresent (ms) | lag1 KMS |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | 2× auto | 131,61 | 2,024 | 9,996 | 7,292 | −0,995 |
| F | 2× auto | 132,45 | 1,981 | 9,917 | 7,245 | −0,995 |
| U | 2× auto | 137,84 | 1,695 | 9,388 | 6,953 | −0,992 |
| C | 3× 174 | 174,00 | 0,335 | 6,757 | 5,499 | −0,245 |
| H | 3× 174 | 173,98 | 0,334 | 6,844 | 5,493 | −0,287 |
| D | 3× 177 | 176,79 | 0,215 | 6,463 | 5,413 | −0,179 |
| G | 3× 177 | 176,64 | 0,218 | 6,523 | 5,398 | −0,197 |
| R | 2× + limite VKD3D 128 | 127,99 | 2,022 | 10,113 | 1,992 | −0,995 |

Em 3×, 177 FPS reduziu o desvio médio em ~35% e o P99 médio em ~4,5% nesta
cena. `R` mostrou que reduzir a espera do pacer não elimina a alternância.

## Assimetria de conclusão GPU

Na execução A (2×), a conclusão GPU calibrada teve medianas alternadas de
~9,67 ms (gerado→real) e ~5,51 ms (real→gerado), desvio 2,07 ms, P99 9,90 ms
e lag1 −0,995, enquanto a entrada de `vkQueuePresentKHR` teve desvio 0,17 ms e
lag1 −0,22. O KMS reproduziu a mesma estrutura (medianas 5,56/9,62 ms, desvio
2,02 ms, lag1 −0,995). Ver [FRAME_PACING.md](FRAME_PACING.md).

## Comparativo de rotas (histórico)

Em 3× a 174 FPS, XWayland, Wayland nativo e Gamescope entregaram 58,00 FPS
base, P99 KMS de 6,86–6,98 ms e desvio ~0,34 ms. Em 2× automático, as três
rotas mostraram alternância curto/longo (ex.: XWayland 5,56/8,55 ms;
Wayland nativo 5,56/9,18 ms; Gamescope 5,56/9,29 ms), com lag1 por volta de
−0,99. Um limite de 116 FPS piorou a dispersão (P99 14,74–14,82 ms).

## Outros marcos históricos

- Validação nativa Windows 11 (17/12/2026) do build público
  `fa83858f7f87`: FFXVI 3×, Hybrid7, `warn=0`, `fail=0`, saída limpa; ver
  [WINDOWS.md](../rdna2/WINDOWS.md). Não confundir com execução Linux.
- Variante experimental de reconstrução foi bit-exata e reduziu tempo interno
  de despacho, mas empatou em FPS no ABBA; não é distribuída.
- Pacote histórico da RX 6950 XT (`5fa3c62a5d04`) e capturas de laboratório
  ficam fora do Git; hashes e relatórios são mantidos no arquivo local.

## O que falta medir

- Build PE desta árvore com `XEFG_VK_GENERATED_BIAS_US` em ABBA (Stock,
  Hybrid7, variante) e em outras cenas/cargas.
- 3× a 177 FPS em exploração, combate, menus, cutscenes, resize e foco.
- Consumo, temperatura, clocks, VRAM e latência de entrada (não medida até
  aqui).
