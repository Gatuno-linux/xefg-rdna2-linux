# Frame pacing Linux — FFXVI 2×/3× na RX 6950 XT

Este documento consolida a fase 1. Ele separa **fato medido**, **leitura de
binário/documentação** e **hipótese experimental**. O ambiente de referência
é CachyOS, RX 6950 XT (RADV), KWin Wayland com XWayland privado, 2560×1440 a
180 Hz, GE-Proton11-19 e FFXVI em Três Juncos. Os identificadores de CRTC e
conector são históricos; o código não os fixa.

## 15. Rodada 8 — Profiling real RADV/ACO e prova causal da alternância 2×

Na rodada 8, a layer local `wsi_r8.so` habilitou `VK_KHR_pipeline_executable_properties` (opt-in) e capturou estatísticas reais do compilador **RADV/ACO** (`Mesa 26.3.3`, RX 6950 XT) para os 12 PSOs do `Hybrid7` (`0x1C238`, `Wave32`), todos com 0 spills:

- `efbe3788` (Pool 4→8): 192 VGPR, 25.600 B LDS, 20.740 B código, **4 waves/SIMD**.
- `748b0baf` (UpSkip 4→4): 160 VGPR, 17.408 B LDS, 14.388 B código, **6 waves/SIMD**.
- `a3c3caa1` (Pool 4→2): 128 VGPR, 16.384 B LDS, 11.384 B código, **8 waves/SIMD**.
- `50f0c205` (Pool 8→4): 80 VGPR, 8.192 B LDS, 6.388 B código, **12 waves/SIMD**.
- `55e5d6b9` / `34517926` / `3453044` (3× Flow, 8 PSOs): 128 VGPR, 15.360 B LDS, 15.876 B código, **8 waves/SIMD**.

A variante `lvw32` (`[loop]` em `tap=0..8` + `single_buf`, preservando `50f0c205` original) reduziu o SPIR-V em −76%, LDS em −47% a −68% e elevou a ocupação real (`efbe3788`: 4→6 w/S; `Flow`: 8→10 w/S). Mesmo assim, nos 5 pares AB/BA de 30 s 2× `aftercapture` (`combat`), o desvio KMS caiu apenas de **1,434 → 1,417 ms** (longe de **1,101 ms** do `Stock`), com leve queda de FPS base em 4/5 pares (70,466 → 69,754 FPS). Isso confirma causalmente que a alternância 2× do `Hybrid7` **não é eliminada por ocupação/LDS de shader**, e sim pela corrida FIFO na `VkQueue` gráfica única (`queueCount=1`) entre `cmd5` e o blit final de apresentação. **Hybrid7 original (`0x1C238`) foi mantido.**

## 1. Espera antes do LocalPresent

### Observação de laboratório

Em 2×, o tempo entre o retorno do `vkQueueSubmit` da cópia e o início do
`LocalPresent` real variou de ~6,9 a ~7,3 ms (mediana). A thread que submeteu
a cópia pertence ao prefixo `nv.sl.dlss_g`. A amostragem de `/proc/<pid>/task`
mostrou `do_select` em 73–84% das amostras nesse intervalo e `wchan=0` no
restante. Em 3×, a segunda gerada esperou ~4,25–4,40 ms e a real
~5,4–5,5 ms; a primeira gerada esperou ~0 ms.

### Origem identificada (leitura de binário e documentação)

No `sl.dlss_g.dll` do Streamline (hash SHA-256 abreviado `3ed9538df724993b`,
versão de plugin compatível com a linha 2.14.16), a thread `thread.pacer` é
criada por `_beginthreadex` e executa a função interna em `0x18004dad0`. O
trabalho de apresentação é despachado para `presentFrame` (`0x180048840`),
originário de `dlfgPresent.cpp`.

O trecho `0x180049a25`–`0x180049c66` implementa um prazo por subquadro:

- lê o relógio `QueryPerformanceCounter` e a frequência com
  `QueryPerformanceFrequency`;
- converte o tempo decorrido em microssegundos;
- calcula um alvo a partir de um índice de subquadro e do passo armazenado no
  contexto do pacer;
- chama `timeBeginPeriod(1)`;
- enquanto o restante até o alvo for `>= 2 ms` (2000 µs), executa `Sleep(1)`
  e repete a leitura do QPC;
- quando restam menos de 2 ms, sai do `Sleep` e executa um laço de spin com
  `YieldProcessor`/QPC até o alvo, com término antecipado associado ao estado
  de apresentação da swapchain.

Portanto a espera não é uma espera por fence Vulkan, evento ou semáforo da
GPU: é um **prazo deliberado do pacer proprietário do Streamline**, baseado em
QPC e no temporizador do Windows. Sob Wine, o `Sleep(1)` é traduzido para uma
espera do kernel que aparece como `do_select`; a fração sem `wchan` medida no
laboratório (~16–30% em 2×/3× e ~74% quando a espera caiu para ~2 ms em `R`)
é compatível com o spin final de até 2 ms. O binário não é redistribuído e
não foi modificado.

### Consequências

- O XeFG não controla o instante em que o Streamline decide chamar o Present;
  o runtime pode apenas observar ou atuar na camada Vulkan a jusante.
- Encurtar aleatoriamente esperas do Wine não altera esse prazo e não foi
  adotado.
- O `LocalPresent` registra o início da função; ele não é uma medida de
  latência física nem de pixels exibidos.

## 2. Por que 2× alterna

A análise de `tools/present/cadence.py` usa os timestamps calibrados de GPU e
as entradas de `vkQueuePresentKHR`. Para a janela central de 20 s:

| Série (execução A) | Mediana | Desvio | P99 | lag1 | medianas pares/ímpares |
| --- | ---: | ---: | ---: | ---: | --- |
| KMS (vblank) | 7,441 ms | 2,024 ms | 9,996 ms | −0,995 | 5,563 / 9,622 ms |
| Entrada de Present | 7,561 ms | 0,172 ms | 8,144 ms | −0,215 | 7,522 / 7,657 ms |
| Conclusão GPU | 8,851 ms | 2,073 ms | 9,902 ms | −0,995 | 9,669 / 5,512 ms |

As transições de conclusão GPU foram ~9,669 ms de gerado para real e
~5,512 ms de real para gerado. Em execuções sem instrumentação de comando
(A/F/U), o padrão se repetiu: a entrada de Present ficou estável, enquanto a
conclusão GPU e o KMS alternaram com correlação lag1 próxima de −0,99. Isso
mostra que a alternância já está presente na conclusão dos trabalhos de cada
classe; a diferença de ~2 ms entre real e gerado é a explicação quantitativa
mais forte, não uma causa exclusiva de XWayland, KWin ou do pacer.

Em 3×, o padrão é de três posições e não se reduz à mesma alternância de dois
intervalos. No histórico, o limite de saída de 177 FPS (≈59 FPS base) foi o
melhor candidato então medido para 180 Hz: desvio KMS de 0,215/0,218 ms e P99
de 6,463/6,523 ms, contra 0,335/0,334 ms e 6,757/6,844 ms a 174 FPS. O
candidato fica em `[Framerate] FramerateLimit=177` com
`[DLSSG] OverrideInterpolationCount=2` somente em cópia de teste; não é
aplicado automaticamente.

A varredura real do build `fe4f1b4cc999` em 27/12/2026 repetiu 174
(desvio 0,334 ms) e 177 (0,217–0,219 ms, três sessões) e estendeu para 178,
179 e 180 FPS. **179 FPS** foi o melhor candidato local desta cena: desvio
KMS 0,122 ms (0,116–0,133), P99 6,150 ms, P99.9 7,057 ms e máximo 7,304 ms
em três sessões. Em 180 FPS o P99 cai para ~5,71 ms, mas surgem eventos raros
de 8,4–9,2 ms no P99.9 e o KMS médio fica em 179,44 Hz contra saída de
179,98 Hz; em 179 o KMS acompanha a saída (178,98 Hz) sem esses episódios.
O controle Stock no mesmo limite mostrou a mesma tendência, indicando que o
efeito vem do limitador/apresentação e não do perfil de shaders. O valor 179
continua experimental: não é aplicado a perfis nem recomendado como política
permanente sem validação em outras cenas, cargas e taxas de atualização.
Detalhes e tabela completa em [BENCHMARKS.md](BENCHMARKS.md).

### Fila gráfica única e ordem FIFO (captura multi-fila)

A camada Vulkan multi-fila (`XEFG_STAMP_ALL=1`, laboratório externo) mediu as
famílias e filas do FFXVI no build `fe4f1b4cc999`:

- a família gráfica 0 tem `queueCount=1`; nela rodam o render do jogo
  (~12,4 ms por quadro real) e o blit final da swapchain, que espera o
  semáforo da fila compute;
- `XeFG::Execute` roda na família compute 1 (~2,1 ms de GPU por quadro gerado;
  `wmma_gpu_bench` mediu 2,58–2,97 ms conforme o perfil/rota);
- na captura `P1_multi` (2× Hybrid7, sem overlap), a fila gráfica ficou 82,8%
  ocupada, com lacunas de ~2,25 ms entre lotes. A entrada de Present do WSI
  permaneceu regular (~7,0–7,4 ms), mas a execução do blit na fila gráfica
  esperava o render do jogo: o blit do quadro real ficava ~4,7–5,0 ms atrás do
  render e o do gerado ~2,8–3,0 ms. Como real e gerado se alternam, a conclusão
  GPU e o KMS herdam a alternância mesmo com o pacer do Streamline escolhendo o
  mesmo intervalo de Present. Não há fila gráfica livre na família 1 para
  deslocar o blit.

A causa imediata da alternância 2× é, portanto, a serialização do render do
jogo e dos blits de swapchain na única fila gráfica, não a cadência de chamada
do Present na CPU. Reordenar ou remover barreiras do blit não é seguro
(dependências de memória/aliasing já registradas no histórico do laboratório).
A alavanca reversível sem alterar a ordem FIFO é liberar o próximo quadro do
jogo antes de o XeFG terminar a geração, mantendo-o no máximo um quadro à
frente — o que o `Overlap` do OptiScaler faz (seção 3).

Tentativas exploratórias de atrasar a apresentação dentro do `vkd3d-proton`
experimental (clone em laboratório, fora do runtime público) foram negativas:
o controle `D0b` (vkd3d 3.2 experimental) teve base 71,07 FPS, KMS desvio
1,476 ms, P99 8,874 ms e `lag1` −0,995; atraso síncrono de 2 ms em
`vkQueuePresentKHR` nas paridades 0/1 piorou (desvio 2,215/1,530 ms, P99
18,3/9,0 ms), o atraso no callback (`D2`) gerou desvio 1,68–1,78 ms, P99
12,1–14,1 ms e WSI desvio 3,7–6,9 ms, e o atraso assíncrono por apresentação
(`D4`) criou threads a cada apresentação, com callbacks fora de ordem e
hitches. Todos foram descartados; o controle `D0b` usa base de vkd3d
diferente e não deve ser comparado aos controles normais.

## 3. Solução experimental em 2×: `[FrameGen] Overlap=aftercapture`

A opção já existe no OptiScaler b1efe62b usado no prefixo de teste
(`dxgi.dll` SHA-256 `b901a73b195c1d73a15705e3…`, não incluído no Git). Ela fica
em `[FrameGen] Overlap` no `OptiScaler.ini`: `auto` resolve Off no FFXVI;
`afterfirstframe` só libera o jogo após a primeira gerada (3× ou mais);
`aftercapture` libera o jogo logo após a lista de captura e funciona em 2×.
Nenhum perfil ou `OptiScaler.ini` original foi editado: os ensaios usaram
cópias reflink isoladas com apenas essa chave sobrescrita (`XEFG_LAB_INI` no
laboratório).

### Mecanismo observado no log do OptiScaler

- O OptiScaler instala hooks em `ID3D12CommandQueue::ExecuteCommandLists`,
  `Signal` e `Wait`. A captura passa a rodar em uma command list própria,
  imediatamente antes das avaliações do XeFG.
- A fila do jogo sinaliza a fence A e, em vez de esperar a fence B
  (`DLSSGState::inputsProcessingCompletionFence`) no fim do conjunto, espera a
  liberação de cada conjunto. O log registra `the game's next frame starts
  after the capture list (set of 1)` e `1999` de `2000` conjuntos liberados
  cedo.
- O pacing do overlap limita o avanço a um quadro: em três janelas de 600
  quadros, o jogo estava um quadro à frente da GPU em 505, 594 e 595, com
  espera média de 0,12 ms (máx 0,25–0,51 ms) e 0 esperas cortadas.
- Na linha do tempo GPU com `stamp` (`P3_stock_aftercap` e
  `P4_hybrid_aftercap`, 2×), a fila gráfica subiu para 96,1% e 94,2% de
  ocupação (contra 82,8% sem overlap) e as lacunas caíram para ~0,31 e
  ~0,36 ms; o intervalo de quadro do jogo no `timing_window` caiu de 14,60 ms
  (controle) para 13,81–13,85 ms nos dois perfis. A fila compute continua
  executando o XeFG em paralelo à fila gráfica.

### Resultado ABBA em 2× (n=3 por braço)

Série inicial ABBA (controle, aftercapture, aftercapture, controle) seguida de
réplicas intercaladas adicionais. Valores são medianas (mín–máx) das três
sessões; `Out` é a taxa KMS.

| Perfil / modo | Base FPS | Out Hz | KMS desvio ms | KMS P99 ms | KMS P99.9 ms | KMS lag1 | WSI desvio ms | WSI lag1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid7 Off | 68,48 (68,04–68,49) | 137,04 (136,03–137,08) | 1,732 (1,728–1,784) | 9,365 (9,350–9,373) | 9,509 (9,433–9,539) | −0,995 (−0,997 a −0,995) | 0,130 (0,104–0,137) | −0,228 (−0,376 a −0,192) |
| Hybrid7 aftercapture | 72,22 (72,17–72,24) | 144,36 (144,21–144,42) | 1,128 (1,085–1,227) | 8,522 (8,503–8,575) | 8,692 (8,689–8,931) | −0,891 (−0,925 a −0,874) | 0,128 (0,121–0,171) | −0,091 (−0,176 a −0,048) |
| Stock Off | 67,47 (67,27–67,55) | 134,93 (134,50–135,06) | 1,831 (1,827–1,831) | 9,490 (9,456–9,569) | 9,724 (9,614–9,732) | −0,997 (−0,997 a −0,995) | 0,125 (0,118–0,146) | −0,339 (−0,366 a −0,201) |
| Stock aftercapture | 72,43 (72,41–72,43) | 144,79 (144,77–144,82) | 0,306 (0,285–0,315) | 7,396 (7,362–7,430) | 8,485 (8,209–8,726) | −0,840 (−0,892 a −0,835) | 0,152 (0,143–0,174) | −0,087 (−0,109 a −0,017) |

- **Throughput:** Hybrid7 +5,5% na base (68,48 → 72,22 FPS) e +5,3% na saída;
  Stock +7,4% na base (67,47 → 72,43 FPS) e +7,3% na saída.
- **Stock:** a alternância de 2× praticamente desaparece. O desvio KMS cai 83%
  (1,831 → 0,306 ms), o P99 cai 22%, o P99.9 cai 12,7% e as medianas
  alternadas ficam ~7,1/6,6 ms (contra 5,56/9,2 ms no controle). Ainda há
  alternância residual pequena (`lag1` −0,840, pares 0,18 ms).
- **Hybrid7:** o desvio KMS cai 35% (1,732 → 1,128 ms), o P99 9% e o P99.9
  8,6%, mas a cadência KMS continua em 5,56/8,2 ms (`lag1` −0,891) — o ganho
  de throughput se confirma, porém o perfil não fica tão uniforme quanto Stock
  com aftercapture. O WSI present é regular nos dois (desvio ~0,13–0,15 ms,
  `lag1` perto de 0), então a irregularidade restante de Hybrid7 fica
  concentrada a jusante no caminho XWayland/VRR; a hipótese de fase entre
  compute/serialização ainda não foi fechada.
- **Estabilidade:** nas 27 sessões com aftercapture desta rodada (2×, 3×,
  janela, logs, captura e movimento), todas tiveram saída limpa, `error_lines=0`
  e `eval_fail=0`; sem novos warnings além do aviso benigno de ProtonFixes.
  Recursos no 2×: GPU 99%, CPU 15,8–16,1% (controle 14,7–15,1%), VRAM
  ~10,4–10,6 GB, 302–303 W, 60–61 °C.
- **Controles negativos:** `Overlap=afterfirstframe` em 2× não teve ganho
  (base 67,46 FPS, KMS desvio 1,816 ms, `lag1` −0,995), como esperado por
  ainda bloquear o jogo até o fim da geração. Combinar aftercapture com limite
  de taxa (`FramerateLimit=138/140/142`) piorou a dispersão (desvio
  1,67/1,55/1,38 ms) e `VKD3D_FRAME_RATE=142/144` ou `AllowedFrameAhead=2`
  ficaram em 1,19–1,32 ms; `auto` sem limite continua melhor.

### 3×, janela e movimento

- **3× limitado a 179 FPS** (n=2 por braço, `OverrideInterpolationCount=2`):
  não há ganho de throughput porque o limitador fixa base 59,66/out ~178,9
  FPS. O aftercapture piora levemente o pacing: Hybrid7 desvio 0,116 →
  0,140 ms (P99.9 6,98 → 7,26 ms), Stock 0,121 → 0,166 ms (P99.9 6,94 →
  7,44 ms), com GPU em 95–97%. O aftercapture não é recomendado em 3× a 179.
- **3× automático** (n=1 exploratório): sem overlap, Hybrid7/Stock entregaram
  ~175–176 Hz (base 62,3/61,7 FPS); com aftercapture a base subiu para
  67,2/67,4 FPS mas a saída caiu para 144,1/168,4 Hz, quebrando a relação 3×.
  Não usar `Overlap=aftercapture` com 3× em limite automático.
- **Janela (VRR desligado no KMS, 180 Hz fixo, n=1 por braço):** WSI Hybrid7
  135,57 → 143,89 Hz (+6,1%, P99 7,851 → 7,325 ms, `lag1` −0,207 → −0,089) e
  Stock 133,93 → 144,71 Hz (+8,0%, P99 7,828 → 7,273 ms, `lag1` −0,297 →
  −0,132). Sem regressão de estabilidade.
- **Movimento contínuo (n=1 por braço, W por 7 s após 3 s de janela):** base
  Hybrid7 68,99 FPS (aftercapture) vs 65,52 (controle), KMS desvio 1,626 vs
  1,855 ms na janela de movimento; a posição final difere entre as execuções
  (o aftercapture anda mais), então é evidência direcional/smoke, não um ABBA
  de cena idêntica. Capturas visuais (16 imagens estáticas por perfil e 20
  durante movimento): sem quadros pretos ou corrupção, HUD nítido; `import`
  adiciona sobrecarga e essas execuções não entraram nas métricas de desempenho.

## 4. Alternativas já avaliadas

| Experimento | Efeito observado | Decisão |
| --- | --- | --- |
| `LowLatencyOutput=7` (limitador simples) | P99 9,40–9,76 ms; não superou controles | Não promover |
| `ForceReflex=1` | P99 9,40–9,83 ms; variabilidade entre controles | Não promover |
| `VKD3D_CONFIG=single_queue` | P99 9,76 ms | Não promover |
| `VKD3D_FRAME_RATE=128` | Reduziu a espera antes do LocalPresent para ~1,99 ms, mas P99 KMS ficou ~10,11 ms e lag1 ≈ −0,995 | Não promover |
| Aquisição antecipada em vkd3d-proton 3.2 | Funcionou, mas a alternância persistiu | Manter apenas laboratório |
| XWayland / Wayland nativo / Gamescope | Alternância presente nas três rotas | Não atribuir a uma rota isolada |
| VRR desligado em janela | KMS fixo em 5,56 ms; WSI mantém desvio ~0,16 ms e X11 alterna (`lag1` ≈ −0,50) | Não resolve |
| Build `fe4f1b4cc999`, 2× Hybrid7 vs Stock | Hybrid7 +0,85% de taxa base; mesmos desvio KMS ~1,8 ms, P99 ~9,5 ms e `lag1` ≈ −0,995 | Manter perfis; Stock intacto |
| `XEFG_RDNA2_FENCE_CACHE=1` | 3 acertos em ~3.765 leituras da fence privada; sem mudança de cadência | Manter desligado |
| Atraso de 2 ms em `vkQueuePresentKHR`/callback/thread no vkd3d experimental | Piorou dispersão ou gerou hitches e callbacks fora de ordem | Não promover |
| OptiScaler `Overlap=aftercapture`, 2× | Stock: +7,4% base, desvio KMS −83%, P99 −22%; Hybrid7: +5,5% base, desvio −35%, alternância residual | Solução experimental recomendada só em cópia; ver seção 3 |
| OptiScaler `Overlap=aftercapture`, 3× 179 | Sem ganho de taxa; desvio 0,116→0,140 ms (Hybrid7) e 0,121→0,166 ms (Stock) | Não usar em 3× |
| OptiScaler `Overlap=aftercapture`, 3× auto | Base sobe para ~67 FPS mas saída cai para 144–168 Hz | Não usar em 3× auto |
| OptiScaler `Overlap=afterfirstframe`, 2× | Base 67,46 FPS, desvio 1,816 ms, `lag1` −0,995 | Sem ganho em 2× |
| `Overlap=aftercapture` + limite 138/140/142 ou `VKD3D_FRAME_RATE` 142/144 | Desvio 1,19–1,67 ms; pior que `auto` (1,128 ms) | Manter `auto` |

O experimento de aquisição antecipada e seus detalhes estão no laboratório
externo (`vkd3d-3.2-early.patch`), fora do runtime público.

## 5. Controlador experimental

Foi adicionada uma opção **desligada por padrão** na política do
`VulkanPolicy::PresentPacer`:

```text
XEFG_VK_GENERATED_BIAS_US=0..4000
```

Quando ativada, apenas os presents de quadros **gerados** do lote são
adiados por esse valor; o slot real mantém o prazo original do lote. O valor
efetivo é limitado à metade de um passo de apresentação, preservando ordem,
não acumulando dívida em atrasos e sendo ignorado em V-Sync FIFO, pausa,
hitch e quando o XeFG não está gerando. O padrão continua 0 (código antigo
inalterado).

Motivo: se a conclusão real é ~2 ms mais longa que a gerada, atrasar apenas
as geradas por ~2 ms alinha as conclusões a `G + Dg + bias = R + Dr` sem
alterar a ordem lógica dos quadros. A hipótese foi testada em política com
ASan/UBSan e, no build real `fe4f1b4cc999`, executada em jogo com
`XEFG_VK_GENERATED_BIAS_US` em 0, 1000, 2000 e 3000 µs. No FFXVI o resultado
foi **negativo/inerte**: não houve linha de `Vulkan present pacer generated
bias` nem de `host_pacing`, e as métricas ficaram indistinguíveis do controle
(base 67,84–68,45 FPS, desvio KMS 1,737–1,793 ms, P99 9,35–9,49 ms). O
caminho do FFXVI é D3D12/vkd3d DP4a/Hybrid7; o `PresentPacer` do
`VulkanHost` não recebe presents dessa translation layer. O valor seguro
depende da cena, resolução e driver e não deve ser promovido sem um título
com host Vulkan nativo que exercite o pacer; no FFXVI a opção permanece
desligada.

## 6. Ferramentas de análise

- `tools/present/prelocal.py`: reconstrói cópias, submits, apresentação e
  amostras de thread a partir da captura sanitizada.
- `tools/present/cadence.py`: compara a cadência de Present, a conclusão GPU
  calibrada e o KMS; emite texto ou `--json`.
- `tools/present/pacing_lab.py`: gera INI de laboratório em stdout sem tocar
  no perfil instalado.
- `tools/present/workers.py`: amostra apenas trabalhadores `nv.sl.dlss_g` do
  processo de teste isolado.

Nada em `tools/present/` deve ser instalado globalmente nem aplicado a saves,
prefixos ou perfis pessoais.

## 7. Limitações

- O CRTC mede vblank; não identifica pixels, latência de entrada, descarte
  individual ou tempo de scanout direto.
- `do_select` identifica o ponto de espera observado pelo kernel, não sozinho
  a função; a atribuição aqui vem do código do plugin e da correlação de
  tempos.
- A calibração de GPU tem desvio e pares incompletos; os números de conclusão
  são uma aproximação calibrada, não timestamps de display.
- A instrumentação adiciona custo; comparações entre execuções devem usar a
  mesma instrumentação e ordem A/B ou ABBA.
- `Overlap=aftercapture` deixa o jogo rodar um quadro à frente da GPU; o ganho
  de throughput em tela cheia e janela foi medido, mas **não** houve medição
  física de latência de entrada nem análise quadro a quadro de artefatos de
  interpolação em câmera em movimento. A verificação visual foi por capturas
  esporádicas (estáticas e um smoke de movimento), sem quadros pretos, HUD
  corrompido ou erro de runtime; a cena medida (Três Juncos) é majoritariamente
  estática. O ganho com Stock é mais completo que com Hybrid7, que mantém
  alternância VRR residual. A opção é experimental, fica no
  `OptiScaler.ini` do usuário e não é gravada automaticamente pelo instalador;
  o `--doctor` apenas a exibe (somente leitura).

## 8. Rodada 2 — alternância residual do Hybrid7 em 2×

### 8.1 Linha temporal completa e identidade dos quadros

A instrumentação de apresentação (`XEFG_STAMP_ALL=1`) e os marcadores de
`OptiScaler.log` (LogLevel 1) confirmaram que os Present calls são regulares
(~6,95–7,00 ms), mas a execução GPU do blit final de apresentação (submit com
blit 2560×1440 para a imagem da swapchain, que espera o semáforo de aquisição)
alterna. Em blocos alternados do Hybrid7 pleno, os intervalos entre conclusões
GPU dos presents ficam ~4,5 e ~9,5 ms (média ~7,0 ms); o KMS os quantiza em
~5,56 ms (período de 180 Hz) e ~8,2–8,5 ms, sem lacunas de sequência ou perda
média: a taxa de saída continua sendo base×2. Em blocos suaves (Stock, ou
Hybrid7 com a camada de apresentação levemente perturbada), os intervalos GPU
ficam ~6,4–7,0 ms e o KMS ~6,7–7,2 ms. Portanto os 5,56 ms são o teto físico
de 180 Hz; os intervalos maiores são compensação VRR/composição, não quadros
perdidos.

A causa imediata é uma corrida de ordem na fila gráfica única: o submit do
blit de apresentação é enfileirado pela thread do pacer em ~6,95 ms, enquanto a
thread do jogo enfileira os lotes de render continuamente. Em um ciclo de
14 ms, o lote de ~2,5 ms que deve ficar antes do blit de apresentação é
submetido ora ~0,1 ms antes, ora ~0,1 ms depois do submit do blit. Quando o
lote vence a corrida, o trabalho GPU entre presents fica ~6,4/6,9 ms
(equilibrado); quando o blit vence, fica ~4,0/9,4 ms e o KMS alterna. A
inspeção do grafo de semáforos mostrou que o Present final espera apenas o
semáforo binário de aquisição da swapchain (`COLOR_ATTACHMENT_OUTPUT|BLIT`) e
que seu blit é ordenado na mesma fila gráfica (família 0) dos lotes do jogo.

### 8.2 O que difere no Hybrid7 pleno

`XeFG::Execute` executa **44 despachos D3D12 por quadro gerado**: 28 despachos
mapeados em camadas (16 Stock + 12 Hybrid7, contando passagens repetidas) e 16
kernels Stock internos não mapeados. O Hybrid7 oficial usa a máscara
`0x1C238` nas camadas 4 `efbe3788`, 5 `50f0c205`, 6 `a3c3caa1`, 10 `748b0baf`
(U-Net) e 15 `55e5d6b9`, 16 `34517926`, 17 `3453044` (Flow); a instrumentação
de despachos (`XEFG_DISPATCH_DUMP=1`, com `XEFG_DISPATCH_DUMP_RESOURCES=0`)
agora captura os 44 despachos também nas rotas Stock.

Tempo total do lote `XeFG::Execute` (`XEFG_WMMA_GPU_BENCH=1`, 300 lotes):

| Configuração | `batch_avg_ms` | KMS desvio (sessões) | KMS P99 |
| --- | ---: | ---: | ---: |
| Stock | 2,9–3,0 | 0,306 ms (n=3) | ~7,4 ms |
| Hybrid7 pleno (`0x1C238`) | 2,61 | 0,94–1,13 ms (muitas) | ~8,5 ms |
| Hybrid7 só Flow (`XEFG_WMMA_LAYER_OFF=unet`, máscara executada `0x1C000`) | 2,81 | 0,22–0,34 ms (4 sessões) | ~7,4 ms |
| Hybrid7 só U-Net (`XEFG_WMMA_LAYER_OFF=flow`, máscara `0x238`) | 2,74 | 0,50–0,64 ms | ~8,5 ms |

A troca de camadas U-Net por Stock (mantendo só Flow Hybrid7) é a única
variante que estabilizou de forma reprodutível o KMS perto de Stock — mas ela
**remove quatro dos sete despachos Hybrid7** e por isso é apenas uma variante
experimental de investigação, não uma promoção do perfil oficial. Desligar uma
única camada U-Net não foi reprodutível (0,39–1,13 ms). A explicação coerente
com as capturas é a troca de caminho crítico: no Stock o `XeFG::Execute`
(~3,3 ms) termina depois do lote gráfico concorrente `cmd5` (~2,8 ms); no
Hybrid7 pleno o compute termina em ~2,9 ms enquanto o `cmd5` concorrente leva
~3,07 ms (o Hybrid7 ocupa CUs de forma diferente e reduz a duração do compute
em ~0,7 ms). Com o compute terminando antes, o blit de apresentação passa a
depender da posição do lote gráfico na fila, expondo a corrida de ~0,1 ms.

Consequência: não há evidência de que o problema sejam os shaders Flow; são as
camadas U-Net Hybrid7 que encurtam o caminho crítico e deslocam a fase de
submissão. Os 12 despachos Hybrid7 individuais não puderam ser medidos com
confiança absoluta pelos timestamps D3D12/vkd3d atuais: no RADV eles medem
progresso do command processor (valores bimodais 0,3–0,5 µs vs 30–150 µs mesmo
com grid e constantes idênticos; `barrier=1` não mudou o padrão), embora a soma
dos 44 despachos acompanhe o total do lote. A distribuição fina por despacho
continua pendente de um profiler de baixo nível (RADV/ACO ou contadores).

### 8.3 Contenção e filas (Fase 2)

- A topologia observada é família gráfica 0 com **uma fila** (`queueCount=1`) e
  família 1 com quatro filas compute/transfer (com suporte a present, sem fila
  gráfica). O `XeFG::Execute` roda em uma fila compute da família 1; captura e
  cópias usam outra fila da mesma família; o jogo renderiza na fila gráfica 0.
- Há concorrência física real: o `cmd5` gráfico do jogo (~3,0 ms) e o compute
  do XeFG (~2,9 ms) executam simultaneamente em famílias distintas, com GPU
  ~99% ocupada e potência ~302–303 W.
- A contenção é assimétrica: o `cmd5` gráfico leva ~2,81 ms no Stock contra
  ~3,02–3,07 ms com Hybrid7/U-Net habilitado; o compute Hybrid7 é mais curto,
  mas não necessariamente mais barato para o trabalho gráfico concorrente.
- Estratégias testadas sem ganho: atrasar o início do compute do XEFG via
  timeline semaphore no layer (200/400 µs baixou a base para 71,9/71,4 FPS e
  piorou o KMS); `VKD3D_CONFIG=no_staggered_submit` (KMS 1,36 ms, pior);
  `VKD3D_SWAPCHAIN_IMAGES=4` (0,99 ms); `AllowedFrameAhead=2` (1,29 ms);
  limites de taxa 138–144 (1,19–1,67 ms). Não há fila gráfica livre para
  mover o blit, e reordenar/remover barreiras não é seguro sem prova de
  dependências.

### 8.4 Modos de apresentação e controles Linux testados

- `VKD3D_SWAPCHAIN_PRESENT_MODE=IMMEDIATE/MAILBOX/FIFO_RELAXED` realmente
  alterou o modo Vulkan (0/1/3), mas não eliminou a alternância do Hybrid7:
  KMS desvio 0,992/1,060/0,765–0,983 ms; repetição do FIFO_RELAXED deu 0,983,
  então o 0,765 foi oscilação de fase. `FIFO` (auto) permaneceu o melhor
  estável para Stock.
- `VKD3D_SWAPCHAIN_LATENCY_FRAMES=1/2` (1,21/1,25 ms em FIFO; 0,98/1,12 ms em
  FIFO_RELAXED) e `VKD3D_SWAPCHAIN_IMAGES=4` não ajudaram.
- Atraso no `vkQueuePresentKHR` por paridade (layer de laboratório) ou no
  submit do blit final: 150–800 µs não estabilizaram de forma reprodutível e
  atrasos grandes derrubaram a taxa; o único resultado com base 75,9 FPS/KMS
  0,368 ms não se repetiu em duas réplicas (72,7/0,978 e 72,4/1,139 ms).
  Atraso de 2,5 ms por paridade quebrou a taxa para 137–141 Hz.
- Editar `OptiScaler.ini` em disco durante a execução **não** reconfigura o
  estado: `Config::Reload` é chamado apenas na inicialização/`LoadFromPath`,
  não há watcher; é necessário reiniciar o jogo ou usar o menu. O controle
  seguro é gerar um INI isolado com `tools/present/pacing_lab.py` (agora com
  `--overlap` e limites 174–180 para 3×; rejeita `aftercapture` em 3×) e
  iniciar uma sessão separada. Nenhum perfil original é editado.
- O diagnóstico `--doctor` agora lê, somente leitura, `[FrameGen] Overlap`,
  o multiplicador derivado das chaves conhecidas do OptiScaler, o
  `VulkanPresentMode` e o backend de apresentação (xwayland/wayland/x11/
  gamescope), e emite recomendações estruturadas (`presentation_policy`) sem
  aplicar limites automáticos. Multiplicador desconhecido tem fallback seguro
  e explícito; `aftercapture` em 3× é marcado como incompatível.

### 8.5 Latência, 3× e PSO seletivo nesta rodada

- Latência de software (não física): com `aftercapture`, o blit final chega à
  GPU em mediana ~3,32 ms após o `vkQueuePresentKHR` no Hybrid7 (P95 3,57 ms),
  contra ~3,81 ms (P95 4,99 ms) sem overlap na captura multi-fila; Stock com
  aftercapture ~2,94 ms (P95 3,16 ms). O submit precede o Present call em
  ~0,04–0,05 ms. Esse proxy não mede input-to-photon nem inclui o tempo de
  captura de entrada; a estratégia de overlap mantém o jogo até um quadro à
  frente da GPU, então latência física continua **não validada**.
- 3×: controles 179 FPS sem overlap com KMS desvio 0,116–0,126 ms (Hybrid7 e
  Stock, n=2 cada), P99 ~6,1–6,2 ms; com `aftercapture` piorou para
  0,135–0,197 ms. `aftercapture` em 3× automático quebrou a relação (saída
  144–168 Hz). 179 segue candidato local de 180 Hz VRR, não padrão universal.
- PSO seletivo (`XEFG_RDNA2_SELECTIVE_PSO=1`): 2× Hybrid7 com aftercapture
  manteve `pso_attempts=12` e `pso_create_us=140.671` (contra 28/381–417k),
  base 72,65 FPS e KMS desvio 1,004 ms; 3× 179 com KMS desvio 0,118 ms e
  `pso_create_us=128.512`. Inicialização fria/quente, recriação de swapchain,
  mudança de resolução e reset de dispositivo ainda precisam de ensaio
  dedicado.

### 8.6 Limites desta rodada

A eliminação completa da alternância com os **sete** despachos Hybrid7
originais em 2× não foi obtida sem intervenção destrutiva; o resultado
reprodutível é que a variante só-Flow (quatro camadas U-Net em Stock) fica em
~0,22–0,34 ms, mas não preserva a máscara executada oficial. A política de
apresentação permanece diagnóstica/recomendatória; controles opt-in continuam
no `pacing_lab.py` (INI isolado) e não alteram perfis. Cenas dinâmicas
(combate, cutscenes, menus, partículas), análise quadro a quadro de artefatos
e latência física input-to-photon continuam pendentes.

## 9. Rodada 3 — topologia D3D12/vkd3d, bistabilidade e protótipo de gate

### 9.1 Reconstrução da submissão D3D12 → vkd3d → Vulkan

Instrumentação apenas de laboratório em `vkd3d-proton` v3.2 (build externo
com trace opt-in de `ExecuteCommandLists`, estado das filas, aquisição/submit
do blit e callback de Present; QPC por thread) e layer Vulkan com TID Linux
mostrou que o FFXVI mantém **três** filas D3D12 relevantes:

- **fila de render do jogo**: família gráfica 0, `DIRECT`, prioridade 0,
  worker próprio; ~5 `ExecuteCommandLists` por quadro real, totalizando 44
  `VkCommandBuffer`s na família 0 por quadro real (70,95 somando família 1);
- **fila de apresentação/swapchain**: família gráfica 0, `DIRECT`, prioridade
  100, worker próprio; recebe 1 `ExecuteCommandLists` curto (cópia/UI, ~0,03
  ms) e 1 `Present` por apresentação a partir da thread do pacer; é a fila
  dona do swapchain e do blit final de 2560×1440;
- **fila compute do XeFG**: família 1, compute, prioridade 100; recebe ~2
  `ExecuteCommandLists` por quadro real (um lote de ~3 ms e um curto).

Não há fila gráfica livre: a família 0 do RADV tem `queueCount=1` e as duas
filas `DIRECT` compartilham a mesma `vkd3d_queue`/`VkQueue` física. O critério
`d3d12_command_queue_needs_staggered_submissions` do vkd3d-proton ativa
**stagger** na fila de render (prioridade 0) enquanto a fila de apresentação
(prioridade 100) está ativa: no trace, 25.390 `ExecuteCommandLists` da fila de
render usaram `stagger=1` contra 11 iniciais com `stagger=0`; a fila de
apresentação usa `stagger=0`. Um `ExecuteCommandLists` de 11 command buffers
foi dividido em chunks 5/1/1/1/2, com `vkWaitSemaphores` na timeline entre
chunks. Assim, o worker de render mantém no máximo um chunk em voo e cada
bloco fica separado por um ponto de espera de GPU; os pacotes da fila de
apresentação (EXEC curto + blit) podem ser inseridos entre esses chunks.

### 9.2 Dois regimes estáveis e a corrida de submissão

A mesma cena/roteiro no laboratório produziu dois regimes estáveis, com a
**mesma** contagem de comandos GPU por quadro real (44 `VkCommandBuffer`s na
família 0, 70,95 no total; nenhuma alteração de shader ou máscara):

| Regime | Origem observada | Saída Hz | Base FPS | KMS std ms | KMS P99 ms | KMS lag1 | Intervalos GPU entre blits | Atraso submit→GPU |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Suave | builds do fonte vkd3d v3.2 (GCC/Clang, llvm-mingw, ndebug, flags GE) e 1 sessão do binário GE | 149,8–152,6 | 74,4–76,2 | 0,23–0,39 | 7,03–7,18 | −0,80 a −0,93 | ~6,4–6,9 ms | ~2,8 ms uniforme |
| Alternado | binário GE do prefixo (padrão; 10 de 11 sessões) | 143,4–144,9 | 71,5–72,1 | 0,62–1,39 | 8,54–9,01 | −0,75 a −0,997 | ~4,4/9,5 ms | ~3,4/1,0 ms |

No regime alternado típico, o blit de apresentação é submetido ~0,09 ms
**antes** do worker de render conseguir submeter o chunk seguinte (por
exemplo, SUB 13,80 ms contra 13,89 ms); o blit é inserido antes do bloco
gráfico de ~2,5 ms, que fica para o intervalo seguinte e produz a divisão
~4,4/9,5 ms. No regime suave, o chunk de ~2,5 ms é submetido ~0,33 ms antes
do blit e a divisão fica ~6,4/6,8 ms. O trabalho por quadro é o mesmo: a
diferença de ~4,5% na taxa base é consequência do regime (por exemplo,
`cmd5` dura ~2,7–2,9 ms no suave contra ~3,0–3,1 ms no alternado, pela
contenção/sobreposição com o compute do XeFG), não de uma mudança de shaders.

O binário GE (SHA-256 `999b482a…`) alternou em praticamente todas as sessões,
mas **uma** sessão espontaneamente entrou no regime suave (151,76 Hz, base
75,8 FPS, KMS std 0,28 ms); repetir o mesmo comando com `VKD3D_DEBUG=info`
voltou ao alternado (144,93 Hz, base 72,1 FPS, KMS std 1,177 ms). Logo, a
diferença entre o binário GE e os builds do fonte não é uma correção
estrutural: é seleção de fase/bacia do escalonador de stagger. A atribuição
anterior (“o Hybrid7 encurta o compute e expõe a corrida”) descreve como o
Hybrid7 desloca a fase, mas o mecanismo raiz é essa bistabilidade do vkd3d
com duas filas D3D12 na mesma `VkQueue`.

### 9.3 Perturbação reproduzível e protótipos de ordenação

Para testar correções no fonte do vkd3d sem depender da fase do binário GE,
foi adicionada uma perturbação opt-in de laboratório: atraso de CPU de
500 µs antes de cada `vkQueueSubmit2` da fila de render, combinado com
`XEFG_VKD3D_SKIP_LAST_WAIT=1` para não fazer o worker esperar o último chunk
de cada `ExecuteCommandLists`. Isso reproduziu o regime alternado do GE:

- `Q500SL` (atraso 500 µs + `SKIP_LAST_WAIT=1`): 143,95 Hz, base 71,7 FPS,
  KMS std 1,387 ms, P99 8,628 ms, medianas 5,56/8,32 ms, lag1 −0,994;
- controles: atraso 500 µs sem `SKIP_LAST_WAIT` = 139,45 Hz/base 69,7 FPS
  (std 1,513); `SKIP_LAST_WAIT` sozinho = 152,23 Hz/base 75,8 FPS (std
  0,424); atraso apenas no `Present` de 50–800 µs no build suave permaneceu
  suave (150,6–152,6 Hz, base 75,3–76,3 FPS), sem reproduzir alternância.

Foram testados dois gates de ordenação no `submit_blit` do vkd3d (código
experimental externo, desligado por padrão):

- **gate 1** (espera apenas quando o worker de render está ativo e a espera
  de timeline já foi satisfeita): mal alterou o caso alternado (140,2 Hz/base
  69,8 FPS, KMS std 1,487 ms; esperas p95 ~474 µs), pois o blit ainda entra
  enquanto o chunk atual está em GPU.
- **gate 2** (condição de variável de evento: o blit espera até o worker de
  render ativo submeter o próximo chunk ou terminar): no caso `Q500SL`
  restaurou KMS suave em **144,46 Hz, base 71,9 FPS, KMS std 0,115 ms, P99
  7,188 ms, lag1 −0,392 ms, medianas ~6,91/6,92 ms**, X11 std 0,104 ms. O
  custo medido é latência/bloqueio da thread de apresentação: as esperas do
  gate ficaram em p50 0,53 ms, p95 1,72 ms, p99 1,89 ms; o intervalo
  `PRESENT_API` → `BLIT_QSUB` subiu de p50 0,123 ms (P95 0,374; P99 0,523)
  para p50 0,996 ms (P95 1,799; P99 1,966); e os intervalos de chamada
  `vkQueuePresentKHR` ficaram alternados (WSI std 0,16→1,56 ms), embora o
  KMS e o X11 tenham ficado suaves. No build suave sem perturbação o gate 2
  manteve 151,77 Hz/base 75,5 FPS, mas o KMS P99 subiu para ~7,9 ms e o WSI
  ficou com std 2,37 ms. Portanto o gate 2 é apenas um protótipo
  experimental: elimina a alternância de vblank sob a perturbação, mas troca
  por bloqueio da fila de apresentação e latência adicional; não deve ser
  promovido nem aplicado a perfis/Proton do usuário.

Controles negativos desta rodada: `SKIP_LAST_WAIT` isolado, atrasos de
`Present` (50–800 µs), gate 1, e as variações de compilador/otimização
(GCC `-O2/-O3`, Clang/libstdc++, llvm-mingw/libc++, `-Db_ndebug=true`,
`-Denable_extended_emulation=true`, flags do build GE) não produziram uma
correção estável; apenas mudaram a fase escolhida. O `VKD3D_DEBUG=info` não
tem efeito determinístico.

### 9.4 Consequência para o projeto

1. O alvo continua sendo **Hybrid7 completo `0x1C238`** com os sete despachos,
   mas a correção não deve depender de ajustar a duração dos shaders U-Net
   para “vencer a corrida”: qualquer mudança de fase volta a expor o outro
   regime em outra cena/carga.
2. Um agendamento robusto precisa tornar o regime suave absorvente sem
   bloquear a thread de apresentação por milissegundos; o gate 2 mostra que
   a ordenação é possível, mas o custo de latência/WSI medido impede promoção.
3. Próximos ensaios: refinar o gate para ordenar em GPU (sem segurar
   `vkQueuePresentKHR`) ou testar um patch opcional no vkd3d-proton apenas em
   laboratório, avaliar Stock/3×/cenas dinâmicas e medir latência física. O
   laboratório externo guarda o patch/experimentos em `~/xefg-cross/round3/`
   (`summary.tsv`, patch do vkd3d, DLL de trace); nada disso entra no Git nem
   substitui o Proton principal.

### 9.5 Limites desta rodada

A instrumentação de trace e o gate rodaram apenas em builds externos de
laboratório, não no pacote público; o binário GE não é substituído. A
perturbação `Q500SL` reproduz as métricas do GE, mas não é idêntica à causa
exata da fase do binário original. A latência medida é proxy de software
(`Present` → submit do blit); input-to-photon físico e análise quadro a quadro
em cenas dinâmicas continuam pendentes. O gate 2 tem bloqueio de apresentação
conhecido e não deve ser recomendado ao usuário.

## 10. Rodada 4 — Fase 1: `vkd3d_build`, `.psol` e seleção do regime

> Correção da interpretação da rodada 3: a diferença entre o binário GE e os
> builds locais do mesmo fonte não era causada por compilador, CRT ou layout.
> Ela vinha do valor de `vkd3d_build` gravado no header dos blobs de PSO e da
> validação do pipeline library do jogo (`ffxvi_b96bc3fb.psol`). Os builds
> locais de 2026-12-27 foram feitos a partir de árvores sem `.git`; o
> `vcstagger` do Meson caiu no fallback `0x12345678` / `"301000"`, enquanto o
> binário GE tem `0x91320c71a02fcd80` e `"v3.2-1-g91320c71a-GE-Proton(dirty)+"`.
> Todos os resultados “suaves” dos builds locais da rodada 3/4 iniciais eram,
> portanto, medições de **primeira execução com `.psol` invalidado**, não do
> estado quente do prefixo.

### 10.1 Evidência de build e caches efetivamente usados

- **Binário GE original (`999b482a…`, 5.750.784 bytes):** `GE-Proton11-19`,
  commit `91320c71a02fcd8852d427c73c8e7cd2351cdb14` + patches `0001` (espera
  de Present limitada/poll), `0002` (não mapear imagem do processo pai),
  `0003` (imprimir versão dirty), `0005` (clamp de wave para Townfall no JSON)
  e `0006` (desligar descriptor heap em NVIDIA). Submódulos idênticos aos
  fontes usados: `dxil-spirv 7ce4a2d`, `dxbc-spirv ffb2ce3` (inclui
  `05f3788`), `Vulkan-Headers ee2ec5f`, `SPIRV-Headers f88a2d7`. O commit
  `91320` difere de `16ff748` apenas em `vkd3d_proton_app_workarounds.json`
  (007 First Light), sem efeito no FFXVI.
- **Compilação:** Meson `--buildtype=plain -Db_ndebug=true
  -Denable_extended_emulation=true`, `b_lto=false`, `b_pgo=off`, C/C++
  `-mcmodel=small -march=nocona -mtune=core-avx2 -mfpmath=sse -O2 -fwrapv
  -fno-strict-aliasing -ffunction-sections -fdata-sections
  -fno-omit-frame-pointer`; no workflow GE `-ggdb` é trocado por `-s`; link
  `-static -static-libgcc -static-libstdc++`, alinhamento de arquivo 4096.
  O binário GE traz comentários `GCC 13-win32`/`14-win32`, importa
  `msvcrt.dll` e tem `.text 0x4833c0`, `.tls 0x10`, `.pdata 0x1c29c`,
  `.idata 0x1d08`.
- **Rebuilds de controle:** GCC 16.2.0 do host (`UCRT`/pthreads, strings
  `15.2.0`/`16.2.0`, `.text 0x485050` no build GE-flags) e GCC 14.2.0-win32
  de pacotes Debian extraídos fora do sistema (`msvcrt`/win32, strings
  `14-win32`/`15-win32`, `.text 0x485170` sem match e `0x4851b0` com match).
  O rebuild GCC 14-win32 de `91320+patches` não é byte-idêntico ao GE
  (`.text 0x4851b0` vs `0x4833c0`, diferença de runtime/objetos pré-compilados
  `15-win32` vs `13-win32`), mas tem os mesmos imports, `.tls 0x10` e
  `vkd3d_shader_interface_key` `0x9e5eb6873d70ddf8`.
- **Onde o build ID é usado:** `vkd3d_serialized_pipeline_library_stream` e
  `vkd3d_pipeline_blob` carregam `vkd3d_build`;
  `d3d12_cached_pipeline_state_validate` em `libs/vkd3d/cache.c` rejeita o
  blob com `D3D12_ERROR_DRIVER_VERSION_MISMATCH` quando `blob->vkd3d_build !=
  vkd3d_build`. O jogo guarda o pipeline library em
  `prefix/drive_c/users/steamuser/AppData/Local/SquareEnix/FINAL FANTASY
  XVI/ffxvi_b96bc3fb.psol` (12.458.648 bytes; contém 77.867 ocorrências do
  build GE `0x91320c71a02fcd80`). O cache PSO do runtime XeFG
  (`.../AppData/Local/dlssg-to-xefg/d3d12_pso_cache_v1_1002_73a5.bin`) também
  é regravado quando o build não coincide.
- **Efeito observável no carregamento:** com `.psol` válido, o FFXVI cria
  28.883 PSOs novos na sessão e grava `vkd3d-proton.cache.write` de
  8.729.656 bytes; com `.psol` rejeitado, cria 75.790 PSOs (superconjunto
  exato: todos os 28.883 hashes do GE mais 46.907 extras) e grava
  22.102.448 bytes. O tamanho por hash comum é idêntico. O cache e o `.psol`
  terminam de ser escritos 3,4–3,8 s **antes** do início da janela de captura;
  não há compilação de PSO concorrendo com a medição. O prefixo do
  `.vkd3d-proton.cache` em `p*/shadercache/VKD3D_shader_cache` não é usado no
  laboratório (`VKD3D_SHADER_CACHE_PATH` não é definido; o vkd3d usa
  `vkd3d-proton.cache` no diretório atual, frio a cada execução); o
  `home/.cache/mesa_shader_cache` é compartilhado e não muda entre os regimes.

### 10.2 Resultados controlados (mesmo lab, `SEC=6`, Hybrid7, 2×, XWayland)

| Condição | `psol` / build ID | n | Regime | KMS Hz | KMS std (ms) | KMS P99 (ms) | `cache.write` (bytes) |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| GE original `999b482a…` | base `9171f42c…`, build GE | 6 | 6/6 alternado | 145,05–145,96 | 1,068–1,140 | 8,352–8,484 | 8.729.656 |
| GE original, `.psol` deletado | reescrito `cdb45cc4…` | 3 | 3/3 suave | 151,24–152,61 | 0,217–0,321 | 6,961–7,086 | 22.102.448 |
| Rebuild GCC 14-win32, build ID match | base `9171f42c…` | 3 | 3/3 alternado | 145,43–145,67 | 1,071–1,189 | 8,383–8,447 | 8.729.656 |
| Rebuild GCC 14-win32, build ID fallback | base `9171f42c…` | 2 | 2/2 suave | 152,29–152,54 | 0,298–0,302 | 7,071–7,079 | 22.102.448 |
| GCC 16 UCRT/posix, build ID match | base `9171f42c…` | 2 | 2/2 alternado | 145,32–145,77 | 1,155–1,183 | 8,409–8,458 | 8.729.656 |
| GCC 16 UCRT/posix, fallback | base `9171f42c…` | 5 | 5/5 suave | 152,57–153,17 | 0,297–0,322 | 7,003–7,079 | 22.102.448 |
| Upstream `91320` GCC 14-win32, match | base `9171f42c…` | 2 | 2/2 alternado | 145,62–145,65 | 1,030–1,125 | 8,405–8,421 | 8.729.656 |
| Upstream `91320` GCC 14-win32, fallback | base `9171f42c…` | 2 | 2/2 suave | 152,17–152,34 | 0,289–0,307 | 7,048–7,067 | 22.102.448 |
| llvm-mingw/libc++, fallback | base `9171f42c…` | 2 | 2/2 suave | 152,69–152,92 | 0,266–0,285 | 6,969–6,988 | 22.102.448 |
| GE original, cache XeFG deletado (`.psol` mantido) | base `9171f42c…` | 2 | 2/2 alternado | 145,54–146,02 | 1,076–1,131 | 8,337–8,424 | 8.729.656 |
| GE com `.psol` reescrito pelo GE frio (`cdb45cc4…`) | `cdb45cc4…` | 1 | alternado | 145,70 | 1,041 | 8,420 | 8.729.656 |
| Rebuild GCC 14 com `.psol` do próprio build (`079c06b5…`) | `079c06b5…` | 1 | alternado | 145,85 | 1,041 | 8,428 | 8.729.656 |

Leitura: com o **mesmo** build ID/`.psol` quente, três toolchains/runtimes
diferentes (GCC 14 msvcrt/win32, GCC 16 UCRT/posix e upstream) reproduzem o
alternado do GE; com fallback de build ID, todos ficam suaves na primeira
execução. Apagar apenas o cache PSO do XeFG não altera o regime; o `.psol`
do jogo é o fator dominante. A persistência mostra que **não é correção**
trocar o build ID ou apagar o `.psol`: após a primeira execução o jogo regrava
o `.psol` com o novo build ID e a execução seguinte volta ao alternado. O
alvo do projeto continua sendo o estado quente (`.psol` válido).

### 10.3 Instrumentação e limites da Fase 1

- **Logs desligados (`VKD3D_DEBUG` ausente):** DLL de trace com build ID
  match, `XEFG_VK_TRACE` ausente → 2/2 alternado (145,63–145,95 Hz, std
  1,008–1,083 ms), `.psol` intacto e `cache.write` 8.729.656.
- **Log mínimo (`VKD3D_DEBUG=info`):** 1/1 alternado (145,67 Hz, std
  1,062 ms) com a mesma DLL; o binário GE já havia alternado com `info`
  (145,94 Hz, std 1,117 ms).
- **Trace textual completo (`XEFG_VK_TRACE`, 50–53 MB/sessão):** com build ID
  match e `.psol` quente, 3 execuções deram 1 suave (152,06 Hz, std 0,289),
  1 mista (145,40 Hz, std 0,763) e 1 alternada (145,09 Hz, std 0,917). O
  trace completo é uma perturbação forte; os traces `R3_T*` da rodada 3
  (trace completo + layer stamp) ficaram todos suaves (std 0,22–0,32) e não
  devem ser tratados como retrato do regime alternado. Uma layer stamp com
  timestamps extras preservou o alternado em 2/2 (145,49/145,30 Hz, std
  1,069/1,115 ms); os novos traces controlados alternado/suave estão em
  `S4_P8_STAMP_*`/`S4_P9_STAMP*` e nos traces textuais `S4_P8_ON_3`
  (alternado) e `S4_P7_ON_1` (suave).
- **Limites:** a Fase 1 identifica a causa da divergência GE × rebuilds e o
  seletor de bacia de inicialização; não identifica ainda o estado dinâmico
  exato que mantém o ciclo-limite após o carregamento (Fase 2), nem valida
  ganho de latência ou de qualidade visual. O `.psol`/cache XeFG são
  artefatos do prefixo de laboratório; originais do usuário permanecem
  intactos. Evidências e DLLs de controle ficam em `~/xefg-cross/round4/`
  (`phase1_summary.tsv`, `d3d12core-*.dll`), fora do Git.

## 11. Rodada 4 — Fase 2: contabilidade, linha temporal e modelo do ciclo-limite

### 11.1 Contabilidade dos command buffers (resolve 11 vs 5/1/1/1/2)

O parser por **fila + worker TID** (sem misturar threads) fecha a soma dos
chunks com `cmds` em 100% dos `ExecuteCommandLists` da janela: **zero
divergências**. O `ExecuteCommandLists` de 11 command buffers aparece em duas
formas conforme o custo estimado dos command buffers daquele quadro:

- sequência de 6 chunks: `5/1/1/1/1/2` (soma 11);
- sequência de 5 chunks: `5/1/1/2/2` (soma 11).

O antigo `5/1/1/1/2 = 10` era um artefato de leitura cruzada de linhas de
threads/filas diferentes; não falta command buffer nem existe um 12º oculto.
O trace `S4_P8_ON_3` (alternado) teve 234 quadros `5/1/1/1/1/2` e 201
`5/1/1/2/2`; o `S4_P7_ON_1` (suave) teve 450/456 na primeira forma. A
variação é de agrupamento por `exec->cmd_cost` (e aparece em blocos de
quadros), não de um comando perdido.

Por quadro real (435 quadros em 6 s no trace alternado; 456 no suave):

| Fila (família/tipo/prio) | Trabalho por quadro real | Command buffers |
| --- | --- | ---: |
| render (0, `DIRECT`, 0) | 2× `cmds=4`, 1× `cmds=3`, 1× `cmds=18`, 1× `cmds=11` | 40 |
| apresentação (0, `DIRECT`, 100) | 1 EXEC curto `cmds=1` + 1 blit por apresentação; 2 apresentações/quadro real | 4 |
| cópia (1, copy, 0) | `cmds=1` + `cmds=8` + `cmds=16` | 25 |
| compute XeFG (1, compute, 100) | 2 execuções `cmds=1` submetidas em par (~0,1 ms entre si) | 2 |
| **total** | | **71** (~70,95 médio) |

Os 44 `VkCommandBuffer`s da família 0 por quadro real documentados na rodada
3 são, portanto, 40 do render + 2 por apresentação (EXEC curto + blit) ×2.
A fila de apresentação usa `stagger=0`; a fila de render usa `stagger=1`
durante toda a captura. O par de `EXEC_WORK` do compute XeFG é submetido
~0,2 ms antes do início do `cmds=11` do render em cada quadro real.

### 11.2 Duração real dos chunks e a corrida dos dois blits por quadro

No `stagger` com profundidade 2 (código de `91320`), após submeter o chunk
`i` o worker espera o valor de timeline do chunk **anterior** e só então
avança para `i+1`; a fila GPU compartilhada mantém um chunk em execução e
outro pendente. Medindo a conclusão de cada chunk pelos intervalos de espera
do worker (trace suave → alternado, em ms):

| chunk | tamanho | suave | alternado |
| --- | ---: | ---: | ---: |
| c0 (`cmd5`/lote de 5 command buffers) | 5 | 2,90 | 3,06 |
| c1 | 1 | 0,85 | 0,84 |
| c2 | 1 | 2,20 | 2,53 |
| c3 | 1 (ou 2) | 0,52 | 0,47 |
| c4 | 1 (ou 2) | 1,15 | 1,35 |
| c5 | 2 (ou ausente no 5-chunk) | 4,95 | 4,93 |
| **soma GPU aprox.** | | **12,6** | **13,2** |
| período do quadro real | | 13,21 | 13,69 |

O `cmd5`/c0 fica ~5–6% mais lento no alternado (2,90→3,06 ms), coerente com
maior sobreposição/contenção com o compute XeFG; c2 e c4 também crescem
~0,3 e ~0,2 ms. A diferença de taxa base (~72 vs ~76 FPS) vem dessa soma, não
de shader diferente.

Cada quadro real tem **dois** `BLIT_QSUB` (um por apresentação, porta de
`PRESENT_API`): um cai na espera do work `cmds=3` (o “bloco” seguinte ao
`cmds=11`) e o outro dentro do `cmds=11`, entre submissões de chunks. O que
distingue os regimes é **onde o segundo blit entra na ordem FIFO da
`VkQueue`**:

- **Suave (`S4_P7_ON_1`, 456/456):** o blit de dentro do `cmds=11` chega
  sempre entre o chunk `c2` submetido e `c3` (`idx 2→3`), ~0,25 ms depois de
  `c2` e ~0,61 ms antes de `c3` (p10–p90: prev 0,18–0,40 ms, next
  0,53–0,65 ms). Ordem GPU: `c0,c1,c2,c3...` com o blit depois de c2; o
  trabalho GPU entre os dois blits fica ~6,3–6,7 ms de cada lado.
- **Alternado (`S4_P8_ON_3`, 870 blits):** 180 dos 435 blits de dentro do
  `cmds=11` chegam **~0,08 ms antes de `c2` ser submetido** (race no fim da
  espera de `c0`: prev ~3,0 ms, next 0,08 ms); outros 255 chegam logo após
  `c2` (prev ~0,05 ms, next ~0,78 ms). Quando o blit vence a corrida e entra
  antes de `c2`, a ordem GPU vira `c0,c1,blit,c2,c3,c4,c5...`: o blit executa
  depois de c1, deixando ~9,4 ms de trabalho GPU até o próximo blit e ~4,1
  ms no intervalo seguinte; se `c2` vence, a divisão fica equilibrada.

O layer `XEFG_STAMP=1` (baixa perturbação, 2/2 alternado e 2/2 suave)
confirma a assinatura em GPU, independente do trace textual:

| Condição (`S4_P9_*`) | Intervalo GPU entre blits (top_tick, ×10 ns) | KMS std/P99 | Intervalo CPU de `vkQueueSubmit2` do blit |
| --- | --- | ---: | ---: |
| alternado (`STAMPALT_1/2`) | 9,34 / 4,51 ms, std 0,194 ms | 1,059–1,075 ms / 8,47–8,62 ms | 6,88 ms, std 0,22 ms |
| suave (`STAMPSM_1/2`) | 6,36 / 6,71 ms, std 0,023 ms | 0,296–0,302 ms / 7,03–7,06 ms | 6,55 ms, std 0,10–0,16 ms |

Ou seja: o intervalo de **submissão** do Present/blit é regular nos dois
regimes (WSI std 0,10–0,22 ms); a alternância nasce do **tempo de execução
GPU** do blit conforme sua posição relativa aos chunks do render na fila
compartilhada, e o `X11`/KMS herdam essa divisão (X11 std 2,27 ms no
alternado vs 0,73 ms no `D3` experimental). O KMS suave ainda mostra uma
alternância residual pequena ~6,3/6,8 ms (std ~0,30 ms) pela fase
180 Hz/VRR/KWin, distinta da divisão severa ~5,56/8,15 ms (std >1 ms).

### 11.3 Evento inicial, manutenção e modelo temporal

O evento de seleção de bacia na Fase 1 é a validação do `.psol`/carga de
28.883 vs 75.790 PSOs; o maintainer dinâmico é o ciclo fechado
`fase do presentador → posição FIFO do blit → divisão do trabalho GPU
entre os dois blits → tempos de conclusão dos chunks → período/fase do
quadro → próxima posição do blit`. O trace `S4_P8_ON_3` é levemente
perturbado (std 0,917 ms; divisão 6,6/7,15 ms) e mostra os dois lados da
race; o `S4_P9_STAMPALT` preserva a divisão severa do GE. Em `S4_P8_ON_2`
o trace completo produziu regime misto (std 0,763 ms); em `S4_P7_ON_1`
suave (std 0,289 ms). O ajuste de fase do Present/blit (não o valor médio)
é o que troca de bacia.

**Replay offline (eventos, não médias):** `~/xefg-cross/round4/tools/trace_replay.py`
lê `vk-trace.txt` + `wsi-*.csv` + `drm.csv`, calibra o offset do QPC do
Wine (~0,505 s em relação ao `CLOCK_MONOTONIC`; o clock do trace textual é
QPC, não monotônico) e gera `replay_events.csv`, `replay_summary.json` e um
`replay.html` (SVG) com linhas para chunks do render, submits, compute,
`PRESENT_API`/`PRESENT_KHR`, `BLIT_QSUB` e vblanks KMS. Saídas verificadas em
`~/xefg-cross/round4/replay_alt/` e `replay_smooth/`. **Modelo:**
`~/xefg-cross/round4/tools/pacing_model.py` reproduce o mapa de fase com os
tempos de serviço medidos: para `p1` (chegada do blit dentro do `cmds=11`)
antes de ~3,0–3,2 ms o blit entra antes de c2 e a divisão GPU fica
~9,4/4,1 ms; depois desse limiar entra depois de c2 e fica ~6,3–6,7 ms
(std cai de ~2,5 para ~0,2 ms). O modelo é **aberto** (tempos de serviço
constantes por regime) e serve para sensibilidade/triagem: ele indica que
aumentar a profundidade do stagger para 3 desloca a janela de inserção (e
que um gate limitado só ajuda se pegar a chegada do blit dentro da janela
de ~0,1–0,2 ms antes de c2, sem atrasar o regime suave).

### 11.4 Limites e correção da rodada 3

O trace textual completo (50–53 MB) não é neutro: 3 execuções quentes deram
1 suave, 1 mista e 1 alternada; os traces `R3_T*` da rodada 3 eram todos
suaves (KMS std 0,22–0,32 ms) e **não** devem ser citados como retrato do
regime alternado. O trace `S4_P8_ON_3` é alternado, porém moderado pela
própria instrumentação; os números severos de alternância vêm do GE original
e dos stamps de baixa perturbação. O modelo não fecha ainda a realimentação
fina de contenção XeFG/clocks/VRR/KWin nem prevê transições espontâneas
sem dados de fase; latência física input-to-photon continuou fora do escopo.
As próximas seções registram os protótipos opt-in de agendamento no clone
externo do vkd3d (Fases 3–5), sempre testados no estado quente de `.psol`.

## 12. Rodada 4 — Fases 3–5: protótipos opt-in, máquina adaptativa e pacote externo

### 12.1 Estratégias A–L no clone externo (`src-91320-proto*`)

Todos os protótipos foram construídos em clones externos do `vkd3d-proton`
`91320` + patches GE, com o **mesmo `vkd3d_build`** (`0x91320c71a02fcd80`) para
carregar o `.psol` quente; cada opção é desligada por padrão, reversível e
não toca o runtime público, o Proton/GE instalado nem perfis/jogos.

| Estratégia | Implementação / env | Resultado (triagem `SEC=6`, Hybrid7 2×) |
| --- | --- | --- |
| A — baseline | sem env (profundidade 2, threshold 16) | 6/6 alternado no GE quente (145,05–145,96 Hz; std 1,07–1,14; P99 8,35–8,48); probe P10 BASE 145,35/std 1,155 |
| B — profundidade 1 | `XEFG_VKD3D_STAGGER_DEPTH=1` | alternado pior: 143,37 Hz, std 1,414, P99 8,624 (mais esperas de CPU/GPU) |
| C — profundidade 3 | `DEPTH=3` | parcial: 3 sessões 145,53–145,80 Hz, std 0,579–0,735, P99 8,51–8,59 (mixed/smooth; não elimina cauda) |
| D — profundidade 4/5 | `DEPTH=4/5` | alternado severo: std 1,75/1,67, P99 13,1 ms (pior) |
| E — agrupamento de chunks | `XEFG_VKD3D_MERGE_THRESHOLD=8 ou 32` | sem efeito: 145,49–145,51 Hz, std 1,072–1,137, P99 8,42–8,46 |
| F — handoff cego limitado | `XEFG_VKD3D_BLIT_HANDOFF_US=100/150/200/300` | H100 parcial (std 0,589/P99 8,38); H150/200/300 suaves na triagem: H200 std 0,20–0,28/P99 7,21–7,91/7,32; H300 std 0,21–0,31/P99 7,33–7,36 |
| G — handoff preditivo (EWMA) | `HANDOFF_US=200`, `ADAPTIVE=1` | candidato simples: 8 de 9 sessões com std 0,21–0,29 ms/P99 7,21–7,46 ms; 1 outlier (std 0,382/P99 8,428); KMS sempre suave |
| H — máquina de estados com histerese | `ADAPTIVE=3` (`proto6`, entrada >=8 eventos próximos em 32, saída 256 blits sem eventos, limite 32) | **candidato principal**: quente 5/5 suave (std 0,243–0,306; P99 7,31–7,40); frio (`.psol` deletado): 1/1 suave sem engajar e **0 esperas**; varredura anterior B8/B64 (pulsos/cooldown) alternou/misturou — cooldown que desliga a correção reabre a alternância |
| I — Gate 1 / Gate 2 (rodada 3) | `XEFG_VKD3D_BLIT_GATE=1/2` | Gate 1 negativo; Gate 2 suaviza KMS sob perturbação mas bloqueia a apresentação (+~0,9 ms `Present`→submit; WSI std 1,56 ms) — referência negativa |
| J — sem stagger | `VKD3D_CONFIG=no_staggered_submit` (rodada 2) | negativo (KMS std ~1,35) |
| K — atraso de `Present`/skip-last | `XEFG_VKD3D_SKIP_LAST_WAIT`, atrasos 50–800 µs | sem correção estável (perturbação de fase/controle) |
| L — ordenação em GPU/outra fila | sem protótipo seguro | bloqueada: `queueCount=1` na família gráfica; espera de semáforo em submissão futura da mesma fila é insegura; blit cross-queue exigiria ownership/concorrência de swapchain fora do escopo pequeno |

O ponto-chave da estratégia G/F é que o blit só é adiado na thread de
apresentação, **com teto de 200 µs** (`HANDOFF_US`), quando o preditor EWMA
(duração esperada por posição/tamanho de chunk registrada pelo worker de
render) indica que o próximo chunk será submetido dentro desse teto. O log
`S4_P15_LOG5` (sessão curta, 3 s) mostrou 168 esperas: 163 terminaram quando
o chunk foi submetido (`seq_delta=1`, p50 31,9 µs) e apenas 5 bateram no teto
de 200 µs; total 8,9 ms de espera na sessão. A versão anterior com preditor
ingênuo (`last_dur`) fazia 619 esperas e 393 estouros (89,9 ms totais); a
EWMA reduziu o custo em ~10×. O KMS ficou suave em ambos os testes
(L5: 144,38 Hz, std 0,234, P99 7,283; LOGTEST: 145,73 Hz, std 0,178,
P99 7,215). No modo cego H200, a espera é aplicada sempre que o render está
ativo; por isso o modo preditivo é preferível para latência/CPU.

### 12.2 Máquina de estados adaptativa (Fase 4)

O modo `ADAPTIVE=3` monitora apenas eventos internos do vkd3d (sem KMS nem
privilégio): a classificação `near` usa `waiting`, `wait_start_ns` e a
duração EWMA esperada do alvo; o anel de 32 bits mantém a histerese. Entrada
com >=8 eventos próximos em 32 blits; saída somente após 256 blits sem
eventos próximos; limite de 32 engajamentos, após o qual a intervenção é
desligada (fallback). Em regime quente alternado o modo engajou e permaneceu
ativo (`S4_P16_M3W_1`: 1.780 linhas em `state=1`, 509 em `state=0` inicial,
475 esperas, 41,2 ms totais; KMS 145,57/std 0,243/P99 7,328). Nas 5 sessões
quentes finais (`S4_P16_M3W_1`, `S4_P17_M3W_2/3`, `S4_P18_M3W_4/5`) o
resultado foi 5/5 suave: KMS std 0,243–0,306 ms (média 0,265, sd 0,025),
P99 7,309–7,400 ms (média 7,338), KMS Hz 145,50–145,86, WSI std
0,109–0,143 ms, X11 std 0,308–0,367 ms, base 72,78–72,96 FPS; tensão,
clock, temperatura, potência e CPU ficaram dentro do ruído do baseline. Em
regime frio já suave (`.psol` deletado) o modo ficou o tempo todo em
`state=0`, com apenas 15 eventos próximos dispersos em 1.844 linhas e
**zero esperas** (`S4_P16_M3C_1`: 152,71 Hz, std 0,318/P99 7,060) — não
corrige permanentemente um regime já bom. A versão anterior com limiar
`near_count>=2` engajou brevemente no frio (`S4_P15_M3COLD_1`: 32 esperas,
1,43 ms) e foi corrigida para o limiar 8/32. A tentativa de pulsos com
cooldown (`ADAPTIVE=2`, B=8/B=64) mostrou que desligar a correção por um
bloco de blits reabre a bacia alternada (std 1,114/0,834), confirmando que o
estado suave não é absorvente sem a ordenação; a máquina deve permanecer
engajada enquanto o sinal `near` persistir.

### 12.3 Fase 5 — integração, pacote externo e rollback

A solução escolhida é o patch isolado do vkd3d-proton com o handoff preditivo
opt-in (não um fork público nem mudança em Proton/GE/XeFG/OptiScaler). O
pacote de laboratório em `~/xefg-cross/round4/phase5/` contém:
`vkd3d-handoff-opt.patch` (447 linhas de diff sobre `91320+patches`),
`d3d12core-91320-handoff-opt.dll`, `README.md`, `rollback.sh` e
`SHA256SUMS`. `rollback.sh` restaura o DLL GE original no runner
`runner-vk-exp` e valida o SHA-256 `999b482a…`; nunca toca o Proton instalado.
O candidato principal é `XEFG_VKD3D_BLIT_HANDOFF_US=200` com
`XEFG_VKD3D_BLIT_HANDOFF_ADAPTIVE=3` (máquina com histerese; o modo `1` é a
alternativa mais simples, sem histerese). O build reprodutível usa o Meson
do laboratório com `--buildtype=plain -Db_ndebug=true
-Denable_extended_emulation=true`, GCC 16 UCRT/posix e o mesmo `.psol`
quente; o patch mantém todas as opções desligadas por padrão (sem env, nada
muda).
**Limitações desta rodada:** o patch não foi testado em Windows nativo,
Wayland nativo, Gamescope, 3×, outras cenas/resoluções nem sessões
prolongadas; a taxa base quente permanece ~72,8 FPS (~145,6 FPS
apresentados), não recuperando os ~75,6–76,4 FPS/151 Hz do regime frio — o
handoff resolve a ordenação blit/chunks e a alternância de KMS, mas não
reduz a contenção gráfica/compute que alonga os chunks no estado quente. O
profiling RADV/ACO dos sete programas Hybrid7 (Fase 9), a automação de
gameplay dinâmico com análise visual (Fase 7) e a validação de latência
física input-to-photon (Fase 8) seguem pendentes e estão registradas no
HANDOFF.

## 13. Rodada 4 — Fase 6 (triagem ABBA) e Fase 8 (latência de software)

A triagem curta `SEC=6`, Hybrid7 2×, XWayland, com `.psol` quente, comparou
o baseline sem env (`proto6`, n=5: `S4_P10_BASE_1`, `S4_P16_BASE_1/2/3`,
`S4_P17_BASE_4`) com o candidato adaptativo `ADAPTIVE=3`, `HANDOFF_US=200`
(n=5: `S4_P16_M3W_1`, `S4_P17_M3W_2/3`, `S4_P18_M3W_4/5`), em ordem
intercalada; métricas por sessão em `~/xefg-cross/round4/phase6_summary.tsv`
e `phase6_mode3.tsv`:

| Métrica (média ± sd; min–max) | Baseline quente (n=5) | Candidato H=200/ADAPTIVE=3 (n=5) |
| --- | --- | --- |
| Base FPS (`timing_window`) | 72,76 ± 0,12 (72,66–73,00) | 72,85 ± 0,08 (72,78–72,96) |
| KMS Hz | 145,46 ± 0,26 (145,25–145,98) | 145,66 ± 0,14 (145,50–145,86) |
| KMS std ms | 1,059 ± 0,198 (0,663–1,176) | **0,265 ± 0,025 (0,243–0,306)** |
| KMS P99 ms | 8,462 ± 0,098 (8,284–8,579) | **7,338 ± 0,036 (7,309–7,400)** |
| KMS lag1 | −0,893 ± 0,062 | −0,769 ± 0,029 |
| KMS alt ms | ~5,56/8,14 (4/5 sessões) | ~6,9/7,0 (5/5 suaves) |
| WSI std ms | 0,120 ± 0,012 | 0,124 ± 0,014 |
| X11 std ms | 2,069 ± 0,430 | **0,351 ± 0,025** |
| GPU busy / sclk / temp / power | 99% / ~2606 MHz / 55,7 °C / 302,5 W | 99% / ~2605 MHz / 56,0 °C / 302,7 W |
| CPU busy % | 20,73 ± 0,24 | 20,80 ± 0,21 |

O baseline de 5 sessões teve 4 alternadas e 1 mista/suave parcial (std
0,663/P99 8,284); o candidato teve 5/5 suaves e manteve WSI, CPU, clocks,
temperatura e potência estatisticamente iguais ao baseline, com ganho
grande em X11 std (2,07→0,35 ms) e KMS std (1,06→0,265 ms). A taxa base não
muda (~72,8 vs 72,8 FPS) e a referência fria de `.psol` fica em 75,65–76,38
FPS (KMS std 0,217–0,318/P99 6,96–7,06), mostrando que o handoff corrige a
ordenação/alternância mas não a contenção de GPU que diferencia o regime
frio. A latência de software foi avaliada pelo log de esperas do preditor
(`S4_P15_LOGTEST`/`LOG5`): 168 esperas em sessão de 3 s, 163 através de
submissão de chunk (p50 31,9 µs), 5 no teto de 200 µs, 8,9 ms totais; o
teto por construção limita o bloqueio da thread de apresentação a 200 µs.
Não houve medida física input-to-photon; `Present`→`blit` foi proxy de
software, e o `ADAPTIVE=3` mantém uma máquina de estados com fallback por
limite de 32 engajamentos. Ficam pendentes para rodadas futuras: ABBA de
sessões longas (≥20 s), cenas dinâmicas/visuais (Fase 7), 3×/Wayland/
Gamescope/VRR (Fase 10), profiling RADV/ACO por shader (Fase 9) e a
validação física de latência.

## 14. Rodada 5 — auditoria do handoff, camadas de cache, V2 e validação prolongada

Base: `main` em `f069a2a` (sem push); laboratório independente
`~/xefg-cross/round5/` (cópia reflink de base-game/base-prefix/runner;
artefatos de `round3/`, `round4/` e `lab/` preservados). Nenhuma alteração
em Proton instalado, Stock, Hybrid7 oficial `0x1C238`, jogos/saves/prefixos/
perfis, `OptiScaler.ini`, caches originais ou KDE. Ambiente: CachyOS, KDE
Plasma Wayland, XWayland privado `:78` 2560×1440 180 Hz VRR, RX 6950 XT
(RADV NAVI21, Mesa 26.3.3), GE-Proton11-19 base (`d3d12core.dll` original
`999b482a…`, `vkd3d_build=0x91320c71a02fcd80`). Fontes externas e relatórios
detalhados: `~/xefg-cross/round5/results/`.

### 14.1 Fase 1 — revisão do handoff v1 e V2 `ADAPTIVE=4`

Auditoria estática do patch de 447 linhas da rodada 4 encontrou problemas
reais de concorrência/ciclo de vida: estáticas de processo (`sm_state`,
`sm_ring`, `sm_log*`) sem lock entre swapchains; ponteiro `target` usado
após soltar `command_queue_mutex` sem proteção de vida (UAF possível na
destruição da fila); snapshot de `waiting/wait_start/expected` sem seqlock;
`ADAPTIVE` desconhecido caindo em handoff cego; `rem=0` saturado sempre
`near`; máquina engajada podendo repetir 200 µs por apresentação com
worker parado/device lost; limite vitalício de 32 engajamentos e sem reset
por swapchain; chave de preditor de 24 bits colidível e 16 chaves sem
eviction; `FILE*` sem `fclose`. O TSan host confirmou 7 data races no modelo
v1 (`sm_ring`, `sm_state`, `sm_smooth_streak`); o teste de 36 ciclos mostrou
exatamente 32 engajamentos e depois fallback permanente; produtor parado
mostrou 200 × 200 µs = 40 ms de espera acumulada.

O teto de 200 µs do v1 é **deadline solicitado em spin-yield**, não limite
observado. Em sessão instrumentada sem carga (`runner-v1audit`, estado A):
433 esperas, p50 47,7 µs, p99 178,1 µs, máx 200,3 µs, overshoot máx 0,3 µs.
Sob 12 hogs `yes` em 24 threads: 389 esperas, 7 timeouts, p99 202,9 µs,
**máx 309,8 µs (overshoot 109,8 µs)**, 4 >10 µs e 3 >50 µs; em todas as
chamadas `SwitchToThread()` retornou `FALSE` (spin quente, ~60–180
iterações/espera no Wine). O v1 não segura lock durante o spin e não causa
deadlock; o risco é UAF do alvo e degradação por desescalonamento.

A variante V2 (`XEFG_VKD3D_BLIT_HANDOFF_ADAPTIVE=4`, DLL
`d3d12core-v2.dll` sha256 `cd1f0c32…`, build ID preservado, fonte externa
`~/xefg-cross/round5/src/src-91320-v2`) traz: estado/log/spinlock por
swapchain; canal com seqlock e atômicos; preditor EWMA+MAD+nº amostras com
chave exata `(cmds_total,chunk_idx,chunk_size)` e 32 chaves LRU; proteção de
vida `registered/users` sob `command_queue_mutex`; confiança mínima (3),
grace de atraso (200 µs), teto dinâmico opcional (`FRAME_DIV`); histerese
8/32, saída após 256 blits sem `near`, fault 8/16 → cooldown 512 →
rearme sem cota vitalícia; modos 0/1/3 mantidos (modo 3 reproduz o limite
de 32) e modo 2/desconhecido desliga (sem fallback cego). Testes host
TSan/ASan/UBSan passaram (máquina, preditor, 300.000 submits concorrentes
de canal com 3 consumidores). O V2 mantém o mesmo spin limitado por
deadline; seu deadline também pode ser estourado por desescalonamento:
CAP100 registrou uma espera de 1659 µs (overshoot 1559 µs) e
OVERDUE_US=50 registrou 2565 µs (overshoot 2315 µs) em uma espera. O V2
mitiga com grace/confiança/fault/cooldown e nunca espera com fila/alvo
fora do padrão; não é deadline de tempo real.

### 14.2 Fase 2 — camadas de cache e seleção do regime

Camadas separadas: `.psol` do jogo (12.458.648 B `9171f42c…`; 46.907 PSOs;
rebuild `cdb45cc4…` 12.456.888 B), cache global VKS4 do vkd3d no CWD
(`vkd3d-proton.cache(.write)`; 28.883 entradas/8.729.656 B com `.psol`
válido; 75.790/22.102.448 B com `.psol` frio), Mesa shader cache (snapshot
congelado de 238.316 arquivos), RADV builtins, cache XeFG
`d3d12_pso_cache_v1_1002_73a5.bin` (8.276 B, 57 hits/0 misses) e o
`shadercache/VKD3D_shader_cache` do prefixo **não usado** sem
`VKD3D_SHADER_CACHE_PATH` (permaneceu inalterado). Steam shader cache não
existe no lab. A comparação byte-a-byte dos arquivos VKS4 mostrou que as
**28.883 entradas do cache quente são um subconjunto exato do cache frio
(28.883 blobs idênticos, 0 divergências; 46.907 chaves só no frio)**.

Matriz controlada (`SEC=6`, Hybrid7 2×, `results/phase2/phase2_report.md`):

| Caso | Descrição | Resultado |
| --- | --- | --- |
| A | `.psol`/Mesa quentes, cache global frio | GE 2/2 alternado (145,48 Hz, std 1,00–1,14, P99 8,40–8,44, base 72,7); V1 2/2 suave lento (145,3, std 0,23–0,25, P99 7,25–7,33, base 72,65) |
| B | `.psol` frio, Mesa quente | GE 2/2 suave rápido (151,7–152,2 Hz, std 0,29, P99 7,01–7,07, base 76,0–76,1); V1 2/2 rápido, **0 esperas**; V1OFF 152,2 |
| F | `.psol` + cache global 28.883 + Mesa quentes | 6 runs: 4 suaves rápidos (151,9–152,7, 0 esperas V1 nos rápidos) e 2 lentos (GE alternado 144,58; V1 suave lento 145,13/P99 8,25/503 esperas); `.write` não é criado (0 PSOs novos); `pso_create_us` XeFG ~307.000→4.463 µs; startup ~22–28 s |
| FS | F + `VKD3D_CONFIG=shader_cache_sync` | curtas: 5/5 GE rápidos (152,1–152,5, std 0,29–0,35, P99 7,03–7,17), V1 0 esperas, V2OFF rápido, V2 2/2 rápido, 1 outlier V2 lento 145,34; porém em 30 s o controle GE alternou (144,73/std 1,21/P99 8,58) e FS+V2 ficou 3/5 rápido e 2/5 lento |
| H | `.psol` reconstruído `cdb45cc4…`, global frio | GE 2/2 alternado (145,65–145,73, std 1,13–1,14, base 72,84–72,88); V1 2/2 suave lento (145,2–145,5, P99 8,16–8,37) |
| D/E/I/J | Mesa frio/all cold/ignore SPIR-V/global off | ver relatório da fase em `results/phase2` e seção 14.7 |

A vantagem fria não é compilação concorrente na janela (o `cache.write`
termina 4,2–5,3 s antes da captura) nem overhead de escrita durante a
captura. O que muda é a quantidade/padrão de criação de PSOs e a fase de
inicialização: `.psol` válido + 28.883 PSOs criados (A/H) leva ao ramo
lento; `.psol` ausente + 75.790 criados (B) é rápido e estável; cache
global quente + `shader_cache_sync` aumenta muito a chance de rápido, mas
não elimina a minoria lenta (fase de escalonamento, não conteúdo de
shader).

Controles adicionais D/E/I/J: `VKD3D_CONFIG=pipeline_library_ignore_spirv`
(I) continuou alternado (145,30 Hz/std 1,135/P99 8,413), descartando o
SPIR-V armazenado no `.psol` como causa. `VKD3D_SHADER_CACHE_PATH=0`
(app-cache-only, J) partindo do `.psol` original de 12 MB produziu 4/4 GE
e 2/2 V2 rápidos suaves em 6 s (151,87–152,74 Hz, std 0,268–0,333, P99
7,014–7,090, base 75,93–76,31) e 5/5 V2 + 1 GE rápidos em 30 s (151,15–
151,87 Hz, std 0,306–0,343, P99 7,094–7,132). **Porém** o app-cache-only
faz o vkd3d regravar o `.psol` do jogo com SPIR-V completo: 1,85 GB (e
cache XeFG 454 KB; até com `pipeline_library_no_serialize_spirv` ficou
840 MB). O run seguinte com esse `.psol` regravado (`J_PERSIST_1`, J
ativo) caiu para suave lento 144,66 Hz/std 0,581/P99 7,275 (V2 engajou,
371 esperas), e sem J alternou 145,21/std 1,202/P99 8,451. Portanto J não
é solução persistente (infla caches do jogo, não usar em prefixo real);
serve como evidência causal de que o caminho de cache global/app cache do
vkd3d altera a fase de criação/serialização que seleciona o regime. D/E
(Mesa frio) ficaram parciais/pendentes por custo de compilação no
laboratório; registrar como limitação.

### 14.3 Fase 3 — pipelines efetivos

Os 28.883 blobs serializados de pipeline do cache global quente são
idênticos byte-a-byte aos do cache frio; `.psol`, DLL XeFG, cache de PSOs
XeFG, perfil `hybrid7` e máscara `0x1C238` são os mesmos em todos os runs;
os traces mostram as mesmas famílias/contagens/sequências de command
buffers (`5/1/1/1/1/2` ou `5/1/1/2/2`; 44 CBs família 0 + 27 família 1 por
quadro real). Não há evidência de shader/pipeline mais lento; a comparação
ISA ACO/SPIR-V por programa (Fase 9) ficou pendente por falta de
ferramenta de decodificação, então a conclusão é temporal, com essa
ressalva explícita.

### 14.4 Fase 4 — linha temporal quente/frio e o que o handoff realmente corrige

Reanálise dos traces (`results/phase4/trace_compare.json`):

| Métrica | Quente rápido `S4_P7_ON_1` | Frio rápido `S4_P7_ONCOLD_1` | Quente alternado `S4_P8_ON_3` |
| --- | --- | --- | --- |
| Período entre `cmds=11` | 13,128 ms | 13,178 ms | **13,763 ms** |
| Lag proxy GPU idx0/idx1/idx2/idx3 | 2,888/0,850/2,201/0,525 ms | 2,863/0,881/2,249/0,522 ms | **3,072**/0,822/**2,547**/0,483 ms |
| Duração `cmds=11` | 7,697 ms | 7,750 ms | **8,354 ms** |
| Blit interno | 450/456 após idx2 (antes idx3) | idem | **180/435 antes de idx2**; 255 depois |

Stamps de baixa perturbação (`XEFG_STAMP=1`, intervalos GPU entre submits
de blit em ms; `stamp_summary.jsonl`):

| Sessão | Regime | GPU blit médio/mediano | std | medianas alternadas | present std |
| --- | --- | --- | --- | --- | --- |
| A + V1 (`STAMP_A_V1`) | suave lento 145,08 | 6,894/6,918 | 0,393 | 6,800/6,953 | 0,123 |
| F outlier + V1 (`STAMP_F_V1`) | suave lento 145,38 | 6,871/6,906 | 0,318 | 6,756/6,935 | 0,108 |
| B GE (`STAMP_B_GE`) | rápido 152,54 | 6,576/6,656 | 0,406 | 6,393/6,707 | 0,336 |
| R4 `STAMPSM_1` | rápido 152,38 | 6,563/6,652 | 0,238 | 6,388/6,713 | 0,113 |
| R4 `STAMPALT_1` | alternado 145,13 | 6,899/6,910 | **2,112** | 9,359/4,441 | 0,214 |

O handoff elimina a divisão 9,36/4,44 ms (std GPU 2,11→0,32–0,39 ms) e
coloca os blits em ~6,89 ms, mas **não** no ramo de ~6,57 ms do regime
rápido; a diferença de ~0,32 ms/saída (≈0,64 ms/quadro real) acompanha os
chunks pesados ~0,6 ms mais longos. Logs V1 controlados (`SEC=6`): F/V1
rápido 0 esperas (`state=0` em 2.199 linhas); A/V1 lento 459 esperas/31,4
ms; B/V1 rápido 0 esperas. O handoff corrige a ordem do blit (uniformidade
KMS) mas não a fase graphics × compute XeFG que sustenta o throughput
menor. Nenhuma das intervenções testadas (caps 25–250, DIV48, OVERDUE50,
profundidades/atrasos das rodadas 3/4) recuperou 152 Hz em A.

### 14.5 Fase 5 — varredura de teto e escolha V2

Triagem `SEC=4`, estado A, V2 `ADAPTIVE=4`, padrões `MIN_SAMPLES=3/
OVERDUE=200/FRAME_DIV=0` (`results/phase5/cap_scan_summary.tsv`):

| Cap µs | Regime | KMS std / P99 | Base FPS | Esperas / timeouts | Total espera | overshoot máx |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | alternado | 1,160 / 8,451 | 72,75 | 0 | 0 | — |
| 25 | alternado | 1,148 / 8,462 | 72,85 | 31 / 19 | 0,75 ms | 1 µs |
| 50 | alternado | 0,957 / 8,507 | 72,80 | 214 / 19 | 7,15 ms | 1 µs |
| 75 | misto | 0,733 / 8,405 | 72,71 | 355 / 20 | 13,61 ms | 1 µs |
| 100 | alternado | 0,899 / 8,507 | 72,62 | 376 / 49 | 21,02 ms | **1559 µs** |
| 125 | suave | 0,281 / 7,381 | 72,95 | 286 / 0 | 11,26 ms | 0 |
| 150 | suave (cauda) | 0,483 / 8,500 | 72,64 | 280 / 30 | 18,19 ms | 1 µs |
| 175 | suave (cauda) | 0,391 / 8,318 | 72,59 | 454 / 8 | 23,35 ms | 1 µs |
| 200 | suave (cauda) | 0,306 / 8,220 | 72,97 | 276 / 7 | 19,75 ms | 1 µs |
| 250 | suave | 0,195 / 7,211 | 72,78 | 421 / 8 | 24,14 ms | 1 µs |

Follow-up `SEC=6`: 125 µs falhou em 1/3 (misto std 0,848/P99 8,46; 2/3
com 23 timeouts e P99 8,26–8,46); 200 µs deu P99 7,28 em 1/3 e 8,22–8,29
em 2/3; **250 µs deu 3/3 suaves** (std 0,195–0,291; P99 7,21–7,33; base
72,37–72,90; total espera 24–38 ms por sessão), com 4–17 timeouts; 250 µs
era pedido como controle, mas foi o ponto mais estável (P99) apesar de
maior espera acumulada. `FRAME_DIV=48` pior (std 0,416/P99 8,31, 51
aborts) e `OVERDUE_US=50` manteve P99 7,21 mas não reduziu espera
(26,9 ms) e teve overshoot de 2,3 ms. Escolha: **V2 `US=250/ADAPTIVE=4`**
com a ressalva de que 250 µs excede o orçamento antes imaginado (~200 µs)
e precisa ser reavaliado por custo de latência; V1 `US=200/ADAPTIVE=3` fica
como referência.

### 14.6 Fase 6 — 30 s e estabilidade

30 s, `WARMUP=3`, n=5 intercalado (`results/phase6/phase6_report.md`):
- A+V2 `250/ADAPTIVE=4`: 5/5 suaves; 4/5 com KMS std 0,248–0,304, P99
  7,294–7,403, base 72,31–72,52 FPS; 1/5 (`AV2_2`) entrou em cooldown de
  fault (1536 linhas em fase 2, 79 timeouts) e teve P99 8,451/base 71,90.
- FS+V2 (`.psol` + cache global + Mesa quentes + `shader_cache_sync`):
  5/5 suaves; 3/5 no ramo rápido — 151,29–151,36 Hz, base 75,67–75,69,
  KMS std 0,311–0,366, P99 7,090–7,169, WSI std 0,150–0,167 — e 2/5 no
  ramo lento suave (144,46–144,64 Hz, base 72,23–72,32, KMS std 0,246–0,248,
  P99 7,335–7,347). Nos rápidos o V2 engajou pouco (13–61 esperas, depois
  desengajou); nos lentos ficou engajado (1.740–1.791 esperas).
- Controles 30 s: Stock FS sem handoff = suave lento 145,30/std 0,283/P99
  7,317/base 72,63; Hybrid7 A GE = alternado 144,46/1,207/8,568/base 72,24;
  Hybrid7 FS GE = **alternado** 144,73/1,207/8,583/base 72,36 (mostra que
  `shader_cache_sync` sozinho não garante o ramo rápido em 30 s); V1
  `200/ADAPTIVE=3` em A = suave 144,89/std 0,335/P99 8,239/base 72,43;
  Stock+V2 em A = suave 145,15/std 0,289/P99 7,351/base 72,56; frio B GE
  = **suave rápido** 151,49/std 0,294/P99 7,082/base 75,76.
- Sensores 30 s: GPU 99%, sclk 2,57–2,61 GHz, 302–303 W, 58–60 °C, CPU
  ~16% — sem diferença relevante entre ramos. Portanto o throughput de
  ~76 FPS é do ramo de fase, não de clock/térmico.
- Metas: a uniformidade (std ~0,25–0,36 e P99 ~7,1–7,4) e o throughput
  frio (~75,7 FPS/151,3 Hz) aparecem em 3/5 sessões FS+V2, mas ainda não
  simultaneamente de forma determinística; em A o V2 garante suavidade
  (~72,4 FPS/144,9 Hz), não os 75 FPS. Estabilidade de 2 min/10 min e
  sessão de 30 min estão registradas na seção 14.12/relatório da fase.
  Controle J (`VKD3D_SHADER_CACHE_PATH=0`): ver §14.2/14.6 — rápido no
  primeiro run com `.psol` de 12 MB, mas regrava `.psol` para 1,85 GB e não
  persiste; não promover.

### 14.7 Fase 7 — gameplay dinâmico e qualidade visual

Automação isolada em XWayland privado `:78` (`~/xefg-cross/round5/lab/
dyninput.py` + `run_dynamic.sh`, Xlib/XTest + XAUTHORITY privado + `import`
ImageMagick) passou a dirigir andar (`W` + mouse), câmera lenta/rápida,
aproximação/ataque/dodge e menu Escape/pausa, com screenshots 2560×1440;
não toca a sessão principal nem saves reais. Sessões visuais (6 s,
screenshots a 1 fps): `WALK_STOCK/HYB`, `CAM_STOCK/HYB`, `COMBAT_HYB`,
`MENU_HYB`; imagens em `~/xefg-cross/round5/lab/.../shots/` e contact
sheets em `results/phase7/contact/`. Revisão visual das amostras: Clive
correndo, câmera girando, HUD/objetivos, menu de Atributos/tela de status
e transições renderizam corretamente, sem artefato grosseiro/corrupção de
HUD nas amostras. **Isso não valida ghosting/cintilação quadro-a-quadro**:
foram PNGs esparsos a 1 fps, não vídeo; revisão humana de vídeo/ROI e
outras áreas/cutscenes/partículas seguem necessárias. As capturas PNG
perturbam fortemente o pacing (KMS 133–142 Hz, std 1,4–2,8 ms, P99
13,6–20,8 ms mesmo em Stock) e não servem para avaliar cadência.

Sessão dinâmica de combate **sem screenshots** em A com V2 cap250
(`R5_P7_DYN_PACE_A_COMBAT`, 10 s): o V2 fez 323 esperas (24 timeouts),
disparou `fault`/cooldown **duas vezes** (992 linhas fase 2) e o KMS voltou
a alternar (140,36 Hz/std 1,336/P99 9,456). Portanto o handoff V2 com esses
parâmetros **não está aprovado para gameplay dinâmico**; a promoção fica
restrita a condições de bancada estáveis até revisar fault/cooldown sob
mudança de carga. Outras cenas (cutscenes, partículas intensas, transições
de história, áreas CPU/GPU-bound) não foram cobertas nesta rodada.

### 14.8 Fase 10 — FG 3× e compatibilidade Linux

FG 3× a 179 FPS sem overlap em 180 Hz (`OverrideInterpolationCount=2`,
`Overlap=off`, Hybrid7 2×→3×, XWayland privado, `SEC=6`):
`R5_P10_3X_B_GE` (frio B, GE) 178,91 Hz, KMS std 0,172, P99 6,255;
`R5_P10_3X_A_V2` (A + V2 cap250) 178,97 Hz, std 0,122, P99 6,243;
`R5_P10_3X_FS_V2` (FS + V2) 178,99 Hz, std 0,107, P99 6,183; WSI std
0,24–0,30, p50 5,55–5,56 ms, `lag1` −0,03..−0,13. O handoff não degradou
o 3× (os logs mostram V2 sem intervenção relevante no 3× naturalmente
suave), mas também não trouxe benefício; pela regra da rodada permanece
**restrito ao cenário 2× validado**. Wayland nativo (foco/teclado global
já bloqueado na rodada 4), Gamescope, VRR on/off com V2, janela/
borderless e PSO seletivo completo (frio/quente/resize/recriação/troca
de multiplicador/reset/falhas) não foram reexecutados nesta rodada; ficam
como pendências de compatibilidade Linux, sem alterar perfis ou sistema.

### 14.9 Fase 11 — integração opcional e diagnóstico

O patch/DLL V2 permanecem **externos** ao Git e ao Proton instalado
(`~/xefg-cross/round5/phase11/`, ver README/`SHA256SUMS`/`rollback.sh`).
No repositório público foi adicionada apenas integração **somente
leitura**: `tools/handoff_diag.py` + `tools/install.py --doctor` (texto e
JSON `vkd3d_handoff`), exibida também na aba Diagnóstico da GUI. O
diagnóstico valida os envs `XEFG_VKD3D_BLIT_HANDOFF_*` (modo inválido
reportado como desligado), lê o cabeçalho VKS4 de `vkd3d-proton.cache(.write)`
e compara o build `0x91320c71a02fcd80`, lista `.psol`/cache XeFG/
shadercache encontrados nos caminhos fornecidos/prefixos Steam conhecidos,
extrai o último perfil/máscara do log do OptiScaler, resume o final do log
CSV adaptativo e informa a topologia de filas como confirmação apenas em
runtime; não instala patch/DLL, não modifica Proton/jogo/caches e nunca
apaga caches. Nenhuma contribuição upstream foi preparada/publicada nesta
rodada.

### 14.10 Fase 8 — latência de software do handoff

Somente latência de software foi medida (não há medição física
input-to-photon; `Present`→submissão é proxy e o log do V2 registra a
espera adicionada antes de `vkd3d_queue_acquire` no `submit_blit`).

| Sessão (30 s, log completo ≈38 s) | Esperas / total | p50 / p95 / p99 / p99.9 / máx por espera | P99 / P99.9 por apresentação | Timeouts/aborts |
| --- | --- | --- | --- | --- |
| `AV2_1` (A normal) | 1.720 / 97,9 ms | 41 / 162 / 250 / 251 / 584 µs | 186 / 251 µs | 29 / 8 |
| `AV2_2` (fault/cooldown) | 583 / 47,6 ms | 40 / 251 / 251 / 252 / 334 µs | 250 / 251 µs | 79 / 6 |
| `AV2_3` | 1.690 / 96,8 ms | 40 / 153 / 180 / 250 / 251 µs | 159 / 203 µs | 5 / 0 |
| `AV2_4` | 1.575 / 85,1 ms | 37 / 161 / 250 / 251 / 251 µs | 172 / 251 µs | 25 / 12 |
| `AV2_5` | 1.784 / 171,2 ms | 80 / 209 / 250 / 251 / 251 µs | 226 / 251 µs | 19 / 11 |
| `HFSV2_2/3/4` (FS rápido) | 13–61 / 2,2–3,5 ms | 26–202 / até 250 µs | **0 / 140–252 µs** | 2–5 / 3–13 |
| `HFSV2_1/5` (FS lento) | 1.740–1.791 / 114,6–137,2 ms | 41–48 / 168–177 / 203–208 / 250–251 / 251 µs | 177–185 / 236–250 µs | 6–7 / 3–8 |
| `STAB10_FS_V2` (10 min rápido) | **64 / 5,19 ms** | 39 / 250 / 251 / 251 / 251 µs | **0 / 0** | 5 / 12 |
| `STAB2_AV2` (2 min A) | 6.128 / 469,9 ms | 49 / 172 / 195 / 247 / 251 µs | 179 / 221 µs | 7 / 0 |
| `STAB2_FS_V2` (2 min lento) | 5.946 / 418,5 ms | 40 / 186 / 250 / 251 / **3.235** µs | 196 / 251 µs | 120 / 10 |

- Em A normal, o V2 cap250 gasta ~2,2–4,5 ms de espera por segundo
  (≈1,4–1,8 mil esperas em ~5,5 mil apresentações); o p99 por apresentação
  fica 159–226 µs, muito abaixo do Gate 2 da rodada 3 (bloqueio p50
  ~0,53 ms/p95 ~1,72 ms no caminho Present→submit, WSI std 1,56).
- Em FS rápido o custo é desprezível (13–61 esperas/2–3 ms em 38 s; 64
  esperas/5,2 ms em 10 min); em FS lento é ~3–3,6 ms/s. WSI std manteve
  0,12–0,17 ms e KMS P99 ~7,29–7,40 (A) ou 7,09–7,20 (FS rápido).
- Overshoot: maioria 0–1 µs; casos isolados por desescalonamento:
  584 µs (AV2_1), 334 µs (AV2_2), 3.235 µs (STAB2_FS_V2, 1 evento). O V2
  não é deadline rígido; o fault/cooldown existe para limitar repetição.
- Limitação: `AV2_2` mostrou que o fault/cooldown pode piorar P99/base
  (8,451/71,90) ao desligar a correção; latência física input-to-photon não
  foi medida e não é declarada validada.

### 14.11 Fase 9 — profiling RADV/ACO (parcial/pendente)

Não foi obtido profiling ISA/contadores confiável dos sete programas
Hybrid7 nesta rodada: o ambiente não tem `rgp`, `sqtt`/`umr` ou `perf`;
`RADV_DEBUG=shaderstats` já havia gerado ~25 MB/52k blocos em ~4 min na
rodada 2 sem mapeamento confiável por camada/despacho. Permanecem não
medidos VGPR/SGPR/LDS/scratch/spills/ocupação/wave32/banda/energia por
programa. O que foi preservado/verificado: os 7 programas oficiais e a
máscara `0x1C238` não foram alterados; o perfil efetivo e a execução
oficial Hybrid7 foram confirmados nos logs; sem evidência de shader
diferente entre regimes (Fase 3). Propor variante de shader sem ISA/
contadores violaria a regra de não alterar shaders sem evidência; fica
como trabalho futuro com ferramenta de captura adequada.

### 14.12 Estabilidade 2 min / 10 min / 30 min (Fase 6)

- `STAB10_FS_V2` (FS + V2 cap250, 10 min, 180 Hz): **rápido suave o tempo
  todo** — KMS 151,21 Hz, std 0,366 ms, P99 7,196 ms, lag1 −0,922, WSI
  std 0,122 ms, base 75,61 FPS, X11 std 0,368 ms. Em 20 bins de 30 s, std
  0,331–0,395 ms e média 6,58–6,63 ms sem tendência; VRAM 10,7488–10,7490 GB
  (estável), GPU 99% (97–99%), sclk média 2.573 GHz, 302,4 W médios, 59→65
  °C, CPU 16,67%; V2 com 64 esperas/5,19 ms totais e 0 faltas. Sem
  degradação, vazamento ou mudança de regime em 10 min.
- `STAB2_FS_V2` (2 min): lento suave 144,46 Hz/std 0,266/P99 7,366, base
  72,24 FPS, WSI std 0,153; 5.946 esperas/418,5 ms, 1 overshoot de 3,2 ms,
  120 timeouts, sem fault (estável no ramo lento).
- `STAB2_AV2` (2 min A): suave 144,60 Hz/std 0,268/P99 7,370, base 72,30,
  6.128 esperas/469,9 ms, 7 timeouts, sem fault; bins estáveis.
- 30 s já mostrou 3/5 rápidos e 2/5 lentos em FS+V2 (e um run `AV2_2` com
  fault/cooldown); a 10 min rápida confirma que, quando o ramo rápido é
  selecionado, ele permanece estável e sem vazamento. Sinapse: o problema
  restante é **seleção determinística do ramo** (3/5 em 30 s, 1/1 em 10
  min, 2 min caiu no lento), não degradação do ramo escolhido.
- Sessão de **30 min** não foi executada nesta rodada (pendente).
