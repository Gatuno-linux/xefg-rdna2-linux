# Memória e recursos

## Evidências consolidadas do laboratório

Na captura de memória em 2× (uma janela de 20 s, 1.368 pares completos, sempre
gerado antes do real):

- cinco faixas de heap foram associadas a buffers mapeados;
- 97 imagens foram referenciadas explicitamente, incluindo 22 de attachment;
  todas tiveram vínculo de memória identificado;
- não foi observada sobreposição explícita de intervalos de requisitos na
  mesma `VkDeviceMemory` com origem real, intermediária e entrada NGX;
- a imagem da swapchain tem alocação opaca (`-1`), fora dessa comparação;
- o lote pesado tinha 120 `Dispatch`, 162 `DispatchIndirect`, 14 cópias de
  imagem e 359 `PipelineBarrier2` (medianas), com duração GPU mediana de
  ~4,86 ms; a posição do lote variava entre segunda e sétima.

## O que não foi provado

- Ausência de sobreposição explícita **não** prova independência: bindless
  descriptors, cópias de descritor pela CPU, aliasing, buffer device address,
  recursos importados, reutilização de handles, acessos efetivos dos shaders e
  memória interna da swapchain continuam não resolvidos.
- O tempo do lote não é custo recuperável nem ganho disponível; não mova o
  blit nem remova barreiras com base apenas na duração.

## Política de VRAM

- O runtime possui guarda adaptativo de VRAM (orçamento consultado via
  interface do dispositivo quando disponível) e escala multiplicadores de
  forma gradual, com histerese; não assume 16 GB fixos.
- Recursos Vulkan compartilhados pelo interop permanecem sob o ciclo de vida
  do vkd3d-proton; recursos temporários e ring buffers devem ser reciclados
  apenas após confirmação de conclusão.
- Testes de pressão de VRAM e resize devem usar cópias isoladas e registrar
  o estado de fallback; nenhuma alteração de memória desta rodada foi feita
  sem evidência.

Consulte [SYNCHRONIZATION.md](SYNCHRONIZATION.md) para fences, semáforos e
aquisição, e [BENCHMARKS.md](BENCHMARKS.md) para o escopo das medições.
