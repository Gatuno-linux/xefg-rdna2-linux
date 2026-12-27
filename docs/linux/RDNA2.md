# RDNA 2 — RX 6950 XT e demais RX 6000

## Alvo de engenharia

- GPU prioritária: AMD Radeon RX 6950 XT (Navi 21, `gfx1030`,
  `1002:73a5`, 16 GB VRAM, 80 CU, 128 MB Infinity Cache).
- A RDNA 2 oferece Wave32/Wave64 e DP4a, mas **não** expõe matrizes nativas
  como WMMA/XMX de gerações posteriores. O caminho oficial usa DP4a/Wave32
  nas camadas selecionadas e Stock nas demais.
- O RADV e o hardware expõem as capacidades efetivas; o código consulta
  capacidades em vez de assumir instruções de RDNA 3/4.

## Hybrid7

Máscara oficial preservada: `0x1C238`, sete shaders Wave32
(`efbe3788`, `50f0c205`, `a3c3caa1`, `748b0baf`, `55e5d6b9`, `34517926`,
`3453044`). O Hybrid7 é o perfil de referência e não é substituído por
variantes experimentais. Stock permanece disponível e é o fallback padrão
quando a identidade ou qualquer requisito falha.

- **RX 6950 XT:** Hybrid7 automático com WMMA quando os requisitos passam;
  validado em FFXVI no Linux/Proton e no Windows 11 nativo (build público
  `fa83858f7f87`).
- **Outras RX 6000 listadas** (`73af`, `73bf`, `73df`, `73e0`, `73ef`, `73ff`,
  `7424`, `743f`): Hybrid7 experimental automático no Linux/Wine/Proton, com
  fallback Stock e `fallback_reason`; no Windows nativo permanecem Stock.
- **Demais RDNA 2/APUs:** Stock. Não há validação física nas demais placas;
  apenas testes sintéticos de política.

## Cobertura e limites

- A análise de shaders e o perfil de ocupação/registradores dependem de
  ferramentas RADV/ACO e de capturas locais; não foram refeitos nesta rodada.
- Não altere a máscara, shaders ou ordem de dispatch sem comparação A/B com
  Hybrid7 e Stock e evidência de qualidade visual.
- `XEFG_RDNA2_SELECTIVE_PSO=1` é uma opção experimental de criação seletiva
  de PSOs fora das sete camadas; requer perfil explícito, não se aplica a A/B e
  pode omitir contadores de despachos Stock.
- `docs/rdna2/COMPATIBILITY.md` contém a matriz completa de compatibilidade e
  as condições de identidade.
