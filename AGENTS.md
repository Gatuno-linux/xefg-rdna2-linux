# XeFG RDNA 2

- Preserve LICENSE, NOTICE.md e as atribuições dos componentes. Mantenha os arquivos do manifesto externo, SDKs, modelos, jogos, logs e pacotes fora do Git.
- Execute `python3 tools/check_source_tree.py` após preparar o índice e `bash tools/audit-linux.sh quick` em um clone limpo. Consulte docs/rdna2/BUILD.md para os testes estendidos em outra cópia.
- Preserve o caminho Stock. Separe evidências de testes Linux, compilação Windows, execução em jogo e medições de desempenho. Não altere perfis nem instalações de jogos durante testes automatizados.
