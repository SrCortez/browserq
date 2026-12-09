# Changelog do browserq

Mudanças de cada versão, a mais nova primeiro. O número fica num lugar só: `browserq/__init__.py`
(o `pyproject.toml` lê dali). O comando `browserq --version` mostra o número.

## [0.2.0] — 2026-12-09

- Novo: `browserq --version` mostra a versão instalada.
- A versão fica num lugar só (`browserq/__init__.py`).
- Este arquivo de mudanças (CHANGELOG.md).
- Os 20 testes rodam com pytest; a conferência do hook funciona no PowerShell (documentação).

## [0.1.0] — 2026-12-08

- Primeira versão: fila para várias sessões do Claude Code usarem um Chrome de verdade, um por vez, com o hook que
  barra quem não está na vez e o mapa de perfis do Chrome.
- O hook bloqueia quando não consegue rodar (falha fechada).
- Instalação a partir do clone; licença MIT em nome de SrCortez.
