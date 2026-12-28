# Roadmap Linux-first — XeFG RDNA 2

Estado consolidado em **27/12/2026**. Este arquivo é o ponto de retomada
persistente; detalhes operacionais ficam nos documentos irmãos e em
[`docs/rdna2/`](../rdna2/).

## Como ler os estados

- **Implementado:** código presente e revisado nesta árvore.
- **Compilado:** compilação ou verificação de sintaxe executada nesta árvore.
- **Validado em laboratório:** teste Linux isolado, sem jogo ou sem build PE novo.
- **Validado em jogo:** execução física registrada em FFXVI na RX 6950 XT.
- **Experimental:** opt-in explícito, fora do padrão.
- **Bloqueado:** depende de componente externo, hardware ou autorização.
- **Pendente:** ainda não iniciado ou sem evidência suficiente.

## Fases

| Fase | Escopo | Estado | Evidência / pendência |
| --- | --- | --- | --- |
| 0 | Reconciliação do histórico, roadmap e ferramentas de laboratório | **Validado em laboratório** | `tools/present/` integrado; replay do pacote da fase 1 aprovado; história de builds separada em [BENCHMARKS.md](BENCHMARKS.md). |
| 1 | Pacing Linux, espera do Streamline e assimetria real/gerado | **Medido em jogo; residual do Hybrid7 aberto** | Build real `fe4f1b4cc999`: `Overlap=aftercapture` em 2× continua sendo o único ganho robusto (Stock +7,4% base/KMS std −83% para 0,306 ms; Hybrid7 +5,5%/−35% para 1,128 ms). Rodada 2: a alternância residual do Hybrid7 pleno vem de o compute terminar (~2,9 ms) antes do lote gráfico concorrente (~3,07 ms), expondo uma corrida de ordem de ~0,1 ms entre o blit de apresentação e o lote do jogo na fila gráfica única; a variante só-Flow (`XEFG_WMMA_LAYER_OFF=unet`) fica em 0,22–0,34 ms mas não preserva os sete despachos. 3× 179 sem overlap segue em 0,116–0,126 ms; aftercapture piora 3× e quebra 3× auto. `XEFG_VK_GENERATED_BIAS_US` continua inerte no D3D12/vkd3d. |
| 2 | Backend Vulkan e interoperação | **Implementado; rota D3D12/vkd3d validada em jogo** | `VulkanHost` ignora DXVK/VKD3D; FFXVI usa D3D12 DP4a/Hybrid7 via vkd3d-proton (`1002:73A5`). Rodada 2 mapeou a topologia: família 0 com 1 fila gráfica e família 1 com 4 filas compute/transfer; há concorrência real (XeFG ~2,9–3,3 ms sobreposto ao lote gráfico ~2,8–3,1 ms, GPU 99%). Modos de apresentação forçados, `VKD3D_SWAPCHAIN_LATENCY_FRAMES/IMAGES`, `no_staggered_submit` e atraso de início do compute não melhoraram; sem título com host Vulkan nativo. |
| 3 | Especialização RDNA 2 | **Validado em jogo; instrumentação parcial** | Hybrid7 oficial `0x1C238` e Stock preservados; 3× confirma `0x0001C238`/`0x00000238`. Rodada 2: 44 despachos por `XeFG::Execute` (28 mapeados + 16 Stock internos); os sete programas oficiais continuam executando. `XEFG_RDNA2_SELECTIVE_PSO=1` confirmou 12 tentativas e ~140 ms/129 ms de criação (2×/3×). A duração individual confiável por despacho e o mapeamento VGPR/SGPR/LDS ainda dependem de profiler RADV/ACO; timestamps D3D12 atuais são ruidosos por despacho. |
| 4 | Memória e sincronização | **Investigado; opt-in sem ganho** | Cache de progresso da fence privada (`XEFG_RDNA2_FENCE_CACHE=1`) testado em jogo 2×: 3 acertos em ~3.765 leituras, sem mudança mensurável; testes ASan/UBSan passam. Nenhuma alteração de ordem, blit ou barreira; não promover. A corrida de ordem do blit de apresentação foi identificada, mas reordenar/remover barreiras sem prova de dependências não foi feito. |
| 5 | Proton, Wine, RADV, KDE/Wayland | **Validado em jogo em XWayland; cobertura dinâmica pendente** | CachyOS kernel `7.4.0-6-cachyos`, Mesa RADV `26.3.3`, GE-Proton11-19, KWin Wayland; XWayland em tela cheia (VRR) e janela. Rodada 2 testou `VKD3D_SWAPCHAIN_PRESENT_MODE` (0/1/3 reais), latência/imagens, `no_staggered_submit`, delays em layer e marcadores de apresentação; nenhum eliminou a alternância do Hybrid7. Cenas dinâmicas (combate, cutscenes, menus, partículas), Wayland nativo e Gamescope permanecem pendentes. |
| 6 | Instalador e doctor | **Implementado; validado em laboratório** | `install.sh`, `tools/install.py`, `tools/verify_install.py`; transações, lock, rollback, relatório sanitizado, `--doctor/--status/--list-games/--list-profiles/--json`. Rodada 2: `--doctor` lê somente leitura `Overlap`, multiplicador derivado, `VulkanPresentMode` e backend de apresentação, e emite `presentation_policy` com recomendações/fallback seguro, sem escrever no INI nem aplicar limites automáticos. `pacing_lab.py` aceita `--overlap` e limites 3× 174–180, rejeita `aftercapture` em 3×. |
| 7 | Interface gráfica KDE | **MVP implementado; testado headless** | `gui/` em Qt 6/QML/Kirigami reutiliza `tools/install.py --json`, detecta jogos Steam/Faugus, mostra ambiente/perfis/pacing e ações confirmadas. Rodada 2 atualizou textos e comandos de pacing (2× aftercapture experimental; 3× 179 sem overlap; limitações do bias e modos forçados). Falta revisão visual em sessão KDE real e acessibilidade; smoke headless permanece pendente de reexecução nesta rodada. |
| 8 | Build e distribuição | **Cross-build PE validado; empacotamento local validado** | DLL/ASI PE32+ x64 reais `fe4f1b4cc999` (25/25 exports da DLL e 2/2 do ASI via `CheckExports.py`), executados em FFXVI em cópias isoladas; `tools/package-linux.py` + `makepkg` locais validados. Binários, dados MFG e capturas ficam fora do Git e não são publicados. |

## Evidências do build real (27/12/2026)

1. **Build e validação PE:** cross-build Linux→PE x64 do commit `fe4f1b4`
   gerou `dlssg_to_xefg_intel_is_better.dll`
   (`1f146441…`, 3.470.848 bytes) e `dlssg_to_xefg_loader.asi`
   (`7a5c986d…`, 536.576 bytes), PE32+ x86-64, imports esperados, 25/25 e
   2/2 exports conferidos. A DLL/ASI foram injetadas em cópias reflink
   isoladas do FFXVI e do prefixo; originais intactos.
2. **Matriz em jogo:** 32 sessões válidas no build `fe4f1b4cc999` em FFXVI
   (Três Juncos, RX 6950 XT, RADV, KWin Wayland, XWayland privado,
   2560×1440/180 Hz, GE-Proton11-19), com `programs_build` matching, saída
   limpa, zero erros/falhas e `hybrid7_pair_observed=true` no 3×. Os números
   completos, medianas, P99/P99.9, VRAM, potência e limitações estão em
   [BENCHMARKS.md](BENCHMARKS.md).
3. **2×:** Hybrid7 68,02 FPS base (136,03 saída) vs Stock 67,44 (134,88);
   ambos mantêm a alternância KMS conhecida (~5,56/9,4 ms, desvio ~1,8 ms,
   `lag1` ≈ −0,995), sem regressão de estabilidade. VRR desligado em janela
   trava o KMS em 180 Hz, mas o WSI mantém desvio ~0,16 ms e X11 alterna.
4. **3×:** 174 e 177 reproduzem o histórico (desvio 0,334 e 0,218 ms). A
   varredura nova 178/179/180 mostra 179 como melhor uniformidade local
   (desvio 0,122 ms, P99 6,150 ms, máximo 7,304 ms) e 180 com eventos raros
   de ~9 ms; o efeito se repete em Stock. O candidato de 179 FPS não é
   aplicado automaticamente.
5. **Experimentos negativos/opt-in:** `XEFG_RDNA2_SELECTIVE_PSO=1` reduz a
   criação inicial de PSOs 28→12 (~60–70% menos tempo) sem alterar o regime;
   `XEFG_RDNA2_FENCE_CACHE=1` teve 3 acertos em ~3.765 leituras, sem ganho;
   `XEFG_VK_GENERATED_BIAS_US=0/1000/2000/3000` não gerou log de pacer nem
   mudou métricas, confirmando que é inerte no caminho D3D12/vkd3d do FFXVI.
   As três opções permanecem experimentais/desligadas.
6. **Histórico da fase 1:** o replay do pacote anterior (`14` janelas,
   `40.759` apresentações, `18.035` grupos completos) foi reproduzido pelo
   `check.py` em extração descartável; a espera antes do LocalPresent foi
   localizada no `sl.dlss_g.dll` (`presentFrame`, QPC + `Sleep(1)` + spin de
   até 2 ms); a conclusão GPU calibrada reproduziu a alternância KMS. Ver
   [FRAME_PACING.md](FRAME_PACING.md).
7. **Fila gráfica única e `Overlap=aftercapture` (27/12/2026, rodada
   seguinte):** captura multi-fila confirmou a família gráfica 0 com uma fila
   (`queueCount=1`) e `XeFG::Execute` na família compute 1 (~2,1 ms/gerado),
   com a fila gráfica 82,8% ocupada e lacunas de ~2,25 ms sem overlap. Com
   `[FrameGen] Overlap=aftercapture` (OptiScaler b1efe62b, só em cópias), a
   fila gráfica foi a 94,2–96,1% e as lacunas a ~0,31–0,36 ms. ABBA 2× com
   n=3 por braço: Stock base 67,47→72,43 FPS (+7,4%), KMS desvio 1,831→0,306
   ms (−83%), P99 9,490→7,396 ms; Hybrid7 68,48→72,22 FPS (+5,5%), desvio
   1,732→1,128 ms (−35%), P99 9,365→8,522 ms, mantendo alternância VRR
   residual (5,56/8,2 ms). Em janela o ganho se manteve (+6,1%/+8,0%). Em 3×
   a 179 FPS não houve ganho e o desvio piorou (0,116→0,140 ms Hybrid7;
   0,121→0,166 ms Stock); em 3× automático o após-captura quebra a relação 3×.
   As 27 sessões aftercapture tiveram saída limpa, zero erros e zero falhas;
   a verificação visual por capturas não viu quadros pretos/corrupção de HUD,
   mas não houve análise quadro a quadro com câmera em movimento nem medida
   física de latência. Detalhes completos e limites em
   [BENCHMARKS.md](BENCHMARKS.md) e [FRAME_PACING.md](FRAME_PACING.md).

8. **Rodada 2 (27/12/2026):** causa residual do Hybrid7 2× localizada na
   disputa de ordem do blit de apresentação (~0,1 ms) na fila gráfica única,
   exposta quando o compute Hybrid7 (~2,9 ms) termina antes do lote gráfico
   concorrente (~3,07 ms); Stock/só-Flow ficam suaves (KMS std 0,22–0,34 ms)
   mas só-Flow não preserva os sete despachos. `XeFG::Execute` tem 44
   despachos (28 mapeados + 16 Stock internos); timestamps por despacho via
   vkd3d/RADV são ruidosos e exigem profiler de baixo nível. Modos de
   apresentação forçados (0/1/3), `VKD3D_SWAPCHAIN_LATENCY_FRAMES/IMAGES`,
   `no_staggered_submit`, atrasos de compute/blit em layer e paridade não
   eliminaram a alternância; um outlier 75,9 FPS/0,368 ms não se reproduziu.
   O `--doctor` ganhou `presentation_policy` somente leitura (multiplicador,
   overlap, modo Vulkan, backend, fallback seguro) e o `pacing_lab.py`
   passou a gerar variantes isoladas com `--overlap` e 3× 174–180 (rejeita
   aftercapture em 3×). PSO seletivo revalidado (12 tentativas, ~140/129 ms).
   Latência de software proxy: aftercapture Hybrid7 ~3,32 ms mediano do
   Present à conclusão GPU do blit vs ~3,81 ms sem overlap; latência física
   input-to-photon continua não medida.

9. **Rodada 3 (27/12/2026):** reconstrução D3D12→vkd3d→Vulkan com trace
   externo mostrou fila de render (`DIRECT`, família 0, prioridade 0) e fila
   de apresentação (`DIRECT`, família 0, prioridade 100) compartilhando a
   mesma `vkd3d_queue`/`VkQueue`; o vkd3d ativa stagger na fila de render
   (chunks de até 5 ms, espera de GPU entre eles) e o blit/Present pode ser
   inserido entre chunks. A alternância é um regime bistável: o mesmo binário
   GE ficou 10 de 11 sessões em ~143–145 Hz/base ~72 FPS/KMS std 0,6–1,4 ms e
   uma vez em 151,76 Hz/base 75,8 FPS/KMS std 0,28 ms; builds do mesmo fonte
   (GCC/Clang/llvm-mingw/flags GE) ficaram suaves (149,8–152,6 Hz/base
   74,4–76,2 FPS), sem mudança de comandos GPU/quadro (44 `VkCommandBuffer`s
   na família 0). A diferença de taxa base decorre do regime (contenção de
   `cmd5` com o compute), não dos shaders. Perturbação opt-in de 500 µs por
   chunk + skip-last reproduziu o alternado (143,95 Hz/base 71,7/KMS std
   1,387 ms). Gate 2 (blit espera próximo chunk do render por variável de
   condição) restaurou KMS suave em 144,46 Hz/base 71,9/KMS std 0,115 ms/P99
   7,19 ms, mas custou +~0,9 ms medianos no `Present`→submit do blit (p95
   1,80 ms), esperas de até 2,2 ms e intervalos de `vkQueuePresentKHR`
   alternados; não foi promovido. Gate 1, `SKIP_LAST_WAIT` isolado, atrasos de
   `Present` 50–800 µs e variações de compilador/flags não corrigiram de forma
   estável. O próximo passo é refinar o agendamento para ordenar em GPU sem
   bloquear a apresentação, mantendo os sete despachos `0x1C238` e sem trocar
   Proton/driver do usuário; o patch/DLL de trace fica no laboratório externo
   `~/xefg-cross/round3/`. Detalhes em [FRAME_PACING.md](FRAME_PACING.md) §9 e
   [BENCHMARKS.md](BENCHMARKS.md).

10. **Rodada 4 — Fase 1 (em andamento):** resolvida a diferença GE × rebuilds:
    o valor `vkd3d_build` nos blobs de PSO e a validação do `.psol` do jogo
    (`ffxvi_b96bc3fb.psol`) determinam se o prefixo carrega o pipeline library
    quente; builds sem `.git` caíam no fallback `0x12345678` e por isso
    ficavam suaves apenas no primeiro run (`.psol` rejeitado/regravado). Com
    `.psol` quente, GE, GCC 14 msvcrt/win32, GCC 16 UCRT/posix e upstream
    `91320` coincidem em 145–146 Hz/KMS std ~1,0–1,19 ms/alternado;
    apagando o `.psol`, o próprio GE fica suave em 151–153 Hz, mas a execução
    seguinte volta ao alternado. Cache XeFG isolado não muda o regime.
    Trace textual completo perturba o regime (1 suave/1 mista/1 alternada em
    3 runs); `VKD3D_DEBUG=info` e layer stamp preservam o alternado. Próximo
    passo: Fase 2 (replay/modelo temporal dos traces controlados) e, depois,
    protótipos de agendamento testados no estado **quente**, sem depender de
    trocar build ID ou limpar cache. Detalhes em [FRAME_PACING.md](FRAME_PACING.md)
    §10 e [BENCHMARKS.md](BENCHMARKS.md).

11. **Rodada 4 — Fases 2–5 (em andamento):** contabilidade fechada (11 =
    `5/1/1/1/1/2` ou `5/1/1/2/2`; zero divergências por fila/TID; 44 CBs
    família 0 = 40 render + 4 apresentação; 27 família 1 = 25 cópia + 2
    compute XeFG; total 71). O segundo blit do quadro entra no `cmds=11`:
    suave sempre após c2 (450/456), alternado 180/435 ~0,08 ms antes de c2;
    stamps mostram intervalos GPU do blit 9,34/4,51 ms (std 0,194) no
    alternado vs 6,36/6,71 ms (std 0,023) no suave, com submits CPU
    regulares. Replay/HTML e modelo de fase ficam em
    `~/xefg-cross/round4/tools/`; modelo indica limiar ~3,0–3,2 ms. Entre
    os protótipos A–L, profundidade 1/4/5, threshold 8/32, sem stagger,
    Gate 1 e atrasos foram negativos; profundidade 3 ficou parcial
    (std 0,58–0,74/P99 8,5–8,6); Gate 2 bloqueia a apresentação. O handoff
    limitado a 200 µs na thread de apresentação com preditor EWMA
    (por posição/tamanho de chunk) foi positivo: `ADAPTIVE=1` 8/9 sessões
    std 0,21–0,29/P99 7,21–7,46 (1 outlier 8,43); `ADAPTIVE=3` com histerese
    8/32, saída 256 blits, limite 32 engajamentos e fallback foi 5/5
    suave no quente (KMS std 0,265±0,025, P99 7,338±0,036, WSI std 0,124,
    X11 std 0,351, base 72,85 FPS) e não engajou no frio (0 esperas,
    sem falso engajamento). Log de esperas: 168 esperas em 3 s, 163 resolvidas
    na submissão do chunk (p50 31,9 µs), 5 no teto, 8,9 ms totais. Patch
    opt-in de 447 linhas, DLL, README, `SHA256SUMS` e rollback em
    `~/xefg-cross/round4/phase5/`, fora do Git; dry-run aplica limpo e não
    toca o Proton instalado. Limitações: taxa base quente ~72,8 FPS (~145,7
    Hz) abaixo do regime frio (~76,0 FPS/152 Hz) e da meta ~75/150; P99
    ~7,34 ms; não testado em 3×, Wayland nativo, Gamescope, Windows, outras
    cenas/resoluções, sessões longas, gameplay dinâmico/visual (Fase 7),
    profiling RADV/ACO (Fase 9) ou latência física input-to-photon (Fase 8);
    ABBA longo (≥20 s) e Fase 10 seguem pendentes. Detalhes em
    `docs/linux/FRAME_PACING.md` §10–§13 e `BENCHMARKS.md`.

12. **Rodada 5 (27/12/2026, em andamento):** auditoria do v1 (TSan 7 data
    races; UAF potencial; teto 200 µs não é deadline observado: máx
    309,8 µs sob 12 hogs; `SwitchToThread` FALSE no Wine; cota vitalícia de
    32; snapshot sem seqlock) e V2 `ADAPTIVE=4` em clone externo com DLL
    `cd1f0c32…` (seqlock, `users/registered`, EWMA+MAD+32 chaves,
    confiança/grace, fault/cooldown/rearme), TSan/ASan/UBSan PASS. Camadas
    de cache separadas: cache global VKS4 quente é subconjunto idêntico do
    frio (28.883 blobs, 0 diff); A (psol/global frio) alterna 145,5 Hz;
    B (psol frio) é rápido 151,7–152,4 Hz/base 76,0 (5/5); cache global
    quente + `VKD3D_CONFIG=shader_cache_sync` elevou o curto para 9/10
    rápidos, mas em 30 s o resultado ainda é 3/5 rápidos (FS+V2: base
    75,67–75,69, KMS std 0,311–0,366, P99 7,090–7,169) e 2/5 lentos suaves
    (144,5 Hz/base 72,2–72,3); A+V2 250/ADAPTIVE=4 ficou 5/5 suave, 4/5 com
    P99 7,294–7,403 e base 72,3–72,5, mas 1/5 entrou em fault/cooldown
    (P99 8,451/base 71,90). Controles I/J: `pipeline_library_ignore_spirv`
    seguiu alternado; `VKD3D_SHADER_CACHE_PATH=0` (app-cache-only) deu
    4/4 GE + 2/2 V2 rápidos em 6 s e 5/5 V2 + 1 GE em 30 s (151,15–151,87
    Hz/std 0,306–0,343/P99 7,094–7,132), mas **regrava o `.psol` para
    1,85 GB** (840 MB com `no_serialize_spirv`) e o run seguinte com o
    `.psol` regravado voltou ao lento/alternado — evidência causal
    transiente, não solução persistente; não usar em prefixos reais.
    Varredura de teto: ≤100 µs alternado/misto,
    125 µs 1/3 misto, 200 µs P99 8,2–8,3 em 2/3, 250 µs 3/3 suave
    (std 0,195–0,291/P99 7,21–7,33; 24–38 ms de espera/sessão); DIV48/
    OVERDUE50 sem ganho. Linha temporal/stamps: handoff elimina 9,36/4,44 ms
    do alternado (std GPU 2,11→0,32–0,39) mas mantém ~6,89 ms vs ~6,57 ms do
    regime rápido; corrige ordem, não a fase graphics×compute. 3× 179 sem
    overlap: 178,91–178,99 Hz, std 0,107–0,172, P99 6,18–6,26 (V2 não
    prejudicou; sem benefício, restrito a 2×). Fase 7: automação XWayland
    privada com Xlib/XTest + screenshots funciona (andar/câmera/combate/
    menu; amostras sem artefato grosseiro; sem validação de ghosting em
    vídeo); capturas perturbam pacing; combate dinâmico sem screenshots
    fez V2 cap250 disparar 2 faults/cooldown e reabrir alternância
    (140,36 Hz/std 1,336/P99 9,456) — V2 não aprovado para gameplay
    dinâmico. Estabilidade: 10 min FS+V2 no ramo rápido = 151,21 Hz/std
    0,366/P99 7,196/WSI std 0,122/base 75,61, bins de 30 s estáveis, VRAM
    constante, 64 esperas/5,19 ms, 0 faltas; 2 min A+V2 e 2 min FS+V2 lento
    estáveis (72,3–72,24 FPS); 30 min não executado. Latência de software
    A+V2: 1.575–1.784 esperas/85–171 ms por ~38 s, p99 por apresentação
    159–226 µs (Gate 2 ~10× pior); física não medida. `tools/handoff_diag.py`
    + doctor/GUI diagnosticam env, cache, build e log sem escrita. Limites:
    throughput rápido + uniforme ainda não determinístico em cache quente;
    em A não recupera 75 FPS; ISA ACO/SPIR-V, latência física, sessão
    30 min, D/E com Mesa frio, Wayland nativo/Gamescope/PSO seletivo
    permanecem em aberto. Detalhes em [FRAME_PACING.md](FRAME_PACING.md) §14
    e [BENCHMARKS.md](BENCHMARKS.md).

## Próximos passos técnicos

1. Refinar o agendamento para tornar absorvente o regime suave do vkd3d
   (Hybrid7 pleno, sete despachos `0x1C238`) em 2× sem bloquear a apresentação
   nem adicionar latência: ordenar em GPU ou proteger a submissão do blit sem
   segurar `vkQueuePresentKHR`; o gate 2 externo provou que o KMS estabiliza
   (std 0,115 ms) mas custou ~0,9 ms no caminho de apresentação. Validar em
   Stock, 3× e cenas dinâmicas, e medir latência física input-to-photon. A
   variante só-Flow é apenas experimental.
2. Validar `Overlap=aftercapture` em 2× em cenas dinâmicas (câmera lenta/rápida,
   combate, cutscenes, menus, partículas) com ABBA controlado e análise quadro
   a quadro de artefatos; medir latência física e testar Wayland nativo/Gamescope.
3. Obter profiling RADV/ACO de baixo nível por despacho Hybrid7 (VGPR/SGPR/LDS,
   cache/banda, ocupação de waves) e estudar variantes internas dos shaders sem
   alterar silenciosamente a máscara oficial; manter referência original.
4. Validar `FramerateLimit=179` (3×, 180 Hz, sem overlap) em outras cenas,
   cargas, resoluções e taxas de atualização; manter 177 como valor histórico e
   não aplicar 179 automaticamente nem combinar com aftercapture.
5. Consolidar PSO seletivo (frio/quente, resize, troca 2×↔3×, reset de
   dispositivo, shaders desconhecidos); manter `FENCE_CACHE` desligado.
6. Exercitar `XEFG_VK_GENERATED_BIAS_US` apenas em host Vulkan nativo;
   continuar integração/instalação/GUI (revisão visual em Plasma real,
   acessibilidade) e cobertura de outras RX 6000.
## Artefatos e limites

- O laboratório privado anterior contém capturas, logs e clones; nada disso
  entra no Git nem é necessário para executar os testes públicos.
- Resultados de hardware valem para FFXVI, RX 6950 XT, RADV, CachyOS e as
  configurações registradas; outras GPUs RX 6000 têm apenas cobertura de
  política até validação física.
- Não há promessa de ganho de FPS, latência ou qualidade sem nova medição.
