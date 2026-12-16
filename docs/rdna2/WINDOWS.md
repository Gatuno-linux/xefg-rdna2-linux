# Windows x64 · teste experimental guiado (PT-BR e English)

> **Aviso importante / Important warning:** o foco oficial e validado deste projeto é **Linux + Steam/Proton (RADV)**. O build Windows x64 é compilado e verificado pela CI (PE32+ x64, exportações e shaders), mas **não foi validado em jogo nativo no Windows/Adrenalin**. Use apenas em uma instalação de teste, com backup. / The officially validated focus is **Linux + Steam/Proton (RADV)**. The Windows x64 build is compiled and checked by CI (PE32+ x64, exports and shaders), but it has **not been validated in a native Windows/Adrenalin game session**. Use only in a test installation, with backups.

## Português (Brasil)

### O que esperar no Windows nativo

| GPU | Comportamento no Windows nativo |
| --- | --- |
| RX 6950 XT (`1002:73a5`) | Pode selecionar **Hybrid7** automaticamente no caminho **WMMA** se identidade, SM 6.6, DOT4 e os sete shaders forem aceitos. Ainda assim, o comportamento nativo no Windows não foi testado em jogo. |
| Outras RX 6000 da [lista elegível](COMPATIBILITY.md) (`73af`, `73bf`, `73df`, `73e0`, `73ef`, `73ff`, `7424`, `743f`) | Permanecem em **Stock** no Windows nativo. Se Hybrid7 for solicitado, o motivo registrado é `experimental_requires_wine`; o Hybrid7 experimental automático é restrito a Wine/Proton. Para testar Hybrid7 nessas placas, use Linux + Steam/Proton/Wine. |
| Outras GPUs | **Stock** ou não suportadas, conforme a política normal. |

Você ainda pode usar o Windows para testar o build, o caminho WMMA/Stock, a instalação manual e a coleta de logs — e é isso que esta página ensina.

### Requisitos

- Windows 10/11 x64 com GPU AMD RDNA 2 e driver AMD Adrenalin atualizado.
- Jogo em DirectX 12 compatível com OptiScaler e com o provedor DLSS-G substituível.
- OptiScaler instalado: a raiz deve conter `OptiScaler.ini` e o `libxess_fg.dll` oficial não modificado (XeFG 1.3.1.78 ou 1.3.4.95). O `libxess_fg.dll` **não** é redistribuído por este projeto.
- Python 3.10 ou superior instalado no Windows (`py --version` deve funcionar). Usamos apenas a biblioteca padrão para preparar os arquivos locais do MFG-Unlocker.
- `tar.exe` (nativo no Windows 10/11) ou 7-Zip para extrair o tarball do instalador.
- Os quatro anexos da release `v0.2.0-rdna2`: payload `.zip`, `source.tar.gz`, `installer.tar.gz` e `redistribution-report.json`, além de `SHA256SUMS`.
- O `MFGUnlocker-v1.7.3.zip` oficial obtido por você em https://github.com/dashdogy/MFG-Unlocker/releases/tag/v1.7.3 (SHA-256 esperado `004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222`). Ele é usado apenas para preparação local; não é redistribuído.
- Backup da pasta `custom\XeMFG XMX` e de `plugins\dlssg_to_xefg_loader.asi` caso já existam.

### Passo 1 — Baixar e conferir os arquivos

Coloque os anexos da release em uma pasta de trabalho, por exemplo `$env:USERPROFILE\Downloads\xefg-rdna2`, e confira os SHA-256 no PowerShell:

```powershell
$AssetDir = "$env:USERPROFILE\Downloads\xefg-rdna2"
Set-Location $AssetDir
Get-Content .\SHA256SUMS | ForEach-Object {
    $parts = $_ -split '\s+', 2
    $expected = $parts[0].ToLower()
    $name = $parts[1].Trim()
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $name).Hash.ToLower()
    if ($actual -ne $expected) { throw "SHA-256 divergente: $name" }
    "OK $name"
}
```

O `MFGUnlocker-v1.7.3.zip` também pode ser conferido:

```powershell
(Get-FileHash -Algorithm SHA256 .\MFGUnlocker-v1.7.3.zip).Hash.ToLower()
# deve ser 004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222
```

### Passo 2 — Extrair o tarball do instalador (ferramentas e manifestos)

O tarball do instalador contém `tools/prepare_local_deps.py` e os manifestos públicos necessários para preparar os arquivos locais. Ele **não** é um instalador `.exe`; no Windows usamos apenas as ferramentas e fazemos a cópia manual.

```powershell
Set-Location $AssetDir
tar -xzf .\XeFG-RDNA2-Linux-installer-0.2.0-rdna2.tar.gz
Set-Location .\XeFG-RDNA2-Linux-0.2.0-rdna2-installer
```

### Passo 3 — Preparar localmente os dados do MFG-Unlocker

```powershell
py -3 tools\prepare_local_deps.py `
  --mfg-unlocker "..\MFGUnlocker-v1.7.3.zip" `
  --output "..\prepared-deps"
```

O comando valida o ZIP oficial e grava em `..\prepared-deps` os 54 programas DXIL, os 83 modelos Vulkan, os três `input_copy_*.spv`, os manifestos, os avisos e o `xefg_cuda_layers.fatbin`. Esses arquivos são preparação local e **não devem ser redistribuídos**.

### Passo 4 — Montar a árvore de instalação

Extraia o ZIP do payload e misture os arquivos preparados dentro de `xefg_mfg_programs`:

```powershell
Set-Location $AssetDir
$Payload = Get-ChildItem .\XeFG-RDNA2-Linux-0.2.0-rdna2-payload-*.zip | Select-Object -First 1
$Stage = "$AssetDir\stage"
Remove-Item -Recurse -Force $Stage -ErrorAction SilentlyContinue
Expand-Archive -LiteralPath $Payload.FullName -DestinationPath $Stage -Force
Copy-Item -Recurse -Force "$AssetDir\prepared-deps\*" `
  "$Stage\custom\XeMFG XMX\dlssg\xefg_mfg_programs\"
```

A árvore final deve conter `custom\XeMFG XMX\dlssg\` (DLL do provedor, `xefg_mfg_programs\...`, licenças e `NOTICE.md`) e `plugins\dlssg_to_xefg_loader.asi`.

### Passo 5 — Copiar para a raiz do OptiScaler (com backup)

Descubra a pasta que contém `OptiScaler.ini` (normalmente a pasta do jogo ou `OptiScaler\`). Ajuste `$OptiRoot` no exemplo abaixo. Feche o jogo antes.

```powershell
$OptiRoot = "D:\Games\Final Fantasy XVI\OptiScaler"   # pasta que contém OptiScaler.ini
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Backup = "$AssetDir\backup-$Stamp"
New-Item -ItemType Directory -Force $Backup | Out-Null

if (Test-Path "$OptiRoot\custom\XeMFG XMX") {
    Copy-Item -Recurse "$OptiRoot\custom\XeMFG XMX" "$Backup\custom-XeMFG-XMX"
}
if (Test-Path "$OptiRoot\plugins\dlssg_to_xefg_loader.asi") {
    Copy-Item "$OptiRoot\plugins\dlssg_to_xefg_loader.asi" "$Backup\dlssg_to_xefg_loader.asi"
}

New-Item -ItemType Directory -Force "$OptiRoot\custom\XeMFG XMX\dlssg", "$OptiRoot\plugins" | Out-Null
Copy-Item -Recurse -Force "$Stage\custom\XeMFG XMX\dlssg\*" "$OptiRoot\custom\XeMFG XMX\dlssg\"
Copy-Item -Force "$Stage\plugins\dlssg_to_xefg_loader.asi" "$OptiRoot\plugins\"
```

Confira o build instalado e o hash da DLL (compare com `manifest.json` do payload, entrada `role: provider_dll`, ou com as notas da release):

```powershell
Get-Content "$OptiRoot\custom\XeMFG XMX\dlssg\xefg_mfg_programs\build_id.txt"
Get-FileHash -Algorithm SHA256 `
  "$OptiRoot\custom\XeMFG XMX\dlssg\dlssg_to_xefg_intel_is_better.dll"
```

Não sobrescreva `OptiScaler.ini`, `libxess_fg.dll` nem outros provedores em `custom\`.

### Passo 6 — Configurar o OptiScaler e o jogo

1. Inicie o jogo com o OptiScaler ativo e abra o menu dele como de costume.
2. Selecione **XeMFG XMX** como provedor de substituição do DLSS-G.
3. Selecione o caminho de rede **WMMA**.
4. Ative a geração de quadros/DLSS-G (3×) e, se disponível, a opção **RDNA 2 Hybrid7**. Na RX 6950 XT ela pode vir marcada automaticamente; nas demais RX 6000 no Windows nativo o esperado é Stock.
5. Salve as configurações e reinicie o jogo.

### Passo 7 — Conferir o log

O log fica ao lado da DLL do provedor:

```text
<OptiScaler>\custom\XeMFG XMX\dlssg\dlssg_to_xefg_intel_is_better.log
```

No PowerShell:

```powershell
$Log = "$OptiRoot\custom\XeMFG XMX\dlssg\dlssg_to_xefg_intel_is_better.log"
Select-String -Path $Log -Pattern `
  'programs_build|wmma_rdna2_profile|wmma_rdna2_dispatch|WMMA route|eval_summary|Session end' |
  Select-Object -Last 25
```

O que procurar:

- `programs_build "state":"match","id":"<build>"` — build correto carregado.
- `wmma_rdna2_profile` — na RX 6950 XT, `effective_profile":"hybrid7"` e `fallback_reason":"none"` quando aceito; nas outras RX 6000 no Windows nativo, `effective_profile":"stock"` com `fallback_reason":"experimental_requires_wine"`.
- `wmma_rdna2_dispatch` — quando Hybrid7 está ativo, `used_dot4":true` e `execute_success":true`.
- `eval_summary ... warn=0 ... fail=0` — avaliação sem avisos/falhas.
- `Session end (clean exit)` — encerramento limpo.

### Passo 8 — Reverter o teste no Windows

Feche o jogo e restaure o backup:

```powershell
Remove-Item -Recurse -Force "$OptiRoot\custom\XeMFG XMX"
if (Test-Path "$Backup\custom-XeMFG-XMX") {
    Copy-Item -Recurse "$Backup\custom-XeMFG-XMX" "$OptiRoot\custom\XeMFG XMX"
}
Remove-Item -Force "$OptiRoot\plugins\dlssg_to_xefg_loader.asi" -ErrorAction SilentlyContinue
if (Test-Path "$Backup\dlssg_to_xefg_loader.asi") {
    Copy-Item "$Backup\dlssg_to_xefg_loader.asi" "$OptiRoot\plugins\dlssg_to_xefg_loader.asi"
}
```

Não apague `OptiScaler.ini`, `libxess_fg.dll` nem outros arquivos de `plugins\` ou `custom\` que não sejam do XeFG.

### O que enviar ao relatar um teste no Windows

Inclua versão do Windows, modelo da GPU e ID PCI (`Get-CimInstance Win32_VideoController | Select-Object Name, PNPDeviceID`), versão do driver AMD, versão do OptiScaler, jogo e API (D3D12), e as linhas relevantes do log. Remova caminhos pessoais, nomes de conta, tokens, UUIDs, saves e capturas com dados pessoais.

## English

### What to expect on native Windows

| GPU | Native Windows behavior |
| --- | --- |
| RX 6950 XT (`1002:73a5`) | May automatically select **Hybrid7** on the **WMMA** path when identity, SM 6.6, DOT4 and the seven shaders pass. Native Windows gameplay is still unvalidated. |
| Other RX 6000 cards in the [eligible list](COMPATIBILITY.md) (`73af`, `73bf`, `73df`, `73e0`, `73ef`, `73ff`, `7424`, `743f`) | Stay on **Stock** on native Windows. If Hybrid7 is requested, the logged reason is `experimental_requires_wine`; automatic experimental Hybrid7 is restricted to Wine/Proton. Use Linux + Steam/Proton/Wine to test Hybrid7 on these cards. |
| Other GPUs | **Stock** or unsupported, following the normal policy. |

You can still use Windows to test the build, the WMMA/Stock path, manual installation and log collection — this page shows how.

### Requirements

- Windows 10/11 x64, an AMD RDNA 2 GPU and a current AMD Adrenalin driver.
- A DirectX 12 game compatible with OptiScaler and with a replaceable DLSS-G provider.
- OptiScaler installed: its root must contain `OptiScaler.ini` and an official unmodified `libxess_fg.dll` (XeFG 1.3.1.78 or 1.3.4.95). This project does **not** redistribute `libxess_fg.dll`.
- Python 3.10+ on Windows (`py --version` should work). Only the standard library is used to prepare the local MFG-Unlocker files.
- `tar.exe` (built into Windows 10/11) or 7-Zip to extract the installer tarball.
- The four release assets of `v0.2.0-rdna2`: payload `.zip`, `source.tar.gz`, `installer.tar.gz`, `redistribution-report.json`, plus `SHA256SUMS`.
- The official `MFGUnlocker-v1.7.3.zip` obtained by you from https://github.com/dashdogy/MFG-Unlocker/releases/tag/v1.7.3 (expected SHA-256 `004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222`). It is used only for local preparation and is not redistributed.
- A backup of `custom\XeMFG XMX` and `plugins\dlssg_to_xefg_loader.asi` if they already exist.

### Step 1 — Download and verify the files

Place the release assets in a working folder such as `$env:USERPROFILE\Downloads\xefg-rdna2`, then verify SHA-256 in PowerShell:

```powershell
$AssetDir = "$env:USERPROFILE\Downloads\xefg-rdna2"
Set-Location $AssetDir
Get-Content .\SHA256SUMS | ForEach-Object {
    $parts = $_ -split '\s+', 2
    $expected = $parts[0].ToLower()
    $name = $parts[1].Trim()
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $name).Hash.ToLower()
    if ($actual -ne $expected) { throw "SHA-256 mismatch: $name" }
    "OK $name"
}
```

You can also check `MFGUnlocker-v1.7.3.zip`:

```powershell
(Get-FileHash -Algorithm SHA256 .\MFGUnlocker-v1.7.3.zip).Hash.ToLower()
# expected 004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222
```

### Step 2 — Extract the installer tarball (tools and manifests)

The installer tarball contains `tools/prepare_local_deps.py` and the public manifests needed to prepare the local files. It is **not** a Windows `.exe` installer; on Windows we use the tools and perform a manual copy.

```powershell
Set-Location $AssetDir
tar -xzf .\XeFG-RDNA2-Linux-installer-0.2.0-rdna2.tar.gz
Set-Location .\XeFG-RDNA2-Linux-0.2.0-rdna2-installer
```

### Step 3 — Prepare the MFG-Unlocker data locally

```powershell
py -3 tools\prepare_local_deps.py `
  --mfg-unlocker "..\MFGUnlocker-v1.7.3.zip" `
  --output "..\prepared-deps"
```

The command verifies the official ZIP and writes the 54 DXIL programs, 83 Vulkan models, three `input_copy_*.spv` modules, manifests, notices and `xefg_cuda_layers.fatbin` into `..\prepared-deps`. These files are local preparation data and **must not be redistributed**.

### Step 4 — Build the installation tree

Extract the payload ZIP and merge the prepared files into `xefg_mfg_programs`:

```powershell
Set-Location $AssetDir
$Payload = Get-ChildItem .\XeFG-RDNA2-Linux-0.2.0-rdna2-payload-*.zip | Select-Object -First 1
$Stage = "$AssetDir\stage"
Remove-Item -Recurse -Force $Stage -ErrorAction SilentlyContinue
Expand-Archive -LiteralPath $Payload.FullName -DestinationPath $Stage -Force
Copy-Item -Recurse -Force "$AssetDir\prepared-deps\*" `
  "$Stage\custom\XeMFG XMX\dlssg\xefg_mfg_programs\"
```

The final tree must contain `custom\XeMFG XMX\dlssg\` (provider DLL, `xefg_mfg_programs\...`, licenses and `NOTICE.md`) and `plugins\dlssg_to_xefg_loader.asi`.

### Step 5 — Copy into the OptiScaler root (with backup)

Find the folder containing `OptiScaler.ini` (usually the game folder or `OptiScaler\`). Adjust `$OptiRoot` below. Close the game first.

```powershell
$OptiRoot = "D:\Games\Final Fantasy XVI\OptiScaler"   # folder containing OptiScaler.ini
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Backup = "$AssetDir\backup-$Stamp"
New-Item -ItemType Directory -Force $Backup | Out-Null

if (Test-Path "$OptiRoot\custom\XeMFG XMX") {
    Copy-Item -Recurse "$OptiRoot\custom\XeMFG XMX" "$Backup\custom-XeMFG-XMX"
}
if (Test-Path "$OptiRoot\plugins\dlssg_to_xefg_loader.asi") {
    Copy-Item "$OptiRoot\plugins\dlssg_to_xefg_loader.asi" "$Backup\dlssg_to_xefg_loader.asi"
}

New-Item -ItemType Directory -Force "$OptiRoot\custom\XeMFG XMX\dlssg", "$OptiRoot\plugins" | Out-Null
Copy-Item -Recurse -Force "$Stage\custom\XeMFG XMX\dlssg\*" "$OptiRoot\custom\XeMFG XMX\dlssg\"
Copy-Item -Force "$Stage\plugins\dlssg_to_xefg_loader.asi" "$OptiRoot\plugins\"
```

Check the installed build and DLL hash (compare with `manifest.json` in the payload, entry `role: provider_dll`, or the release notes):

```powershell
Get-Content "$OptiRoot\custom\XeMFG XMX\dlssg\xefg_mfg_programs\build_id.txt"
Get-FileHash -Algorithm SHA256 `
  "$OptiRoot\custom\XeMFG XMX\dlssg\dlssg_to_xefg_intel_is_better.dll"
```

Do not overwrite `OptiScaler.ini`, `libxess_fg.dll` or other providers under `custom\`.

### Step 6 — Configure OptiScaler and the game

1. Launch the game with OptiScaler active and open its menu as usual.
2. Select **XeMFG XMX** as the DLSS-G replacement provider.
3. Select the **WMMA** network path.
4. Enable frame generation/DLSS-G (3×) and, if shown, **RDNA 2 Hybrid7**. On the RX 6950 XT it may be checked automatically; on other RX 6000 cards on native Windows, Stock is expected.
5. Save settings and restart the game.

### Step 7 — Inspect the log

The log is written next to the provider DLL:

```text
<OptiScaler>\custom\XeMFG XMX\dlssg\dlssg_to_xefg_intel_is_better.log
```

In PowerShell:

```powershell
$Log = "$OptiRoot\custom\XeMFG XMX\dlssg\dlssg_to_xefg_intel_is_better.log"
Select-String -Path $Log -Pattern `
  'programs_build|wmma_rdna2_profile|wmma_rdna2_dispatch|WMMA route|eval_summary|Session end' |
  Select-Object -Last 25
```

Look for:

- `programs_build "state":"match","id":"<build>"` — the expected build is loaded.
- `wmma_rdna2_profile` — on RX 6950 XT, `effective_profile":"hybrid7"` and `fallback_reason":"none"` when accepted; on other RX 6000 cards on native Windows, `effective_profile":"stock"` with `fallback_reason":"experimental_requires_wine"`.
- `wmma_rdna2_dispatch` — with active Hybrid7, `used_dot4":true` and `execute_success":true`.
- `eval_summary ... warn=0 ... fail=0` — evaluation without warnings or failures.
- `Session end (clean exit)` — clean shutdown.

### Step 8 — Roll back the Windows test

Close the game and restore the backup:

```powershell
Remove-Item -Recurse -Force "$OptiRoot\custom\XeMFG XMX"
if (Test-Path "$Backup\custom-XeMFG-XMX") {
    Copy-Item -Recurse "$Backup\custom-XeMFG-XMX" "$OptiRoot\custom\XeMFG XMX"
}
Remove-Item -Force "$OptiRoot\plugins\dlssg_to_xefg_loader.asi" -ErrorAction SilentlyContinue
if (Test-Path "$Backup\dlssg_to_xefg_loader.asi") {
    Copy-Item "$Backup\dlssg_to_xefg_loader.asi" "$OptiRoot\plugins\dlssg_to_xefg_loader.asi"
}
```

Do not delete `OptiScaler.ini`, `libxess_fg.dll` or unrelated files under `plugins\` or `custom\`.

### What to include in a Windows test report

Include the Windows version, GPU model and PCI ID (`Get-CimInstance Win32_VideoController | Select-Object Name, PNPDeviceID`), AMD driver version, OptiScaler version, game and API (D3D12), and the relevant log lines. Remove personal paths, account names, tokens, UUIDs, saves and captures containing personal data.
