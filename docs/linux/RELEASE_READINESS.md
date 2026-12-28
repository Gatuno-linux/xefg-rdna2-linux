# Estado de lançamento após a rodada 6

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
