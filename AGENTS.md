# XeFG RDNA 2

- Preserve LICENSE, NOTICE.md e as atribuições dos componentes. Mantenha os arquivos do manifesto externo, SDKs, modelos, jogos, logs e pacotes fora do Git.
- Execute `python3 tools/check_source_tree.py` após preparar o índice e `bash tools/audit-linux.sh quick` em um clone limpo. Consulte docs/rdna2/BUILD.md para os testes estendidos em outra cópia.
- Preserve o caminho Stock. Separe evidências de testes Linux, compilação Windows, execução em jogo e medições de desempenho. Não altere perfis nem instalações de jogos durante testes automatizados.

## Coordenação entre Antigravity, OpenCode e Codex

- Nesta máquina, consulte `~/.config/agents/AGENTS.md` e `~/.config/agents/COLLABORATION.md`. Confira o ambiente em `~/.config/agents/SYSTEM.md` quando necessário.
- Leia [HANDOFF.md](HANDOFF.md) e confira a branch, a worktree e as alterações locais antes de editar. Combine quem edita cada arquivo. Preserve o trabalho anterior.
- Separe os diretórios de validação e registre o ambiente usado em cada etapa. Identifique claramente o que foi verificado em Linux, em Windows e dentro do jogo.
- Na passagem de trabalho, atualize o histórico com agente, data, escopo, estado Git, alterações, validações e pendências. O pedido atual define o que pode ser executado.
