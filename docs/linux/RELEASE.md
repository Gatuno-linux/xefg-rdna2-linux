# Build, validação e distribuição

## Checklist local Linux

```bash
python3 tools/check_source_tree.py
python3 tools/check_distribution.py
bash tools/audit-linux.sh quick
python3 -B -m unittest discover -s tests/distribution -p 'test_*.py' -v
python3 -B tools/present/test_pacing_lab.py
python3 -B tools/present/test_cadence.py
python3 -B tools/present/test_memory.py
XEFG_SYNTAX_STUB_SHADERS=1 bash tests/vulkan_runtime/check_syntax.sh clang++ g++
```

Execute estas validações em clone/cópia limpa quando o resultado for usado
como evidência de release. O `check_source_tree.py` usa o índice Git; não
inclua `PROMPT` local, logs, capturas, CSV de benchmark, ZIP, DLL ou SDKs.

## Compilação cruzada PE

O procedimento está em [BUILD.md](../rdna2/BUILD.md). Requer `clang-cl`,
`lld-link`, `llvm-ml`, árvore MSVC CRT/Windows SDK em formato xwin e
Vulkan-Headers v1.4.363. Sem esses componentes, registre o build como
**não verificado**; não declare PE validado apenas por sintaxe.

```bash
export XEFG_MSVC_DIR="$HOME/xefg-cross/msvc"
export XEFG_VULKAN_INCLUDE_DIR="$HOME/xefg-cross/Vulkan-Headers/include"
export XEFG_CROSS_OUT="$(mktemp -d)"
bash tools/cross-build-rdna2.sh
```

## Empacotamento

- `tools/build_distribution.py` e `tools/check_distribution.py` validam
  manifestos, metadados e o conteúdo redistribuível.
- O payload público contém apenas arquivos A/C; dados locais do MFG-Unlocker
  (categoria E), `libxess_fg.dll` e OptiScaler ficam fora do Git e do pacote.
- Preserve `LICENSE`, `NOTICE.md`, avisos de terceiros e atribuições.
- Não publique releases, pacotes, branches remotas ou pushes sem autorização
  explícita. Gere artefatos locais e registre hashes/limitações no HANDOFF.
