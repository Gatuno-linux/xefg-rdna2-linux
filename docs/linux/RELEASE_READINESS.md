# Estado de lançamento após a rodada 8

**Preview local (XWayland pronto para RC1 com fallback Stock; Wayland nativo físico com apresentação 180 Hz VRR confirmada, gameplay pendente de etapa manual).**
O caminho estável mantém Proton/GE-Proton sem fork obrigatório, padrões do
usuário e fallback Stock. Nenhum código de produção foi alterado na rodada 8:
**Hybrid7 original (`0x1C238`)** foi mantido após o profiling real RADV/ACO e
os testes AB/BA provarem que reduzir LDS/VGPR dos shaders não elimina a
alternância residual 2× na `VkQueue` gráfica única.

## Novidades da rodada 8

- **Wayland nativo físico (`WL_phys_probe`, KWin `6.8.4`, `card1-DP-2` 2560×1440@180 Hz):** confirmada apresentação direta via `winewayland.so`/`drv` (zero `winex11.so`), `vkCreateWaylandSurfaceKHR` → `vkCreateSwapchainKHR` (`2560×1440`, FIFO) → **313/315 `vkQueuePresentKHR`** (175,95 Hz, P50 5,562 ms), transição DRM **`vrr_enabled: 0 → 1`** (311/2.697 vblanks, 179,78 Hz) e `Hybrid7` armado. Falta apenas validação manual em gameplay para completar a matriz FG ativa no Wayland físico (`~/xefg-cross/round8/run_r8/manual/run_manual_wayland_phys.sh`).
- **Profiling real RADV/ACO (`VK_KHR_pipeline_executable_properties`):** os 12 PSOs do `Hybrid7` (`Wave32`) foram medidos em jogo real e 8 variantes foram compiladas com `dxc 1.10`. A melhor variante (`lvw32`: `[loop]` + `single_buf`) cortou SPV em −76%, LDS em −47% a −68% e subiu ocupação (`efbe3788`: 4→6 w/S; `Flow`: 8→10 w/S), mas nos 5 pares AB/BA de 30 s 2× `aftercapture` reduziu o desvio KMS em apenas ~0,03 ms (1,434 → 1,417 ms) com pequena queda de FPS base em 4/5 pares (70,466 → 69,754 FPS).

## Condições para promoção (atualizadas na rodada 8)

- [x] Apresentação Wine Wayland nativa física no KWin 2560×1440@180 Hz com transição `vrr_enabled: 0 → 1`.
- [x] Profiling real RADV/ACO dos 7 programas Hybrid7 (`VGPR`, `SGPR`, `LDS`, `spills`, `waves/SIMD`).
- [ ] Gameplay com FG ativo em Wayland nativo físico (etapa manual preparada, não executada).
- [ ] Qualidade temporal em vídeo contínuo, combate com inimigos confirmados e latência física input-to-photon.

---

## Histórico — Estado após a rodada 7

**Preview local (pronto para RC1 em XWayland com fallback Stock; Wayland nativo ainda em preview).**
O caminho estável de referência mantém o Proton sem fork obrigatório,
os padrões do usuário e o fallback Stock. Em XWayland privado (RX 6950 XT,
180 Hz VRR), o pacote e o ciclo completo do instalador (`doctor`, `dry-run`,
`install`, `verify`, falha parcial recusada, `update`, `rollback`, `uninstall`)
foram validados em destino descartável com os binários PE x64 `a49395349936`.
O handoff V2, o fence cache e o PSO seletivo permanecem desligados por padrão.

## Evidência no FFXVI (Rodada 7 — `a49395349936`)

RX 6950 XT (`1002:73a5`), Mesa RADV `26.3.3`, kernel `7.4.0-6-cachyos`,
KWin `6.8.4`, XWayland privado, VRR ativo, 2560×1440, GE-Proton11-19 (`999b482a`).
Medianas de **5 pares balanceados (AB/BA) de 30 s** por bloco (`combat`, sem capturas).

|Configuração|n|FPS base|KMS Hz|Desvio ms|P99 ms|P99.9 ms|Lag1|
|---|---:|---:|---:|---:|---:|---:|---:|
|Stock 2× aftercapture|5|69,965|139,565|1,101|10,933|15,125|−0,306|
|Hybrid7 2× aftercapture|5|69,849|139,248|1,491|10,971|14,229|−0,627|
|Hybrid7 3× auto 177|5|58,492|175,406|0,460|7,604|10,563|+0,190|
|Hybrid7 3× auto 179|5|59,096|176,982|0,444|7,563|10,144|+0,307|

- **2× `aftercapture`:** Stock teve menor desvio KMS nos 5/5 pares (1,101 vs 1,491 ms), com FPS base praticamente empatado (69,965 vs 69,849 FPS). Ambos superaram claramente `Overlap=auto` na triagem curta (`T1`: 68,23 FPS / std 1,758 ms; `T2`: 67,85 FPS / std 1,788 ms).
- **3× `auto` (180 Hz):** `179` superou `177` em FPS base nos 5/5 pares (+0,604 FPS), P95, P99 e P99.9. Não impor 179 em outros monitores.
- **PSO seletivo (`XEFG_RDNA2_SELECTIVE_PSO=1`, triagem n=1):** reduziu `pso_attempts` de 28 para 12 (`pso_create_us` frio 113,4 ms vs 372,8 ms sem seletivo; quente 94,2 ms) sem regressão de FPS sustentado (72,83 / 72,88 FPS).

## Estabilidade de 30 minutos (Rodada 7)

`ENDURANCE_R7` (`Hybrid7 2× aftercapture`, `a49395349936`, XWayland privado, VRR ativo):
1.800,0 s contínuos, 30/30 amostras visuais de gameplay (`focus_lost=0`, zero mapa/diálogo/morte),
142.400 avaliações (`ok=142.399`, `missing_pair=1`, `fail=0`), zero lacunas KMS (`gaps=0`),
78,882 FPS base / 157,743 Hz KMS (desvio 1,001 ms, P99 10,027 ms),
VRAM 10,688 → 10,485 GB, temperatura 60,5 → 65,4 °C (pico 68 °C), 302,5 W,
saída limpa (`Session end (clean exit)`).

## Condições para promoção

- [x] Verificações de árvore, distribuição e auditorias Linux `quick` e `full` em clones limpos (`029e773`).
- [x] Cross-build PE x64 limpo (`a49395349936`) com 49 exports na DLL, 2 no ASI e 668 programas conferidos.
- [x] Pacote Arch/CachyOS validado e ciclo completo de instalação, falha parcial, update, rollback e desinstalação em destino descartável.
- [x] Controles Stock e Hybrid7 em 5+5 pares balanceados AB/BA de 30 s e estabilidade de 30 min.
- [x] Diagnóstico CLI/GUI separando ambiente detectado, backend solicitado e backend observado (GUI smoke `1.0`, `1.25`, `1.5`).
- [x] Evidência positiva de carregamento Wayland nativo no `GE-Proton11-19` (`kwin_wayland --virtual`).
- [ ] Wayland nativo em apresentação física DRM/CRTC a 180 Hz com VRR.
- [ ] Qualidade temporal em vídeo contínuo e combate com inimigos confirmados.
- [ ] Latência física input-to-photon e contadores RADV/ACO por kernel.

Consulte também [limitações](KNOWN_ISSUES.md), [compatibilidade](COMPATIBILITY.md) e [linhagem](UPSTREAM_COMPARISON.md).

---

## Histórico — Estado após a rodada 6

**Preview local.** O caminho estável de referência mantém o Proton sem
patch, os padrões do usuário e o fallback Stock. Para avaliação de
desempenho, testar Hybrid7 0x1C238 com aftercapture em 2× ou 179 FPS
em 3× a 180 Hz com Overlap automático. São recomendações de laboratório,
sem alterações automáticas de perfil. O handoff fica separado e experimental.

## Evidência no FFXVI

RX 6950 XT, KWin, XWayland privado, VRR ativo, 2560×1440, GE-Proton11-19.
Payload fe4f1b4cc999. Medianas de cinco execuções de 30 s por linha.
O roteiro movimenta o personagem e envia ataques. O recorte de apresentação
descarta 0,5 s por extremidade. KMS mede vblank, não imagens únicas.

|Configuração|FPS base|KMS Hz|Desvio ms|P99 ms|
|---|---:|---:|---:|---:|
|Stock 2× aftercapture|68,69|137,00|1,132|10,964|
|Hybrid7 2× aftercapture|69,74|139,13|1,532|11,005|
|Hybrid7 2× aftercapture V2|69,33|138,23|1,354|10,994|
|Hybrid7 2× aftercapture FS V2|69,78|139,38|1,409|11,194|
|Hybrid7 3× auto 179|59,00|176,73|0,448|7,763|

FS combina cache global pré-carregado e shader_cache_sync. O V2 com
cache global inicialmente vazio registrou 287 timeouts e 21 entradas em
recuperação nas cinco janelas centrais. O cooldown de 96 teve 386 timeouts
em três sessões. O ganho de regularidade sobre GE foi pequeno frente ao
controle Stock. Nenhum resultado justifica promover V2 ou desenvolver V3
sem primeiro identificar um preditor mais confiável.

## Condições para promoção

- [x] Verificações de árvore, distribuição e auditoria Linux rápida em ecff4e2.
- [x] Controles Stock e Hybrid7 em hardware com sessão isolada.
- [ ] Validar o pacote exato a distribuir em instalação e rollback descartáveis.
- [ ] Verificar qualidade temporal em vídeo e cenários com inimigos confirmados.
- [ ] Testar recuperação das opções experimentais antes de promovê-las.

Wayland nativo, Gamescope e latência física continuam sem validação desta
matriz. O profiling por kernel é uma melhoria futura. Consulte também
[limitações](KNOWN_ISSUES.md) e [linhagem](UPSTREAM_COMPARISON.md).

## Estabilidade

A primeira sessão de 30 minutos entrou em diálogo de mapa e foi
descartada para desempenho. Na repetição com passos laterais e ataques,
30 capturas espaçadas mostraram gameplay. Em 1.800 s houve zero lacunas
KMS, VRR ativo, 78,49 FPS base e 156,92 Hz KMS, desvio 1,044 ms e P99
10,178 ms. A temperatura amostrada chegou a 69 °C. VRAM de 10,53 para
10,40 GB. O runtime encerrou com 141.764 avaliações, um par ausente e
zero falhas. A cena e as capturas diferem dos ensaios curtos. Esses dados
só sustentam estabilidade naquela carga. Não houve confirmação de inimigos.
