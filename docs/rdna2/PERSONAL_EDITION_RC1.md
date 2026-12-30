# XeFG RDNA 2 Linux — RX 6950 XT Personal Edition 1.0 RC1

Edição pessoal local, instalável e reversível sobre o runtime PE32+ x86-64 congelado da fase M5 (`m5rx6950b`). Esta entrega separa claramente:

- **Versão da edição pessoal:** `1.0-rc1` (`rx6950xt-personal`, pacote Arch `xefg-rdna2-rx6950xt-personal`, `pkgver=1.0.rc1`)
- **Versão das ferramentas:** `0.2.0-rdna2`
- **Schema de manifesto:** `1`
- **ID PE congelado:** `m5rx6950b`

O pacote pessoal **não** declara `replaces` nem `provides` de `xefg-rdna2-linux`, evitando substituição acidental do pacote genérico.

## 1. Perfis e limites de escopo
- `Stock` e `Hybrid7` (`0x1C238` na fase 1; `0x00000238` na fase 2 em `3×`) permanecem intactos.
- Nenhum código de `src/`, shader, peso, política PCI, compilação de PSO ou pacing foi alterado na M6.
- A embalagem não produz ganho de FPS nem de qualidade visual.
- Captura visual, dumps e instrumentações experimentais permanecem desligados por padrão.

## 2. Recomendação informativa (somente leitura)
- GPU alvo: AMD Radeon RX 6950 XT (`1002:73a5`), driver RADV (`vulkan-radeon`)
- Sessão: CachyOS KDE Plasma em KWin Wayland nativo, `2560×1440@180 Hz`, VRR automático
- `OptiScaler.ini` (não editado pelo instalador nem pela GUI):
  - `[DLSSG] OverrideInterpolationCount = 2` (`3×`)
  - `[Framerate] FramerateLimit = 179`
  - `[FrameGen] Overlap = auto` (não usar `aftercapture` em `3×`)
- Configuração de VRR automático não comprova VRR ativo em jogo; confirme via telemetria DRM em execução.

## 3. Montagem offline do kit privado (sem downloads)
O kit privado (`rx6950xt-personal-1.0-rc1-kit`) contém apenas os PEs M5 intactos, `build_id.txt`, licenças/notices, `mfg_programs.sha256`, `manifest.json` e `SHA256SUMS`. Os **668 programas externos** (`xefg_mfg_programs/*`) são referenciados com `source: "deps"` e **não** são redistribuídos dentro do kit.

```bash
python3 -B tools/build_personal_edition.py \
  --edition-dir /caminho/para/edition-m5 \
  --programs-dir /caminho/para/xefg_mfg_programs \
  --output /caminho/para/rx6950xt-personal-1.0-rc1-kit
```

Para validar apenas um kit já montado:
```bash
python3 -B tools/build_personal_edition.py \
  --verify-kit /caminho/para/rx6950xt-personal-1.0-rc1-kit \
  --programs-dir /caminho/para/xefg_mfg_programs
```

## 4. Instalação, diagnóstico, atualização, rollback e remoção (CLI)
Todos os comandos abaixo operam somente em modo offline e exigem destino explícito (`--optiscaler-dir`) para operações mutáveis:

```bash
# Diagnóstico somente leitura (exibe diferenças frente à recomendação)
xefg-rdna2-rx6950xt-install --doctor --json

# Simulação sem escrita
xefg-rdna2-rx6950xt-install --offline --dry-run --install \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-dir "/caminho/para/rx6950xt-personal-1.0-rc1-kit/payload" \
  --deps-dir "/caminho/para/xefg_mfg_programs"

# Instalação transacional
xefg-rdna2-rx6950xt-install --offline --install --yes \
  --optiscaler-dir "/caminho/para/OptiScaler" \
  --payload-dir "/caminho/para/rx6950xt-personal-1.0-rc1-kit/payload" \
  --deps-dir "/caminho/para/xefg_mfg_programs"

# Verificação de integridade
xefg-rdna2-rx6950xt-install --verify --optiscaler-dir "/caminho/para/OptiScaler"

# Reversão / desinstalação (preserva arquivos de terceiros e OptiScaler.ini)
xefg-rdna2-rx6950xt-install --rollback --optiscaler-dir "/caminho/para/OptiScaler"
xefg-rdna2-rx6950xt-install --uninstall --optiscaler-dir "/caminho/para/OptiScaler"
```

## 5. Empacotamento local Arch/CachyOS (somente ferramentas)
```bash
python3 -B tools/package-linux.py \
  --edition personal-rx6950xt \
  --output /caminho/novo/linux-tools-pkg \
  --build
```
O pacote de ferramentas não inclui DLLs, ASI nem programas externos MFG.
