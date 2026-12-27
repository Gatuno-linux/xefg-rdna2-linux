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

## 3. Alternativas já avaliadas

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

O experimento de aquisição antecipada e seus detalhes estão no laboratório
externo (`vkd3d-3.2-early.patch`), fora do runtime público.

## 4. Controlador experimental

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

## 5. Ferramentas de análise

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

## 6. Limitações

- O CRTC mede vblank; não identifica pixels, latência de entrada, descarte
  individual ou tempo de scanout direto.
- `do_select` identifica o ponto de espera observado pelo kernel, não sozinho
  a função; a atribuição aqui vem do código do plugin e da correlação de
  tempos.
- A calibração de GPU tem desvio e pares incompletos; os números de conclusão
  são uma aproximação calibrada, não timestamps de display.
- A instrumentação adiciona custo; comparações entre execuções devem usar a
  mesma instrumentação e ordem A/B ou ABBA.
