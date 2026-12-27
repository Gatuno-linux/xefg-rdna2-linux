# Solução de problemas

Consulte primeiro [TROUBLESHOOTING.md](../rdna2/TROUBLESHOOTING.md) e
[COMPATIBILITY.md](../rdna2/COMPATIBILITY.md). Para problemas de log,
comece pelo `--doctor` sanitizado e pelas linhas relevantes do provedor.

## Verificações rápidas

```bash
./install.sh --doctor
./install.sh --doctor --report ~/xefg-doctor.txt
./install.sh --optiscaler-dir "/caminho/OptiScaler" --verify
python3 tools/rdna2.py hybrid7 "/caminho/OptiScaler" -- wine jogo.exe
```

- **Perfil não é Hybrid7:** procure `fallback_reason` em
  `wmma_rdna2_profile`; confira identidade em `wmma_adapter_probe`, WMMA
  selecionado, SM 6.6/DOT4, sete shaders Wave32 e máscara `0x1C238`. Em GPU
  não listada, o padrão é Stock.
- **`XEFG_RDNA2_DOT4=0`:** mantém Stock com WMMA; não troca para XMX Port.
- **Jogo fecha ao iniciar:** verifique `programs_build` com `state":"match"`,
  `Session end (clean exit)`, build ID e logs sem expor tokens/caminhos.
- **Instalação recusada:** leia a mensagem; o instalador não sobrescreve
  arquivos não gerenciados, symlinks ou backups divergentes. Faça backup e
  use `--dry-run` antes de qualquer mutação.
- **Frame pacing:** 2× automático ainda apresenta assimetria; não use opções
  experimentais como `XEFG_VK_GENERATED_BIAS_US` em produção (no FFXVI
  D3D12 ele é inerte). Em 3×, 177 FPS é o candidato histórico e 179 FPS foi
  o melhor resultado local do build `fe4f1b4cc999` em 180 Hz; ambos são
  hipóteses de laboratório e não são aplicados automaticamente.

## Privacidade ao pedir ajuda

Não publique logs completos, nomes de conta, caminhos pessoais, números de
série, UUIDs, saves, capturas com dados pessoais ou tokens. Use os relatórios
sanitizados do doctor/verify e recorte apenas as linhas relevantes.
