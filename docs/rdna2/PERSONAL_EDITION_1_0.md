# XeFG RDNA 2 Linux — RX 6950 XT Personal Edition 1.0

**[Instalação online no CachyOS (1.0.0-3)](RELEASE_1_0_3.md)** — a seção abaixo registra o kit privado original. O kit público é preparado automaticamente a partir do build 6e4f2880e9bf.

Edição pessoal estável (`1.0`), instalável, verificável e reversível sobre o **runtime PE32+ x86-64 congelado da RC3 (`1.0-rc3` / `rc3rx6950`)**, mantendo **Stock** e **Hybrid7** (`0x1C238` fase 1; `0x00000238` fase 2 no `3×`) intactos e sem qualquer alteração em `src/`.

**Revisão anterior do pacote Arch/CachyOS — 1.0.0-2.** O instalador bloqueia conteúdo divergente com o mesmo identificador de build, mesmo quando a versão declarada aumenta. A revisão mantém o runtime RC3. As referências a 1.0.0-1 abaixo descrevem a primeira edição estável.

## 1. Separação explícita de versões

| Camada | Identificador | Observação |
| --- | --- | --- |
| Edição pessoal (rótulo público) | `1.0` | Edição consolidada RX 6950 XT Personal Edition |
| Pacote Arch/CachyOS e ferramentas da edição | `1.0.0` (`xefg-rdna2-rx6950xt-personal 1.0.0-2`) | Estritamente superior a `1.0.rc3-1` no `vercmp` (`1.0.0-1 > 1.0.rc3-1`), sem `epoch`, sem `replaces`/`provides`/`conflicts` |
| Runtime PE32+ congelado | `1.0-rc3` (`rc3rx6950`) | Binários preservados byte a byte da RC3; zero recompilação |
| Motor base do instalador genérico | `0.2.0-rdna2` (manifesto v1) | Compatível com `xefg-rdna2-linux` e fluxos genéricos |

A atualização do pacote de ferramentas de `1.0.rc3-1` para `1.0.0-1` é **idempotente** em jogos que já executam o runtime `1.0-rc3` (`rc3rx6950`): a interface reconhece o estado como **"Já está atualizado"** e não oferece falsa atualização nem reinstalação destrutiva.

## 2. Garantias da versão 1.0

### Reparo transacional sem perda de dados (`--install --repair`)
- **Planejamento prévio único** (`build_repair_plan`): valida permissões, espaço livre (`2×` payload + backups), conflitos (outra DLL provedora, arquivos não gerenciados), symlinks e hardlinks (`st_nlink > 1`) antes de qualquer escrita.
- **Prova de propriedade estrita:** nunca apaga arquivos por nome sem correspondência SHA-256 no `state.json`. Em `corrupted` ou `unmanaged_manual` com arquivos presentes, recusa apagar sem adoção explícita idêntica byte a byte (`--adopt-existing`). Arquivos gerenciados modificados manualmente pelo usuário também são preservados e bloqueiam o reparo.
- **Journal durável v2 (`applying` → `committed`):** qualquer falha, `ENOSPC` ou `SIGKILL` antes do commit restaura o estado exato anterior (inclusive permissões, lacunas degradadas e snapshots anteriores de rollback). Após o commit, a recuperação conclui apenas a limpeza pendente sem reverter a transação confirmada. A recuperação é idempotente e compatível com journals v1.
- **Preservação do histórico:** se a instalação degradada possuía um snapshot de rollback íntegro compatível (ex.: versão anterior `1.0-rc2`), ele é preservado após o reparo; diretórios desconhecidos dentro de `.xefg-rdna2/` nunca são apagados.

### Proteção contra downgrade silencioso e ordenação estrita de versões
- **Classificador único** (`classify_transition`) compartilhado por CLI, `--inspect-target --json`, `--dry-run` e GUI.
- Comparação numérica estrita (`1.0-rc1 < 1.0-rc2 < 1.0-rc3 < 1.0-rc9 < 1.0-rc10 < 1.0 == 1.0.0 < 1.0.1 < 1.1 < 1.10`; `0.0.0-adopted < 0.2.0-rdna2 < 0.2.1-rdna2`), ignorando `+buildmeta` e bloqueando conservadoramente strings não ordenáveis (`unknown_version`).
- Bloqueia **downgrade** (`1.0-rc3 → 1.0-rc2`, `1.0.0 → 1.0-rc3`), **build diferente na mesma versão**, **conteúdo divergente no mesmo build** e **edição incompatível** — sem atalho em `--yes`, `--non-interactive` ou `--repair`.
- **Guarda TOCTOU (`--expected-state-fingerprint`):** a GUI passa o fingerprint observado na prévia; se o estado em disco mudar antes da confirmação, a operação é recusada.
- **Rollback explícito preservado:** `Restaurar versão anterior` (`--rollback`) continua funcionando exclusivamente sobre snapshots locais íntegros.

## 3. Uso pela interface gráfica e CLI

- **Menu KDE:** **XeFG para OptiScaler** (`xefg-rdna2-rx6950xt-gui`), com detecção automática de jogos Steam/Faugus, layout dividido do OptiScaler (ex.: `OptiScaler.ini` na raiz e arquivos em `OptiScaler/`), kit pessoal em `$XDG_DATA_HOME/xefg-rdna2-rx6950xt-personal/current`, confirmação explícita e verificação automática pós-operação.
- **CLI offline:**

```bash
# Diagnóstico somente leitura
xefg-rdna2-rx6950xt-install --doctor --json

# Inspeção somente leitura de um jogo/OptiScaler
xefg-rdna2-rx6950xt-install --inspect-target "/caminho/para/Jogo" --json

# Simulação sem escrita e reparo transacional
xefg-rdna2-rx6950xt-install --install --repair --dry-run --non-interactive \
  --optiscaler-dir "/caminho/para/Jogo" \
  --payload-dir "/caminho/para/kit/payload" \
  --deps-dir "/caminho/para/deps/xefg_mfg_programs"

# Verificação, rollback explícito e desinstalação limpa
xefg-rdna2-rx6950xt-install --verify --optiscaler-dir "/caminho/para/Jogo"
xefg-rdna2-rx6950xt-install --rollback --optiscaler-dir "/caminho/para/Jogo"
xefg-rdna2-rx6950xt-install --uninstall --optiscaler-dir "/caminho/para/Jogo"
```

## 4. Rollback separado por camada

1. **Pacote Arch/CachyOS (ferramentas e GUI):** reinstale a cópia preservada do pacote anterior (`1.0.rc3-1`) com `pacman -U` quando desejar reverter apenas a GUI/CLI.
2. **Dados privados (`$XDG_DATA_HOME/xefg-rdna2-rx6950xt-personal/`):** o link `current` aponta para `releases/<versao>` (ex.: `releases/1.0-rc3`); a recuperação privada mantém o kit congelado sem depender de laboratórios temporários.
3. **Cada jogo individualmente:** use **Restaurar versão anterior** na GUI ou `xefg-rdna2-rx6950xt-install --rollback --optiscaler-dir "/caminho/para/Jogo"` (ou `--uninstall` para remover apenas os arquivos gerenciados, preservando `OptiScaler.ini`, `libxess_fg.dll`, saves e perfis).

## 5. Limites honestos
- O runtime PE32+ (`1.0-rc3` / `rc3rx6950`) permanece congelado em relação à RC3; a fase 1.0 consolida confiabilidade do instalador, GUI, empacotamento e recuperação sem alterar código de shader, `src/`, `Stock` ou `Hybrid7`.
- Validação física prolongada de gameplay específica do binário RC3 permanece registrada como etapa manual separada (o histórico da M5 `m5rx6950b` não substitui teste em jogo de uma nova compilação).
- `libxess_fg.dll` oficial compatível (`1.3.1.78` ou `1.3.4.95`) e os 668 programas externos (`xefg_mfg_programs`, categoria E) não são redistribuídos no código-fonte nem no pacote Arch.
