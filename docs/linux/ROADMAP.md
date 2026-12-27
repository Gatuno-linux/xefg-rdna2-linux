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
| 1 | Pacing Linux, espera do Streamline e assimetria real/gerado | **Medido em jogo; experimental** | Build real `fe4f1b4cc999` em FFXVI: 2× Hybrid7/Stock reproduzem alternância KMS (~1,8 ms de desvio, `lag1` ≈ −0,995); causa imediata localizada na fila gráfica única (família 0: render + blits) com `XeFG::Execute` na compute 1. `Overlap=aftercapture` do OptiScaler em 2×: Stock +7,4% base e desvio KMS −83% (0,306 ms), Hybrid7 +5,5% base e desvio −35% (1,128 ms, alternância residual); 3× 179 fica levemente pior com overlap e 3× auto não deve usar overlap. `XEFG_VK_GENERATED_BIAS_US` continua inerte no D3D12/vkd3d. |
| 2 | Backend Vulkan e interoperação | **Implementado; rota D3D12/vkd3d validada em jogo** | `VulkanHost` ignora instâncias/dispositivos DXVK/VKD3D; FFXVI executa D3D12 DP4a/Hybrid7 com WMMA via vkd3d-proton (`wmma_adapter_probe source=vkd3d_physical_device`, `1002:73A5`, `dxgi_spoofed=true`). Sem benchmark em título com host Vulkan nativo nem transferência de swapchain Vulkan neste ciclo. |
| 3 | Especialização RDNA 2 | **Validado em jogo** | Hybrid7 oficial `0x1C238` e Stock preservados; 2× Hybrid7 +0,85% de taxa base contra Stock; 3× confirma o par `0x0001C238`/`0x00000238` com `hybrid7_pair_observed=true`; `XEFG_RDNA2_SELECTIVE_PSO=1` reduz PSOs 28→12 e tempo de criação ~60–70%, mantém os sete despachos e segue experimental/desligado. |
| 4 | Memória e sincronização | **Investigado; opt-in sem ganho** | Cache de progresso da fence privada (`XEFG_RDNA2_FENCE_CACHE=1`) testado em jogo 2×: 3 acertos em ~3.765 leituras, sem mudança mensurável; testes ASan/UBSan passam. Nenhuma alteração de ordem, blit ou barreira; não promover. |
| 5 | Proton, Wine, RADV, KDE/Wayland | **Validado em jogo em XWayland; cobertura adicional necessária** | CachyOS kernel `7.4.0-6-cachyos`, Mesa RADV `26.3.3`, GE-Proton11-19, KWin Wayland; XWayland em tela cheia (VRR ligado) e janela (VRR desligado) medidos no build novo. Wayland nativo e Gamescope permanecem com evidência histórica; a tentativa de automação nativa no build novo não teve foco confiável. |
| 6 | Instalador e doctor | **Implementado; validado em laboratório** | `install.sh`, `tools/install.py`, `tools/verify_install.py`; transações, lock, rollback, relatório sanitizado, `--doctor/--status/--list-games/--list-profiles/--json`. O `--doctor` lê e informa `[FrameGen] Overlap` do `OptiScaler.ini` sem escrever no arquivo. |
| 7 | Interface gráfica KDE | **MVP implementado; compilado e testado headless** | `gui/` em Qt 6/QML/Kirigami reutiliza `tools/install.py --json`, detecta jogos Steam/Faugus, mostra ambiente/perfis/pacing e ações confirmadas; falta revisão visual em sessão KDE e acessibilidade. Desktop/ícone e wrappers já são gerados pelo pacote local. |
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

## Próximos passos técnicos

1. Validar `Overlap=aftercapture` em 2× em outras cenas com movimento de
   câmera, combate, menus e cutscenes, com ABBA de cena controlada e análise
   quadro a quadro de artefatos; medir latência física de entrada/present e
   explicar/estabilizar a alternância VRR residual de Hybrid7. A opção segue
   experimental e fora de perfis originais; o `--doctor` apenas exibe o valor.
2. Validar `FramerateLimit=179` (3×, 180 Hz) em outras cenas, cargas,
   resoluções e taxas de atualização; manter 177 como valor histórico e não
   aplicar 179 automaticamente sem nova evidência. Não combinar 179 ou 3×
   automático com `Overlap=aftercapture`.
3. Exercitar `XEFG_VK_GENERATED_BIAS_US` em um título com host Vulkan nativo
   que use o `PresentPacer`; no FFXVI D3D12 o resultado é inerte. Sem ganho
   comprovado, manter desligado e documentar o limite.
4. Reavaliar `XEFG_RDNA2_SELECTIVE_PSO=1` em mais cenas e considerar
   promoção somente após ABBA e verificação de qualidade; `FENCE_CACHE`
   permanece desligado por falta de ganho mensurável.
5. Continuar as fases 2–7: cobertura de identidade PCI em outras RX 6000,
   testes de instalação/doctor, revisão visual da GUI em Plasma real
   (DPI fracionária, acessibilidade) e refinamento do pacote local.

## Artefatos e limites

- O laboratório privado anterior contém capturas, logs e clones; nada disso
  entra no Git nem é necessário para executar os testes públicos.
- Resultados de hardware valem para FFXVI, RX 6950 XT, RADV, CachyOS e as
  configurações registradas; outras GPUs RX 6000 têm apenas cobertura de
  política até validação física.
- Não há promessa de ganho de FPS, latência ou qualidade sem nova medição.
