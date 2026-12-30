## XeFG para OptiScaler 1.0 · CachyOS e Arch Linux x86-64

Baixe o pacote **1.0.0-3** e **SHA256SUMS** na mesma pasta. Abra um terminal nessa pasta e execute

```bash
sha256sum -c SHA256SUMS &&
sudo pacman -U ./xefg-rdna2-rx6950xt-personal-1.0.0-3-x86_64.pkg.tar.zst
```

1. Feche o jogo e abra **XeFG para OptiScaler** no menu, sem sudo.
2. Selecione o jogo ou escolha a pasta que contém o executável Windows do jogo. Use apenas em jogos que permitam modificações e sem anticheat.
3. Clique em **Baixar e configurar dependências** se o botão aparecer. Confira o destino antes de prosseguir. Sem OptiScaler, essa ação adiciona a prévia 10.0.1 como `dxgi.dll`, cria `OptiScaler.ini` e a pasta `OptiScaler/`. Ela configura a entrada Upscaler e a saída DLSSG com XeMFG XMX.
4. Clique em **Instalar XeFG** e confirme a prévia dos arquivos. Se já tinha OptiScaler, o instalador preserva o INI existente. Confira no menu do OptiScaler se os plugins ASI estão habilitados e XeMFG XMX está selecionado.
5. Para o novo carregador DXGI, adicione `WINEDLLOVERRIDES=dxgi=n,b %command%` nas opções de inicialização do Steam. Em outros launchers, defina a variável `WINEDLLOVERRIDES` com valor `dxgi=n,b`. Preserve outras entradas existentes. Ative o upscaling no jogo para usar a entrada Upscaler.

### Componentes

O modo online usa o [runtime público](https://github.com/Gatuno-linux/xefg-rdna2-linux/releases/tag/v1.0.0) do build `6e4f2880e9bf` e prepara localmente 145 arquivos do [MFG-Unlocker 1.7.3](https://github.com/dashdogy/MFG-Unlocker/releases/tag/v1.7.3). Os outros 530 arquivos vêm do runtime. O kit privado RC3 existente continua disponível se já estiver configurado.

O [OptiScaler de testes](https://github.com/optiscaler/OptiScaler-nightly/releases/tag/nightly-20261229) inclui o XeSS FG. Se faltar somente a DLL em uma instalação existente, ela vem do [SDK Intel](https://github.com/intel/xess/tree/v3.0.2/bin). Todos os downloads têm SHA-256 fixado. Se a origem retirar ou mudar o arquivo, o preparo para com erro. O modo manual offline continua disponível em Avançado.

No terminal, use `xefg-rdna2-rx6950xt-install --prepare-online "/pasta/com/OptiScaler"` ou `--prepare-with-optiscaler "/pasta/do/jogo"` para preparar uma instalação nova. A desinstalação de XeFG preserva o OptiScaler, o XeSS FG e o kit local. Para remover também o carregador novo, faça backup dos ajustes e retire somente os três itens criados no passo 3 e a opção de inicialização correspondente.
