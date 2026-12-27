# Sincronização, filas e fallback

## Evidências

- O fluxo do FFXVI em 2× mostrou três trabalhadores: avaliação/geração
  (`vkd3d_queue0`), cópia/apresentação (`vkd3d_queue1`) e lote gráfico pesado
  (`vkd3d_queue2`). Os dois últimos compartilharam a mesma fila gráfica
  Vulkan; os IDs absolutos variam e não são codificados.
- O lote pesado foi submetido por outro trabalhador e já estava na mesma fila
  quando a apresentação recebeu a imagem. A ordem observada foi sempre
  gerado antes do real nos 5.535 pares completos.
- A aquisição antecipada experimental em vkd3d-proton 3.2 funcionou (a imagem
  foi adquirida ~6,9 ms antes em mediana), mas **não removeu a alternância**.
  O patch permanece apenas no laboratório e não é requisito do runtime.
- Em 3×, a segunda avaliação é associada à primeira pelo mesmo backbuffer
  quando `OutputReal` é nulo; a sequência completa do grupo é validada antes
  de qualquer conclusão de pacing.
- O cache experimental `XEFG_RDNA2_FENCE_CACHE=1` guarda somente o maior valor
  concluído da fence privada e monotônica de cada fila do runtime; não
  transfere marcas entre fences nem substitui a consulta ao driver após
  avanço. É opt-in, exige `hybrid7` sob Wine/Proton e foi validado por teste
  ASan/UBSan; não altera fences do jogo. No FFXVI 2× (`fe4f1b4cc999`) houve
  apenas 3 acertos em ~3.765 consultas (~0,08%), sem ganho de cadência; não
  promover.
- O `PresentPacer` e o host de apresentação usam semáforos/fences existentes
  e nunca reciclam imagens ou semáforos antes da conclusão; em erro ou
  timeout, drenam e retornam ao caminho seguro.

## Regras de segurança

1. Nunca altere a ordem lógica entre quadros (gerado → real em 2×; ordem de
   três posições em 3×) sem prova completa de dependências.
2. Nunca remova barreiras, mova blit ou sinalize semáforo cedo apenas por
   análise temporal; layouts, ownership de fila e acessos de shader precisam
   ser comprovados.
3. Em falha de PSO, fila, fence ou `Queue::Wait`, publique Stock para o
   próximo par e registre o motivo; não continue usando estado parcial.
4. Testes de concorrência/TSan/ASan são bem-vindos em políticas e testes
   Linux, mas não substituem validação em jogo.

O relatório histórico de filas está no laboratório externo; este repositório
mantém apenas ferramentas e políticas sanitizadas.
