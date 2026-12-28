# Comparação com a linhagem original

A referência de código é kedaitinh12/dlssg-to-xefg-xmx em
`cf71f1cf7576b0bb3340d2294209f643ad669156`, conforme NOTICE.md.
A árvore Linux comparada é `ecff4e2`. O histórico local começa na
importação `f15d0f0`. O diff direto entre as pastas src das duas
revisões registra 36 arquivos, 3.080 inserções e 1.495 remoções.

O fork de referência já contém DP4a, suporte a Vulkan e código de pacing.
Entre as mudanças locais estão a política de filas, caminhos de identidade
e seleção RDNA 2, instrumentação, cross-build, instalador e ferramentas KDE.
Reproduza a comparação com `git diff --no-index --stat upstream/src audit/src`
em clones dessas revisões.

Stock é uma rota do runtime atual. Aftercapture pertence ao OptiScaler
e o handoff V2 depende de outra DLL do vkd3d-proton. A matriz da rodada 6
mede essas configurações com payload `fe4f1b4cc999`. Ela, isoladamente, não estabelece
um ganho de FPS sobre o upstream. A compilação cruzada do upstream com
ferramentas emprestadas também não equivale a um binário oficial.

## Comparação direta em jogo

Foram compilados dois pares DLL/ASI PE x64 com o mesmo script e shim
do projeto Linux. Para a referência, os dois arquivos foram copiados
para um clone descartável, mantendo src original. A versão ecff4e2 usou
90 entradas externas verificadas. As 668 entradas do inventário local
de programas foram conferidas antes da comparação. O marcador build_id
foi preparado pelo laboratório para cada par e não prova sozinho a origem
dos dados. Ambos os builds expõem 49 entradas na DLL e duas no ASI.

FFXVI, 2560×1440, RX 6950 XT, GE-Proton11-19, d3d12core original
999b482a, XWayland privado, VRR, 2× aftercapture. Cinco pares de
30 s com ordem alternada, mesmo roteiro de deslocamento e ataques,
PSOL e Mesa pré-carregados, cache global inicialmente vazio.
As rotas efetivas foram confirmadas no TSV. Medianas entre sessões.

|Métrica|cf71f1c d3d12_dxil|ecff4e2 rdna2_hybrid7|
|---|---:|---:|
|FPS base|69,556|69,729|
|KMS Hz|138,695|139,177|
|Desvio KMS ms|1,737|1,501|
|P99 KMS ms|11,145|11,047|
|Desvio WSI ms|0,858|0,784|

O desvio KMS caiu em todos os cinco pares, com redução de 13,58%
entre medianas. O aumento de 0,25% na mediana de FPS base é pequeno
frente à variação entre sessões. O P99 só melhorou em três pares.
O teste compara as rotas efetivas dos dois builds. Não isola mudanças
individuais nem mede latência física. Não extrapolar para outros títulos.

## Atualização da rodada 7 (`a49395349936`)

O cross-build PE x64 em clone limpo a partir de `a493953` (com as 90 entradas
externas restauradas e 668 programas conferidos contra o manifesto local)
reproduziu os mesmos exports (`49` na DLL, `22/22` declarados, `2` no ASI)
e o marcador `a49395349936` sem modificação. Na comparação interna 2× `aftercapture`
em 5 pares balanceados AB/BA (`combat`, XWayland privado, GE-Proton11-19 `999b482a`),
`Stock` teve mediana de 69,965 FPS e desvio KMS 1,101 ms contra 69,849 FPS e
1,491 ms no `Hybrid7`, reproduzindo o comportamento da rodada 6. A comparação
direta contra o binário derivado de `cf71f1c` não foi reexecutada nesta rodada
(nenhuma alteração no runtime ocorreu entre `ecff4e2` e `a493953`).
