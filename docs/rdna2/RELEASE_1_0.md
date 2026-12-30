## Instalação no CachyOS e Arch Linux (x86-64)

Baixe o arquivo **.pkg.tar.zst** e o **SHA256SUMS** em *Assets*. Abra o terminal na pasta onde salvou os dois arquivos e execute:

```bash
sha256sum -c SHA256SUMS &&
sudo pacman -U ./xefg-rdna2-rx6950xt-personal-1.0.0-2-x86_64.pkg.tar.zst
```

Abra **XeFG para OptiScaler** no menu de aplicativos ou execute `xefg-rdna2-rx6950xt-gui` sem sudo.

A versão **1.0.0-2** inclui a interface em português e inglês, busca de jogos, verificação, reparo e restauração. A revisão 2 bloqueia atualizações com conteúdo divergente identificado como o mesmo build.

**Para ativar a geração de quadros no jogo**, é preciso ter o OptiScaler, o kit local do runtime 1.0-rc3 (`rc3rx6950`), a DLL oficial compatível `libxess_fg.dll` e os 668 programas externos. Esses componentes não estão incluídos no pacote. [Consulte o guia da edição](https://github.com/Gatuno-linux/xefg-rdna2-linux/blob/v1.0.0/docs/rdna2/PERSONAL_EDITION_1_0.md).
