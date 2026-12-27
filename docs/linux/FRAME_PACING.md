# Frame pacing Linux — FFXVI 2×/3× na RX 6950 XT

Este documento consolida a fase 1. Ele separa **fato medido**, **leitura de
binário/documentação** e **hipótese experimental**. O ambiente de referência
é CachyOS, RX 6950 XT (RADV), KWin Wayland com XWayland privado, 2560×1440 a
180 Hz, GE-Proton11-19 e FFXVI em Três Juncos. Os identificadores de CRTC e
conector são históricos; o código não os fixa.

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
