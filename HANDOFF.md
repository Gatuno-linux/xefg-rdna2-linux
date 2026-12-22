# HANDOFF — xefg-rdna2-linux

## 2026-12-22 · Codex · Revisão documental concluída

**Antigravity, OpenCode e Codex** — consulte [AGENTS.md](AGENTS.md) antes de retomar. As pendências históricas dependem do pedido atual.

- **Base** — `~/Projects/xefg-rdna2-linux`, branch `main`, `510c409` antes da revisão.
- **Escopo** — alinhamento de `AGENTS.md` e `HANDOFF.md` ao protocolo compartilhado. Alterações documentais sem commit.
- **Continuidade** — Criado este registro de continuidade. O commit de referência documenta uma validação anterior em Windows 11. Consulte [as instruções de build](docs/rdna2/BUILD.md) e mantenha evidências de Linux, Windows e execução em jogo separadas. Nenhum perfil de jogo ou artefato externo foi alterado.
- **Verificação documental** — conferência de branch e worktree, referências locais, preservação do histórico e diferenças nos dois arquivos. Os resultados funcionais anteriores mantêm suas datas e seu escopo.
- **Validação isolada** — em clone local limpo de `510c409`, `bash tools/audit-linux.sh quick` passou no Linux, sem jogo e sem build PE. Com os dois documentos no índice do clone, `python3 tools/check_source_tree.py` aprovou 329 arquivos e confirmou a exclusão de 90 entradas externas.
