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
| 1 | Pacing Linux, espera do Streamline e assimetria real/gerado | **Em investigação / experimental** | Espera identificada em `sl.dlss_g.dll` (`presentFrame`, `pacer.cpp`); hipótese de assimetria de conclusão GPU reproduz a cadência KMS. Controlador experimental `XEFG_VK_GENERATED_BIAS_US` implementado e testado só em política; sem build PE novo e sem teste em jogo. |
| 2 | Backend Vulkan e interoperação | **Implementado; auditoria parcial** | `VulkanHost`, `Vkd3dInterop`, `D3D12VulkanWmma` e `VulkanRuntime` já reutilizam dispositivo/filas; mapa em [VULKAN_BACKEND.md](VULKAN_BACKEND.md). Sem novo benchmark PE neste ciclo. |
| 3 | Especialização RDNA 2 | **Implementado; preservado** | Hybrid7 oficial `0x1C238` e Stock intactos. Sete camadas Wave32/DP4a; dez Stock. Sem alteração de máscara. |
| 4 | Memória e sincronização | **Investigado; sem alteração de ordem** | Evidências de heap, imagens, semáforos e fences consolidadas em [MEMORY.md](MEMORY.md) e [SYNCHRONIZATION.md](SYNCHRONIZATION.md). Nenhuma reordenação de blit/barreira foi feita. |
| 5 | Proton, Wine, RADV, KDE/Wayland | **Implementado; cobertura adicional necessária** | Detecção de Wine/Proton e identidade PCI; políticas e rotas documentadas em [PROTON.md](PROTON.md), [RADV.md](RADV.md) e [KWIN_WAYLAND.md](KWIN_WAYLAND.md). |
| 6 | Instalador e doctor | **Implementado; validado em laboratório** | `install.sh`, `tools/install.py`, `tools/verify_install.py`; transações, lock, rollback, relatório sanitizado, `--doctor/--status/--list-games/--list-profiles/--json`. |
| 7 | Interface gráfica KDE | **MVP implementado; compilado e testado headless** | `gui/` em Qt 6/QML/Kirigami reutiliza `tools/install.py --json`, detecta jogos Steam/Faugus, mostra ambiente/perfis/pacing e ações confirmadas; falta revisão visual em sessão KDE e acessibilidade. Desktop/ícone e wrappers já são gerados pelo pacote local. |
| 8 | Build e distribuição | **Parcialmente bloqueado** | `tools/package-linux.py` gera fonte reproduzível, PKGBUILD e pacote `.pkg.tar.zst` local validado com `makepkg`; desktop/ícone/wrappers instalados. Cross-build PE Windows continua bloqueado pela ausência de toolchain MSVC/xwin; nenhuma publicação automática. |

## Evidências da fase 1 (27/12/2026)

1. O replay do pacote da fase 1 (`14` janelas, `40.759` apresentações,
   `18.035` grupos completos, FFXVI/Três Juncos/RX 6950 XT) foi reproduzido
   pelo `check.py` em extração descartável.
2. A espera anterior ao `LocalPresent` real em 2× foi localizada no loop de
   prazo de `sl.dlss_g.dll` (`presentFrame`, origem `dlfgPresent.cpp`):
   `QueryPerformanceCounter` + `timeBeginPeriod(1)` + `Sleep(1)` enquanto o
   restante é `>= 2 ms`, seguido de spin com QPC. O `do_select` observado no
   kernel é compatível com a tradução de `Sleep(1)` pelo Wine; a fração sem
   `wchan` (~16–30%) corresponde ao spin final de até 2 ms.
3. Em 2×, a entrada de `vkQueuePresentKHR` é regular (~7,5 ms, `lag1` próximo
   de zero), mas a conclusão GPU calibrada alterna cerca de 5,5/9,5 ms
   (`lag1` ≈ −0,99), reproduzindo os intervalos KMS quase exatamente. A
   diferença de duração GPU entre real e gerado (~2 ms) explica a alternância
   melhor que uma causa exclusiva do XWayland/KWin.
4. Em 3×, o candidato de 177 FPS de saída reduziu o desvio dos intervalos KMS
   de ~0,335 ms para ~0,215 ms no conjunto histórico; continua experimental e
   não é aplicado automaticamente.
5. Opções já testadas sem ganho consistente (limitador simples, Reflex
   desligado, fila única, `VKD3D_FRAME_RATE=128`, aquisição antecipada) foram
   mantidas fora do padrão.

## Próximos passos técnicos

1. Compilar PE x64 do controlador experimental `XEFG_VK_GENERATED_BIAS_US`
   quando a toolchain MSVC/xwin estiver disponível e rodar ABBA em cópia
   privada do FFXVI, com Stock, Hybrid7 e variante, medindo KMS/VRR, GPU e
   estabilidade. Não promover sem evidência.
2. Se a compensação estática não for robusta, substituir por observação de
   classe e estimativa de diferença com limites, mantendo desligado por
   padrão e fallback Stock intacto.
3. Continuar as fases 2–6 em paralelo: melhorar cobertura de identidade PCI,
   testes de instalação/doctor e documentação de memória/sincronização.
4. Revisar a GUI KDE (`gui/`) em sessão Plasma real e validar acessibilidade,
   DPI fracionária e integração com o pacote local; manter o mesmo contrato
   JSON/CLI e nunca editar perfis silenciosamente.

## Artefatos e limites

- O laboratório privado anterior contém capturas, logs e clones; nada disso
  entra no Git nem é necessário para executar os testes públicos.
- Resultados de hardware valem para FFXVI, RX 6950 XT, RADV, CachyOS e as
  configurações registradas; outras GPUs RX 6000 têm apenas cobertura de
  política até validação física.
- Não há promessa de ganho de FPS, latência ou qualidade sem nova medição.
