# Runtime Linux/Proton

## Perfis e seleção

- **Stock:** caminho original, sempre disponível; é o fallback quando a
  identidade, o adaptador ou qualquer requisito do Hybrid7 falha.
- **Hybrid7 oficial:** máscara fixa `0x1C238` (`efbe3788`, `50f0c205`,
  `a3c3caa1`, `748b0baf`, `55e5d6b9`, `34517926`, `3453044`, todas Wave32).
  Sete camadas usam Wave32/DP4a e dez permanecem Stock. A máscara não é
  alterada por variáveis de ambiente não documentadas.
- **Overrides de teste:** `XEFG_RDNA2_PROFILE=stock` força Stock no processo
  do jogo; `XEFG_RDNA2_PROFILE=hybrid7` ou `hybrid7-experimental` solicita o
  perfil explicitamente e ainda faz fallback se os requisitos falharem.
- **DOT4/WMMA:** `XEFG_RDNA2_DOT4=0` mantém WMMA ativo em Stock e desliga a
  substituição DOT4; `XEFG_RDNA2_DOT4=1` permite o caminho Wave32. A
  telemetria `used_dot4` só conta despachos Wave32/Wave64 reais.

## Identidade e fallback

`AdapterIdentity` combina DXCore, D3DKMT, dispositivo físico consultado via
`Vkd3dInterop::QueryAdapterIds` e enumeração DXGI/display. Fontes divergentes
para o mesmo LUID ou identidade ambígua resultam em `identity_uncertain` e
Stock. Nomes textuais de GPU não ativam caminhos RDNA 2.

Se a criação ou associação de um PSO obrigatório falhar, o conjunto oficial é
invalidado para o próximo par; o log registra `fallback_reason` e
`official_hybrid7_executed` confirma os sete despachos distintos em uma
execução bem-sucedida. `XEFG_RDNA2_SELECTIVE_PSO=1` é experimental, exige
perfil explícito e não pode ser usado com configuração A/B.

## Variáveis relevantes

| Variável | Efeito | Padrão |
| --- | --- | --- |
| `XEFG_RDNA2_PROFILE` | `stock`, `hybrid7`, `hybrid7-experimental` | automático/INI |
| `XEFG_RDNA2_DOT4` | `0` desliga DOT4; `1` permite | automático |
| `XEFG_HOST_VSYNC` | `1`/`0` informa VSync ao host D3D12 | desconhecido |
| `XEFG_HOST_SPIN_US` | `100`/`250` reduz janela de spin do host sob Wine; `auto` ativa margem adaptativa do timer de espera sob Wine (experimental) | 400 µs |
| `XEFG_RDNA2_SELECTIVE_PSO` | cria só os PSOs das sete camadas (experimental; exige perfil explícito e sem A/B; no FFXVI 28→12 PSOs) | desligado |
| `XEFG_RDNA2_FENCE_CACHE` | `1` ativa cache experimental de progresso da fence privada da fila (exige `hybrid7` e Wine/Proton; sem ganho mensurável no FFXVI) | desligado |
| `XEFG_VK_GENERATED_BIAS_US` | atraso experimental (0–4000 µs) apenas em presents gerados no `PresentPacer` Vulkan; inerte no caminho D3D12/vkd3d do FFXVI | 0 (desligado) |
| `XEFG_VK_PACING` | `off`, `auto`, `force` para o pacer Vulkan | `auto` |
| `XEFG_VK_SWAPCHAIN_BUFFERS` | alvo de imagens da swapchain MFG | 8 |
| `XEFG_FRAME_TIMING` | grava TSV de tempos por quadro (diagnóstico) | desligado |

As variáveis de laboratório (`XEFG_TRACE_DIR`, `XEFG_CHAIN`, `XEFG_STAMP`,
`XEFG_COPY_WORKER`, `XEFG_GPU`, `XEFG_BATCH4`, `XEFG_MEMORY`, `XEFG_UPSTREAM`)
pertencem a `tools/present/` e não devem ser usadas fora de processos de
teste isolados.

## Log e diagnóstico

O log do provedor fica em `custom/XeMFG XMX/dlssg/` dentro da raiz do
OptiScaler. Campos úteis: `programs_build` (`state":"match","id":...`),
`wmma_adapter_probe`, `wmma_rdna2_profile`, `wmma_rdna2_dispatch`,
`eval_summary` e `Session end (clean exit)`. `estimated_output_fps` é uma
estimativa de produção; não mede o que o monitor exibiu.

Em 3×, a primeira passagem intermediária executa a máscara oficial completa
`0x0001C238` e a segunda executa a continuação `0x00000238`; o log confirma o
par com `hybrid7_pair_observed:true`. Por isso `official_hybrid7_executed`
aparece `true` na primeira entrada de despacho e `false` na segunda, e o
rótulo de rota do `timing.tsv` pode sair como `rdna2_hybrid` (última
passagem) mesmo com `profile":"hybrid7"`. Para validar o 3×, use
`hybrid7_pair_observed`, `executed_hybrid_w32_mask` e as duas entradas de
`wmma_rdna2_dispatch`, não apenas o rótulo de rota.

Consulte [LAUNCHER.md](../rdna2/LAUNCHER.md) para o launcher A/B e
[FRAME_PACING.md](FRAME_PACING.md) para os limites de medição.
