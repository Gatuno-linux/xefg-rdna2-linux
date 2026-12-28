# Benchmarks e histórico de evidências

## Escopo

Os números deste documento vêm de medições em FFXVI (Três Juncos), RX
6950 XT, RADV, CachyOS, KWin Wayland com XWayland privado, 2560×1440 a 180 Hz,
GE-Proton11-19 e Hybrid7 `0x1C238`, em cópias isoladas. A primeira seção
descreve o build real `fe4f1b4cc999` desta árvore; as seções seguintes
preservam o histórico de builds anteriores e não devem ser misturadas com o
build novo. Nenhum valor é promessa universal para outras cenas, resoluções
ou GPUs.

## Rodada 8 — Wayland nativo físico, RADV/ACO e pares AB/BA (`orig` vs `lvw32`)

Ambiente: RX 6950 XT (`1002:73a5`), Mesa RADV `26.3.3`, kernel `7.4.0-6-cachyos`, KWin `6.8.4`, GE-Proton11-19 (`999b482a`), payload `a49395349936`.

### Apresentação física Wine Wayland (`WL_phys_probe`)
- `PROTON_ENABLE_WAYLAND=1`, `WAYLAND_DISPLAY=wayland-1`, `DISPLAY` ausente (`winewayland.so`/`drv`, zero `winex11.so`).
- Cadeia Vulkan: `vkCreateWaylandSurfaceKHR` (`0x7fa0e40d0b80`) → `vkCreateSwapchainKHR` (`0x7fa0f4163cf0`, `2560×1440`, `min_images=3`, `FIFO`) → **313/315 `vkQueuePresentKHR`** (**175,95 Hz**, P50 **5,562 ms**).
- DRM físico `card1-DP-2`: `vrr_enabled: 0 → 1` (311/2.697 vblanks), **179,78 Hz**, std **0,123 ms**, P50 **5,556 ms**.

### Pares balanceados AB/BA de 30 s (`combat`, XWayland privado, `vrr=True`, `gaps=0`)

| Bloco | Braço | n | Base FPS | KMS Hz | Std ms | P99 ms | P99.9 ms | Lag1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2× `aftercapture` | `orig` (`0x1C238`) | 5 | 70,466 | 140,652 | 1,434 | 10,971 | 14,063 | −0,577 |
| 2× `aftercapture` | `lvw32` (`[loop]`+`single_buf`) | 5 | 69,754 | 139,147 | 1,417 | 10,783 | 14,705 | −0,606 |
| 3× `auto` 179 | `orig` (`0x1C238`) | 3 | 59,097 | 177,001 | 0,409 | 7,540 | 9,841 | +0,259 |
| 3× `auto` 179 | `lvw32` (`[loop]`+`single_buf`) | 3 | 59,127 | 176,983 | 0,409 | 7,525 | 10,714 | +0,310 |

- Na triagem cética 3× (`REP1..REP3`), o resultado isolado `75,67 FPS / 0,344 ms` de `v_opt_mix_w64` não se repetiu (71,82–71,91 FPS / 0,609–1,145 ms), confirmando seleção estocástica da bistabilidade do FFXVI.

## Build `fe4f1b4cc999` — medição real no FFXVI (27/12/2026)

### Ambiente e método

- Build PE x64 `fe4f1b4cc999` (commit `fe4f1b4`), DLL
  `1f146441aa2fe548c7ea3e59c275d0de0b4e3d9deedb2d542665e0d4e5d447ef` e ASI
  `7a5c986d14324af568c6e12a36014d9a6c2d243568f5e7e99e27fe966702b302`;
  25/25 exports da DLL e 2/2 do ASI conferidos por `tools/CheckExports.py`.
- CachyOS, kernel `7.4.0-6-cachyos`, Mesa/vulkan-radeon `26.3.3`, RX 6950 XT
  (`1002:73A5`, RADV NAVI21), GE-Proton11-19, monitor 2560×1440 180 Hz com
  Adaptive Sync, OptiScaler/Streamline do prefixo de teste. O jogo de
  referência foi FFXVI em Três Juncos, em cópias reflink isoladas de jogo e
  prefixo; os originais não foram modificados.
- XWayland privado em tela cheia (VRR ligado) e uma variante em janela sem
  `-fullscreen` (VRR desligado). Cada sessão tem ~23 s de coleta; a análise
  usa a janela central de 20 s. `timing_window.tsv` é recortado pela mesma
  janela. Foram coletados KMS via CRTC, XPresent, `vkQueuePresentKHR` (WSI),
  tempos por quadro do provedor e sensores (`amdgpu`/CPU).
- **32 sessões válidas** na matriz final: todas com
  `programs_build "state":"match","id":"fe4f1b4cc999"`, saída limpa
  (`Session end (clean exit)`), `error_lines=0`, `eval_fail=0`, zero lacunas
  de sequência KMS e VRR=`1` nas sessões em tela cheia. O único aviso do log
  em todas as sessões é o esperado `XMX (native) ... automatically switched
  to WMMA` (`warn_lines=1`). Nenhum fallback de Hybrid7 foi observado.
- Três tentativas preliminares foram descartadas porque o bloqueio de tela
  do KDE entrou no meio da captura e corrompeu VRR/KMS; foram repetidas após
  inibição temporária de idle/screensaver, sem alterar configurações
  permanentes do KDE. A rota Wayland nativo do build novo não teve automação
  de foco confiável nesta rodada; a comparação histórica de rotas permanece
  nas seções seguintes.

### 2× — Hybrid7 versus Stock (ABBA)

Cada linha é a média de duas sessões alternadas (Hybrid7, Stock, Stock,
Hybrid7) em XWayland com VRR ligado; `Out` é `base × 2` e KMS/WSI são a taxa
apresentada.

| Perfil | Base FPS | Out FPS | KMS Hz | KMS desvio ms | KMS P99 ms | KMS lag1 | WSI desvio ms | WSI P99 ms | X11 desvio ms | X11 lag1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid7 `0x1C238` | 68,02 | 136,03 | 136,01 | 1,774 | 9,461 | −0,994 | 0,157 | 7,815 | 2,074 | −0,996 |
| Stock (28 despachos) | 67,44 | 134,88 | 134,80 | 1,815 | 9,484 | −0,996 | 0,140 | 7,816 | 2,014 | −0,997 |

Hybrid7 ficou ~0,85% acima de Stock na taxa base/saída nesta cena, com a
mesma alternância KMS curto/longo (medianas ~5,56/9,4 ms, `lag1` ≈ −0,995) e
sem regressão de estabilidade. A regularidade da entrada WSI (`lag1` −0,23)
contrasta com KMS/X11, que carregam a alternância de conclusão de quadro. O
padrão KMS é o mesmo já atribuído à diferença de conclusão real/gerado; não
é causado pelo limiar de perfil.

Recursos medianos nessas sessões: GPU 99%, CPU 14,7–18,9%, VRAM
10,36–10,51 GB, potência ~302 W, temperatura 58–59 °C.

### 2× — VRR desligado em janela

Duas sessões Hybrid7 em janela XWayland sem `-fullscreen` (VRR=`0`):

| Modo | Base FPS | Out FPS | KMS Hz | KMS desvio ms | KMS lag1 | WSI desvio ms | WSI P99 ms | X11 desvio ms | X11 lag1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Janela VRR desligado | 67,84 | 135,69 | 180,00 | 0,000 | −0,504 | 0,157 | 7,869 | 2,576 | −0,504 |

Com VRR desligado o KMS trava em 5,556 ms, mas o WSI continua com o mesmo
desvio (~0,157 ms) e a alternância aparece em X11 (`lag1` ≈ −0,50). Desligar
VRR não elimina a irregularidade de conclusão, apenas a esconde no intervalo
fixo do vblank. Isso é coerente com os controles históricos de janela.

### 3× — varredura de `FramerateLimit` em 180 Hz

`OverrideInterpolationCount=2`; `FramerateLimit` é o limite de saída do
OptiScaler. As células com intervalo mostram min–max entre repetições.

| Limite | n | Base FPS | Out FPS | KMS Hz | KMS desvio ms | KMS P99 ms | KMS P999 ms | KMS máx ms | KMS lag1 | WSI desvio ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| auto | 1 | 62,30 | 186,90 | 175,10 | 0,467 | 8,129 | 8,394 | 8,602 | +0,140 | 0,140 |
| 174 | 1 | 58,00 | 174,00 | 174,00 | 0,334 | 6,807 | 7,570 | 7,955 | −0,308 | 0,266 |
| 177 | 3 | 59,00 | 176,98 | 176,98 | 0,218 (0,217–0,219) | 6,526 (6,493–6,542) | 7,542 (7,472–7,623) | 8,012 (7,823–8,258) | −0,161 | 0,255 |
| 178 | 2 | 59,33 | 177,99 | 177,98 | 0,177 (0,171–0,183) | 6,380 (6,376–6,383) | 7,360 (7,324–7,396) | 7,995 (7,831–8,160) | −0,094 | 0,262 |
| 179 | 3 | 59,66 | 178,98 | 178,98 | 0,122 (0,116–0,133) | 6,150 (6,100–6,190) | 7,057 (6,859–7,237) | 7,304 (7,075–7,570) | −0,046 | 0,254 |
| 180 | 3 | 59,99 | 179,98 | 179,44 | 0,175 (0,172–0,179) | 5,706 (5,624–5,782) | 8,873 (8,413–9,218) | 9,465 (9,411–9,524) | +0,208 | 0,255 |


Observações:

- Os valores de 174 e 177 reproduzem o histórico (desvio 0,334/0,335 ms em
  174; 0,215–0,219 ms em 177), confirmando que a medição é comparável entre
  builds e execuções.
- Em **179**, o desvio KMS cai ~44% frente a 177 (0,122 vs 0,218 ms), o P99
  cai ~5,8% e o máximo ~8,8%; o P99.9 (~7,06 ms) é o menor da varredura. O
  KMS acompanha a saída (178,98 Hz) sem os episódios de ~9 ms vistos em 180.
- Em **180**, o P99 é baixo (~5,71 ms), mas há eventos raros de 8,4–9,2 ms
  no P99.9 (máximo ~9,5 ms) e o KMS médio cai para 179,44 Hz, abaixo da
  saída de 179,98 Hz. Ou seja, encostar no teto de 180 Hz troca hits raros
  por perda de uniformidade; **179** é o melhor candidato local desta cena.
- `FramerateLimit=177` continua sendo o valor histórico documentado; a
  varredura nova **não foi aplicada automaticamente** a nenhum perfil. A
  recomendação permanente exige repetir 179 em outras cenas, cargas e taxas
  de atualização e medir a latência/qualidade visual.

Recursos medianos da faixa 3× (limites 174–180): GPU 92–96%, CPU
13,3–13,8%, VRAM 10,4–10,6 GB, potência 290–298 W, temperatura 58–61 °C;
a base em 174–180 ficou em 58,00, 59,00, 59,33, 59,66 e 59,99 FPS para
174, 177, 178, 179 e 180, respectivamente.

### 3× — controles Stock

| Configuração | n | Base FPS | Out FPS | KMS Hz | KMS desvio ms | KMS P99 ms | KMS máx ms | KMS lag1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock auto | 1 | 61,71 | 185,13 | 175,93 | 0,402 | 7,143 | 8,590 | +0,286 |
| Stock 179 | 1 | 59,66 | 178,98 | 178,98 | 0,116 | 6,179 | 7,120 | −0,047 |
| Stock 180 | 1 | 59,99 | 179,98 | 179,57 | 0,128 | 5,714 | 9,199 | +0,204 |

O controle Stock no mesmo limite reproduz a mesma tendência de pacing
(179 estável, 180 com eventos raros e KMS abaixo da saída), confirmando que
o efeito do limitador não é exclusivo do Hybrid7. No automático, Hybrid7
ficou ~1% acima de Stock na taxa base (62,30 vs 61,71 FPS), com sete
despachos Wave32 oficiais e o par de continuação `0x0001C238`/`0x00000238`
registrado no 3× (`hybrid7_pair_observed=true`).

### Solução experimental 2× — `[FrameGen] Overlap=aftercapture` (OptiScaler)

Descoberta desta rodada: o `Overlap` já existente no OptiScaler b1efe62b do
prefixo de teste (`dxgi.dll` SHA-256 `b901a73b195c1d73a15705e3…`) remove o
bloqueio do próximo quadro do jogo até o fim da geração. O ensaio editou
somente `[FrameGen] Overlap=aftercapture` em cópias reflink isoladas de
`OptiScaler.ini`; nenhum jogo, perfil, prefixo ou binário original foi
alterado. `auto` resolve Off no FFXVI e `afterfirstframe` não trouxe ganho em
2×.

O mecanismo foi confirmado por log (`LogLevel=2`) e pela linha do tempo GPU:
o OptiScaler envia a captura em uma command list própria antes das avaliações,
substitui a espera da fila do jogo pela fence B (`inputsProcessingCompletionFence`)
por uma liberação por conjunto e limita o avanço a um quadro (em janelas de
600 quadros o jogo ficou um quadro à frente em 505/594/595, espera média
0,12 ms, 0 esperas cortadas, 1999/2000 conjuntos liberados cedo). Na captura
multi-fila, a fila gráfica única (família 0) passou de 82,8% de ocupação e
lacunas de ~2,25 ms (`P1_multi`) para 96,1%/94,2% e lacunas de ~0,31/0,36 ms
(`P3_stock_aftercap`/`P4_hybrid_aftercap`), enquanto `XeFG::Execute` continuou
na família compute 1 (~2,1 ms GPU por gerado). O intervalo de quadro do jogo
no `timing_window` caiu de 14,60 ms (controle) para 13,81–13,85 ms.

**ABBA 2× — Hybrid7 e Stock, 3 sessões por braço.** Série inicial
controle/aftercapture/aftercapture/controle com réplicas intercaladas
adicionais. Células: mediana (mín–máx); `Out` é a taxa KMS.

| Perfil / modo | Base FPS | Out Hz | KMS desvio ms | KMS P99 ms | KMS P99.9 ms | KMS lag1 | WSI desvio ms | WSI lag1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid7 Off | 68,48 (68,04–68,49) | 137,04 (136,03–137,08) | 1,732 (1,728–1,784) | 9,365 (9,350–9,373) | 9,509 (9,433–9,539) | −0,995 (−0,997 a −0,995) | 0,130 (0,104–0,137) | −0,228 (−0,376 a −0,192) |
| Hybrid7 aftercapture | 72,22 (72,17–72,24) | 144,36 (144,21–144,42) | 1,128 (1,085–1,227) | 8,522 (8,503–8,575) | 8,692 (8,689–8,931) | −0,891 (−0,925 a −0,874) | 0,128 (0,121–0,171) | −0,091 (−0,176 a −0,048) |
| Stock Off | 67,47 (67,27–67,55) | 134,93 (134,50–135,06) | 1,831 (1,827–1,831) | 9,490 (9,456–9,569) | 9,724 (9,614–9,732) | −0,997 (−0,997 a −0,995) | 0,125 (0,118–0,146) | −0,339 (−0,366 a −0,201) |
| Stock aftercapture | 72,43 (72,41–72,43) | 144,79 (144,77–144,82) | 0,306 (0,285–0,315) | 7,396 (7,362–7,430) | 8,485 (8,209–8,726) | −0,840 (−0,892 a −0,835) | 0,152 (0,143–0,174) | −0,087 (−0,109 a −0,017) |

- **Hybrid7:** +5,5% de base, KMS desvio −35%, P99 −9%, P99.9 −8,6%, mas a
  cadência KMS continua alternando 5,56/8,2 ms (`lag1` −0,891); a alternância
  residual não é eliminada.
- **Stock:** +7,4% de base, KMS desvio −83% (1,831 → 0,306 ms), P99 −22%,
  P99.9 −12,7%; medianas alternadas ~7,1/6,6 ms no lugar de 5,56/9,2 ms. É o
  resultado mais uniforme em 2× até agora.
- Recursos medianos: GPU 99%, CPU 15,8–16,1% (controle 14,7–15,1%), VRAM
  ~10,4–10,6 GB, 302–303 W, 60–61 °C. As 27 sessões aftercapture desta rodada
  (incluindo 3×, janela, logs, captura e movimento) tiveram saída limpa,
  `error_lines=0`, `eval_fail=0` e nenhum warning novo além do aviso benigno
  de ProtonFixes.
- **Controles negativos:** `Overlap=afterfirstframe` em 2× ficou em base 67,46
  FPS, KMS desvio 1,816 ms e `lag1` −0,995; aftercapture com
  `FramerateLimit=138/140/142` piorou o desvio para 1,67/1,55/1,38 ms;
  `VKD3D_FRAME_RATE=142/144` para 1,19/1,32 ms; `AllowedFrameAhead=2` para
  1,29 ms. Nenhum limite ou variável melhorou sobre `auto`.
- **3× a 179 FPS** (`OverrideInterpolationCount=2`, n=2 por braço): o limitador
  fixa base 59,66 FPS e out ~178,9 Hz; sem ganho. O aftercapture piorou o
  desvio de 0,116 → 0,140 ms (Hybrid7; P99.9 6,967 → 7,260 ms) e 0,121 →
  0,166 ms (Stock; P99.9 6,941 → 7,443 ms), com GPU 95–97%. Não recomendado
  em 3× a 179.
- **3× automático** (n=1 exploratório): sem overlap Hybrid7/Stock ~175–176 Hz
  (base 62,3/61,7 FPS); com aftercapture a base subiu a 67,2/67,4 FPS mas a
  saída caiu para 144,1/168,4 Hz, quebrando a relação 3×. Não usar em 3× auto.
- **Janela com VRR desligado no KMS (180 Hz fixo, n=1):** WSI Hybrid7
  135,57 → 143,89 Hz (+6,1%), P99 7,851 → 7,325 ms, `lag1` −0,207 → −0,089;
  Stock 133,93 → 144,71 Hz (+8,0%), P99 7,828 → 7,273 ms, `lag1` −0,297 →
  −0,132. Ganho mantido em janela, sem regressão de estabilidade.
- **Movimento contínuo (smoke, n=1):** segurando W por 7 s após 3 s de janela,
  base Hybrid7 68,99 FPS com aftercapture vs 65,52 no controle e KMS desvio no
  trecho de movimento 1,626 vs 1,855 ms. Como a posição final difere (o
  aftercapture percorre mais), é evidência direcional, não um ABBA de cena
  idêntica.
- **Verificação visual:** 16 capturas `import` por perfil parado (Hybrid7 e
  Stock com aftercapture) e 20 durante movimento: sem quadros pretos,
  corrupção ou HUD desalinhado; as capturas trazem sobrecarga e não foram
  usadas nas métricas de desempenho.
- **Limites:** não houve medição física de latência de entrada nem análise
  quadro a quadro de artefatos com câmera em movimento; a cena medida (Três
  Juncos) é majoritariamente estática. O ganho com Stock é mais completo que
  com Hybrid7, que mantém alternância VRR residual. A opção é experimental, não
  é escrita em `OptiScaler.ini` pelo instalador e o `--doctor` apenas informa o
  valor lido (`[FrameGen] Overlap=...`).

### Rodada 2 — alternância residual do Hybrid7 em 2× (27/12/2026)

Continuação do build `fe4f1b4cc999` no mesmo ambiente, com o `Overlap=aftercapture`.
Cada sessão usou cópias reflink; nenhum perfil original foi editado.

**Subconjuntos Hybrid7 e tempo de geração.** `XEFG_WMMA_LAYER_OFF` desliga
camadas selecionadas; o log `executed_hybrid_w32_mask` confirma a máscara
executada. `WmmaGpuBench` mede o lote completo de `XeFG::Execute` (44
despachos medidos pelo dump: 28 mapeados + 16 Stock internos).

| Configuração | Máscara executada | `batch_avg_ms` | Base FPS | KMS desvio ms | KMS P99 ms | Observação |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Stock | `0` | ~2,9–3,0 | 72,3–72,5 | 0,306 (n=3) | ~7,4 | referência |
| Hybrid7 pleno | `0x1C238` | 2,606 | 72,0–72,7 | 0,94–1,13 (muitas) | ~8,5 | alternância residual |
| Só Flow (`--layer-off unet`) | `0x1C000` | 2,810 | 72,2–72,7 | 0,221–0,341 (n=4) | 7,36–8,26 | suave, mas remove 4 camadas U-Net Hybrid7 |
| Só U-Net (`--layer-off flow`) | `0x000238` | 2,739 | 71,8–72,4 | 0,50–0,64 | ~8,5 | intermediário |
| `--layer-off suspect` (= só U-Net) | `0x000238` | — | 72,55 | 0,644 | 8,40 | reproduz o só U-Net |
| U-Net camada 4 off (`efbe3788`) | 6 camadas | 2,712 | 72,1–72,5 | 0,389–0,926 | 8,40–8,53 | não reprodutível |
| U-Net camada 5 off (`50f0c205`) | 6 camadas | 2,654 | 72,3–72,4 | 0,505–0,986 | 8,40–8,56 | não reprodutível |
| U-Net camada 6 off (`a3c3caa1`) | 6 camadas | 2,620 | 72,33 | 0,782 | 8,58 | não reprodutível |
| U-Net camada 10 off (`748b0baf`) | 6 camadas | 2,652 | 72,2–72,5 | 0,607–1,131 | 8,47–8,59 | não reprodutível |

A captura multi-fila explicou a diferença: em blocos alternados do Hybrid7
pleno, os intervalos GPU entre blits de apresentação eram ~4,5/9,5 ms (KMS
~5,56/8,2–8,5 ms), enquanto no Stock e no só-Flow ficavam ~6,4–7,0 ms. O
`CMD5` gráfico concorrente durou ~2,81 ms no Stock, ~3,03 ms no só-Flow e
~3,07 ms no Hybrid7 pleno; o compute do XeFG durou ~3,32 ms, ~3,16 ms e
~2,90 ms, respectivamente. O Hybrid7 pleno encurta o compute abaixo do lote
gráfico concorrente, colocando o blit final atrás de uma disputa de ordem de
~0,1 ms entre a thread do pacer e a thread do jogo na fila gráfica única.

**Controles de apresentação, fila e atraso** (todos com Hybrid7 pleno em 2×,
overlap aftercapture; valores de KMS desvio em ms):

| Experimento | Base FPS | KMS desvio ms | Decisão |
| --- | ---: | ---: | --- |
| `VKD3D_SWAPCHAIN_PRESENT_MODE=IMMEDIATE` (modo 0) | 72,59 | 0,992 | não resolve |
| `...=MAILBOX` (modo 1) | 72,44 | 1,060 | não resolve |
| `...=FIFO_RELAXED` (modo 3) | 72,91 | 0,765 / 0,983 | oscilação; não resolve |
| `VKD3D_SWAPCHAIN_LATENCY_FRAMES=1` (FIFO) | 72,35 | 1,212 | pior |
| `VKD3D_SWAPCHAIN_LATENCY_FRAMES=2` (FIFO) | 72,09 | 1,246 | pior |
| `VKD3D_SWAPCHAIN_IMAGES=4` | 72,50 | 0,986 | sem ganho |
| `VKD3D_CONFIG=no_staggered_submit` | 72,32 | 1,355 | pior |
| Layer: atraso de 200/400 µs no submit compute do XeFG | 71,93/71,39 | 1,326/1,346 | pior |
| Layer: atraso no submit do blit de apresentação 150–800 µs | 72,0–75,9 (outlier) | 0,37–1,29 | não reprodutível; outlier 800 µs repetiu 0,98/1,14 |
| Layer: atraso de 2,5 ms em Present/paridade | 137,8–141,5 saída | 1,22–1,25 | queda de taxa |
| `FramerateLimit` 142/140/138 (rodada anterior) | 71/70/69 | 1,38/1,55/1,67 | pior que auto |

**Latência de software proxy** (stamps calibrados; não é latência física):

| Caso | `present_call`→GPU blit P50 | P95 | Submit→Present call P50 |
| --- | ---: | ---: | ---: |
| Hybrid7 aftercapture (alternado) | 3,32 ms | 3,57 ms | 0,05 ms |
| Hybrid7 aftercapture (captura suave) | 3,24–3,29 ms | 3,43–3,46 ms | 0,04–0,05 ms |
| Hybrid7 só-Flow aftercapture | 3,15 ms | 3,34 ms | 0,05 ms |
| Stock aftercapture | 2,94 ms | 3,16 ms | 0,04 ms |
| Hybrid7 sem overlap (`P1_multi`) | 3,81 ms | 4,99 ms | 0,04 ms |

Em `aftercapture` o blit chega à GPU em mediana mais cedo que sem overlap,
mas o jogo pode ficar até um quadro à frente; isso não valida latência física
input-to-photon. A latência física, o tempo de input e a análise quadro a
quadro de artefatos continuam pendentes.

**PSO seletivo — confirmação da rodada 2 (`XEFG_RDNA2_SELECTIVE_PSO=1`):**

| Caso | Base/Out FPS | KMS desvio ms | KMS P99 ms | PSO attempts | PSO create µs |
| --- | --- | ---: | ---: | ---: | ---: |
| Hybrid7 2× aftercapture | 72,65 / 145,26 | 1,004 | 8,42 | 12 | 140.671 |
| Hybrid7 3× 179 | 59,66 / 178,98 | 0,118 | 6,145 | 12 | 128.512 |

Os valores confirmam a redução 28→12 e ~60–70% no tempo de criação, sem
alterar o regime de apresentação; inicialização fria/quente, recriação de
swapchain, troca de resolução e reset de dispositivo continuam pendentes.

**Reconfiguração em runtime:** o fonte do OptiScaler b1efe62b carrega
`Config` na inicialização (`Config::LoadFromPath`/`Reload` só no carregamento)
e não observa alterações do `OptiScaler.ini` em disco. Editar o arquivo com o
jogo aberto não altera o estado; é preciso reiniciar ou usar o menu. O
`pacing_lab.py` agora gera variantes isoladas com `--overlap`
(`auto|off|aftercapture`, com aftercapture rejeitado em 3×) e limites 3×
174–180; o `--doctor` lê as chaves e emite recomendações sem escrever no INI.

### PSO seletivo — `XEFG_RDNA2_SELECTIVE_PSO=1`

| Caso | PSO attempts | PSO create µs | Máscara anexada | Máscara executada | KMS desvio ms | Base/Out FPS |
| --- | ---: | ---: | --- | --- | ---: | ---: |
| Hybrid7 2× padrão (n=2) | 28 | 381–417k | `0x0001FFFF` | `0x0001C238` | 1,77 | 68,02 / 136,03 |
| Hybrid7 2× seletivo | 12 | 142.990 | `0x0001C238` | `0x0001C238` | 1,782 | 68,05 / 136,10 |
| Hybrid7 3× 177 padrão (n=3) | 28 | 299–363k | `0x0001FFFF` | par `0x0001C238`/`0x00000238` | 0,218 | 59,00 / 176,98 |
| Hybrid7 3× 177 seletivo | 12 | 118.834 | `0x0001C238` | par `0x01C238`/`0x238` | 0,230 | 58,99 / 176,97 |
| Hybrid7 3× 179 padrão (n=3) | 28 | 393–611k | `0x0001FFFF` | par `0x01C238`/`0x238` | 0,122 | 59,66 / 178,98 |
| Hybrid7 3× 179 seletivo | 12 | 129.527 | `0x0001C238` | par `0x01C238`/`0x238` | 0,138 | 59,66 / 178,97 |

O modo seletivo reduz a criação inicial de 28 para 12 tentativas de PSO e o
tempo correspondente (~60–70% menor nas comparações), preservando os sete
despachos oficiais e o par do 3×. Os despachos Stock fora das sete camadas
ficam fora dos contadores do hook (`stock_dispatches=0`), como documentado.
A cadência em regime não muda além do ruído; continua experimental e
desligado por padrão.

### Cache de fence privada — `XEFG_RDNA2_FENCE_CACHE=1`

Em duas sessões 2× Hybrid7, o log de encerramento registrou
`private_fence_cache hits=3 reads=3761` e `hits=3 reads=3769` (~0,08% de
acertos). Base 68,05/68,20 FPS, KMS desvio 1,780/1,770 ms e P99 9,44/9,34 ms,
indistinguíveis do controle. O cache é correto e opt-in, mas não traz ganho
mensurável nesta cena; permanece desligado.

### `XEFG_VK_GENERATED_BIAS_US` — resultado negativo no FFXVI

Quatro sessões 2× Hybrid7 com `XEFG_VK_GENERATED_BIAS_US=0`, `1000`, `2000`
e `3000` µs não registraram nenhuma linha de `Vulkan present pacer generated
bias` nem de `host_pacing`. As métricas ficaram em: base 67,84–68,45 FPS,
saída 135,69–136,90 FPS, KMS desvio 1,737–1,793 ms, P99 9,35–9,49 ms,
`lag1` −0,994 a −0,997, sem regressão. Isso confirma que, no FFXVI, o
caminho é D3D12/vkd3d DP4a/Hybrid7 e o `PresentPacer` do `VulkanHost` não
recebe as apresentações da translation layer; a variável é **inerte** aqui.
O resultado não valida a hipótese de bias em jogos Vulkan nativos; a opção
continua desligada por padrão e exige teste em um título com host Vulkan.

### Estabilidade e limites

- Todas as 32 sessões válidas tiveram build matching, saída limpa, zero
  erros de runtime, zero falhas de avaliação e zero lacunas KMS.
- O encerramento solicitado via WM_DELETE_WINDOW faz o runner Proton retornar
  código 1 em algumas sessões, mas o provedor registra saída limpa; isso já
  era known limitation do laboratório X11 e não é falha do runtime.
- KMS mede vblank; não mede fótons, latência de entrada, descarte individual
  nem tempo de scanout. A conclusão GPU e os tempos internos são calibrados
  ou amostrados, não relógio do monitor.
- A cena/não há sincronização de câmera entre sessões; pequenas diferenças de
  FPS base entre execuções (~0,5–1%) devem ser lidas como ruído de cena.

## Fase 1 — 14 janelas centrais de 20 s (histórico, builds anteriores)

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
cena contra 174. `R` mostrou que reduzir a espera do pacer não elimina a
alternância. O build `fe4f1b4cc999` repetiu 174 e 177 com os mesmos desvios
e estendeu a varredura para 178–180, onde 179 foi o melhor candidato local.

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
−0,99. Um limite de 116 FPS piorou a dispersão (P99 14,74–14,82 ms). A
medição nova em `fe4f1b4cc999` cobriu XWayland (VRR ligado e desligado); a
rota Wayland nativo não teve automação confiável nesta rodada e permanece
com evidência histórica.

## Outros marcos históricos

- Validação nativa Windows 11 (17/12/2026) do build público
  `fa83858f7f87`: FFXVI 3×, Hybrid7, `warn=0`, `fail=0`, saída limpa; ver
  [WINDOWS.md](../rdna2/WINDOWS.md). Não confundir com execução Linux.
- Variante experimental de reconstrução foi bit-exata e reduziu tempo interno
  de despacho, mas empatou em FPS no ABBA; não é distribuída.
- Pacote histórico da RX 6950 XT (`5fa3c62a5d04`) e capturas de laboratório
  ficam fora do Git; hashes e relatórios são mantidos no arquivo local.

## O que falta medir

- Encontrar uma política de agendamento/apresentação que elimine a alternância
  residual do **Hybrid7 pleno** em 2× preservando os sete despachos oficiais
  `0x1C238`; a variante só-Flow (`XEFG_WMMA_LAYER_OFF=unet`) fica em
  ~0,22–0,34 ms mas reduz a máscara executada e não é promoção. A rodada 3
  mostrou que a causa raiz é a bistabilidade do stagger do vkd3d entre duas
  filas D3D12 na mesma `VkQueue`, não os shaders: o protótipo de gate 2
  estabilizou o KMS (std 0,115 ms) sob perturbação, mas bloqueou a thread de
  apresentação (+~0,9 ms mediano no `Present`→submit) e alocou WSI; precisa
  de ordenação em GPU/sem bloqueio antes de qualquer promoção.
- Medir a duração individual confiável dos 44 despachos (12 Hybrid7 distribuídos
  em 7 programas) com profiler de baixo nível RADV/ACO; os timestamps D3D12
  atuais via vkd3d são bimodais/ruidosos por despacho e só o total do lote é
  estável. Mapear pressão de VGPR/SGPR/LDS/cache dos shaders Hybrid7.
- Validar `Overlap=aftercapture` em 2× em outras cenas com movimento de câmera,
  combate, cutscenes, menus e partículas, com ABBA de cena controlada, análise
  quadro a quadro de ghosting/HUD/artefatos e medida física de latência
  input-to-photon; a cena atual é majoritariamente estática e os testes de
  movimento são smoke direcional (posição final difere).
- Testar controles opt-in de apresentação em janela/VRR e outros backends
  (Wayland nativo, Gamescope) sem alterar perfis originais; validar o novo
  `--overlap` do `pacing_lab.py` e a política do `--doctor` em mais INIs reais.
- Consolidar o PSO seletivo em inicialização fria/quente, recriação de
  swapchain, mudança de resolução, alternância 2×↔3×, reinicialização do
  dispositivo e shaders desconhecidos; manter o fence cache desligado até
  haver ganho mensurável.
- Confirmar 179 FPS (3×, 180 Hz, sem overlap) em outras cenas/cargas e nunca
  combiná-lo com `Overlap=aftercapture`; 177 continua o valor histórico.
- Testar `XEFG_VK_GENERATED_BIAS_US` apenas em um título com host Vulkan nativo,
  onde o `PresentPacer` receba presents; no FFXVI D3D12 ele é inerte.
- Levar o Hybrid7 oficial a outras RX 6000 elegíveis fisicamente (o restante
  continua coberto apenas por política/simulação).

## Rodada 3 — topologia D3D12/vkd3d e bistabilidade do stagger

A instrumentação de laboratório em `vkd3d-proton` v3.2 (trace de
`ExecuteCommandLists`/filas/blit/Present) e a layer com TID Linux confirmaram:
fila de render do jogo (`DIRECT`, família 0, prioridade 0, ~5
`ExecuteCommandLists`/quadro real, 44 `VkCommandBuffer`s na família 0 por
quadro), fila de apresentação/swapchain (`DIRECT`, família 0, prioridade 100,
1 EXEC curto + 1 Present por apresentação) e fila compute do XeFG (família 1,
prioridade 100, ~2 execuções/quadro real). O vkd3d ativa `stagger=1` na fila
de render (25.390 submissões) porque a fila de apresentação de prioridade
maior compartilha a mesma `vkd3d_queue`/`VkQueue` (stagger=0 nela); chunks de
um `ExecuteCommandLists` de 11 command buffers foram divididos em 5/1/1/1/2,
com espera de GPU na timeline entre chunks.

| Caso | Saída Hz | Base FPS | KMS std ms | KMS P99 ms | KMS lag1 | Intervalos GPU do blit / observação |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Binário GE do prefixo (11 sessões, 10 alternadas) | 143,4–144,9 | 71,5–72,1 | 0,62–1,39 | 8,54–9,01 | −0,75 a −0,997 | ~4,4/9,5 ms; atraso submit→GPU ~3,4/1,0 ms |
| 1 sessão espontânea do mesmo binário GE | 151,76 | 75,8 | 0,28 | 7,03 | −0,888 | regime suave: ~6,4–6,9 ms, espera ~2,8 ms uniforme |
| Fonte vkd3d v3.2 (GCC/Clang/llvm-mingw, ndebug, flags GE) | 149,8–152,6 | 74,4–76,2 | 0,23–0,39 | 7,03–7,18 | −0,80 a −0,93 | mesmo trabalho/quadro; regime suave |
| Perturbação `Q500SL` (atraso 500 µs/chunk + skip-last) | 143,95 | 71,7 | 1,387 | 8,628 | −0,994 | reproduz o alternado do GE |
| `Q500SL` + gate 2 (blit espera próximo chunk do render) | 144,46 | 71,9 | 0,115 | 7,188 | −0,392 | KMS/X11 suaves, mas WSI alterna (std 1,56 ms) e `Present`→submit p50 0,12→1,00 ms |
| Build suave + gate 2 | 151,77 | 75,5 | 0,333 | 7,906 | −0,805 | sem alternância, mas WSI std 2,37 ms e P99 pior que o controle |

Controles negativos: atraso no `Present` (50–800 µs) no build suave não
reproduziu alternância; `SKIP_LAST_WAIT` isolado ficou suave (152,23 Hz/base
75,8 FPS, std 0,424 ms); gate 1 não corrigiu o caso alternado (140,2 Hz/base
69,8 FPS, std 1,487 ms). A conclusão é que a diferença de ~4,5% na taxa base
é consequência do regime de escalonamento (contenção/sobreposição de `cmd5`
com o compute XeFG), não de shaders ou do Hybrid7 em si; nenhum gate foi
incorporado ao runtime/produção. Detalhes em [FRAME_PACING.md](FRAME_PACING.md)
seção 9; artefatos e patch experimental ficam no laboratório externo, fora do
Git.

## Rodada 4 — Fase 1: build ID, `.psol` e seleção do regime (corrige rodada 3)

A rodada 4 isolou a causa da diferença GE × builds locais vista na rodada 3:
não é compilador/CRT/layout, mas o **valor de `vkd3d_build`** e a validação
do pipeline library do jogo (`ffxvi_b96bc3fb.psol`) em `cache.c`. Os builds
locais de árvore sem `.git` usaram o fallback `0x12345678`/`"301000"` e
rejeitaram o `.psol` do prefixo (que contém o build GE
`0x91320c71a02fcd80`); o binário GE e os rebuilds com o build ID correto
carregam o `.psol` quente.

- `.psol` válido: 28.883 PSOs novos por sessão, `vkd3d-proton.cache.write`
  com 8.729.656 bytes; `.psol` rejeitado: 75.790 PSOs (todos os 28.883 hashes
  do GE + 46.907 extras), cache com 22.102.448 bytes. A carga/escrita de PSO
  termina 3,4–3,8 s antes da janela de captura.
- **Quente (`psol` GE `9171f42c…`):** GE original 6/6 alternado
  (145,05–145,96 Hz, KMS std 1,068–1,140 ms, P99 8,352–8,484 ms); rebuild
  GCC 14-win32 Debian 3/3 alternado (145,43–145,67 Hz, std 1,071–1,189 ms);
  rebuild GCC 16 UCRT/posix 2/2 alternado (145,32–145,77 Hz, std
  1,155–1,183 ms); upstream `91320` GCC 14 2/2 alternado (145,62–145,65 Hz,
  std 1,030–1,125 ms); GE com cache XeFG apagado 2/2 alternado
  (145,54–146,02 Hz, std 1,076–1,131 ms). Todos os casos quentes mantêm
  `cache.write` 8.729.656 bytes.
- **Frio (`psol` deletado ou build ID fallback):** GE original com `.psol`
  deletado 3/3 suave (151,24–152,61 Hz, std 0,217–0,321 ms, P99
  6,961–7,086 ms, `.psol` reescrito `cdb45cc4…`, cache 22.102.448 bytes);
  rebuilds GCC 14, GCC 16, upstream e llvm-mingw sem match ficaram suaves
  (152,17–153,17 Hz, std 0,266–0,334 ms, cache 22.102.448 bytes).
- **Persistência:** a suavidade do primeiro run não é correção: com o `.psol`
  reescrito pelo GE frio (`cdb45cc4…`) a execução seguinte com GE original
  alternou (145,70 Hz, std 1,041 ms); o rebuild GCC 14 usando o `.psol` que
  ele mesmo regravou (`079c06b5…`) também alternou (145,85 Hz, std 1,041 ms).
  Trocar o build ID/limpar o `.psol` só desloca o regime para um único run.
- **Instrumentação:** DLL de trace com build ID correto, trace desligado →
  2/2 alternado (145,63–145,95 Hz, std 1,008–1,083 ms); `VKD3D_DEBUG=info`
  → 1/1 alternado (145,67 Hz, std 1,062 ms); trace textual completo
  (`XEFG_VK_TRACE`) → 1 suave (152,06 Hz, std 0,289), 1 mista (145,40 Hz,
  std 0,763) e 1 alternada (145,09 Hz, std 0,917); layer `XEFG_STAMP=1`
  preservou 2/2 alternado (145,49/145,30 Hz, std 1,069/1,115 ms). Os traces
  `R3_T*` da rodada 3 eram todos suaves (std 0,22–0,32) e não representam o
  regime alternado; os traces controlados novos ficam em
  `S4_P8_STAMP_*`/`S4_P9_STAMP*` e `S4_P8_ON_3`/`S4_P7_ON_1`.
- **Limite:** os números de FPS/KMS acima são da janela curta de 6 s de
  triagem (`SEC=6`); a Fase 6 deverá repetir ABBA com n≥5 e métricas
  completas. Detalhes e tabela completa em [FRAME_PACING.md](FRAME_PACING.md)
  §10; resumo por sessão em `~/xefg-cross/round4/phase1_summary.tsv`, fora do
  Git.

## Rodada 4 — Fases 2–5: linha temporal, protótipos e handoff preditivo

- **Contabilidade/linha temporal:** parser por fila+TID fechou a soma dos
  chunks em 100% (zero divergências); o `ExecuteCommandLists` de 11 command
  buffers é `5/1/1/1/1/2` (6 chunks) ou `5/1/1/2/2` (5 chunks), não
  `5/1/1/1/2=10`. Por quadro real: 40 command buffers no render + 4 na
  apresentação (2 por apresentação ×2) = 44 na família 0; 27 na família 1
  (25 cópia + 2 compute XeFG) = 71 (~70,95). Duração GPU aprox. dos chunks
  (suave→alternado): `cmd5`/c0 2,90→3,06 ms; c1 0,85→0,84; c2 2,20→2,53;
  c3 0,52→0,47; c4 1,15→1,35; c5 4,95→4,93. O segundo blit do quadro entra
  no `cmds=11`: no suave sempre após c2 (450/456; prev 0,25 ms/next 0,61 ms);
  no alternado 180/435 chegam ~0,08 ms antes de c2, criando ordem
  `c0,c1,blit,c2...`. Stamps de baixa perturbação: intervalos GPU do blit
  9,34/4,51 ms (std 0,194) no alternado vs 6,36/6,71 ms (std 0,023) no
  suave; submits CPU regulares (std 0,10–0,22 ms). Replay offline/HTML e
  modelo de fase em `~/xefg-cross/round4/tools/{trace_replay,pacing_model}.py`
  e `replay_alt/`/`replay_smooth/`; o limiar de fase do modelo fica em
  ~3,0–3,2 ms (antes de c2 → divisão 9,4/4,1; depois → 6,3–6,7).
- **Protótipos A–L (`SEC=6`, Hybrid7 2×, `.psol` quente):** baseline 6/6
  alternado (std 1,07–1,16; P99 8,35–8,50); profundidade 1 alternado pior
  (143,37 Hz/std 1,414); profundidade 3 parcial (std 0,579–0,735/P99 8,51–
  8,59); profundidade 4/5 severa (std 1,67–1,75/P99 13,1); threshold 8/32
  sem efeito (std 1,07–1,14); Gate 1 negativo, Gate 2 bloqueia apresentação
  (+~0,9 ms/WSI std 1,56); sem stagger/handoff cego/atrasos já negativos ou
  insuficientes. Handoff limitado cego: US=200 deu std 0,20–0,28/P99 7,21–
  7,91; handoff **preditivo por EWMA** (US=200, `ADAPTIVE=1`) deu 8/9
  sessões com std 0,21–0,29 ms e P99 7,21–7,46 ms (1 outlier std 0,382/P99
  8,428; KMS sempre suave). O log de esperas (sessão 3 s) mostrou 168
  esperas, 163 resolvidas na submissão do chunk (p50 31,9 µs) e 5 no teto
  de 200 µs; total 8,9 ms vs 89,9 ms/619 esperas/393 estouros do preditor
  ingênuo.
- **Máquina adaptativa (candidato principal):** modo 3 com histerese 8/32,
  saída 256 blits sem eventos e limite 32 engajamentos: **5/5 sessões
  quentes suaves** — KMS std 0,265±0,025 ms (0,243–0,306), P99 7,338±0,036 ms
  (7,309–7,400), base 72,85±0,08 FPS, WSI std 0,124±0,014 ms, X11 std
  0,351±0,025 ms; baseline quente n=5: 4/5 alternado + 1 parcial (std
  1,059±0,198/P99 8,462±0,098, X11 2,069±0,430, WSI 0,120). Frio M3C_1
  (`.psol` deletado): std 0,318/P99 7,060 com zero esperas/falso
  engajamento; pulsos/cooldown (B8/B64) reabrem a alternância (std
  1,114/0,834). Sensores: GPU 99%, sclk ~2,6 GHz, 56 °C, ~302 W, CPU
  ~20,8% — sem regressão vs baseline. Detalhes em
  [FRAME_PACING.md](FRAME_PACING.md) §11–§13 e nos TSVs
  `phase6_summary.tsv`/`phase6_mode3.tsv` (fora do Git).
- **Pacote e limites:** patch opt-in de 447 linhas, DLL, README,
  `SHA256SUMS` e `rollback.sh` em `~/xefg-cross/round4/phase5/` (fora do
  Git; dry-run aplica limpo em `91320+patches`); rollback restaura o DLL GE
  `999b482a…` no runner de laboratório, sem tocar o Proton instalado.
  Limitações: taxa base quente permanece ~72,8 FPS (~145,7 Hz apresentados;
  o regime frio de `.psol` dá ~76,0 FPS/152 Hz), P99 de KMS ~7,34 ms,
  WSI std ~0,12 ms; teste foi triagem curta de 6 s, não ABBA longo; não
  testado em 3×, Wayland nativo, Gamescope, Windows, outras cenas/resoluções
  ou sessões longas; Fases 7 (gameplay dinâmico/visual), 9 (profiling
  RADV/ACO) e latência física input-to-photon continuam pendentes.

## Rodada 5 — auditoria, camadas de cache, V2 e validação prolongada (27/12/2026)

Base `f069a2a`; laboratório externo novo em `~/xefg-cross/round5/`
(relatórios detalhados e TSVs por fase fora do Git). Ambiente: CachyOS,
KDE Wayland, XWayland privado `:78` 2560×1440 180 Hz VRR, RX 6950 XT RADV
NAVI21/Mesa 26.3.3, GE-Proton11-19 (`d3d12core.dll` original `999b482a…`,
`vkd3d_build=0x91320c71a02fcd80`), FFXVI Hybrid7 `0x1C238`, 2×
`Overlap=aftercapture`, `SEC=6` triagem / `SEC=30` prolongado.

- **Auditoria v1 (Fase 1):** estáticas de processo com corrida (TSan: 7
  data races em `sm_ring`/`sm_state`/`sm_smooth_streak`), alvo sem proteção
  de vida, snapshot sem seqlock, modo inválido caindo em handoff cego,
  `rem=0` sempre `near`, limite vitalício de 32 engajamentos, log sem
  `fclose`. Teto de 200 µs é deadline solicitado: normal p99 178 µs/máx
  200,3 µs; sob 12 hogs máx **309,8 µs** (overshoot 109,8 µs), 4 >10 µs e
  3 >50 µs; `SwitchToThread()` retornou `FALSE` em todas as chamadas
  (spin quente no Wine). V2 (`ADAPTIVE=4`, DLL `cd1f0c32…`) passou
  TSan/ASan/UBSan (inclui 300.000 submits concorrentes) e adiciona
  seqlock, proteção `users/registered`, preditor EWMA+MAD+32 chaves,
  confiança/grace, fault/cooldown/rearme por swapchain; também pode ter
  overshoot por desescalonamento (1559–2315 µs em casos isolados).
- **Camadas de cache (Fase 2):** cache global VKS4 quente (28.883 entradas,
  8.729.656 B) é subconjunto exato e idêntico byte-a-byte do cache frio
  (75.790 entradas, 22.102.448 B; 0 divergências). `.psol` quente (46.907
  PSOs) + criação de 28.883 PSOs = alternado (A, GE 2/2: 145,48 Hz/std
  1,00–1,14/P99 8,40–8,44/base 72,7; H `.psol` reconstruído 2/2 alternado
  145,65–145,73). `.psol` frio (75.790 criados) = suave rápido (B 5/5:
  151,7–152,4 Hz, std 0,28–0,30, P99 7,01–7,07, base 75,85–76,19; V1
  0 esperas). Cache global quente (F) = 4/6 rápidos e 2/6 lentos; FS
  (+`VKD3D_CONFIG=shader_cache_sync`) curto 9/10 rápidos, mas em 30 s
  ainda 3/5 rápidos (2/5 lentos suaves) e controle FS GE alternou em
  144,73 Hz. XeFG pso cache 57 hits/0 miss; `shadercache` do prefixo não
  usado sem `VKD3D_SHADER_CACHE_PATH`; cache XeFG/Steam não explica.
- **Pipelines (Fase 3):** sem evidência de shader/PSO efetivo diferente
  (blobs idênticos, mesmo perfil/máscara, mesmas contagens 44+27 CBs);
  ISA ACO/SPIR-V dos 7 programas não extraído (Fase 9 pendente).
- **Linha temporal (Fase 4):** rápido vs alternado: período 13,128 vs
  13,763 ms; chunks pesados idx0/idx2 2,89/2,20 → 3,07/2,55 ms; blit
  interno rápido após idx2 em 450/456, alternado antes de idx2 em 180/435.
  Stamps GPU (blit): lento V1 6,894 ms std 0,393; rápido 6,56–6,58 ms std
  0,24–0,41; alternado 9,36/4,44 ms std 2,11. Handoff corrige ordem/KMS
  (V1 F 0 esperas; A 459 esperas/31,4 ms), mas mantém ~6,9 ms e não
  recupera ~6,57 ms/152 Hz.
- **Teto V2 (Fase 5, A, SEC=4/6):** ≤100 µs alternado/misto; 125 µs
  1/3 misto (23 timeouts); 150/175/200 com cauda P99 8,2–8,5 em parte
  das amostras; **250 µs 3/3 suave em follow-up** (std 0,195–0,291, P99
  7,21–7,33, base 72,37–72,90, 24–38 ms de espera/sessão; 4–17 timeouts).
  `FRAME_DIV=48` pior (std 0,416/P99 8,31); `OVERDUE_US=50` P99 7,21 mas
  espera 26,9 ms e overshoot 2,3 ms. V2 adota spin bounded + grace/fault;
  não é deadline rígido.
- **30 s (Fase 6):** A+V2 cap250 5/5 suaves (4/5 std 0,248–0,304/P99
  7,294–7,403/base 72,31–72,52; 1/5 com fault/cooldown P99 8,451/base
  71,90). FS+V2 5/5 suaves: 3/5 rápidos (151,29–151,36 Hz/base
  75,67–75,69/std 0,311–0,366/P99 7,090–7,169) e 2/5 lentos suaves
  (144,46–144,64/base 72,23–72,32). Controles 30 s: Stock FS 145,30/std
  0,283/P99 7,317/base 72,63; Hybrid7 A GE alternado 144,46/1,207/8,568/
  72,24; Hybrid7 FS GE alternado 144,73/1,207/8,583/72,36; V1 A suave
  144,89/std 0,335/P99 8,239/base 72,43; Stock+V2 A suave 145,15/std
  0,289/P99 7,351/base 72,56; frio B GE rápido 151,49/std 0,294/P99
  7,082/base 75,76. GPU 99%, sclk ~2,58–2,61 GHz, ~303 W, 58–60 °C, CPU
  ~16% em todos — diferença é de fase de escalonamento, não clock/energia.
- **Controle J (`VKD3D_SHADER_CACHE_PATH=0`):** 6 s 4/4 GE + 2/2 V2
  rápidos (151,87–152,74 Hz, std 0,268–0,333, P99 7,014–7,090, base
  75,93–76,31); 30 s 5/5 V2 + 1 GE rápidos (151,15–151,87, std 0,306–0,343,
  P99 7,094–7,132), mas **regrava o `.psol` para 1,85 GB** (840 MB com
  `pipeline_library_no_serialize_spirv`) e o run seguinte com o `.psol`
  regravado voltou ao lento/alternado (J_PERSIST 144,66/std 0,581/P99
  7,275, 371 esperas; sem J 145,21/std 1,202/P99 8,451). Não é solução
  persistente; não usar em prefixo real.
- **3× (Fase 10):** 179 FPS sem overlap, 180 Hz: B GE 178,91 Hz/std 0,172/
  P99 6,255; A+V2 250 178,97/std 0,122/P99 6,243; FS+V2 178,99/std
  0,107/P99 6,183 — handoff não prejudicou 3×; sem benefício demonstrado,
  permanece restrito ao cenário 2× validado.
- **Estabilidade:** 10 min FS+V2 no ramo rápido: 151,21 Hz, std 0,366,
  P99 7,196, WSI std 0,122, base 75,61, X11 std 0,368; 20 bins de 30 s
  estáveis (std 0,331–0,395 ms), VRAM 10,7488–10,7490 GB, 302,4 W médios,
  59→65 °C, CPU 16,67%, 64 esperas/5,19 ms totais, 0 faltas. 2 min A+V2:
  144,60 Hz/std 0,268/P99 7,370/base 72,30, 6.128 esperas/469,9 ms; 2 min
  FS+V2 no ramo lento: 144,46/std 0,266/P99 7,366/base 72,24, 5.946
  esperas/418,5 ms e 1 overshoot de 3,2 ms. Sessão de 30 min não executada.
- **Fase 7 — gameplay dinâmico/visual:** automação XWayland privada
  (XTest + screenshots) cobre andar/câmera/combate/menu; amostras sem
  artefato grosseiro/corrupção de HUD/menu (revisão de stills; ghosting em
  vídeo não validado). Screenshots perturbam pacing (133–142 Hz/std
  1,4–2,8/P99 13,6–20,8). Combate dinâmico sem screenshots em A+V2 cap250:
  323 esperas/24 timeouts/2 faults/992 linhas cooldown → 140,36 Hz/std
  1,336/P99 9,456 (alternado): V2 não aprovado para gameplay dinâmico.
- **Fase 8 — latência de software:** A+V2 30 s: 1.575–1.784 esperas/85–171 ms
  (≈2,2–4,5 ms/s), p99 por apresentação 159–226 µs, p99.9 203–251 µs, máx
  251–584 µs; 1/5 (`AV2_2`) fault/cooldown com P99 8,451. FS rápido:
  13–61 esperas/2,2–3,5 ms; 10 min rápido 64 esperas/5,19 ms. Gate 2 da
  rodada 3 bloqueava p50 ~0,53 ms/p95 ~1,72 ms no Present→submit, ~10×
  pior; física input-to-photon não medida.
- **Limites:** throughput rápido + suave simultâneos ainda não são
  determinísticos em cache quente (3/5 em FS+V2; 2/5 lentos suaves; 2 min
  caiu no lento; 10 min ficou rápido); cold B é estável (1/5 30 s + 5/5
  6 s). D/E com Mesa frio parciais, ISA ACO/latência física/Wayland nativo/
  Gamescope/VRR on-off/PSO seletivo completo/30 min pendentes; registrados
  no `HANDOFF.md`/relatórios da rodada.
