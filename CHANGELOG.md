# Changelog

## 1.0 (pkg `1.0.0-2` — correção de integridade `divergent_content` no mesmo build)

- **Correção de segurança em `tools/install.py` (`classify_transition`):** quando o `build_id` válido do estado instalado e do manifesto candidato são iguais mas o conjunto de arquivos gerenciados diverge em caminho, tamanho ou SHA-256, a transição agora retorna sempre `divergent_content` (bloqueando `install`, `update`, `repair`, `--yes`, `--non-interactive` e `--adopt-existing`), mesmo quando a versão candidata é numericamente superior (ex.: `1.0-rc3 → 1.0.0` com o mesmo `rc3rx6950`). Dois `build_id` ausentes ou inválidos nunca são mais tratados como iguais.
- **Correção no `--dry-run` de adoção parcial (`_run_action`):** ao simular `--install --adopt-existing` sobre subconjunto parcial de arquivos idênticos, as linhas do plano agora são derivadas diretamente sem reutilizar `plan_actions("update", ...)` com `build_id` coincidente.
- **Regressão M14:** nova suíte `tests/distribution/test_m14_divergent_content.py` cobrindo hash divergente de mesmo tamanho, tamanho divergente, caminho adicionado/removido/renomeado, `files` como lista e `_by_path`, payloads sintéticos consistentes e preservação dos fluxos `identical`, `downgrade`, `upgrade`, `rollback` e reparo de arquivo ausente. Nenhuma alteração em `src/`, shaders, `Stock`, `Hybrid7` (`0x1C238`) ou no runtime congelado `1.0-rc3` (`rc3rx6950`).

## 1.0 (RX 6950 XT Personal Edition — ferramentas 1.0.0, runtime congelado 1.0-rc3 / rc3rx6950)

- **Reparo transacional sem perda de dados (P0-A):** `tools/install.py` substituiu a limpeza prévia destrutiva de `--install --repair` pelo planejador único `build_repair_plan()` e por journal durável v2 (`applying` → `committed`), com prova de propriedade por SHA-256, recusa de hardlinks/symlinks/arquivos modificados manualmente, preservação de snapshots anteriores de rollback e diretórios desconhecidos em `.xefg-rdna2/`, e recuperação idempotente compatível com journals v1.
- **Proteção contra downgrade silencioso e ordenação estrita de versões (P0-B):** novo comparador `parse_content_version()`/`compare_content_versions()` e classificador único `classify_transition()` consumido por CLI, `--inspect-target --json`, `--dry-run` e GUI — bloqueando downgrades (`1.0-rc3 → 1.0-rc2`, `1.0.0 → 1.0-rc3`), build diferente na mesma versão, conteúdo divergente e edição incompatível, mantendo a atualização de empacotamento `1.0.rc3-1 → 1.0.0-1` idempotente sobre o runtime congelado `rc3rx6950` e preservando o rollback explícito por snapshot local.
- **Guarda TOCTOU e pós-verificação na GUI:** `--expected-state-fingerprint` em `tools/install.py` e `gui/src/backend.{h,cpp}` impede aplicar uma confirmação quando o destino mudou após a prévia; `gui/src/backend.cpp` só anuncia sucesso final de instalação/atualização/reparo após `--verify` passar; `gui/qml/Main.qml` exibe a separação clara `1.0 (ferramentas 1.0.0)` vs runtime instalado e consome os motivos do classificador de transição sem comparar versões em QML.
- **Empacotamento Arch/CachyOS `1.0.0-1`:** `tools/package-linux.py` (`pkgver=1.0.0`, `vercmp 1.0.0-1 1.0.rc3-1 > 0`, sem `epoch`/`replaces`/`provides`/`conflicts`) e `packaging/xefg-rdna2-rx6950xt-gui.desktop` atualizados para `1.0`.
- **Suíte de provas e documentação:** nova suíte `tests/distribution/test_m13_transactional_and_versions.py` cobrindo failpoints pré/pós-commit, `SIGKILL`, `ENOSPC`, journal corrompido, hardlinks, TOCTOU e matriz bidirecional de versões; guia consolidado em `docs/rdna2/PERSONAL_EDITION_1_0.md`. Nenhuma alteração em `src/`, shaders, `Stock` ou `Hybrid7` (`0x1C238`).

## 1.0-rc1 (RX 6950 XT Personal Edition — ferramentas 0.2.0-rdna2, manifesto v1)

- Edição pessoal local, instalável e reversível sobre o runtime PE32+ congelado da fase M5 (`m5rx6950b`, sem alterações em `src/`, shaders, ABI, Stock ou Hybrid7 `0x1C238`).
- `packaging/manifest.schema.json` e `tools/install.py`: suporte a IDs de edição pessoal (`m5rx6950b`), metadados opcionais `edition`/`provenance`, persistência em `state.json`, resolução `source="deps"` para programas externos locais e recomendação pessoal somente leitura (RX 6950 XT / RADV / CachyOS KDE Wayland nativo / 3× / 179 / `Overlap=auto`).
- Novo utilitário offline `tools/build_personal_edition.py` para montar e verificar o kit privado `rx6950xt-personal-1.0-rc1-kit` sem redistribuir os 668 programas externos restritos.
- `tools/package-linux.py --edition personal-rx6950xt` e `packaging/xefg-rdna2-rx6950xt-gui.desktop`: pacote Arch local separado (`xefg-rdna2-rx6950xt-personal`, `pkgver=1.0.rc1`) sem `replaces`/`provides` do pacote genérico.
- GUI (`gui/qml/Main.qml`): exibição somente leitura da edição pessoal e diferenças frente à recomendação.
- Documentação em `docs/rdna2/PERSONAL_EDITION_RC1.md` e testes em `tests/distribution/test_personal_edition.py`.
 — XeFG RDNA 2 Linux/Proton

## Unreleased · 2026-12-27 — rodada 5: auditoria, caches, V2 e validação prolongada

- **Fase 1 — auditoria do handoff v1:** identificadas corridas de dados nas
  estáticas de processo (`sm_ring`/`sm_state`/`sm_smooth_streak`, 7 data
  races TSan no modelo), risco de UAF do alvo após soltar o mutex, snapshot
  de espera sem seqlock, modo inválido em handoff cego, `rem=0` sempre
  `near`, cota vitalícia de 32 engajamentos e log sem `fclose`. O teto de
  200 µs é deadline solicitado: p99 178 µs/máx 200,3 µs sem carga;
  sob 12 hogs, máx 309,8 µs (overshoot 109,8 µs; 4 >10 µs, 3 >50 µs);
  `SwitchToThread()` retornou FALSE no Wine (spin quente). Criado V2
  `ADAPTIVE=4` (seqlock, `users/registered`, EWMA+MAD+32 chaves, confiança/
  grace, fault/cooldown/rearme por swapchain, sem cota vitalícia, sem lock
  durante espera), DLL `cd1f0c32…`, build ID preservado; TSan/ASan/UBSan
  PASS, incluindo 300.000 submits concorrentes e modo 3 legado com limite
  de 32 reproduzido. V2 também observou overshoot de 1,5–2,3 ms por
  desescalonamento em esperas isoladas.
- **Fase 2 — caches:** camadas separadas (`.psol`, cache global VKS4 no
  CWD, Mesa, RADV builtins, XeFG pso cache, `shadercache` do prefixo não
  usado, Steam ausente no lab). Cache global quente (28.883 entradas,
  8.729.656 B) é subconjunto idêntico byte-a-byte do frio (75.790 entradas,
  22.102.448 B; 0 divergências). A (`.psol`/Mesa quentes, global frio):
  GE alternado 2/2 (145,48 Hz/std 1,00–1,14/P99 8,40–8,44); H (`.psol`
  reconstruído): alternado 2/2. B (`.psol` frio, 75.790 PSOs): suave
  rápido 5/5 (151,7–152,4 Hz, std 0,28–0,30, P99 7,01–7,07, base
  75,9–76,2; V1 0 esperas). F (cache global quente, 0 `.write` novo):
  4/6 rápidos e 2/6 lentos; FS (`VKD3D_CONFIG=shader_cache_sync`): curto
  9/10 rápidos, mas em 30 s 3/5 rápidos e controle FS GE alternou
  (144,73/std 1,207/P99 8,58). Controle I (`pipeline_library_ignore_spirv`)
  seguiu alternado; J (`VKD3D_SHADER_CACHE_PATH=0`/app-cache-only) deu
  4/4 GE + 2/2 V2 rápidos em 6 s e 5/5 V2 + 1 GE em 30 s (151,15–151,87 Hz,
  std 0,306–0,343, P99 7,094–7,132), **mas regrava o `.psol` para 1,85 GB**
  (840 MB com `no_serialize_spirv`) e o run seguinte com esse `.psol` voltou
  ao lento/alternado (J_PERSIST 144,66/std 0,581; sem J 145,21/std 1,202).
  É evidência causal transiente, não solução persistente; não usar em
  prefixos reais. Trabalho de cache termina 4,2–5,3 s antes da captura; a
  vantagem não é compilação concorrente.
- **Fase 3/4 — pipelines e linha temporal:** sem evidência de shader/PSO
  efetivo diferente (blobs idênticos, perfil/máscara/mesmos 44+27 CBs);
  ISA ACO pendente. Rápido vs alternado: período 13,13 vs 13,76 ms; chunks
  pesados 2,89/2,20 vs 3,07/2,55 ms; blit interno após idx2 em 450/456 vs
  antes em 180/435. Stamps GPU: handoff lento ~6,89 ms std 0,32–0,39;
  rápido ~6,56–6,58 ms; alternado 9,36/4,44 ms std 2,11. Handoff V1
  corrige ordem/KMS (F 0 esperas/2.199 linhas; A 459 esperas/31,4 ms) mas
  não corrige a fase graphics×compute que mantém ~6,9 ms.
- **Fase 5 — V2/caps:** varredura 0–250 µs em A; ≤100 µs alternado/misto,
  125 µs 1/3 misto, 200 µs P99 8,2–8,3 em 2/3; **250 µs 3/3 suave**
  (std 0,195–0,291, P99 7,21–7,33, base 72,4–72,9, espera 24–38 ms/sessão);
  `FRAME_DIV=48`/`OVERDUE_US=50` não melhoraram. Candidato V2
  `US=250/ADAPTIVE=4`.
- **Fase 6 — 30 s:** A+V2 5/5 suaves (4/5 std 0,248–0,304/P99 7,294–7,403/
  base 72,3–72,5; 1/5 fault/cooldown P99 8,451/base 71,90); FS+V2 5/5
  suaves, 3/5 rápidos (151,3 Hz/base 75,67–75,69/std 0,31–0,37/P99 7,09–
  7,17) e 2/5 lentos suaves (144,5–144,6/base 72,2–72,3). Controles:
  Stock FS 145,30/std 0,283/P99 7,317/base 72,63; Hybrid7 A GE alternado
  144,46/1,207/8,568; Hybrid7 FS GE alternado 144,73/1,207/8,583; V1 A
  144,89/std 0,335/P99 8,239; Stock+V2 A 145,15/std 0,289/P99 7,351; frio B
  151,49/std 0,294/P99 7,082/base 75,76. GPU 99%, ~2,6 GHz, ~303 W,
  58–60 °C; diferença é fase de escalonamento, não clock.
- **Fase 7 — gameplay dinâmico/visual:** automação isolada XWayland privado
  `:78` com Xlib/XTest (`dyninput.py`/`run_dynamic.sh`) cobriu andar, câmera,
  aproximação/ataque/dodge e menu Escape/pausa, com screenshots 2560×1440 e
  contact sheets; amostras de Stock/Hybrid7/V2 sem artefato grosseiro ou
  corrupção de HUD/menu. Capturas PNG a 1 fps perturbam o pacing (133–142 Hz,
  std 1,4–2,8 ms) e não validam ghosting/cintilação em vídeo. Combate
  dinâmico sem screenshots em A com V2 cap250 fez 323 esperas, 2 faltas/
  cooldown (992 linhas) e reabriu alternância (140,36 Hz/std 1,336/P99
  9,456): **handoff não aprovado para gameplay dinâmico** com os parâmetros
  atuais.
- **Fase 10 — 3×:** 179 FPS sem overlap: frio B GE 178,91 Hz/std 0,172/P99
  6,255; A+V2 178,97/std 0,122/P99 6,243; FS+V2 178,99/std 0,107/P99 6,183
  — sem regressão, sem benefício; handoff permanece restrito ao 2× validado.
  Wayland nativo, Gamescope, VRR on/off com V2, janela/borderless e PSO
  seletivo completo seguem pendentes.
- **Diagnóstico/integração opcional:** `tools/handoff_diag.py` e
  `tools/install.py --doctor` passam a reportar, somente leitura, modo V2/
  validade de env, cabeçalho VKS4/build, camadas de cache encontradas,
  perfil/máscara do log do jogo, log adaptativo recente e
  compatibilidade/topologia esperada; campo `vkd3d_handoff` no JSON e
  linha no diagnóstico da GUI. Nenhum patch/DLL é instalado ou aplicado.
- **Estabilidade/latência de software:** 10 min FS+V2 no ramo rápido:
  151,21 Hz/std 0,366/P99 7,196/WSI std 0,122/base 75,61/X11 std 0,368,
  20 bins de 30 s sem tendência, VRAM 10,7488–10,7490 GB, 302,4 W,
  59→65 °C, CPU 16,67%, 64 esperas/5,19 ms totais, 0 faltas; 2 min A+V2
  144,60/std 0,268/P99 7,370/base 72,30 (6.128 esperas/469,9 ms); 2 min
  FS+V2 lento 144,46/std 0,266/P99 7,366/base 72,24 (5.946 esperas/418,5
  ms, 1 overshoot de 3,2 ms). Fase 8 (software): A+V2 30 s com 1.575–1.784
  esperas/85–171 ms, p99 por apresentação 159–226 µs/p99.9 203–251 µs;
  FS rápido 13–61 esperas/2,2–3,5 ms; Gate 2 anterior bloqueava ~10× mais;
  latência física input-to-photon não medida.
- **Limites/pendências:** throughput rápido + uniforme simultâneos ainda
  não garantidos em cache quente (3/5 FS+V2; 2/5 lentos suaves; 2 min caiu
  no lento; 10 min ficou rápido); em A o V2 uniformiza (~72,4 FPS/145 Hz)
  mas não recupera 75 FPS; metas ideais de std <0,25 ms não atingidas de
  forma consistente; Fases 8 (latência física), 9 (ISA/VGPR/etc.), D/E com
  Mesa frio, 30 min de estabilidade e Wayland nativo/Gamescope/PSO completo
  seguem parciais/pendentes e documentadas.

## Unreleased · 2026-12-27 — rodada 4 (em andamento): Fases 2–5, handoff preditivo

- **Fase 2:** contabilidade fechada por fila/TID (11 command buffers =
  `5/1/1/1/1/2` ou `5/1/1/2/2`, soma sempre igual, zero divergências; 44
  command buffers família 0/quadro real = 40 render + 4 apresentação; 27
  família 1 = 25 cópia + 2 compute XeFG; 71 total). O blit interno do
  `cmds=11` cai após c2 no suave (450/456; prev 0,25 ms/next 0,61 ms) e em
  180/435 quadros ~0,08 ms antes de c2 no alternado, criando a ordem
  `c0,c1,blit,c2...` que separa os intervalos GPU do blit em 9,34/4,51 ms
  (stamp std 0,194) vs 6,36/6,71 ms (std 0,023) no suave; submits CPU
  regulares (std 0,10–0,22 ms). Duração aprox. dos chunks (suave→alternado):
  c0 2,90→3,06; c1 0,85→0,84; c2 2,20→2,53; c3 0,52→0,47; c4 1,15→1,35;
  c5 4,95→4,93 ms. Criados replay HTML/SVG+CSV+JSON e modelo de fase
  calibrado em `~/xefg-cross/round4/tools/{trace_replay,pacing_model}.py`
  (saídas `replay_alt/`, `replay_smooth/`), mostrando o limiar de fase em
  ~3,0–3,2 ms. Corrigida a atribuição da rodada 3: os traces `R3_T*` eram
  suaves (std 0,22–0,32) e não retratam o alternado.
- **Fases 3–4:** protótipos A–L no clone externo do vkd3d com build ID match
  e `.psol` quente: baseline alternado 6/6; profundidade 1/4/5, threshold
  8/32, sem stagger, Gate 1 e atrasos negativos; profundidade 3 parcial
  (std 0,58–0,74/P99 8,5–8,6); Gate 2 bloqueia apresentação (+~0,9 ms/WSI
  std 1,56). O handoff limitado (`XEFG_VKD3D_BLIT_HANDOFF_US=200`) na thread
  de apresentação com preditor EWMA por posição/tamanho de chunk e máquina
  de estados (`ADAPTIVE=3`: histerese 8/32, saída 256 blits, limite 32
  engajamentos, fallback) deu 5/5 sessões quentes suaves: KMS std
  0,265±0,025 ms (0,243–0,306), P99 7,338±0,036 ms (7,309–7,400), base
  72,85±0,08 FPS, WSI std 0,124±0,014 ms (baseline 0,120), X11 std
  0,351±0,025 ms (baseline 2,069); GPU 99%, ~2,6 GHz, 56 °C, ~303 W, CPU
  ~20,8%, sem regressão. No regime frio já suave (`.psol` deletado) não
  engajou e fez 0 esperas. Log de esperas: 168 esperas em 3 s, 163
  resolvidas na submissão do chunk (p50 31,9 µs), 5 no teto de 200 µs,
  8,9 ms totais (vs 89,9 ms/619 esperas do preditor ingênuo).
- **Fase 5:** integração escolhida como patch isolado opt-in de vkd3d-proton
  (447 linhas sobre `91320+patches`), com patch, DLL, README, `SHA256SUMS` e
  `rollback.sh` em `~/xefg-cross/round4/phase5/`, fora do Git; dry-run aplica
  limpo, todas as opções desligadas por padrão, rollback restaura o DLL GE
  `999b482a…` no runner de laboratório sem tocar o Proton instalado. Não é
  fork público nem alteração de Proton/GE/XeFG/OptiScaler.
- **Limites/pendências:** a taxa base quente permanece ~72,8 FPS (~145,7 Hz
  apresentados) vs ~76,0 FPS/152 Hz no regime frio e meta ~75/150; P99 KMS
  ~7,34 ms (meta ≤~7,2); triagem `SEC=6` intercalada n=5 (não ABBA longo
  ≥20 s); Fase 7 (gameplay dinâmico/visual), Fase 8 física, Fase 9
  (profiling RADV/ACO) e Fase 10 (3×/Wayland/Gamescope/VRR/PSO) pendentes.
  Documentação em `FRAME_PACING.md` §10–§13, `BENCHMARKS.md`, `ROADMAP.md`,
  `CHANGELOG.md`, `HANDOFF.md`; nenhuma alteração de runtime público.

## Unreleased · 2026-12-27 — rodada 4 (em andamento): Fase 1, `vkd3d_build` e `.psol`

- Causa da diferença GE × builds locais isolada no laboratório externo: o
  binário GE (`999b482a…`) tem `vkd3d_build=0x91320c71a02fcd80` e valida o
  pipeline library do jogo (`ffxvi_b96bc3fb.psol`); rebuilds feitos de
  árvores sem `.git` caíram no fallback `0x12345678`/`"301000"` e rejeitaram
  o `.psol`, criando 75.790 PSOs por sessão em vez de 28.883 (cache.write
  22.102.448 vs 8.729.656 bytes). A carga de PSO termina 3,4–3,8 s antes da
  captura.
- Evidência controlada: com `.psol` quente, GE (6/6), rebuild GCC 14-win32
  (3/3), GCC 16 UCRT/posix (2/2) e upstream `91320` (2/2) alternam
  (~145–146 Hz, KMS std ~1,0–1,19 ms); deletando o `.psol`, o GE original
  fica suave (3/3, 151,24–152,61 Hz, std 0,217–0,321 ms). Apagar o cache PSO
  do XeFG não altera o regime. A suavidade do primeiro run não persiste: o
  `.psol` regravado faz a execução seguinte voltar ao alternado, tanto no GE
  quanto no rebuild. Compilador/CRT/layout não são causais.
- Instrumentação: `VKD3D_DEBUG=info` e layer `XEFG_STAMP=1` preservam o
  alternado (2/2 e 1/1); trace textual completo (`XEFG_VK_TRACE`) perturbou
  em 3 execuções (1 suave, 1 mista, 1 alternada). Os traces `R3_T*` da rodada
  3 eram suaves (std 0,22–0,32) e não representam o alternado; novos traces
  controlados foram gravados em `S4_P8_STAMP_*`/`S4_P9_STAMP*` e
  `S4_P8_ON_3`/`S4_P7_ON_1`.
- Documentação: `docs/linux/FRAME_PACING.md` §10, `BENCHMARKS.md`,
  `ROADMAP.md`, `HANDOFF.md` e este changelog. Nenhuma alteração de runtime
  público, perfil, jogo, prefixo original, driver ou Proton instalado; artefatos
  e DLLs de controle em `~/xefg-cross/round4/`, fora do Git.

## Unreleased · 2026-12-27 — rodada 3: topologia D3D12/vkd3d, bistabilidade e protótipo de gate

- Investigação externa (laboratório, sem alterar o runtime público) com trace
  no `vkd3d-proton` v3.2 e layer com TID Linux reconstruiu a submissão do
  FFXVI: fila de render (`DIRECT`, família 0, prioridade 0, ~5
  `ExecuteCommandLists`/quadro real, 44 `VkCommandBuffer`s na família 0 por
  quadro), fila de apresentação/swapchain (`DIRECT`, família 0, prioridade
  100, 1 EXEC curto + Present) e fila compute do XeFG (família 1,
  prioridade 100). O vkd3d ativa stagger na fila de render (25.390 submissões,
  chunks 5/1/1/1/2 em um `ExecuteCommandLists` de 11 command buffers, com
  espera de GPU entre chunks) porque as duas filas `DIRECT` compartilham a
  única `VkQueue` gráfica (`queueCount=1`).
- Regime alternado documentado com o binário GE do prefixo: ~143,4–144,9 Hz,
  base ~71,5–72,1 FPS, KMS std 0,62–1,39 ms, intervalos GPU do blit
  ~4,4/9,5 ms; o mesmo binário entrou espontaneamente uma vez no regime suave
  (151,76 Hz, base 75,8 FPS, KMS std 0,28 ms) e builds do fonte v3.2
  (GCC/Clang/llvm-mingw, ndebug, flags GE) ficaram suaves em 149,8–152,6 Hz
  (base 74,4–76,2 FPS), com a mesma contagem de comandos GPU por quadro. A
  diferença de ~4,5% na taxa base é consequência do regime de escalonamento
  (contenção de `cmd5` com o compute), não dos shaders Hybrid7; a atribuição
  anterior de causa exclusiva ao Hybrid7 foi refinada para seleção de fase.
- Controles/protótipo: perturbação opt-in de 500 µs por chunk na fila de
  render + `SKIP_LAST_WAIT=1` reproduziu o alternado (143,95 Hz, base 71,7 FPS,
  KMS std 1,387 ms, lag1 −0,994); `SKIP_LAST_WAIT` isolado ficou suave
  (152,23 Hz/base 75,8 FPS, std 0,424 ms); atrasos de Present 50–800 µs e
  variações de compilador/flags não corrigiram de forma estável. Gate 1 não
  corrigiu; gate 2 (blit espera próximo chunk do render por variável de
  condição) restaurou KMS suave em 144,46 Hz/base 71,9 FPS/KMS std 0,115 ms/
  P99 7,188 ms, mas adicionou ~0,9 ms mediano (p95 ~1,8 ms) entre Present e
  submit do blit e intervalos de `vkQueuePresentKHR` alternados (WSI std
  1,56 ms); não é promovido e não altera INI/perfis/Proton.
- Documentação: `docs/linux/FRAME_PACING.md` (§9), `BENCHMARKS.md`,
  `ROADMAP.md`, `HANDOFF.md` e este changelog. Artefatos/patch/DLL de trace
  ficam no laboratório externo (`~/xefg-cross/round3/`), fora do Git; nenhuma
  mudança de runtime público foi feita nesta rodada.

## Unreleased · 2026-12-27 — rodada 2: alternância residual Hybrid7, topologia de filas e política de apresentação

- Investigação da alternância residual do Hybrid7 2× com `Overlap=aftercapture`:
  captura multi-fila e marcadores de apresentação mostraram intervalos GPU de
  blit alternando ~4,5/9,5 ms (KMS 5,56/8,2–8,5 ms; 5,56 ms = 180 Hz) contra
  ~6,4–7,0 ms no Stock/só-Flow; a causa é a disputa de ordem de ~0,1 ms entre
  o blit de apresentação e o lote gráfico concorrente na fila gráfica única,
  exposta quando o compute Hybrid7 (~2,9 ms) termina antes do lote gráfico
  (~3,07 ms). A variante só-Flow (`XEFG_WMMA_LAYER_OFF=unet`) fica em
  0,22–0,34 ms, mas não preserva os sete despachos `0x1C238`.
- Instrumentação de despachos ampliada em `DispatchGraphDumper`/`wmma_route`:
  `XEFG_DISPATCH_DUMP_RESOURCES=0` evita o custo dos hooks de descritores,
  `XEFG_DISPATCH_DUMP_BARRIER=1` adiciona barreira antes do timestamp final e
  as rotas Stock agora também registram os 44 despachos por `XeFG::Execute`
  (28 mapeados + 16 Stock internos). Os timestamps individuais via
  vkd3d/RADV mostraram-se ruidosos; o total do lote continua estável.
- Controles negativos registrados: modos Vulkan 0/1/3, latência/imagens da
  swapchain, `no_staggered_submit`, atraso de compute/blit em layer, limites
  de taxa e atraso por paridade não eliminaram a alternância; um outlier de
  75,9 FPS/0,368 ms não se reproduziu. Latência de software proxy medida
  (aftercapture Hybrid7 ~3,32 ms vs ~3,81 ms sem overlap), sem validar
  latência física.
- `tools/install.py --doctor`: política somente leitura `presentation_policy`
  com backend, multiplicador de FG derivado, overlap e modo Vulkan, regras
  para 2×/3×, aviso de incompatibilidade de aftercapture em 3× e fallback
  seguro; testes de distribuição ampliados.
- `tools/present/pacing_lab.py`: `--overlap auto|off|aftercapture` (rejeita
  aftercapture em 3×) e limites 3× 174–180; testes atualizados. GUI QML e
  `gui/README.md` atualizados para 2× aftercapture experimental e 3× 179 sem
  overlap; `docs/linux/` (FRAME_PACING, BENCHMARKS, ROADMAP, INSTALLATION) e
  HANDOFF atualizados.

## Unreleased · 2026-12-27 — fila gráfica única e `Overlap=aftercapture` em 2×

- Causa imediata da alternância 2× refinada com captura multi-fila: a família
  gráfica 0 tem uma única fila (`queueCount=1`) que serializa o render do jogo
  e os blits de swapchain; `XeFG::Execute` roda na família compute 1. Sem
  overlap a fila gráfica ficou 82,8% ocupada com lacunas de ~2,25 ms.
- Solução experimental em 2×: `[FrameGen] Overlap=aftercapture` do OptiScaler
  (b1efe62b, já presente no build de teste), aplicado somente em cópias
  isoladas de `OptiScaler.ini`; nenhum perfil original foi editado. ABBA com
  n=3 por braço: Stock base 67,47→72,43 FPS (+7,4%) e KMS desvio
  1,831→0,306 ms (−83%); Hybrid7 68,48→72,22 FPS (+5,5%) e desvio
  1,732→1,128 ms (−35%, mantendo alternância VRR residual). Janela confirmou
  o ganho (+6,1%/+8,0%); em 3× a 179 FPS não houve ganho e o desvio piorou;
  em 3× automático a relação 3× quebra. 27 sessões aftercapture com saída
  limpa, zero erros e zero falhas.
- Testes negativos de atraso de apresentação no vkd3d experimental
  (síncrono no Present, callback e thread por apresentação) e de limites de
  taxa combinados ao aftercapture foram descartados.
- `--doctor` do instalador passou a exibir, somente leitura, o valor de
  `[FrameGen] Overlap` encontrado no `OptiScaler.ini` (campo
  `framegen_overlap` no JSON), sem modificar o arquivo; teste dedicado cobre
  leitura, seção correta, comentário e ausência de escritas.
- Documentação atualizada em `docs/linux/FRAME_PACING.md`, `BENCHMARKS.md`,
  `ROADMAP.md`, `INSTALLATION.md` e `HANDOFF.md`.

## Unreleased · 2026-12-27 — build PE real e matriz em FFXVI (Linux/Proton)

- Recuperados do laboratório e consolidados em `fe4f1b4`: rastreamento
  Triplet/pair do Hybrid7 3× com log reduzido, pré-filtragem de PSOs seletivos
  por tamanho/digest, cache opt-in de progresso da fence privada
  (`XEFG_RDNA2_FENCE_CACHE=1`), margem adaptativa do timer de espera do host
  (`XEFG_HOST_SPIN_US=auto`) e testes ASan/UBSan de triplet/seleção de PSO.
- Cross-build PE x64 real do commit `fe4f1b4` gerado fora do Git e validado
  com `CheckExports.py` (25/25 exports da DLL, 2/2 do ASI), PE32+ x86-64,
  imports esperados e hashes registrados no HANDOFF.
- Execução física em FFXVI (Três Juncos, RX 6950 XT, RADV, KWin Wayland,
  XWayland privado, 180 Hz, GE-Proton11-19) em 32 sessões válidas com cópias
  reflink isoladas: Hybrid7 2× 68,02 FPS base vs Stock 67,44 (+0,85%), mesma
  alternância KMS; 3× confirmou o par `0x1C238`/`0x238` e a varredura
  174–180 identificou 179 FPS como melhor candidato local (desvio KMS
  0,122 ms, P99 6,150 ms, máximo 7,304 ms) sem aplicação automática.
- Experimentos: `XEFG_RDNA2_SELECTIVE_PSO=1` reduziu PSOs 28→12 e o tempo de
  criação ~60–70% mantendo os sete despachos; `XEFG_RDNA2_FENCE_CACHE=1`
  teve 3 acertos em ~3.765 leituras, sem ganho; `XEFG_VK_GENERATED_BIAS_US`
  em 0–3000 µs foi inerte no caminho D3D12/vkd3d do FFXVI. As três opções
  permanecem experimentais/desligadas.
- Documentação atualizada em `docs/linux/` (benchmarks, frame pacing, roadmap,
  runtime, RDNA 2, Vulkan, sincronização, KWin/Wayland, compatibilidade e
  troubleshooting) e README; binários, payload MFG e capturas permanecem fora
  do Git e não foram publicados.

## Unreleased · 2026-12-27 — descoberta de jogos e pacote local Linux

- Adicionado `--list-games` ao instalador/doctor (somente leitura): descobre
  jogos instalados via `appmanifest_*.acf` do Steam e `games.json` do Faugus,
  associa o OptiScaler presente no jogo e sanitiza caminhos; não lê saves nem
  prefixos. Suporta `--json` e relatório.
- GUI KDE (`gui/`) agora lista os jogos detectados e preenche a raiz
  OptiScaler ao selecionar um jogo com OptiScaler; smoke test headless
  confirmou `doctor=1 profiles=1 games=1 export=1`.
- Adicionados `packaging/xefg-rdna2-gui.desktop`, ícone SVG e
  `tools/package-linux.py`, que gera archive reproduzível de `git archive HEAD`,
  `PKGBUILD` e `SHA256SUMS` e, com `--build`, compila o pacote Arch/CachyOS
  local com wrappers, desktop/ícone e árvore de ferramentas/documentação.
  Nenhum payload externo é incluído e nada é publicado.
- Validação local com `makepkg`: pacote `xefg-rdna2-linux 0.2.0.rdna2-1`
  gerado em diretório temporário; archive reproduzível em duas execuções;
  `desktop-file-validate`, `bash -n` dos wrappers e inspeção de conteúdo
  aprovados. Cross-build PE continua bloqueado pela ausência de MSVC/xwin.

## Unreleased · 2026-12-27 — fase 1, ferramentas de apresentação e documentação Linux-first

- Integrou `tools/present/` (camada de instrumentação, análise de cadeia,
  memória, filas, timestamps, aquisição antecipada e custo de apresentação)
  com `cadence.py` para comparar entrada de Present, conclusão GPU calibrada e
  KMS; testes de política/laboratório passam no `audit-linux.sh quick`.
- Registrou a investigação da espera anterior ao `LocalPresent`: loop de prazo
  do pacer proprietário em `sl.dlss_g.dll` (`presentFrame`), com QPC,
  `timeBeginPeriod(1)`, `Sleep(1)` e spin final de até 2 ms; o `do_select`
  observado é compatível com a tradução de `Sleep` pelo Wine.
- Documentou a assimetria de conclusão GPU (~2 ms entre real e gerado) como
  explicação quantitativa da alternância 2× observada no KMS, preservando as
  ressalvas de calibração e instrumentação.
- Adicionou opção experimental desligada por padrão
  `XEFG_VK_GENERATED_BIAS_US` ao `PresentPacer` Vulkan, limitada a metade de
  um passo e testada em política com ASan/UBSan; sem build PE novo nem teste
  em jogo nesta rodada.
- Ampliou o instalador/doctor com `--detect`, `--diagnose`, `--status`,
  `--list-profiles`, `--export-report` e `--json`, com testes de somente
  leitura, estado degradado e sanitização.
- Criou a documentação persistente em `docs/linux/`: arquitetura, roadmap,
  runtime, backend Vulkan, RDNA 2, Proton, RADV, KWin/Wayland, frame pacing,
  memória, sincronização, benchmarks, instalação, troubleshooting,
  compatibilidade e release.
- Adicionou MVP nativo de GUI em `gui/` (Qt 6/QML com Kirigami/tema KDE):
  diagnóstico, status/verify, instalação/update/rollback/uninstall com
  confirmação, perfis, recomendações de pacing 2×/3×, exportação JSON
  sanitizada, PT-BR/inglês; compilado com CMake/Ninja e aprovado em smoke
  test headless, sem revisão visual em Plasma nem build PE novo.

## Unreleased · 2026-12-17 — native Windows 11 validation

- Record native Windows 11 Pro 26H2 validation of the public Windows x64 `v0.2.0-rdna2` build (`fa83858f7f87`, payload provider DLL `323f481b…`) in Final Fantasy XVI 1.03 (D3D12, 2560×1440, 3× FG, model 16) on the RX 6950 XT (`1002:73a5`, driver 32.0.21045.35002, unmodified `libxess_fg.dll` 1.3.1.78, OptiScaler 10.0.0-dev `d5d0bb91`): Stock, Auto, explicit Hybrid7 and `XEFG_RDNA2_DOT4=0` fallback sessions passed with the expected `effective_profile`/`fallback_reason`, `execute_success=true`, `warn=0`, `fail=0` and clean exit.
- Update `README.md`, `docs/rdna2/WINDOWS.md` and `docs/rdna2/COMPATIBILITY.md` to replace statements that native Windows gameplay was unvalidated with the scoped reference-configuration validation, exact log evidence, scope and limitations.
- Document the local experimental reconstruction evaluation (`h_reuse` in I1 + original in I2, local builds not distributed): bit-exactness (51 expanded cases + fuzz; 20 in-game events, 60 comparisons of 58,982,400 active bytes = 3,538,944,000 bytes, zero differences), paired GPU timing (mixed pair 659.68 → 646.90 µs, −1.94%, 6/6 cycles), RGP/SPM (8 valid of 14 captures) and ABBA FPS (4×120 s; original 167.875/167.600 vs mixed 175.358/166.708 presented FPS; tie). The original build remains recommended; experimental DLL/DXIL stayed local and was not added to Git or the release payload.

## 0.2.0-rdna2 · local candidate

- Enable experimental Hybrid7 automatically for selected discrete Navi 21–24 RX 6000 IDs under Wine/Proton when runtime eligibility checks pass; keep Stock opt-out/fallback and accept `hybrid7-experimental` as an explicit override alias.
- Keep WMMA active in Stock when `XEFG_RDNA2_DOT4=0` and report actual Wave32/Wave64 replacement dispatches in `used_dot4`.
- Preserve RX 6950 XT Auto, INI, live toggle and explicit Stock. Keep the fixed seven-layer Wave32 mask.
- Update launcher, menu, installer diagnostics, versioned packages and policy tests.
- Review the bilingual README and docs, add the step-by-step experimental Windows x64 guide (`docs/rdna2/WINDOWS.md`) with PowerShell commands, native-Windows GPU behavior, log checks and rollback, and publish `v0.2.0-rdna2` with verified release assets.
- Hardware validation on additional adapters remains pending.


## 2026-12-16 — Distribution architecture, installer and redistribution audit (0.1.0-rdna2)

- Added a sanitized public distribution audit (`docs/rdna2/DISTRIBUTION-AUDIT.md`),
  component dependency register (`docs/rdna2/DEPENDENCIES.md`,
  `packaging/components.json`, `packaging/manifest.schema.json`), chosen hybrid
  strategy (`docs/rdna2/DISTRIBUTION.md`), installation/troubleshooting/
  compatibility guides and bilingual README updates.
- Added `install.sh`, `tools/install.py`, `tools/verify_install.py` and
  `tools/prepare_local_deps.py`: Brazilian Portuguese CLI, read-only doctor,
  dry-run, transactional install/update/rollback/uninstall, per-installation
  lock, symlink/path safety, safe ZIP validation, local state manifest and
  recovery of interrupted operations. The installer performs no downloads and
  never accepts third-party licenses.
- Added `tools/build_distribution.py` and `tools/check_distribution.py` plus a
  distribution test suite covering isolated installation, update preservation,
  rollback by hashes, uninstall preservation, offline operation, invalid
  manifests/archives, corruption, conflicts, permissions, space, locks,
  interrupted recovery and privacy/metadata checks.
- Extended active CI (`.github/workflows/linux.yml`) with packaging/privacy,
  syntax, ShellCheck and distribution tests while keeping `contents: read`.
  Added an inactive release-workflow template under `docs/ci-disabled/` until
  publication is explicitly authorized.
- Preserved RC11 functional code, Stock and Hybrid7 paths, menu behavior and all
  original credits/notices. Components classified category E (provider DLL embedding the
  Intel-derived witness table and the DXIL/Vulkan model program sets) remain
  excluded from the proposed public distribution; local preparation from the
  official MFG-Unlocker v1.7.3 release was verified without private repositories.
- Validation summary for this entry is recorded in the task evidence directory;
  no game, Proton prefix, driver, real game installation or private release was
  modified, and no push, PR or release was created.
