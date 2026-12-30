# XeFG para OptiScaler · RX 6950 XT Personal Edition 1.0

[![Linux source checks](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/linux.yml/badge.svg?branch=main)](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/linux.yml)
[![Windows clean A-only build](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/windows-build.yml/badge.svg?branch=main)](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/windows-build.yml)

A interface em português e inglês encontra jogos, verifica a instalação do XeFG e permite restaurar a versão anterior ou desinstalar os arquivos gerenciados. Esta edição para Linux/Proton usa Qt 6 e Kirigami.

**[Guia da Personal Edition](docs/rdna2/PERSONAL_EDITION_1_0.md)** · [Código da interface](gui/) · [Histórico de mudanças](CHANGELOG.md)

## Instalar a interface no Arch Linux ou CachyOS

**[Baixar o pacote pronto para CachyOS x86-64 e consultar a instalação](https://github.com/Gatuno-linux/xefg-rdna2-linux/releases/tag/v1.0.0-3)**

Para compilar o pacote de ferramentas `1.0.0-3` em x86-64, execute em uma pasta onde ainda não exista o clone abaixo.

```bash
sudo pacman -S --needed git base-devel cmake ninja python qt6-base qt6-declarative qt6-svg kirigami 7zip
git clone https://github.com/Gatuno-linux/xefg-rdna2-linux.git
cd xefg-rdna2-linux
python3 tools/package-linux.py --edition personal-rx6950xt --pkgrel 3 --output ../xefg-pkg --build
sudo pacman -U ../xefg-pkg/packages/xefg-rdna2-rx6950xt-personal-1.0.0-3-x86_64.pkg.tar.zst
xefg-rdna2-rx6950xt-gui
```

Em **Meus jogos**, escolha a pasta do executável. Clique em **Baixar e configurar dependências** e depois em **Instalar XeFG**. O preparo online pode adicionar o OptiScaler de testes em jogos sem anticheat. Para o novo carregador, configure `WINEDLLOVERRIDES=dxgi=n,b %command%` no Steam. [Guia de instalação e fontes dos downloads](docs/rdna2/RELEASE_1_0_3.md).

## Projeto base e versões anteriores

**0.2.0-rdna2 · Edição pública com código-fonte, instalador Linux e builds verificados** · [English](#english) · [Instalação](docs/rdna2/INSTALLATION.md) · [Windows x64](docs/rdna2/WINDOWS.md) · [Compatibilidade](docs/rdna2/COMPATIBILITY.md) · [Distribuição](docs/rdna2/DISTRIBUTION.md) · [Dependências](docs/rdna2/DEPENDENCIES.md) · [Projeto original](https://github.com/kedaitinh12/dlssg-to-xefg-xmx)

Adaptação do XeMFG XMX para geração de quadros em GPUs AMD RDNA 2 no Linux/Proton, com foco de referência na **Radeon RX 6950 XT**. A aba **XeMFG XMX RDNA2** no OptiScaler reúne estado da GPU, perfil ativo, ajustes e diagnósticos opcionais.

**Validação no Windows 11 nativo (17/12/2026):** o build público Windows x64 `v0.2.0-rdna2` (`fa83858f7f87`) foi testado e aprovado em jogo no Windows 11 Pro 26H2 com RX 6950 XT, Final Fantasy XVI 1.03 (D3D12, 2560×1440, FG 3×, modelo 16) e Hybrid7. As sessões Stock, Auto, Hybrid7 explícito e fallback com `XEFG_RDNA2_DOT4=0` passaram com `execute_success=true`, `warn=0`, `fail=0` e saída limpa; uma variante experimental local de reconstrução foi bit-exata e teve ganho interno nos tempos de despacho, mas empatou em FPS e não é distribuída — mantenha o build original. Detalhes e limitações em [docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md).

**Validação Linux/Proton (27/12/2026):** o cross-build PE x64 `fe4f1b4cc999` desta árvore foi executado em Final Fantasy XVI na RX 6950 XT (CachyOS, RADV/Mesa 26.3.3, GE-Proton11-19, KWin Wayland, XWayland privado, 2560×1440/180 Hz) em 32 sessões isoladas válidas: `programs_build` matching, saída limpa, zero falhas e pares Hybrid7 3× confirmados. Em 2×, Hybrid7 ficou ~0,85% acima de Stock na taxa base (68,02 vs 67,44 FPS) com a mesma estabilidade; em 3×, a varredura 174–180 encontrou 179 FPS como melhor uniformidade local (desvio KMS 0,122 ms vs 0,218 ms em 177), sem aplicar o valor automaticamente. `XEFG_VK_GENERATED_BIAS_US` mostrou-se inerte no caminho D3D12/vkd3d do FFXVI. Detalhes e ressalvas em [docs/linux/BENCHMARKS.md](docs/linux/BENCHMARKS.md).

## O que há de novo na 0.2.0-rdna2

- **Hybrid7 automático na RX 6950 XT** (`1002:73a5`), preservando Auto, INI, menu e fallback Stock.
- **Hybrid7 experimental automático nas demais RX 6000 elegíveis** no Linux/Wine/Proton, sem variável de ambiente: `73af`, `73bf` (Navi 21), `73df` (Navi 22), `73e0`, `73ef`, `73ff` (Navi 23) e `7424`, `743f` (Navi 24).
- **Fallback seguro para Stock** se identidade, arquitetura, Wine/Proton, SM 6.6, DOT4, máscara ou os sete shaders Wave32 falharem — o motivo aparece em `fallback_reason`.
- **Correções de política e telemetria:** `XEFG_RDNA2_DOT4=0` mantém o WMMA ativo em Stock (sem trocar para XMX Port) e `used_dot4` passa a indicar apenas despachos Wave32/Wave64 reais.
- **Instalador offline transacional** com `--verify`, `--update`, `--rollback`, `--uninstall` e adoção segura por manifesto/hash.
- **Build cross-compilado PE x64** e payload A/C verificado; `libxess_fg.dll`, OptiScaler e os dados locais do MFG-Unlocker continuam fornecidos pelo usuário.

## O que o Hybrid7 faz

O **Hybrid7** executa Wave32/DP4a em sete das 17 camadas do modelo 16 e mantém as outras dez no caminho Stock original. A máscara fixa é `efbe3788:w32,50f0c205:w32,a3c3caa1:w32,748b0baf:w32,55e5d6b9:w32,34517926:w32,3453044:w32` (`0x1C238`).

No Linux/Proton, a seleção automática ocorre quando todos os requisitos passam:

1. GPU AMD RDNA 2 com identidade PCI confiável e não ambígua (DXCore, D3DKMT, dispositivo físico do vkd3d ou DXGI corroborado por display).
2. RX 6950 XT ou uma das oito IDs RX 6000 elegíveis acima.
3. Caminho de rede **WMMA** selecionado no OptiScaler.
4. Wine/Proton para as placas experimentais; adaptador discreto (não APU/iGPU).
5. Shader Model 6.6, DOT4 habilitado, sem split/Wave64 conflitante e os sete shaders Wave32 presentes.
6. Máscara personalizada ausente ou exatamente `0x1C238`.

Se algo falhar, o XeFG permanece em **Stock** e registra `fallback_reason` no log. GPUs não listadas, APUs e outros fabricantes continuam em Stock.

Na árvore de desenvolvimento, uma falha de criação ou associação de PSO obrigatório desativa o conjunto oficial a partir do próximo par. O campo `official_hybrid7_executed` confirma os sete despachos distintos em uma execução bem-sucedida. A estimativa `estimated_output_fps` não mede o que o monitor exibiu. Veja [diagnóstico e ensaios no Linux](docs/rdna2/LAUNCHER.md#diagnóstico-no-linux), o [roadmap Linux-first](docs/linux/ROADMAP.md) e a investigação de [frame pacing](docs/linux/FRAME_PACING.md).

## Compatibilidade resumida

| GPU / ambiente | Linux + Steam/Proton | Windows nativo |
| --- | --- | --- |
| RX 6950 XT (`1002:73a5`) | Referência validada em jogo; Hybrid7 automático | **Validado em jogo no Windows 11** na configuração de referência (FFXVI 1.03, D3D12, 2560×1440, FG 3×, modelo 16, Hybrid7; 17/12/2026); manter o build original |
| Outras RX 6000 da lista | Hybrid7 experimental automático com WMMA, fallback Stock | **Stock** no Windows nativo (`experimental_requires_wine`), sem validação física nativa; use Linux/Proton para testar Hybrid7 |
| Outras RDNA 2 / APUs | Stock | Stock |
| RDNA 3/4, NVIDIA, Intel | Não validadas nesta auditoria | Não validadas nesta auditoria |

Detalhes, matriz completa e limitações: [docs/rdna2/COMPATIBILITY.md](docs/rdna2/COMPATIBILITY.md). Instruções passo a passo para testar no Windows: [docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md).

## Requisitos

### Linux/Proton

- Linux x86_64 (foco em CachyOS/Arch, Wayland e Steam/Proton; RADV/Mesa).
- Bash, Python 3.10+ (somente biblioteca padrão) e Git (apenas para operações com código-fonte).
- OptiScaler instalado: raiz contendo `OptiScaler.ini` e `libxess_fg.dll` oficial não modificado, compatível com XeFG **1.3.1.78** ou **1.3.4.95** (não redistribuído).
- Para instalar o payload público: `MFGUnlocker-v1.7.3.zip` oficial obtido em https://github.com/dashdogy/MFG-Unlocker/releases/tag/v1.7.3 (SHA-256 `004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222`). O instalador não baixa nada e não aceita licenças de terceiros.
- Jogo D3D12 compatível com OptiScaler e DLSS-G substituível; a referência de teste é **Final Fantasy XVI**.

### Windows x64 (experimental)

- Windows 10/11 x64, GPU AMD RDNA 2, driver Adrenalin atualizado.
- OptiScaler com `OptiScaler.ini` e `libxess_fg.dll` oficial compatível.
- Python 3.10+ para executar `tools/prepare_local_deps.py` localmente, `tar.exe` ou 7-Zip, e os anexos da release.
- O caminho nativo Windows foi **validado em jogo em 17/12/2026** na configuração de referência (Windows 11 Pro 26H2, RX 6950 XT, FFXVI 1.03, D3D12, 2560×1440, FG 3×, modelo 16, Hybrid7); outras GPUs, jogos e drivers não foram validados nativamente. Siga o guia manual [docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md) e faça backup antes.

## Instalação rápida no Linux (a partir dos anexos da release)

Baixe da release os arquivos abaixo (o sufixo `<BUILD_ID>` é o build curto da release) e coloque-os na mesma pasta:

- `XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip`
- `XeFG-RDNA2-Linux-0.2.0-rdna2-source.tar.gz`
- `XeFG-RDNA2-Linux-installer-0.2.0-rdna2.tar.gz`
- `redistribution-report.json`
- `SHA256SUMS`

Confira os checksums e extraia o tarball do instalador:

```bash
sha256sum -c SHA256SUMS
tar -xzf XeFG-RDNA2-Linux-installer-0.2.0-rdna2.tar.gz
cd XeFG-RDNA2-Linux-0.2.0-rdna2-installer
```

Diagnostique (somente leitura), simule e instale de forma offline:

```bash
./install.sh --doctor

./install.sh --doctor \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-archive "/caminho/para/XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip"

./install.sh --dry-run \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-archive "/caminho/para/XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --offline

./install.sh --install --offline --non-interactive --yes \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-archive "/caminho/para/XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip" \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip"
```

O comando `--doctor` acima com `--optiscaler-dir` é opcional; rode primeiro `./install.sh --doctor` sem argumentos para ver o ambiente, depois `--verify`, `--update`, `--rollback` ou `--uninstall` conforme necessário:

```bash
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --verify
python3 tools/verify_install.py --optiscaler-dir "/caminho/para/OptiScaler" --report "$HOME/xefg-verify.json"
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --rollback
./install.sh --optiscaler-dir "/caminho/para/OptiScaler" --uninstall
```

O instalador grava apenas `custom/XeMFG XMX/dlssg/`, `plugins/dlssg_to_xefg_loader.asi` e o estado `.xefg-rdna2/` dentro da raiz do OptiScaler selecionada. `OptiScaler.ini`, `libxess_fg.dll`, outros provedores, arquivos do jogo e prefixos Proton não são alterados.

## Configuração e verificação no jogo (Linux)

1. Inicie o jogo pelo Steam/Proton (ou Faugus) com o OptiScaler carregado.
2. Abra o menu do OptiScaler, selecione **XeMFG XMX** como provedor DLSS-G, escolha **WMMA** como caminho de rede, ative DLSS-G/geração de quadros 3× e salve.
3. Confira o log em `custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log`:

```bash
grep -E 'programs_build|wmma_rdna2_profile|wmma_rdna2_dispatch|WMMA route|eval_summary|Session end' \
  "/caminho/para/OptiScaler/custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log" | tail -25
```

Sinais de sucesso:

- `programs_build "state":"match","id":"<BUILD_ID>"` — build correto carregado.
- `wmma_rdna2_profile` com `effective_profile":"hybrid7"` e `fallback_reason":"none"` quando Hybrid7 foi aceito; nas placas experimentais aparece `"experimental_adapter":true`.
- `wmma_rdna2_dispatch` com `used_dot4":true`, `execute_success":true` e contadores Wave32/Stock coerentes.
- `eval_summary` com `warn=0` e `fail=0`; encerramento com `Session end (clean exit)`.

### Forçar Stock ou usar override explícito

- Desmarque **RDNA 2 Hybrid7** no menu do OptiScaler ou defina `Rdna2Hybrid7 = false` no INI.
- Por jogo, use `XEFG_RDNA2_PROFILE=stock` nas opções de inicialização do Steam (`%command%`) ou no Faugus.
- Use `XEFG_RDNA2_DOT4=0` para desligar DOT4/WMMA e permanecer em Stock com WMMA ativo.
- `XEFG_RDNA2_PROFILE=hybrid7-experimental` continua aceito como alias de override explícito; ele bloqueia a caixa de seleção durante a sessão. Remova as variáveis para voltar ao controle automático/menu.

## Windows x64 — como testar

O foco oficial é Linux/Proton, mas a release também fornece DLL/ASI PE x64 compilados e verificados pela CI. Em **17/12/2026**, o build público Windows x64 `v0.2.0-rdna2` (`fa83858f7f87`) foi **testado e aprovado em jogo no Windows 11 nativo** na configuração de referência: Windows 11 Pro 26H2, RX 6950 XT, FFXVI 1.03 (D3D12, 2560×1440, FG 3×, modelo 16), `libxess_fg.dll` 1.3.1.78 e OptiScaler 10.0.0-dev `d5d0bb91`. As sessões Stock, Auto, Hybrid7 explícito e fallback com `XEFG_RDNA2_DOT4=0` registraram `programs_build` `fa83858f7f87`, `execute_success=true`, `warn=0`, `fail=0` e saída limpa; no Hybrid7, `fallback_reason=none`, máscara `0x1C238` e `used_dot4=true`.

- A **RX 6950 XT** seleciona Hybrid7 automaticamente com WMMA no Windows nativo quando os requisitos passam (validado em jogo no Windows 11 na configuração acima). Para uso diário, mantenha o build original: uma variante experimental local de reconstrução (`h_reuse`/mista) foi bit-exata e teve ganho interno nos tempos de despacho, mas empatou em FPS no ABBA e não é distribuída.
- As **outras RX 6000** permanecem em **Stock** no Windows nativo (`experimental_requires_wine`); não foram validadas fisicamente no Windows. O Hybrid7 experimental automático delas é restrito ao Linux/Wine/Proton.
- O instalador `.sh` é para Linux; no Windows a instalação é **manual via PowerShell**: use `tools/prepare_local_deps.py` do tarball do instalador para extrair os dados locais do MFG-Unlocker, mescle-os ao payload em `xefg_mfg_programs`, copie `custom\XeMFG XMX` e `plugins\dlssg_to_xefg_loader.asi` para a raiz do OptiScaler (com backup), selecione **WMMA** e confira o log.

O passo a passo completo, com comandos PowerShell, verificação de hashes, backup, logs, rollback e os detalhes/limitações da validação no Windows 11, está em **[docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md)**.

## Instalação manual alternativa e preparação local

Se preferir não usar o instalador, copie o payload preservando exatamente:

```text
custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll
custom/XeMFG XMX/dlssg/xefg_mfg_programs/...
custom/XeMFG XMX/dlssg/LICENSE
custom/XeMFG XMX/dlssg/LICENSE-MFG-Unlocker.txt
custom/XeMFG XMX/dlssg/LICENSE-MinHook.txt
custom/XeMFG XMX/dlssg/NOTICE.md
plugins/dlssg_to_xefg_loader.asi
```

Não sobrescreva `OptiScaler.ini`, `libxess_fg.dll` nem outro provedor DLL; mantenha backup e hashes dos arquivos substituídos. O payload da release contém 530 arquivos A/C e `manifest.json`; os 145 arquivos locais do MFG-Unlocker (138 deles categoria E) ficam fora do ZIP e podem ser preparados com:

```bash
python3 tools/prepare_local_deps.py \
  --mfg-unlocker "/caminho/para/MFGUnlocker-v1.7.3.zip" \
  --output "/caminho/para/prepared-deps"
```

O comando valida o ZIP/DLL oficial, extrai 54 programas DXIL, 83 modelos Vulkan, 3 `input_copy_*.spv`, manifestos, avisos e o fatbin, e não acessa a rede. Esses dados não são redistribuídos por este projeto.

## Solução de problemas e atualização

- Consulte [docs/rdna2/INSTALLATION.md](docs/rdna2/INSTALLATION.md) para opções do instalador, estado local, rollback e desinstalação.
- Consulte [docs/rdna2/TROUBLESHOOTING.md](docs/rdna2/TROUBLESHOOTING.md) para mensagens de erro e causas prováveis.
- Consulte [docs/rdna2/LAUNCHER.md](docs/rdna2/LAUNCHER.md) para o launcher `tools/rdna2.py` e comparações A/B (Stock, Hybrid7, Wave32, Wave64).
- Para comparar perfil, desative Hybrid7 pelo menu/INI ou use `XEFG_RDNA2_PROFILE=stock` apenas no processo do jogo.
- A GUI nativa Qt 6/QML (`gui/`) é um cliente do mesmo instalador CLI; consulte [`gui/README.md`](gui/README.md) para compilar e testar.

## Compilação local, testes e GitHub Actions

Em um clone Git com Bash, Python 3.10+, Git e GCC com C++20/ASan/UBSan:

```bash
python3 tools/check_source_tree.py
python3 tools/check_distribution.py
bash tools/audit-linux.sh quick
python3 -B -m unittest discover -s tests/distribution -p 'test_*.py' -v
```

A suíte completa com os 91 insumos externos (em cópia separada) e a compilação cruzada opcional para Windows (clang-cl, lld-link, llvm-ml, MSVC SDK via xwin, Vulkan-Headers v1.4.363) estão em [docs/rdna2/BUILD.md](docs/rdna2/BUILD.md). O workflow público `linux.yml` executa integridade, ShellCheck, testes Python/C++ e verificações de distribuição; `windows-build.yml` compila DLL, ASI, shaders WMMA e empacota o payload limpo A/C. Ambos usam `contents: read` e não publicam releases automaticamente.

## Limitações, licenças e créditos

- **Validação física:** a RX 6950 XT foi validada em Final Fantasy XVI no Linux/Proton (RADV, 2560×1440, 3×, DOT4/Hybrid7) e, em 17/12/2026, também no Windows 11 Pro 26H2 nativo (D3D12, 2560×1440, 3×, modelo 16, Hybrid7, driver 32.0.21045.35002, `libxess_fg.dll` 1.3.1.78 e OptiScaler 10.0.0-dev `d5d0bb91`). As demais RX 6000 têm cobertura sintética de política; outras GPUs, jogos, drivers e resoluções não foram validados nativamente. A variante experimental local de reconstrução foi bit-exata e reduziu o tempo interno de despacho, mas empatou em FPS; não há promessa de ganho de FPS, qualidade visual, latência ou compatibilidade universal com RDNA 2.
- **Sem dados Intel no Git:** o repositório não contém DLL, ASI, shaders compilados, modelos, pesos ou runtime Intel. O payload público da release contém 530 arquivos A/C (9 A, 521 C) e `manifest.json`; os 145 arquivos locais do MFG-Unlocker (incluindo 138 categoria E) ficam fora do ZIP. `libxess_fg.dll` e OptiScaler são dependências externas do usuário e não são redistribuídos.
- **Licenças:** modificações RDNA 2 por Gatuno-linux, dezembro de 2026, sob GNU GPL v3 ou posterior (`LICENSE`). Base no [build 460](https://github.com/kedaitinh12/dlssg-to-xefg-xmx/commit/cf71f1cf7576b0bb3340d2294209f643ad669156) de kedaitinh12, linhagem `FakeMichau/dlssg-to-xefg` → `realdody/dlssg-to-xefg-xmx` → `kedaitinh12/dlssg-to-xefg-xmx`. Integra componentes do [MFG-Unlocker de dashdogy](https://github.com/dashdogy/MFG-Unlocker), com créditos adicionais a Coldwood1026/OptiScaler, Magpie Experimental e larp-dilih conforme [NOTICE.md](NOTICE.md). Consulte também [avisos de terceiros](NOTICE.md) e o [aviso sobre dados derivados do Intel XeSS](third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt).
- **Privacidade:** ao relatar problemas, use relatórios sanitizados (`--doctor --report`/`--verify --report`) e linhas relevantes do log sem tokens, nomes de conta, caminhos pessoais completos, números de série, UUIDs, saves ou capturas com dados pessoais.

---

## English

**XeFG for OptiScaler · RX 6950 XT Personal Edition 1.0**

The bilingual Linux GUI and CLI are available in the Arch/CachyOS tools package `1.0.0-3`. Follow the build commands above. Choose Download and configure dependencies to prepare the public kit and missing components, then Install XeFG. New OptiScaler installations use a preview build and require the DXGI override in Proton. See the [Personal Edition guide](docs/rdna2/PERSONAL_EDITION_1_0.md).

**0.2.0-rdna2 · Public edition with source, Linux installer and verified builds** · [Installation](docs/rdna2/INSTALLATION.md) · [Windows x64](docs/rdna2/WINDOWS.md) · [Compatibility](docs/rdna2/COMPATIBILITY.md) · [Distribution](docs/rdna2/DISTRIBUTION.md) · [Dependencies](docs/rdna2/DEPENDENCIES.md) · [Original project](https://github.com/kedaitinh12/dlssg-to-xefg-xmx)

This project adapts XeMFG XMX for frame generation on AMD RDNA 2 GPUs under Linux/Proton, with the **Radeon RX 6950 XT** as the reference target. The **XeMFG XMX RDNA2** tab in OptiScaler reports GPU state, active profile, settings and optional diagnostics.

**Native Windows 11 validation (2026-12-17):** the public Windows x64 `v0.2.0-rdna2` build (`fa83858f7f87`) was tested and approved in game on Windows 11 Pro 26H2 with the RX 6950 XT, Final Fantasy XVI 1.03 (D3D12, 2560×1440, 3× FG, model 16) and Hybrid7. Stock, Auto, explicit Hybrid7 and `XEFG_RDNA2_DOT4=0` fallback sessions passed with `execute_success=true`, `warn=0`, `fail=0` and clean exit; a local experimental reconstruction variant was bit-exact and reduced internal dispatch times, but tied in FPS and is not distributed — keep the original build. Details and limitations in [docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md).

### What is new in 0.2.0-rdna2

- **Automatic Hybrid7 on the RX 6950 XT** (`1002:73a5`), preserving Auto, INI, menu controls and Stock fallback.
- **Automatic experimental Hybrid7 on the other eligible RX 6000 cards** under Linux/Wine/Proton, with no environment variable required: `73af`, `73bf` (Navi 21), `73df` (Navi 22), `73e0`, `73ef`, `73ff` (Navi 23), and `7424`, `743f` (Navi 24).
- **Safe Stock fallback** if identity, architecture, Wine/Proton, SM 6.6, DOT4, mask or the seven Wave32 shaders fail — the reason is recorded in `fallback_reason`.
- **Policy and telemetry fixes:** `XEFG_RDNA2_DOT4=0` keeps WMMA active in Stock (no switch to XMX Port), and `used_dot4` now reports only real Wave32/Wave64 replacements.
- **Transactional offline installer** with `--verify`, `--update`, `--rollback`, `--uninstall` and safe manifest/hash-based adoption.
- **Cross-compiled PE x64 build** and verified A/C payload; `libxess_fg.dll`, OptiScaler and local MFG-Unlocker program data remain user-supplied.

### What Hybrid7 does

**Hybrid7** runs Wave32/DP4a on seven of the 17 model-16 layers and keeps the other ten on the original Stock path. The fixed mask is `efbe3788:w32,50f0c205:w32,a3c3caa1:w32,748b0baf:w32,55e5d6b9:w32,34517926:w32,3453044:w32` (`0x1C238`).

On Linux/Proton the automatic selection succeeds only when every requirement passes:

1. AMD RDNA 2 GPU with trusted, unambiguous PCI identity (DXCore, D3DKMT, vkd3d physical device or DXGI corroborated by display enumeration).
2. RX 6950 XT or one of the eight eligible RX 6000 IDs listed above.
3. **WMMA** network path selected in OptiScaler.
4. Wine/Proton for experimental cards; discrete adapter (not an APU/iGPU).
5. Shader Model 6.6, DOT4 enabled, no conflicting split/Wave64 mode and all seven Wave32 shaders present.
6. No custom mask, or a custom mask exactly equal to `0x1C238`.

On any failure the runtime stays on **Stock** and logs `fallback_reason`. Unlisted GPUs, APUs and other vendors remain on Stock.

In the development tree, a required PSO creation or attachment failure disables the official set at the next frame pair. Check `official_hybrid7_executed` for a successful execution of all seven layers. The `estimated_output_fps` field estimates production and cannot measure physical display cadence. See the [Linux-first roadmap](docs/linux/ROADMAP.md) and [frame pacing investigation](docs/linux/FRAME_PACING.md).

### Compatibility summary

| GPU / environment | Linux + Steam/Proton | Native Windows |
| --- | --- | --- |
| RX 6950 XT (`1002:73a5`) | Validated reference in game; automatic Hybrid7 | **Validated in native Windows 11 gameplay** in the reference configuration (FFXVI 1.03, D3D12, 2560×1440, 3× FG, model 16, Hybrid7; 2026-12-17); keep the original build |
| Other RX 6000 cards in the list | Automatic experimental Hybrid7 with WMMA, Stock fallback | **Stock** on native Windows (`experimental_requires_wine`), not physically validated on native Windows; use Linux/Proton to test Hybrid7 |
| Other RDNA 2 / APUs | Stock | Stock |
| RDNA 3/4, NVIDIA, Intel | Not validated in this audit | Not validated in this audit |

See [docs/rdna2/COMPATIBILITY.md](docs/rdna2/COMPATIBILITY.md) for the full matrix and limitations. For step-by-step Windows testing instructions, see [docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md).

### Requirements

#### Linux/Proton

- Linux x86_64 (CachyOS/Arch, Wayland and Steam/Proton are the documented focus; RADV/Mesa).
- Bash, Python 3.10+ (standard library only) and Git (source operations only).
- Installed OptiScaler: root containing `OptiScaler.ini` and an official unmodified `libxess_fg.dll` compatible with XeFG **1.3.1.78** or **1.3.4.95** (not redistributed).
- To install the public payload: official `MFGUnlocker-v1.7.3.zip` from https://github.com/dashdogy/MFG-Unlocker/releases/tag/v1.7.3 (SHA-256 `004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222`). The installer downloads nothing and never auto-accepts third-party licenses.
- A D3D12 game compatible with OptiScaler and a replaceable DLSS-G provider; **Final Fantasy XVI** is the reference test.

#### Windows x64 (experimental)

- Windows 10/11 x64, AMD RDNA 2 GPU, current Adrenalin driver.
- OptiScaler with `OptiScaler.ini` and an official compatible `libxess_fg.dll`.
- Python 3.10+ to run `tools/prepare_local_deps.py` locally, `tar.exe` or 7-Zip, and the release assets.
- The native Windows path was **validated in game on 2026-12-17** in the reference configuration (Windows 11 Pro 26H2, RX 6950 XT, FFXVI 1.03, D3D12, 2560×1440, 3× FG, model 16, Hybrid7); other GPUs, games and drivers were not validated natively. Follow the manual guide [docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md) and keep backups.

### Quick install on Linux (from release assets)

Download the release files below (the `<BUILD_ID>` suffix is the short build ID of the release) into one folder:

- `XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip`
- `XeFG-RDNA2-Linux-0.2.0-rdna2-source.tar.gz`
- `XeFG-RDNA2-Linux-installer-0.2.0-rdna2.tar.gz`
- `redistribution-report.json`
- `SHA256SUMS`

Verify checksums and extract the installer tarball:

```bash
sha256sum -c SHA256SUMS
tar -xzf XeFG-RDNA2-Linux-installer-0.2.0-rdna2.tar.gz
cd XeFG-RDNA2-Linux-0.2.0-rdna2-installer
```

Diagnose (read-only), preview and install offline:

```bash
./install.sh --doctor

./install.sh --dry-run \
  --optiscaler-dir "/path/to/OptiScaler" \
  --payload-archive "/path/to/XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip" \
  --mfg-unlocker "/path/to/MFGUnlocker-v1.7.3.zip" \
  --offline

./install.sh --install --offline --non-interactive --yes \
  --optiscaler-dir "/path/to/OptiScaler" \
  --payload-archive "/path/to/XeFG-RDNA2-Linux-0.2.0-rdna2-payload-<BUILD_ID>.zip" \
  --mfg-unlocker "/path/to/MFGUnlocker-v1.7.3.zip"
```

After installation, use `--verify`, `--update`, `--rollback` or `--uninstall` against the selected OptiScaler root:

```bash
./install.sh --optiscaler-dir "/path/to/OptiScaler" --verify
python3 tools/verify_install.py --optiscaler-dir "/path/to/OptiScaler" --report "$HOME/xefg-verify.json"
./install.sh --optiscaler-dir "/path/to/OptiScaler" --rollback
./install.sh --optiscaler-dir "/path/to/OptiScaler" --uninstall
```

The installer writes only `custom/XeMFG XMX/dlssg/`, `plugins/dlssg_to_xefg_loader.asi` and local state `.xefg-rdna2/` inside the selected OptiScaler root. `OptiScaler.ini`, `libxess_fg.dll`, other providers, game files and Proton prefixes are untouched.

### In-game configuration and verification (Linux)

1. Start the game through Steam/Proton (or Faugus) with OptiScaler loaded.
2. Open the OptiScaler menu, select **XeMFG XMX** as the DLSS-G provider, choose **WMMA** as the network path, enable DLSS-G/frame generation 3× and save.
3. Inspect `custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log`:

```bash
grep -E 'programs_build|wmma_rdna2_profile|wmma_rdna2_dispatch|WMMA route|eval_summary|Session end' \
  "/path/to/OptiScaler/custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log" | tail -25
```

Success signs:

- `programs_build "state":"match","id":"<BUILD_ID>"` — expected build loaded.
- `wmma_rdna2_profile` with `effective_profile":"hybrid7"` and `fallback_reason":"none"` when Hybrid7 is accepted; experimental adapters also log `"experimental_adapter":true`.
- `wmma_rdna2_dispatch` with `used_dot4":true`, `execute_success":true` and consistent Wave32/Stock counters.
- `eval_summary` with `warn=0` and `fail=0`; clean exit with `Session end (clean exit)`.

#### Force Stock or use an explicit override

- Uncheck **RDNA 2 Hybrid7** in the OptiScaler menu or set `Rdna2Hybrid7 = false` in the INI.
- Per game, use `XEFG_RDNA2_PROFILE=stock` in Steam launch options (`%command%`) or Faugus.
- Use `XEFG_RDNA2_DOT4=0` to disable DOT4/WMMA while keeping WMMA active in Stock.
- `XEFG_RDNA2_PROFILE=hybrid7-experimental` remains accepted as an explicit override alias; it locks the checkbox for that session. Remove overrides to return to automatic/menu control.

### Windows x64 — how to test

The officially validated focus is Linux/Proton, but the release also provides CI-verified x64 PE DLL/ASI binaries. On **2026-12-17**, the public Windows x64 `v0.2.0-rdna2` build (`fa83858f7f87`) was **tested and approved in native Windows 11 gameplay** in the reference configuration: Windows 11 Pro 26H2, RX 6950 XT, FFXVI 1.03 (D3D12, 2560×1440, 3× FG, model 16), `libxess_fg.dll` 1.3.1.78 and OptiScaler 10.0.0-dev `d5d0bb91`. Stock, Auto, explicit Hybrid7 and `XEFG_RDNA2_DOT4=0` fallback sessions logged `programs_build` `fa83858f7f87`, `execute_success=true`, `warn=0`, `fail=0` and clean exit; under Hybrid7, `fallback_reason=none`, mask `0x1C238` and `used_dot4=true`.

- The **RX 6950 XT** selects Hybrid7 automatically with WMMA on native Windows when the requirements pass (validated in Windows 11 gameplay in the configuration above). For daily use, keep the original build: a local experimental reconstruction variant (`h_reuse`/mixed) was bit-exact and had an internal dispatch-time gain, but tied in ABBA FPS and is not distributed.
- The **other RX 6000 cards** remain on **Stock** on native Windows (`experimental_requires_wine`); they were not physically validated on Windows. Their automatic experimental Hybrid7 is restricted to Linux/Wine/Proton.
- The `.sh` installer is Linux-only; on Windows, installation is **manual through PowerShell**: run `tools/prepare_local_deps.py` from the installer tarball to extract the local MFG-Unlocker data, merge it into the payload's `xefg_mfg_programs`, copy `custom\XeMFG XMX` and `plugins\dlssg_to_xefg_loader.asi` into the OptiScaler root (with backup), select **WMMA** and inspect the log.

The complete step-by-step guide with PowerShell commands, hash verification, backup, logs, rollback and the Windows 11 validation details/limitations is in **[docs/rdna2/WINDOWS.md](docs/rdna2/WINDOWS.md)**.

### Manual alternative and local preparation

To install without the installer, copy the payload preserving this exact layout:

```text
custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.dll
custom/XeMFG XMX/dlssg/xefg_mfg_programs/...
custom/XeMFG XMX/dlssg/LICENSE
custom/XeMFG XMX/dlssg/LICENSE-MFG-Unlocker.txt
custom/XeMFG XMX/dlssg/LICENSE-MinHook.txt
custom/XeMFG XMX/dlssg/NOTICE.md
plugins/dlssg_to_xefg_loader.asi
```

Do not overwrite `OptiScaler.ini`, `libxess_fg.dll` or another provider DLL; keep backups and hashes of replaced files. The release payload contains 530 A/C files plus `manifest.json`; the 145 local MFG-Unlocker files (138 of them category E) stay outside the ZIP and can be prepared with:

```bash
python3 tools/prepare_local_deps.py \
  --mfg-unlocker "/path/to/MFGUnlocker-v1.7.3.zip" \
  --output "/path/to/prepared-deps"
```

The command verifies the official ZIP/DLL, extracts 54 DXIL programs, 83 Vulkan models, 3 `input_copy_*.spv`, manifests, notices and the fatbin, and performs no network access. These files are not redistributed by this project.

### Troubleshooting and updates

- See [docs/rdna2/INSTALLATION.md](docs/rdna2/INSTALLATION.md) for installer options, local state, rollback and uninstallation.
- See [docs/rdna2/TROUBLESHOOTING.md](docs/rdna2/TROUBLESHOOTING.md) for error messages and likely causes.
- See [docs/rdna2/LAUNCHER.md](docs/rdna2/LAUNCHER.md) for the `tools/rdna2.py` launcher and A/B comparisons (Stock, Hybrid7, Wave32, Wave64).
- For a Stock comparison, disable Hybrid7 from the menu/INI or set `XEFG_RDNA2_PROFILE=stock` only in the game process.
- The native Qt 6/QML GUI (`gui/`) is a thin client of the same CLI installer; see [`gui/README.md`](gui/README.md) to build and test it.

### Local builds, tests and GitHub Actions

In a Git checkout with Bash, Python 3.10+, Git and GCC with C++20/ASan/UBSan:

```bash
python3 tools/check_source_tree.py
python3 tools/check_distribution.py
bash tools/audit-linux.sh quick
python3 -B -m unittest discover -s tests/distribution -p 'test_*.py' -v
```

The full suite with the 91 external inputs (in a separate copy) and the optional Windows cross-build (clang-cl, lld-link, llvm-ml, MSVC SDK via xwin, Vulkan-Headers v1.4.363) are described in [docs/rdna2/BUILD.md](docs/rdna2/BUILD.md). The public `linux.yml` workflow runs integrity, ShellCheck, Python/C++ tests and distribution checks; `windows-build.yml` builds the DLL, ASI, WMMA shaders and packages the clean A/C payload. Both use `contents: read` and do not publish releases automatically.

### Limitations, licenses and credits

- **Physical validation:** the RX 6950 XT was validated in Final Fantasy XVI on Linux/Proton (RADV, 2560×1440, 3×, DOT4/Hybrid7) and, on 2026-12-17, also in native Windows 11 Pro 26H2 (D3D12, 2560×1440, 3×, model 16, Hybrid7, driver 32.0.21045.35002, `libxess_fg.dll` 1.3.1.78 and OptiScaler 10.0.0-dev `d5d0bb91`). Other RX 6000 cards have synthetic policy coverage only; other GPUs, games, drivers and resolutions were not validated natively. The local experimental reconstruction variant was bit-exact and reduced internal dispatch time, but tied in FPS; no FPS gain, visual quality, latency or universal RDNA 2 compatibility is promised.
- **No Intel data in Git:** the repository contains no DLL, ASI, compiled shaders, models, weights or Intel runtime. The public release payload contains 530 A/C files (9 A, 521 C) plus `manifest.json`; the 145 local MFG-Unlocker files (including 138 category E) stay outside the ZIP. `libxess_fg.dll` and OptiScaler are external user dependencies and are not redistributed.
- **Licenses:** RDNA 2 modifications by Gatuno-linux, December 2026, under GNU GPL v3.0-or-later (`LICENSE`). Based on [build 460](https://github.com/kedaitinh12/dlssg-to-xefg-xmx/commit/cf71f1cf7576b0bb3340d2294209f643ad669156) by kedaitinh12, lineage `FakeMichau/dlssg-to-xefg` → `realdody/dlssg-to-xefg-xmx` → `kedaitinh12/dlssg-to-xefg-xmx`. Integrates components from [MFG-Unlocker by dashdogy](https://github.com/dashdogy/MFG-Unlocker), with further credits to Coldwood1026/OptiScaler, Magpie Experimental and larp-dilih in [NOTICE.md](NOTICE.md). See also [third-party notices](NOTICE.md) and the [Intel XeSS-derived program-data notice](third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt).
- **Privacy:** when reporting issues, use sanitized reports (`--doctor --report`/`--verify --report`) and relevant log lines without tokens, account names, full personal paths, serial numbers, UUIDs, saves or captures containing personal data.
