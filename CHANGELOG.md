# Changelog — XeFG RDNA 2 Linux/Proton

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
