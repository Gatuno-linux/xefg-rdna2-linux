# Launcher e análise do A/B no Linux/Proton

Este documento cobre `tools/rdna2.py` e `tools/test_rdna2.py`. O launcher não
altera o registro do Wine, não mexe em perfis globais e trabalha em uma cópia
do ambiente do processo. Os testes usam apenas fixtures temporárias.

## Uso

```bash
python3 tools/rdna2.py stock   "$ROOT" -- wine jogo.exe
python3 tools/rdna2.py hybrid7 "$ROOT" -- wine jogo.exe
python3 tools/rdna2.py hybrid7-experimental "$ROOT" -- wine jogo.exe
python3 tools/rdna2.py wave32  "$ROOT" -- wine jogo.exe
python3 tools/rdna2.py wave64  "$ROOT" -- wine jogo.exe
python3 tools/rdna2.py ab      "$ROOT" -- wine jogo.exe

python3 tools/rdna2.py report rodada1.csv rodada2.csv rodada3.csv
```

`$ROOT` é a raiz de uma instalação OptiScaler isolada, contendo
`custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll`. O comando depois de
`--` é preservado como lista: espaços, hífens e argumentos com `--` não são
reinterpretados por um shell. O código de saída do jogo é devolvido pelo
launcher.

## Modos e ambiente

| Modo | Efeito no processo filho |
|---|---|
| `stock` | Remove as chaves de rota e define explicitamente `XEFG_RDNA2_PROFILE=stock` (força `stock` mesmo se o `OptiScaler.ini` ou o padrão da RX 6950 XT / RX 6000 elegível ativarem `Hybrid7`). |
| `hybrid7-experimental` | Override explícito compatível para a máscara fixa do Hybrid7 nas RX 6000 elegíveis no Wine/Proton. O perfil já é automático nessas placas; a seleção explícita é por processo e volta a Stock se os requisitos falharem. Veja [IDs e diagnóstico](COMPATIBILITY.md). |
| `hybrid7` | Solicita o perfil Hybrid7 oficial/automático para **AMD Radeon RX 6950 XT (`1002:73a5`, RADV NAVI 21)** e para as RX 6000 elegíveis no Wine/Proton: define `XEFG_RDNA2_PROFILE=hybrid7`, `XEFG_RDNA2_DOT4=1` e `XEFG_RDNA2_HYBRID=efbe3788:w32,50f0c205:w32,a3c3caa1:w32,748b0baf:w32,55e5d6b9:w32,34517926:w32,3453044:w32`. Em GPU não elegível, identidade incerta/ambígua, máscara divergente ou shader ausente, o runtime faz fallback automático para `stock` com motivo explícito no log (`wmma_rdna2_profile`). |
| `wave32` | Define `XEFG_RDNA2_DOT4=1`. |
| `wave64` | Define `XEFG_RDNA2_DOT4=1` e `XEFG_RDNA2_HYBRID` com a lista `layers=` de `tools/rdna2-ab.txt`. |
| `ab` | Igual ao perfil de ensaio: copia `tools/rdna2-ab.txt` para `dlssg_to_xefg_ab.txt` durante a execução e o remove ao final. |
| `report` | Não lança nada; valida e analisa os CSVs. |

Antes de lançar, o launcher remove do **filho** as chaves de ensaio
(`XEFG_RDNA2_PROFILE`, `XEFG_RDNA2_DOT4`, `XEFG_RDNA2_HYBRID`,
`XEFG_WMMA_DOT4_WAVE64`, `XEFG_WMMA_DOT4_SPLIT`, `XEFG_WMMA_LAYER_OFF`,
`XEFG_GPU_PROFILER`, `XEFG_D3D12_NATIVE_WMMA`, `XEFG_NATIVE_CHAIN`,
`XEFG_RDNA2_COOPMAT`) e aplica somente as do modo. `os.environ` do processo pai
não é modificado. Para forçar `stock` explicitamente, use o modo `stock`
(`XEFG_RDNA2_PROFILE=stock`); remover o launcher devolve o controle ao
`OptiScaler.ini` / padrão do dispositivo.

Diagnóstico opcional de despachos (fora do fluxo normal): `XEFG_DISPATCH_DUMP=1`
com `XEFG_DISPATCH_DUMP_AT`/`COUNT` grava `dispatch_graph_*.tsv` com os 44
despachos por `XeFG::Execute` (incluindo rotas Stock desde a rodada 2);
`XEFG_DISPATCH_DUMP_RESOURCES=0` desliga os hooks de descritores que causavam
queda de FPS no laboratório e `XEFG_DISPATCH_DUMP_BARRIER=1` insere uma
barreira UAV antes do timestamp final. No RADV/vkd3d os timestamps individuais
por despacho são ruidosos (medem progresso do command processor); use apenas
os totais de grupo e o `wmma_gpu_bench` para comparar rotas.

## Arquivos manuais e concorrência

- Se `dlssg_to_xefg_ab.txt` já existir (regular ou symlink, inclusive quebrado),
  o launcher recusa a operação em qualquer modo e preserva o arquivo.
- Se `dlssg_to_xefg_wmma_layers.txt` existir, o launcher também recusa: é um
  perfil manual do usuário.
- Se o `dlssg_to_xefg_ab.csv` anterior existir, o launcher recusa para não
  sobrescrever a evidência; arquive-o antes.
- A criação usa `open('xb')`, exclusiva. Dois launchers concorrentes: o segundo
  falha com erro claro e não remove o arquivo do primeiro.
- O launcher só remove o `dlssg_to_xefg_ab.txt` que ele mesmo criou, e somente
  se o inode e o conteúdo ainda forem os dele. Se o usuário substituir o
  arquivo durante o jogo, a substituição é preservada.

## Sinais e limitações

- `SIGTERM` e `SIGINT` recebidos **pelo launcher** são registrados sem lançar
  exceção. O launcher não envia sinal ao filho e espera o término natural dele.
  O perfil permanece durante toda a execução e só é removido depois que o filho
  termina, se ainda for o arquivo criado pelo launcher. O código de saída é 143
  (`SIGTERM`) ou 130 (`SIGINT`), mesmo que o filho tenha retornado outro código.
- O mesmo vale para `stock`, `wave32` e `wave64`; nesses modos não há perfil
  temporário para remover.
- Se o terminal enviar o sinal ao **grupo** (Ctrl-C), o jogo também o recebe. O
  launcher não envia sinais e aguarda o término natural do que restar do filho.
- `SIGKILL` não pode ser tratado: o launcher morre sem cleanup; o filho pode
  continuar e o `dlssg_to_xefg_ab.txt` pode permanecer. Remova manualmente
  somente depois de conferir que o arquivo é da execução interrompida e que o
  jogo terminou.
- Comandos que retornam antes do jogo, como `steam -applaunch`, encerram a
  vigência do perfil quando o comando do launcher termina, não quando o jogo
  fecha. Prefira o comando real com `%command%` nas opções de inicialização do
  Steam; não presuma que `steam -applaunch` permaneça ativo.
- O launcher não altera o ambiente do pai e não usa shell.

## Contrato do CSV (perfil 240×2)

O cabeçalho tem exatamente estas nove colunas, nesta ordem:

```text
set,frames,median_ms,mean_ms,min_ms,p90_ms,gen_median_ms,pass_overflow,status
```

Cada arquivo de rodada deve ter exatamente `stock`, `wave32` e `wave64`, uma
linha de cada. Para o perfil padrão, cada linha deve ter:

- `frames` exatamente **480** (240 pares por bloco × 2 blocos);
- `pass_overflow` exatamente **0**;
- `status` exatamente **ok**;
- `median_ms`, `mean_ms`, `min_ms`, `p90_ms` e `gen_median_ms` finitos;
- `median_ms`, `mean_ms`, `min_ms` positivos; `gen_median_ms` não negativo;
- `min_ms <= median_ms <= p90_ms`.

Qualquer valor fora disso invalida a rodada; o analisador não trata resultado
parcial como recomendação `stock`. O código de saída é 1 e a mensagem aponta o
arquivo e o conjunto.

O perfil é identificado pelo cabeçalho e pelos 480 pares; um CSV de outro
perfil deve ser analisado com uma expectativa própria, não com este perfil.

## Independência e triagem

- Cada arquivo é aberto **uma vez** em modo binário; `fstat`, leitura e análise
  usam o mesmo descritor. Arquivos repetidos pelo mesmo inode são recusados.
- A identidade de conteúdo é um SHA-256 canônico de **todas as nove colunas**
  por rota, em ordem estável `stock`, `wave32`, `wave64`, com números
  normalizados. LF, CRLF, BOM UTF-8, ordem das linhas e casas decimais não
  criam uma rodada independente.
- Qualquer cópia canônica em outro inode torna o resultado **inconclusivo**,
  mesmo que existam três outros arquivos únicos. Sem evidência adicional não há
  recomendação.
- Menos de três rodadas independentes → **inconclusivo**.
- Com três rodadas válidas, a triagem é a mesma do protocolo:
  - candidato elegível se, em **todas** as rodadas,
    `mediana_candidata <= 0.97 × mediana_stock` (ganho de pelo menos 3%) e
    `p90_candidata <= p90_stock`;
  - entre os elegíveis, escolhe a menor mediana; se nenhum for elegível,
    `stock`.
- A análise imprime as medianas/p90 por rota e o candidato para validação
  visual. Ela não promove nada automaticamente e não mede imagem, estabilidade
  ou latência de entrada.
- Metadados de sessão continuam necessários para comprovar independência real:
  o hash mostra que os dados são iguais, não que vieram de processos, cenas ou
  execuções diferentes.

## Testes

```bash
python3 -B tools/test_rdna2.py
```

O comando descobre `tests/rdna2_launcher/test_launcher.py` e roda 34 testes:
cabeçalho, 240/479/481, NaN/infinito, p90 inválido, overflow,
`partial`/`unavailable`, inode repetido, conteúdo normalizado repetido
(LF/CRLF/BOM, ordem de linhas e casas decimais), três únicos + cópia, todas as
nove colunas, os CSVs de C fornecidos no parecer, menos de três rodadas,
critério 3%/p90, argumentos com espaços/hífens, código de saída, ambiente do
pai, perfil manual, symlink quebrado, CSV anterior, comando ausente, arquivo
substituído durante o jogo, concorrência, `SIGTERM`/`SIGINT` no launcher (ab,
stock e wave32), filho concluindo naturalmente e perfil durante/depois da
execução.

O teste também é chamado por `tools/audit-linux.sh quick`.

## Limitações

- Testes sintéticos, sem Steam, Proton, jogo real, GPU ou imagem.
- O filho observado é direto. Processos intermediários que retornam antes do
  jogo encerram a vigência do perfil; use `%command%` para o processo real.
- `SIGKILL` deixa o perfil para remoção manual; ver acima.
- Sinais enviados ao grupo também atingem o filho; o launcher não os reenvia.
- Para comparar resultados, use três rodadas em processos novos e preserve
  os arquivos CSV originais fora do repositório.
- O comportamento do jogo ao receber sinais e o fechamento do processo não são
  controlados por este script.

No Steam já aberto, use `XEFG_RDNA2_PROFILE=hybrid7-experimental %command%` como override explícito nas opções do jogo (nas RX 6000 elegíveis o Hybrid7 experimental já é automático no Wine/Proton com WMMA; para forçar Stock, use `XEFG_RDNA2_PROFILE=stock`). O cliente existente pode não herdar o ambiente de um segundo processo Steam. Para o teste direto, passe ao launcher o executável que inicia o jogo com o prefixo correto.

## Diagnóstico no Linux

Na árvore de desenvolvimento, o launcher atribui um identificador aleatório ao filho com `XEFG_RDNA2_LAUNCH_ID`. Para Stock, Hybrid7 e A/B, procura o despacho correspondente nos últimos 4 MiB do log ao terminar. Um aviso de sessão sem confirmação preserva o código de saída do filho. Logs antigos, execução abreviada ou uma instância do Steam já aberta podem impedir a confirmação. Use um processo que aguarde o jogo. No Steam, o wrapper pode envolver `%command%` nas opções de inicialização. No Faugus, use o comando efetivo do jogo com o prefixo adequado.

- `wmma_adapter_probe` registra a origem da identidade. Divergências entre fontes ligadas ao LUID impedem o perfil oficial. O dispositivo físico do vkd3d é consultado no Wine quando a interface está disponível e o interop não foi desligado.
- `wmma_rdna2_dispatch` distingue a máscara solicitada, a máscara de PSOs Wave32 associados e `executed_hybrid_w32_mask`. Confira `official_hybrid7_executed`, `pso_attempts` e `pso_create_us`. O tempo é cumulativo de criação das substituições D3D12 e não mede tempo de GPU.
- `XEFG_RDNA2_SELECTIVE_PSO=1` é experimental. Requer perfil Hybrid7 explícito e ausência de configuração A/B. Evita criar substituições fora das sete camadas. Os despachos Stock sem substituição podem ficar fora dos contadores do hook. O padrão continua preparando os PSOs como antes.
- `XEFG_HOST_VSYNC=1` informa ao host D3D12 que deve usar pacing nativo XeFG. O valor `0` informa VSync desligado. Sem override, o estado fica desconhecido e a estratégia anterior permanece. A variável não altera o KWin nem força o monitor.
- `XEFG_HOST_SPIN_US=100` ou `250` reduz experimentalmente a janela final do HostPresentWait sob Wine. O padrão continua em 400 µs. Compare `host_wait` e os intervalos P50/P95/P99 de `host_pacing`. Eles medem o lado do processo.
- `XEFG_HOST_SPIN_US=auto` ativa, somente sob Wine/Proton, a margem adaptativa do timer de espera do HostPresentWait (começa em ~250 µs e acompanha o atraso do `SetWaitableTimer`). O agendamento não muda; o padrão continua fixo em 400 µs e a opção não foi validada em jogo porque o FFXVI usa o caminho D3D12/WMMA.
- `XEFG_RDNA2_FENCE_CACHE=1` ativa experimentalmente o cache de progresso da fence privada da fila D3D12 do runtime, apenas com `XEFG_RDNA2_PROFILE=hybrid7` sob Wine/Proton. O log de encerramento mostra `private_fence_cache hits=... reads=...`. O padrão é desligado.
- `estimated_output_fps` substitui `output_fps`. O desconto em `wait_avg_ms` considera a espera explícita de pacing da ponte Vulkan. O trabalho inteiro de interpolação deixou de ser tratado como bloqueio.

### Ensaio físico pendente

Comparar Stock e Hybrid7 em 2× e 3× com a mesma cena em XWayland, Wayland confirmado e Gamescope aninhado. Registrar versões, taxa do monitor, estado de VRR e limitadores. Separar cache frio de quente e repetir em ordem ABBA. Comparar tempos de frame, utilização da CPU, qualidade, descartes e apresentação efetiva antes de adotar qualquer ajuste experimental.
