# Validação e compilação da RC11

[English](#english) · [Visão geral](../../README.md) · [Perfis](LAUNCHER.md)

## 1. Verificar o código em Linux

Use um clone Git, pois as ferramentas consultam o índice e o identificador do commit. No Arch Linux e CachyOS, as dependências dos testes são Git, Bash, Python, GCC, Binutils, Clang e as bibliotecas de sanitização do compilador. Execute os comandos na raiz.

```bash
python3 tools/check_source_tree.py
bash tools/audit-linux.sh quick
```

A primeira verificação confere o índice Git, as licenças e o manifesto. A segunda testa o launcher, os resultados A/B sintéticos, o verificador de pacotes, o inventário simulado e as políticas C++ com ASan e UBSan. Os testes abrem sockets Unix locais temporários. Não precisam de sessão Steam, driver de GPU ou jogo.

## 2. Preparar uma cópia local para a suíte completa

Use uma cópia separada para evitar misturar dependências com a árvore de publicação. É necessário ter um clone local autorizado do [projeto original](https://github.com/kedaitinh12/dlssg-to-xefg-xmx) com o commit `cf71f1cf7576b0bb3340d2294209f643ad669156`. Um clone raso pode não conter essa revisão.

```bash
upstream=/caminho/para/o/clone-original
git -C "$upstream" cat-file -t cf71f1cf7576b0bb3340d2294209f643ad669156
python3 tools/restore_external.py "$upstream"
bash tools/audit-linux.sh full
```

O script lê objetos Git locais e valida os SHA-256 antes de gravar. Se um arquivo existente for diferente, a operação para sem substituí-lo. Repetir o comando verifica os arquivos já presentes.

| Arquivos locais | Quantidade | Uso |
| --- | ---: | --- |
| `third_party/xefg_mfg_programs/vulkan/*.spv` | 86 | Programas Vulkan e três shaders de cópia |
| `third_party/glslang/glslang.exe` | 1 | Ferramenta Windows para geração de shaders |
| `src/MfgPort/{HalfInputs,XeFGFlowUp,XeFGSplatPadded}.h` | 3 | Shaders compilados em tabelas C++ |
| `src/MfgPort/RuntimeLayout.generated.h` | 1 | Tabelas geradas de identificação do runtime |

A suíte completa acrescenta verificações dos programas Vulkan, do leitor de layouts e da sintaxe com Clang e GCC. Parte desses testes usa substitutos locais das APIs Windows. O script de restauração não executa o compilador Windows nem faz downloads. Os 91 arquivos ficam fora do Git. Para compartilhar fontes, use `git archive HEAD` em vez de compactar a pasta de trabalho.

Para preparar localmente o conjunto de programas externos a partir de uma release oficial do MFG-Unlocker fornecida pelo usuário, use `python3 tools/prepare_local_deps.py --mfg-unlocker CAMINHO/MFGUnlocker-v1.7.3.zip --output DIR`; o script valida hashes fixados e não acessa a rede. O `glslang.exe` Windows é apenas ferramenta de build: em Linux, `tools/GenerateXeFgCoopMat.py --glslang` aceita o `glslangValidator` oficial da distribuição. Consulte [INSTALAÇÃO](INSTALLATION.md), [DISTRIBUIÇÃO](DISTRIBUTION.md) e [DEPENDÊNCIAS](DEPENDENCIES.md).

## 3. Compilação cruzada opcional

A compilação para Windows x64 exige `clang-cl`, `lld-link`, `llvm-ml`, uma árvore local MSVC CRT/Windows SDK no formato xwin e Vulkan-Headers v1.4.363. Confira as condições dos fornecedores antes de obter as dependências. Use uma pasta de saída nova.

```bash
export XEFG_MSVC_DIR="$HOME/xefg-cross/msvc"
export XEFG_VULKAN_INCLUDE_DIR="$HOME/xefg-cross/Vulkan-Headers/include"
export XEFG_CROSS_OUT="$(mktemp -d)"
bash tools/cross-build-rdna2.sh
```

O script gera a DLL do provedor e o carregador ASI. O identificador padrão usa os 12 primeiros caracteres do commit. A compilação não gera uma distribuição completa para o jogo. Os projetos do Visual Studio e os scripts de geração têm requisitos próprios, incluindo ferramentas e downloads externos. Eles não são executados pela CI desta edição.

## English

Use a Git checkout with Bash, Git, Python 3.10+, GCC with C++20, ASan and UBSan, and standard Linux build tools. Run the commands in section 1 for offline tests. Local Unix sockets must be available.

For extended tests, also install Clang. In a separate working copy, point `upstream` in section 2 at an authorized local clone containing the pinned build 460 commit. The restore tool checks 86 SPIR-V files, one glslang executable and four generated headers against [SHA-256 hashes](../../external-sha256.json). It refuses conflicting files. Keep all restored inputs local.

Section 3 requires the MSVC CRT and Windows SDK in xwin layout, Vulkan-Headers v1.4.363 and the LLVM tools listed above. The cross-build emits a provider DLL and loader ASI. Neither the Linux tests nor the cross-build validate gameplay.

For a locally authorized installation flow with a prepared payload, and for local extraction of pinned program data from a user-supplied official MFG-Unlocker v1.7.3 archive, see [INSTALLATION.md](INSTALLATION.md), [DISTRIBUTION.md](DISTRIBUTION.md) and [DEPENDENCIES.md](DEPENDENCIES.md). The Windows `glslang.exe` is build-only; the Python generator accepts a Linux `glslangValidator` via `--glslang`.

### Source-only runtime syntax check

`XEFG_SYNTAX_STUB_SHADERS=1 bash tests/vulkan_runtime/check_syntax.sh clang++ g++` uses temporary array declarations for the three absent shader headers in a clean checkout. This parses C++ against Linux stubs without linking or executing any shaders. The full validation with external data remains separate. The cross-build accepts `--msvc` instead of `XEFG_MSVC_DIR` and creates a unique temporary output by default. Set `--out` to select a dedicated location.
