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
