# Laboratório de apresentação Linux

Somente para processos de teste isolados, em um XWayland privado dedicado ao jogo.
Não instala camada, modifica o compositor ou exige acesso de escrita no DRM.
Para uma saída física ativa e uma swapchain principal em Linux x86-64 com
Vulkan-Headers, libdrm, libxcb, pkg-config, Python 3.10+, C e C++17.

1. Rode `bash tools/present/build.sh "$PWD/../probes"` com destino novo. Crie uma pasta de coleta privada por processo. Defina VK_LAYER_PATH para o diretório compilado, VK_INSTANCE_LAYERS=VK_LAYER_XEFG_present e XEFG_TRACE_DIR para a pasta de coleta, só no processo de teste. Confira que existe um único wsi-*.csv, com eventos present. A camada observa a entrada e a saída de vkQueuePresentKHR. O campo detail em swap descreve o modo na criação e em present descreve o índice de imagem. Não infira o modo efetivo por quadro. Os identificadores brutos de swapchain são locais ao processo e devem ser anonimizados antes de compartilhar.
2. Em cena estável, com DISPLAY e XAUTHORITY do servidor privado já definidos, grave na pasta de coleta. Substitua o dispositivo pelo nó card do adaptador em teste.

```bash
python3 -c 'import time;print(time.time_ns()-time.monotonic_ns())' >offset
"$probes/xcomplete" 23 >x.csv &
observer=$!
"$probes/crtc" /dev/dri/card1 23 >drm.csv 2>drm.txt
wait "$observer"
```

3. Encerre o aplicativo normalmente para descarregar os buffers. Se o OptiScaler estiver em nível Debug ou Trace, use `python3 extract_opti.py coleta caminho/OptiScaler.log` na mesma máquina e fuso. O horário de parede é aproximado. A extração reconhece LocalPresent com microssegundos. Não inclua o log original nos resultados.
4. Rode `python3 analyze.py coleta` para a janela de 20 s a partir do segundo 1,5. Verifique resultados do Vulkan e gaps da sequência do CRTC. VRR_ENABLED é consultado a cada 50 ms e a sequência a cada 1 ms. O observador XCB cobre as janelas já existentes no início da leitura. UST repetido significa carimbo repetido. Cadência de vblank não identifica o conteúdo da tela. Não há medição de latência de entrada, scanout direto ou descarte individual. A instrumentação pode afetar o processo. Compare uma passagem com log reduzido.

Para Wine Wayland nativo, omita x.csv. Confirme o driver carregado no processo.
Opcionalmente forneça base.csv com os intervalos dt_ms e gen_frames do TSV do
XeFG já recortados para aproximadamente os mesmos 20 s. O relógio do TSV é
relativo e pode haver atraso de gravação. Não associe suas linhas a vblanks
individuais. O contador da base representa linhas com intervalo informado.

Compare lag1 (correlação de intervalos consecutivos), medianas das duas
paridades e desvio padrão da soma de intervalos vizinhos. Uma sequência
curto/longo estável tende a lag1 próximo de −1 e soma pouco variável.
Uma inversão de fase pode aproximar as medianas. Compare também a dispersão
absoluta e descarte interpretações de alternância se houver lacunas de sequência.
Para comparar multiplicadores, verifique a taxa base medida depois de definir
o limite de saída do OptiScaler. Em 3×, 171 e 174 correspondem a 57 e 58 FPS
base apenas se o limite atuar e o jogo sustentar a taxa.

## Sonda opcional da fila no RADV

Use somente em processo isolado de laboratório, com uma swapchain comum,
fila gráfica que também apresenta e um semáforo binário de espera. Ative
XEFG_GPU=1 junto com XEFG_TRACE_DIR. Faça controles sem a variável. Não use
com conteúdo protegido, grupos de dispositivos, filas exclusivas de
apresentação ou em sessões que recriem a swapchain durante a medida.

O marcador submete uma operação sem comandos na fila de apresentação,
aguardando o semáforo original e sinalizando um semáforo por imagem para
o Present. A reutilização pressupõe nova aquisição da imagem. Uma thread
observa a fence de cada submissão e grava ready com o mesmo start_ns do
present. end_ns de ready é o instante da observação na CPU, inclui espera
na fila e atraso de escalonamento. Não é timestamp interno de shader nem
tempo de execução isolado da GPU. O custo inclui submissão, criação de
fence e observação. O tempo de present inclui a instrumentação. A sonda
aguarda a fila apenas durante a destruição do dispositivo.

Analise somente rodadas com contagens completas, resultados de sucesso
e linha Fence no relatório quando armada. O analisador associa as fences
às entradas da janela pelo start_ns, swapchain e índice. Uma conclusão
pode ficar logo após a borda da janela. X Present e KMS têm recortes de
tempo independentes. As paridades de fluxos diferentes não identificam
os mesmos quadros. lag1 tem pouca utilidade em relógio quase fixo.

## Timestamps de hardware no FFXVI 2×

Sonda de laboratório para o RADV Navi 21, família gráfica 0, timestampPeriod
10 ns, timestampValidBits 64, suporte a VK_EXT_calibrated_timestamps, fila
única de apresentação. Confirme esses parâmetros com vulkaninfo. Não instale
globalmente. Use XEFG_STAMP=1 com XEFG_TRACE_DIR em vez de XEFG_GPU.
A camada solicita a extensão de calibração quando necessário. O caminho de
controle continua disponível sem essas variáveis.

Cada dispositivo recebe um stamp-PID-N.csv. A camada aprende semáforos
binários de Present e identifica o sinal correspondente em uma submissão
posterior que reutilize o mesmo semáforo. Descarta-se a fase inicial.
Para este ensaio suponha somente um produtor de interesse por chamada,
uma espera e um sinal por produtor, uma swapchain estável e sem recriação
dos semáforos. Não use filas protegidas ou grupos de dispositivos.
Os comandos de timestamp envolvem os comandos originais no próprio lote.
Há 256 pares de consultas. A leitura é diferida, sem WAIT por quadro.
Há uma espera de dispositivo na destruição. A leitura calibrada inclui
device_tick, mono_ns e deviation_ns. O timestamp inicial não mede
isoladamente a espera do semáforo. O final precede o sinal ALL_COMMANDS
e não é a hora exata de exibição ou do sinal.

Copie o CSV do dispositivo ativo como stamp.csv na pasta com drm.csv,
wsi-*.csv e opti_events.csv. Este último é extraído do Trace do OptiScaler
com o relógio convertido para CLOCK_MONOTONIC pelo deslocamento local.
Use colunas time_ns,kind,id e eventos eval (DLSSG replacement), local
(LocalPresent com ID decimal), vk e end (entrada e saída do hook Vulkan).
Rode python3 stamps.py pasta para obter classified.csv. Confirme os
resultados Vulkan e as lacunas KMS separadamente com analyze.py.

A classificação é inferida pela sequência do par interpolado → atual.
Requer dois LocalPresent entre avaliações, com chamadas Vulkan contidas
nos respectivos hooks. Não identifica os pixels. Verifique a ordem do
provedor antes de generalizar. São excluídos pares incompletos ou com
desvio de calibração acima de 100 µs. Exige cobertura mínima de 95%.

Para extrair os eventos locais salve em offset o valor em ns de
time.time_ns() - time.monotonic_ns() próximo do começo da coleta. Rode
python3 extract_pairs.py pasta caminho/OptiScaler.log no mesmo fuso no
mesmo dia local da coleta, sem cruzar a meia-noite. Não inclua o log no
pacote. Mantenha a extração fora de sua instalação.

## Rastreamento de recursos do FFXVI em 2×

Uso exclusivo de laboratório. Restrito a uma sessão com um dispositivo
ativo, uma swapchain estável 2560 × 1440, imagens inteiras, um contexto
NGX, comandos primários, transferências CopyImage e BlitImage explícitas.
Não generalize para pipelines que usem composição por shader, múltiplas
regiões ou várias avaliações concorrentes. Não instale a sonda globalmente.

Em pasta vazia de build, roles.sh recebe a DLL local fa83858f7f87 com
49 exports. Compila um adaptador de diagnóstico PE x64. A parte C++ usa
clang-cl para a ordem dos métodos NGX no ABI MSVC. A parte C usa MinGW.
No clone descartável, o módulo original é labcore.dll, na pasta do
provedor inserida no WINEPATH privado. O adaptador ocupa o nome original,
encaminha 48 exports e observa os três recursos do EvaluateFeature, sem
alterar os argumentos. O log roles.csv é privado e contém handles brutos.
Não aplique o procedimento a instalações ou prefixos pessoais.

Ative XEFG_CHAIN=1, XEFG_STAMP=1 e XEFG_UPSTREAM=1 na camada local, com
Trace do OptiScaler. A presença de XEFG_UPSTREAM habilita a medição
adicional de lotes únicos não vazios na mesma fila gráfica. A camada
agora reutiliza 256 pares de consultas. O log graph-PID.csv registra
chamadas, não o instante físico de cada sinal. O campo batch_ns permite
associar marcas de GPU ao primeiro lote. Os demais tempos de submissão
são observações no host. A camada introduz trabalho e sincronização.

Na cópia sanitizada, roles.csv associa as leituras QPC às avaliações do
log pela sequência completa, com verificação da diferença de relógio.
graph.csv.gz usa tempo, tipo e cinco campos numéricos como em chain.inc.
seed guarda um sinal binário anterior ao recorte. Substitua os handles
por identificadores consistentes em todos os arquivos. Não compartilhe
logs originais. Para analisar, rode python3 chain.py pasta. O analisador
repete as cópias na ordem de submissão, verifica Backbuffer → OutputReal,
o par de saídas, a imagem intermediária, o blit, o slot, a aquisição e o
semáforo de Present. Não há fallback de paridade. Uma associação de
handles comprova a rota da imagem, não a identidade pixel a pixel.

all_paths.csv inclui as bordas. paths.csv inclui somente pares completos.
Em dependencies.csv, source 0 significa aquisição WSI para kind acquire.
O tempo signal_ns é o da chamada ou submissão associada. Comparações
entre timestamps de hardware usam ticks de 10 ns no mesmo dispositivo.

### Quarto lote no laboratório RADV

Com a cadeia e os timestamps ativos, XEFG_BATCH4=1 habilita o registro de
comandos de vkQueueSubmit2 em um dispositivo. Reserve vários GiB por minuto.
Os arquivos ops e shaders são privados. O primeiro contém registros little
endian (t, comando, índice, tamanho), seguidos de tamanho registros de oito
uint64. O segundo é CSV de metadados. Não armazena código SPIR-V.

Após anonimizar graph.csv.gz, guarde no diretório privado ids.json com
o mesmo mapa de handles decimais para inteiros, incluindo zero para zero.
Rode chain.py DIRETORIO, fourth.py DIRETORIO e decode4.py PRIVADO DIRETORIO.
O arquivo partial restringe o piloto a dois comandos, zero esperas e dois sinais.
A seleção usa a ordem dos lotes não vazios entre a cópia e o blit na fila final.
O relógio QPC é conferido com deriva limitada a 500 ppm. A calibração local
estima o período da GPU próximo a 10 ns. Não extrapole para outros dispositivos.

Em instances.csv, pattern remete a patterns.csv.gz. Os códigos de operação
seguem four.inc e chain.inc. No bind (1), a é o ponto de ligação e b contém
as impressões dos estágios. Em shaders.csv, bytes zero indica identificador
do driver ou módulo desconhecido se o hash também for zero. FNV-1a de 64 bits
serve para agrupamento local. calls conta comandos, sem expandir indiretos.
Bibliotecas sem linhas de estágio não entram na lista. refs compara referências
explícitas de cópia, limpeza e barreira com src, mid e image. Não resolve
descritores, memória compartilhada, acessos em shaders nem comandos secundários.
Os timestamps delimitam o lote instrumentado e não medem cada operação.

### Memória, heap e origem da aquisição

Em laboratório Linux x64 com headers VK_EXT_descriptor_heap, adicione
XEFG_MEMORY=1 aos quatro sinalizadores de lote, timestamps e cadeia.
Use apenas um dispositivo. Reserve espaço para o log desde a inicialização.
Rode memory.py PRIVADO DIRETORIO após chain.py. A seleção entre cópia e blit independe da posição e requer a
assinatura observada de 120 dispatches diretos, 162 indiretos e 14 cópias.
Os eventos adicionais ficam no grafo privado. Exclua-os do grafo público.
Somente memory.csv contém os agregados sem endereços.

As faixas de imagens usam os requisitos de memória Vulkan e o deslocamento
de bind. O teste cobre sobreposição na mesma VkDeviceMemory para imagens
ordinárias, sem suporte a planos separados, sparse ou importações externas.
O mapa de views, endereços e binds mantém o último valor observado, sem
rastrear destruição ou unmap. A escrita histórica de um descritor não prova
residência atual, cópia por CPU ou uso pelo shader. Somente heaps com base
exata de buffer consultada e mapeamento observado têm correspondência CPU.
Os nomes de threads identificam o trabalhador Vulkan imediato. A pilha de
chamadas D3D12 e o objeto de fila do aplicativo não são inferidos do nome.

### Experimento de aquisição antecipada

Use early.py com o diretório anonimizado de uma captura que tenha worker.csv
(marcadores QPC do vkd3d-proton em ns), opti.csv (chamadas LocalPresent em
tempo monotônico) e os arquivos de chain.py. Recalcula os CSV derivados.
O pareamento exige slot idêntico e candidato único dentro de 1,5 ms do
Present Vulkan, após ajuste QPC por mediana. O tempo de entrada é estimado
pela duração até o marcador anterior à chamada Vulkan. O intervalo de cópia
parte do retorno da submissão na CPU, sem inferir conclusão da GPU.

Somente a análise de agendamento permite descartar pares sem calibração e
manter identificados por source=-1 os sinais de timeline sem valor exato.
A validação padrão de chain.py permanece estrita. Não use o modo de
agendamento para certificar dependências completas da GPU.

### Espera anterior ao LocalPresent no FFXVI

O laboratório usa uma cópia do OptiScaler com FGInput NvngxFG e substituição
XeMFG XMX. pacing_lab.py lê o INI e envia a variante para stdout. Mantenha o
original separado. Exemplo para uma cópia descartável em monitor de 180 Hz:

    python3 -B pacing_lab.py base.ini --multiplier 3 --limit 179 > lab.ini
    python3 -B pacing_lab.py base.ini --multiplier 2 --overlap aftercapture > lab-2x.ini

A opção `--output 7` em 2× serve apenas para comparar o limitador simples com
a seleção automática. `--overlap` aceita `auto`, `off` e `aftercapture`
(apenas em 2×; combinar `aftercapture` com 3× é rejeitado). Em 3×, `--limit`
aceita 174–180; 179 FPS foi o melhor candidato local em 180 Hz VRR, mas não é
um limite universal e 177 continua o histórico. A ferramenta exige que as
chaves alteradas existam no INI e nunca edita o arquivo original; ela não
ativa FG no jogo, não modifica o runtime, não altera a máscara e não procura
instalações.

Na camada Linux use XEFG_COPY_WORKER=1 junto de XEFG_CHAIN=1, XEFG_STAMP=1
e XEFG_UPSTREAM=1. O evento recorder registra o comando, TID no namespace,
prefixo de thread do DLSS-G e tempo de CPU. workers.py DIRETORIO 23 SAIDA
amostra os trabalhadores nv.sl.dlss_g do único processo ffxvi.exe com cwd
igual ao diretório indicado. O mapeamento via NSpid requer procfs local.
Associe os dois registros antes da anonimização. Reserve o índice zero para
threads sem correspondência. Nunca publique os arquivos brutos.

Para prelocal.py, use uma pasta com os arquivos de chain.py, workers.csv
anonimizado e local.csv com tempos monotônicos em ns de SyncInterval e
Calling original present. O script usa o CRTC como referência para a janela
central de 20 segundos e valida a sequência das saídas. Em 3× a segunda
avaliação pode informar OutputReal nulo. Vincule OutputInterpolated dessa
avaliação à primeira pelo mesmo backbuffer e pela última avaliação anterior
à gravação da cópia. O teste é específico para 2560×1440 e a rota estudada.

### Cadência de conclusão GPU versus KMS

`cadence.py DIRETORIO [--json]` lê `prelocal.csv` e `drm.csv` de uma captura
sanitizada e compara a janela central de 20 s da entrada de Present, da
conclusão GPU calibrada (`present + gpu_after_ms`) e dos vblanks KMS. O
relatório mostra medianas, desvio, P99, lag1, medianas das duas paridades e
medianas por transição de classe (`generated->real`, `real->generated`).
Use-o para testar se a cadência KMS acompanha a conclusão GPU em vez da
entrada de Present. Ele não mede pixels nem latência física e não deve ser
executado sobre logs privados sem sanitização.

O intervalo começa no retorno de Submit na CPU e termina no marcador
SyncInterval. Valores negativos pequenos são possíveis por concorrência.
O marcador não é a primeira instrução da função. wchan indica o ponto de
espera observado pelo kernel. Zero não prova execução, e do_select não
identifica a API Windows nem a origem exata do prazo. A amostragem e a
instrumentação adicionam custo. Não use os dados como latência de entrada.

Para medir o custo de desativar o Reflex na cópia, --disable-reflex é
aceito apenas no ensaio 2× com saída automática. A latência pode aumentar.
As combinações deste laboratório não são uma política universal de driver.
