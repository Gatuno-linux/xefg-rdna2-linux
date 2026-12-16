# XeFG RDNA 2 · Linux / Proton

[![Linux source checks](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/linux.yml/badge.svg?branch=main)](https://github.com/Gatuno-linux/xefg-rdna2-linux/actions/workflows/linux.yml)

**RC11 · Código-fonte experimental** · [English](#english) · [Testes e compilação](docs/rdna2/BUILD.md) · [Projeto original](https://github.com/kedaitinh12/dlssg-to-xefg-xmx)

Adaptação do XeMFG XMX para estudar a geração de quadros em GPUs AMD RDNA 2 com Proton. O foco é a Radeon RX 6950 XT. A aba **XeMFG XMX RDNA2** reúne o estado da GPU, os ajustes do perfil e os diagnósticos opcionais.

> Esta edição é destinada a quem quer estudar, testar ou compilar o código. Não contém um pacote pronto para instalar no jogo.

## O que o perfil faz

O **Hybrid7** solicita Wave32 em sete das 17 camadas do modelo 16 e mantém as outras dez no caminho original. A seleção automática depende do adaptador `1002:73a5` e dos shaders esperados. Para usar a referência de comparação em uma instalação compatível, defina `XEFG_RDNA2_PROFILE=stock` apenas no processo do jogo.

| Recurso | Onde começar |
| --- | --- |
| Comparar Stock, Hybrid7, Wave32 e Wave64 | [Perfis e medições](docs/rdna2/LAUNCHER.md) |
| Rodar testes locais sem GPU ou jogo | [Guia de validação](docs/rdna2/BUILD.md) |
| Conferir os arquivos externos | [Manifesto SHA-256](external-sha256.json) |
| Consultar a origem dos componentes | [Créditos e avisos](NOTICE.md) |

A referência de desenvolvimento da RC11 foi Final Fantasy XVI no Linux com Proton, RX 6950 XT, RADV, 2560 × 1440, modelo 16 e multiplicador 3×. Esse cenário não demonstra ganho geral de FPS nem compatibilidade com outras placas. A validação desta edição cobre testes locais em Linux. Não houve novo teste em jogo.

## Teste rápido

Em um clone Git, com Bash, Python 3.10+, Git e GCC com suporte a C++20, ASan e UBSan, rode na raiz do projeto.

```bash
python3 tools/check_source_tree.py
bash tools/audit-linux.sh quick
```

O [fluxo de integração contínua](.github/workflows/linux.yml) executa os mesmos comandos em Linux. Ele não baixa os componentes externos nem publica binários.

## English

This experimental source edition adapts XeMFG XMX for AMD RDNA 2 under Proton. **Hybrid7** requests Wave32 on seven layers of model 16 and keeps the other ten on the stock path. The reference setup was Final Fantasy XVI on a Radeon RX 6950 XT with RADV at 1440p and 3× frame generation. Results on other systems may differ.

Run the two commands above in a Git checkout for offline Linux tests. The [build guide](docs/rdna2/BUILD.md#english) describes the 91 external inputs required for the extended checks and build preparation. This repository does not include a game-ready download, compiled shaders, proprietary runtimes or model weights.

## Créditos e licenças

Modificações RDNA 2 por Gatuno-linux, dezembro de 2026, a partir do [build 460](https://github.com/kedaitinh12/dlssg-to-xefg-xmx/commit/cf71f1cf7576b0bb3340d2294209f643ad669156) de kedaitinh12. A [documentação original](README.upstream.md) descreve o projeto de origem, inclusive funcionalidades e downloads próprios.

A base integra componentes do [MFG-Unlocker de dashdogy](https://github.com/dashdogy/MFG-Unlocker) e adapta partes do [dlssg-to-xefg de FakeMichau](https://github.com/FakeMichau/dlssg-to-xefg). Os pacotes publicados por esses projetos são versões independentes. Esta edição distribui apenas fontes, testes e documentação.

Consulte a [GNU GPL v3](LICENSE), os [avisos de terceiros](NOTICE.md) e o [aviso sobre dados derivados do Intel XeSS](third_party/xefg_mfg_programs/vulkan/XEFG-PROGRAMS-NOTICE.txt). Os hashes identificam arquivos externos e não concedem permissão para redistribuí-los.
