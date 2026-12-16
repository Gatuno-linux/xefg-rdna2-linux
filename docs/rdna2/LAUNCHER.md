# Launcher e análise do A/B no Linux/Proton

Este documento cobre `tools/rdna2.py` e `tools/test_rdna2.py`. O launcher não
altera o registro do Wine, não mexe em perfis globais e trabalha em uma cópia
do ambiente do processo. Os testes usam apenas fixtures temporárias.

## Uso

```bash
python3 tools/rdna2.py stock   "$ROOT" -- steam -applaunch 123
python3 tools/rdna2.py hybrid7 "$ROOT" -- steam -applaunch 123
python3 tools/rdna2.py hybrid7-experimental "$ROOT" -- wine jogo.exe
python3 tools/rdna2.py wave32  "$ROOT" -- steam -applaunch 123
python3 tools/rdna2.py wave64  "$ROOT" -- steam -applaunch 123
python3 tools/rdna2.py ab      "$ROOT" -- steam -applaunch 123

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
