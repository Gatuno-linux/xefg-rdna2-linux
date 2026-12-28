# XeFG RDNA 2 — GUI nativa KDE (Qt 6 / QML)

Interface nativa em Qt 6/QML com tema Breeze, controles Kirigami e textos em
português brasileiro e inglês. É um cliente fino do mesmo backend do CLI
(`tools/install.py`) e do launcher de laboratório; não reimplementa regras
de instalação nem edita `OptiScaler.ini`, perfis de jogos, saves ou prefixos.

## Estado

- **Implementado e compilado:** janela Qt 6/QML, detecção de ambiente/GPU/
  OptiScaler, descoberta somente leitura de jogos Steam/Faugus, status/verify,
  exportação de relatório JSON sanitizado, ações transacionais com confirmação
  (instalar/atualizar/rollback/desinstalar), catálogo de perfis, prévia de
  opções de lançamento (Stock/Hybrid7) e recomendações de pacing 2×/3×.
- **Validado em laboratório Linux:** build CMake/Ninja e smoke test headless
  com `QT_QPA_PLATFORM=offscreen`; o teste executa doctor/status/perfis e
  confere a exportação sem caminho pessoal.
- **Pendente:** revisão visual/interação em sessão KDE real, acessibilidade
  assistiva, integração de benchmark, edição explícita de perfis por jogo
  (quando o contrato CLI existir), empacotamento `.desktop` e instalação
  system-wide.

## Dependências

- Qt 6.5+ com `Core`, `Gui`, `Qml`, `Quick`, `QuickControls2`.
- Runtime QML do KDE: `org.kde.kirigami`, `org.kde.desktop` (Breeze) e
  `QtQuick.Dialogs`.
- Python 3.10+ e o próprio checkout do projeto (`tools/install.py`).

No CachyOS/Arch, os pacotes usuais são `qt6-base`, `qt6-declarative`,
`qt6-svg`, `kirigami` e `kf6-*` correspondentes; o projeto não instala nem
altera pacotes automaticamente.

## Compilar e executar

```bash
cmake -S gui -B build/gui -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/gui -j2
./build/gui/xefg-rdna2-gui
```

O binário encontra o checkout por `XEFG_REPO_ROOT` ou pelo caminho compilado
da árvore-fonte. Ao executar fora do checkout:

```bash
XEFG_REPO_ROOT=/caminho/para/xefg-rdna2-linux ./xefg-rdna2-gui
```

Teste sem servidor gráfico:

```bash
bash gui/smoke-test.sh
```

## Operações e segurança

- `Atualizar diagnóstico` executa `--doctor --json` e consulta o status da
  raiz escolhida; o log mostra os comandos e a saída sanitizada.
- A aba **Instalação** só altera a raiz OptiScaler selecionada, com
  confirmação explícita; usa o lock, staging, backup e journal do CLI. Os
  campos de payload/MFG-Unlocker são caminhos locais fornecidos pelo usuário.
- `Rollback` e `Desinstalar` também pedem confirmação e não removem arquivos
  de terceiros.
- A aba **Diagnóstico** lista jogos detectados em Steam/Faugus; escolher um
  jogo com OptiScaler apenas preenche a raiz selecionada. Também mostra a
  linha somente leitura `vkd3d handoff` (modo/validade de env, caches
  encontrados, build VKS4 e resumo do log adaptativo) vinda do mesmo
  `--doctor --json`; nada é aplicado ou editado.
- A aba **Perfis e pacing** é somente leitura: mostra comandos copiáveis para
  o launcher e para `pacing_lab.py`, sem tocar no perfil instalado. O comando
  2× de laboratório gera `Overlap=aftercapture` (candidato experimental) e o
  3× gera 179 FPS sem overlap; são recomendações experimentais, não políticas
  aplicadas silenciosamente.
- O empacotamento local Arch/CachyOS (wrapper, `.desktop` e ícone) é gerado
  por `tools/package-linux.py`; consulte [RELEASE.md](../docs/linux/RELEASE.md).
- O relatório exportado contém o diagnóstico/status já sanitizados e nunca
  sobrescreve um arquivo existente.
