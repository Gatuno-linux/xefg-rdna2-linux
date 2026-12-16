# XeFG RDNA 2 · Linux / Proton

[![Linux source checks](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/linux.yml/badge.svg?branch=main)](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/linux.yml)

**0.2.0-rdna2 · Edição pública de código-fonte com instalador local** · [English](#english) · [Instalação](docs/rdna2/INSTALLATION.md) · [Distribuição](docs/rdna2/DISTRIBUTION.md) · [Dependências](docs/rdna2/DEPENDENCIES.md) · [Projeto original](https://github.com/kedaitinh12/dlssg-to-xefg-xmx)

Adaptação do XeMFG XMX para estudar a geração de quadros em GPUs AMD RDNA 2 com Proton. O foco é a Radeon RX 6950 XT. A aba **XeMFG XMX RDNA2** reúne o estado da GPU, os ajustes do perfil e os diagnósticos opcionais.

### RX 6000 no Linux · Hybrid7 experimental automático

A RX 6950 XT mantém a seleção automática e o controle no menu. Nas demais RX 6000 da [lista de compatibilidade](docs/rdna2/COMPATIBILITY.md), o Hybrid7 experimental também é ativado automaticamente no Wine/Proton com o caminho **WMMA**, desde que a GPU ativa, o SM 6.6 e os sete shaders sejam validados. Não é preciso variável de ambiente.

Selecione **WMMA** no OptiScaler. Para voltar ao Stock, desative a opção no menu/INI, use `XEFG_RDNA2_PROFILE=stock` nas opções de inicialização do Steam ou `XEFG_RDNA2_DOT4=0`; no Faugus, defina a variável somente para o jogo. A variável `XEFG_RDNA2_PROFILE=hybrid7-experimental` continua aceita como override explícito. Um override externo bloqueia a caixa de seleção durante a sessão. Confira `wmma_rdna2_profile` e `wmma_rdna2_dispatch` no log. A versão 0.2.0 é candidata local, sem validação física nas placas adicionais.

## O que o perfil faz

O **Hybrid7** solicita Wave32 em sete das 17 camadas do modelo 16 e mantém as outras dez no caminho original. A seleção automática depende do adaptador `1002:73a5` ou de uma RX 6000 elegível no Wine/Proton com os shaders esperados. Para usar a referência de comparação em uma instalação compatível, defina `XEFG_RDNA2_PROFILE=stock` apenas no processo do jogo. O perfil Stock permanece o caminho seguro e fallback; a máscara e os shaders permanecem iguais aos da 0.1.0.

| Recurso | Onde começar |
| --- | --- |
| Instalar, verificar, atualizar, rollback e desinstalar | [Guia de instalação](docs/rdna2/INSTALLATION.md) |
| Entender a estratégia e limites de redistribuição | [Distribuição](docs/rdna2/DISTRIBUTION.md) e [auditoria](docs/rdna2/DISTRIBUTION-AUDIT.md) |
| Classificação A–E dos componentes | [Dependências](docs/rdna2/DEPENDENCIES.md) e [`packaging/components.json`](packaging/components.json) |
| Compatibilidade e hardware testado | [Compatibilidade](docs/rdna2/COMPATIBILITY.md) |
| Problemas e mensagens do instalador | [Solução de problemas](docs/rdna2/TROUBLESHOOTING.md) |
| Rodar testes locais sem GPU ou jogo | [Guia de validação](docs/rdna2/BUILD.md) |
| Comparar Stock, Hybrid7, Wave32 e Wave64 | [Perfis e medições](docs/rdna2/LAUNCHER.md) |
| Conferir arquivos externos excluídos | [Manifesto SHA-256](external-sha256.json) |
| Créditos e avisos | [NOTICE.md](NOTICE.md) |

## Hardware testado, compatibilidade e requisitos

- **Referência de desenvolvimento da RC11:** Final Fantasy XVI no Linux com Proton, RX 6950 XT (`1002:73a5`), RADV, Wayland, 2560 × 1440, modelo 16 e multiplicador 3×. Esse cenário não demonstra ganho geral de FPS nem compatibilidade com outras placas; esta auditoria não executou o jogo nem mediu desempenho.
- **Compatibilidade conhecida:** CachyOS/Arch Linux x86_64 com Wayland, Steam/Proton e OptiScaler é o foco documentado. Outras GPUs RDNA 2, RDNA 3/4, NVIDIA/CUDA e Intel não foram verificadas; o modo experimental automático exige identificação confiável, adaptador discreto, Wine/Proton e os sete shaders. Se a verificação falhar, o perfil retorna a Stock. A ausência de cooperação/consulta de matrizes no RADV NAVI21 já está refletida no comportamento RC11.
- **Requisitos mínimos:** Linux x86_64, Bash, Python 3.10+ (somente biblioteca padrão), uma instalação existente do OptiScaler com `OptiScaler.ini` e `libxess_fg.dll` compatível não modificado (XeFG 1.3.1.78 ou 1.3.4.95) obtido de fonte oficial.
- **Dependências externas:** OptiScaler, `libxess_fg.dll` da Intel e, para preparação local dos dados de programa, a release oficial `MFGUnlocker-v1.7.3.zip`/`MFGUnlocker.dll` fornecida pelo usuário. O instalador não baixa nem redistribui esses componentes e não aceita licenças de terceiros automaticamente.
- **Payload local:** necessário para instalar o provedor DLL/ASI nesta edição de código-fonte; pode vir de uma compilação local autorizada ou de um payload público futuro após revisão de licenciamento.

## Instalação rápida e manual

Primeiro diagnóstico (somente leitura):

```bash
./install.sh --version
./install.sh --doctor
./install.sh --help
```

Quando houver um payload local autorizado (diretório com `manifest.json` ou ZIP) e, se o manifesto exigir, a release oficial do MFG-Unlocker:

```bash
./install.sh \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-dir "/caminho/para/payload-local" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --offline --doctor

./install.sh \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-dir "/caminho/para/payload-local" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --offline --dry-run

./install.sh \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-dir "/caminho/para/payload-local" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --offline --install
```

Sem argumentos, `./install.sh` oferece um fluxo orientado em português do Brasil e não altera nada sem confirmação. A instalação escreve somente em `custom/XeMFG XMX/dlssg/`, `plugins/dlssg_to_xefg_loader.asi` e no estado local `.xefg-rdna2/` dentro do OptiScaler selecionado; `OptiScaler.ini`, `libxess_fg.dll`, outros provedores, arquivos do jogo e prefixos Proton não são alterados.

**Instalação manual alternativa:** copie uma árvore de payload local autorizada preservando exatamente
`custom/XeMFG XMX/dlssg/{dlssg_to_xefg_intel_is_better.dll,xefg_mfg_programs/...,LICENSE,LICENSE-MFG-Unlocker.txt,LICENSE-MinHook.txt,NOTICE.md}`
e `plugins/dlssg_to_xefg_loader.asi` para a raiz do OptiScaler selecionado; não sobrescreva outro provedor DLL, `OptiScaler.ini` ou `libxess_fg.dll` e mantenha backup/hashes dos arquivos substituídos. O instalador oferece o mesmo caminho com validação prévia, transação e rollback.

Preparação local isolada dos dados de programa (opcional):

```bash
python3 tools/prepare_local_deps.py \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --output "/tmp/xefg-local-deps/xefg_mfg_programs"
```

## Atualização, verificação, rollback e desinstalação

```bash
./install.sh --optiscaler-dir "/caminho/OptiScaler" --verify
python3 tools/verify_install.py --optiscaler-dir "/caminho/OptiScaler" --report "$HOME/xefg-verify.json"
./install.sh --optiscaler-dir "/caminho/OptiScaler" --payload-dir "/caminho/novo-payload" --update
./install.sh --optiscaler-dir "/caminho/OptiScaler" --rollback
./install.sh --optiscaler-dir "/caminho/OptiScaler" --uninstall
```

`--update` preserva configurações pessoais e recusa arquivos gerenciados modificados manualmente; `--rollback` restaura o snapshot anterior (ou remove somente arquivos gerenciados após uma primeira instalação); `--uninstall` remove apenas componentes registrados no estado local. O instalador usa trava por instalação, validação completa antes da primeira escrita, journal de transação e recuperação de instalação interrompida. Consulte [INSTALLATION.md](docs/rdna2/INSTALLATION.md) e [TROUBLESHOOTING.md](docs/rdna2/TROUBLESHOOTING.md).

## Teste rápido, compilação local e GitHub Actions

Em um clone Git, com Bash, Python 3.10+, Git e GCC com suporte a C++20, ASan e UBSan, rode na raiz do projeto:

```bash
python3 tools/check_source_tree.py
python3 tools/check_distribution.py
bash tools/audit-linux.sh quick
python3 -B -m unittest discover -s tests/distribution -p 'test_*.py' -v
```

A suíte completa em cópia isolada e a compilação cruzada opcional estão em [docs/rdna2/BUILD.md](docs/rdna2/BUILD.md). O fluxo público `.github/workflows/linux.yml` executa verificações de integridade, sintaxe, ShellCheck, testes Python/C++, instalador simulado, documentação, privacidade e estrutura de distribuição com `contents: read`, sem baixar componentes externos nem publicar binários. A preparação de um workflow de release separado está desativada em `docs/ci-disabled/release-distribution.yml` até autorização expressa; não há release pública publicada por esta edição.

## Limitações, licenças e créditos

- Esta edição pública distribui apenas fontes, testes, documentação, metadados e instalador; não contém DLL, ASI, shaders compilados, modelos, pesos ou runtime Intel.
- O caminho Stock e o comportamento da RC11 foram preservados. Não há promessa de ganho de FPS, de compatibilidade universal com RDNA 2, de execução em todos os jogos/Proton ou de validação de qualidade visual nesta auditoria.
- O instalador nunca baixa arquivos, nunca executa `curl | bash`, nunca aceita EULA/licença de terceiros e nunca modifica instalações reais de jogos sem `--optiscaler-dir` explícito.
- Modificações RDNA 2 por Gatuno-linux, dezembro de 2026, a partir do [build 460](https://github.com/kedaitinh12/dlssg-to-xefg-xmx/commit/cf71f1cf7576b0bb3340d2294209f643ad669156) de kedaitinh12, linhagem de forks `FakeMichau/dlssg-to-xefg` → `realdody/dlssg-to-xefg-xmx` → `kedaitinh12/dlssg-to-xefg-xmx`. A [documentação original](README.upstream.md) descreve o projeto de origem, inclusive funcionalidades e downloads próprios.
- A base integra componentes do [MFG-Unlocker de dashdogy](https://github.com/dashdogy/MFG-Unlocker) e adapta partes do [dlssg-to-xefg de FakeMichau](https://github.com/FakeMichau/dlssg-to-xefg), com créditos também a Coldwood1026/OptiScaler, Magpie Experimental e larp-dilih conforme [NOTICE.md](NOTICE.md). Os pacotes publicados por esses projetos são versões independentes; esta edição distribui apenas fontes, testes documentação e instalador.
- Consulte a [GNU GPL v3](LICENSE), os [avisos de terceiros](NOTICE.md) e o [aviso sobre dados derivados do Intel XeSS](third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt). Os hashes identificam arquivos externos e não concedem permissão para redistribuí-los. A licença Intel XeSS permite redistribuição apenas de binário não modificado com aviso e proíbe engenharia reversa/descompilação/desmontagem; os componentes classificados E não entram na distribuição pública proposta.
- Ao relatar problemas, use os relatórios sanitizados (`--doctor --report`/`--verify --report`) e linhas relevantes de log sem tokens, nomes de conta, caminhos pessoais completos, números de série, UUIDs, saves ou capturas com dados pessoais.

## English

**0.2.0-rdna2 · Public source edition with local installer** · [Installation](docs/rdna2/INSTALLATION.md) · [Distribution](docs/rdna2/DISTRIBUTION.md) · [Dependencies](docs/rdna2/DEPENDENCIES.md) · [Original project](https://github.com/kedaitinh12/dlssg-to-xefg-xmx)

This public source edition adapts XeMFG XMX for AMD RDNA 2 under Proton, focused on the Radeon RX 6950 XT. The **XeMFG XMX RDNA2** tab reports GPU state, profile settings and optional diagnostics.

### RX 6000 on Linux · automatic experimental Hybrid7

The RX 6950 XT retains its automatic selection and live controls. On the other [listed RX 6000 devices](docs/rdna2/COMPATIBILITY.md), experimental Hybrid7 is also selected automatically under Wine/Proton on the **WMMA** path when the active adapter, SM 6.6 and the seven shaders validate. No environment variable is required.

Select **WMMA** in OptiScaler. To force Stock, turn the option off in the menu/INI, set `XEFG_RDNA2_PROFILE=stock` in the Steam launch options, or set `XEFG_RDNA2_DOT4=0`; in Faugus set the variable for that game only. `XEFG_RDNA2_PROFILE=hybrid7-experimental` remains accepted as an explicit override. A foreign override locks the checkbox for that session. Inspect `wmma_rdna2_profile` and `wmma_rdna2_dispatch` in the log. This local candidate has no physical validation on the additional cards.

### Purpose and differences from the original base

**Hybrid7** requests Wave32 on seven of the 17 model-16 layers and keeps the other ten on the stock path. Automatic selection depends on adapter `1002:73a5` or an eligible RX 6000 device under Wine/Proton with the expected shaders. For a comparison reference in a compatible installation, set `XEFG_RDNA2_PROFILE=stock` only in the game process. Stock remains the safe path and fallback. Relative to the upstream XeMFG XMX base, this fork adds RDNA 2 Hybrid7/Stock profile handling, the RC11 menu cards/cleanup, Linux/Proton tests, launcher A/B tooling and cross-build tooling; the upstream lineage is FakeMichau's dlssg-to-xefg → realdody/dlssg-to-xefg-xmx → kedaitinh12/dlssg-to-xefg-xmx (build 460), with MFG-Unlocker code/components integrated and credited. Version 0.2.0 preserves the seven-layer mask and shaders.

### Tested hardware, compatibility and requirements

- **RC11 development reference:** Final Fantasy XVI on Linux/Proton, RX 6950 XT (`1002:73a5`), RADV, Wayland, 2560×1440, model 16 and 3× multiplier. This does not demonstrate general FPS gains or compatibility with other cards; this audit did not run the game or measure performance.
- **Known compatibility:** CachyOS/Arch Linux x86_64, Wayland, Steam/Proton and OptiScaler are the documented focus. Other RDNA 2 GPUs, RDNA 3/4, NVIDIA/CUDA and Intel were not verified; the automatic experimental profile requires a trusted discrete RDNA 2 adapter under Wine/Proton plus the seven shaders, and falls back to Stock if any eligibility check fails. Compatibility with the reference GPU is not proof of universal RDNA 2 compatibility.
- **Minimum requirements:** Linux x86_64, Bash, Python 3.10+ (standard library only), an existing OptiScaler root with `OptiScaler.ini` and a compatible unmodified `libxess_fg.dll` (XeFG 1.3.1.78 or 1.3.4.95) from an official source.
- **External dependencies:** OptiScaler, Intel `libxess_fg.dll`, and for local preparation of the pinned program data the official `MFGUnlocker-v1.7.3.zip`/`MFGUnlocker.dll` supplied by the user. The installer neither downloads nor redistributes these components and never auto-accepts third-party licenses.
- **Local payload:** required to install the provider DLL/ASI in this source edition; it may come from a locally authorized build or a future public payload after licensing review.

### Quick install, manual alternative and operations

Start with read-only diagnosis:

```bash
./install.sh --version
./install.sh --doctor
./install.sh --help
```

With a locally authorized payload directory or ZIP (and the official MFG-Unlocker release when the manifest has `mfg_unlocker` entries):

```bash
./install.sh --optiscaler-dir "/path/to/OptiScaler" \
  --payload-dir "/path/to/local-payload" \
  --mfg-unlocker "/path/to/MFGUnlocker-v1.7.3.zip" \
  --offline --dry-run
./install.sh --optiscaler-dir "/path/to/OptiScaler" \
  --payload-dir "/path/to/local-payload" \
  --mfg-unlocker "/path/to/MFGUnlocker-v1.7.3.zip" \
  --offline --install
```

Without arguments, `./install.sh` offers a guided Brazilian Portuguese flow and changes nothing without confirmation. It writes only `custom/XeMFG XMX/dlssg/`, `plugins/dlssg_to_xefg_loader.asi` and local state `.xefg-rdna2/` inside the selected OptiScaler root; `OptiScaler.ini`, `libxess_fg.dll`, other providers, game files and Proton prefixes are untouched. A manual alternative is to copy a locally authorized payload tree preserving the exact managed layout shown in [INSTALLATION.md](docs/rdna2/INSTALLATION.md) without overwriting another DLL/`OptiScaler.ini`/`libxess_fg.dll`, keeping backups/hashes.

Verification, update, rollback and uninstall commands are:

```bash
./install.sh --optiscaler-dir "/path/OptiScaler" --verify
python3 tools/verify_install.py --optiscaler-dir "/path/OptiScaler" --report "$HOME/xefg-verify.json"
./install.sh --optiscaler-dir "/path/OptiScaler" --payload-dir "/path/new-payload" --update
./install.sh --optiscaler-dir "/path/OptiScaler" --rollback
./install.sh --optiscaler-dir "/path/OptiScaler" --uninstall
```

`--update` preserves personal configuration and refuses manually modified managed files; `--rollback` restores the previous snapshot (or removes only managed files after a first install); `--uninstall` removes only state-recorded components. The installer provides a per-installation lock, complete pre-write validation, transactional journal and interrupted-install recovery. See [INSTALLATION.md](docs/rdna2/INSTALLATION.md) and [TROUBLESHOOTING.md](docs/rdna2/TROUBLESHOOTING.md).

Local standalone program preparation is available with `python3 tools/prepare_local_deps.py --mfg-unlocker /path/MFGUnlocker-v1.7.3.zip --output /tmp/xefg-local-deps/xefg_mfg_programs`; it performs no network access and verifies pinned hashes.

### Local build, GitHub Actions, troubleshooting and limitations

Run the fast public checks in a Git checkout:

```bash
python3 tools/check_source_tree.py
python3 tools/check_distribution.py
bash tools/audit-linux.sh quick
python3 -B -m unittest discover -s tests/distribution -p 'test_*.py' -v
```

The [build guide](docs/rdna2/BUILD.md) describes the 91 external inputs required for extended checks and build preparation. The public `.github/workflows/linux.yml` workflow runs tree integrity, syntax, ShellCheck, Python/C++ tests, simulated installer operations, documentation, privacy and distribution-structure checks with `contents: read`; it downloads no external components and publishes no binaries. A separate release-workflow template is inactive at `docs/ci-disabled/release-distribution.yml` until explicit authorization; this edition publishes no release. This repository does not include a game-ready download, compiled shaders, proprietary runtimes, model weights or Intel-derived binaries. See [TROUBLESHOOTING.md](docs/rdna2/TROUBLESHOOTING.md) for actionable errors and [COMPATIBILITY.md](docs/rdna2/COMPATIBILITY.md) for the compatibility matrix.

### Credits, licenses and reporting problems

Modifications RDNA 2 by Gatuno-linux, December 2026, based on [build 460](https://github.com/kedaitinh12/dlssg-to-xefg-xmx/commit/cf71f1cf7576b0bb3340d2294209f643ad669156) by kedaitinh12, with fork lineage `FakeMichau/dlssg-to-xefg` → `realdody/dlssg-to-xefg-xmx` → `kedaitinh12/dlssg-to-xefg-xmx`. The [original documentation](README.upstream.md) describes the upstream project. The base integrates components from [MFG-Unlocker by dashdogy](https://github.com/dashdogy/MFG-Unlocker) and adapts parts of [dlssg-to-xefg by FakeMichau](https://github.com/FakeMichau/dlssg-to-xefg); further credits are in [NOTICE.md](NOTICE.md). These projects' releases are independent versions; this edition distributes only source, tests, documentation and installer.

See the [GNU GPL v3](LICENSE), [third-party notices](NOTICE.md) and the [Intel XeSS-derived program-data notice](third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt). Hashes identify external files and do not grant permission to redistribute them. Intel's XeSS license allows only unmodified binary redistribution with notice and prohibits reverse engineering/decompilation/disassembly; category E components are excluded from the proposed public distribution. When reporting issues, include sanitized reports (`--doctor --report`/`--verify --report`) and relevant log lines without tokens, account names, full personal paths, serial numbers, UUIDs, saves or personal captures.
