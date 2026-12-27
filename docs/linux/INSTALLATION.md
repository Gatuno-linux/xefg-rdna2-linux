# Instalação Linux

O guia detalhado de opções, layout de arquivos e segurança está em
[INSTALLATION.md](../rdna2/INSTALLATION.md). Este resumo cobre o fluxo
esperado no CachyOS/Arch.

## Fluxo offline

```bash
./install.sh --version
./install.sh --doctor

./install.sh --dry-run \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-archive "/caminho/para/payload.zip" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --offline

./install.sh --install --offline --non-interactive --yes \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-archive "/caminho/para/payload.zip" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip"
```

Operações de manutenção:

```bash
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --verify
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --payload-dir "/novo/payload" --update
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --rollback
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --uninstall
./install.sh --list-games --json
```

`--list-games` é somente leitura: lê manifestos `appmanifest_*.acf` das
bibliotecas Steam e `games.json` do Faugus, mostra apenas jogos cujo diretório
ainda existe e associa o OptiScaler encontrado dentro do jogo. Caminhos são
exibidos com `~`; saves, prefixos e credenciais não são lidos nem exibidos.

`--doctor` também é somente leitura: quando encontra um `OptiScaler.ini`, ele
exibe o valor atual de `[FrameGen] Overlap` (campo `framegen_overlap` no
`--json`) e aponta para [FRAME_PACING.md](FRAME_PACING.md). O instalador não
grava essa opção; `Overlap=aftercapture` é experimental, tem ganho medido em
2× com Stock e Hybrid7 e não deve ser usado em 3×.

## Garantias

- O instalador não baixa arquivos nem aceita licenças de terceiros.
- Escreve apenas os caminhos gerenciados dentro da raiz OptiScaler escolhida e
  o estado local `.xefg-rdna2/`; não altera `OptiScaler.ini`,
  `libxess_fg.dll`, outros provedores, jogos, saves ou prefixos.
- Usa lock no diretório, staging, backup, journal e verificação de SHA-256;
  recuperação interrompida valida o plano antes de tocar arquivos vivos.
- Recusa symlinks e caminhos fora da área gerenciada; relatórios exigem
  arquivo novo.
- O payload, o `libxess_fg.dll` oficial e o `MFGUnlocker-v1.7.3.zip` são
  fornecidos pelo usuário; o projeto não redistribui dados da Intel nem DLLs
  comerciais.
- `tools/verify_install.py` verifica uma instalação sem escrever no alvo.

## Requisitos

Linux x86_64, Python 3.10+ (somente biblioteca padrão), Bash, OptiScaler com
`OptiScaler.ini` e `libxess_fg.dll` oficial (1.3.1.78 ou 1.3.4.95). Para o
jogo, D3D12 compatível e provedor DLSS-G substituível (referência: FFXVI).
