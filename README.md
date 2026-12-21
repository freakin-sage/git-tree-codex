# git-tree for Codex desktop

Open an interactive branch graph in the right panel. The desktop skill uses a local Python service to read and update the project with Git.

<img width="1205" height="825" alt="image" src="https://github.com/user-attachments/assets/5f56c6f5-d41a-416b-8c23-7a298632c247" />

## Install

Requires Codex desktop, Python 3.9 or later, and Git.

```sh
git clone https://github.com/freakin-sage/git-tree-codex.git
mkdir -p ~/.codex/skills
ln -s "$(pwd)/git-tree-codex/skills/git-tree" ~/.codex/skills/git-tree
```

In a Codex project chat, select and send `$git-tree`. You can also select `git-tree` from the `@` picker. To open a different repository, include its path in your message.

## Use

Switch between Branch columns, Commit list, and Metro map. Select a commit or branch to navigate, then use the panel for commits, branches, and merges. The map refreshes when Git changes outside the panel. **Local + GitHub** shows remote-tracking branches. **Fetch** refreshes that view. Pushes are manual.

For design and behavior details, see [spec.md](spec.md). For the Claude Code version, see [git-tree-claude](https://github.com/freakin-sage/git-tree-claude).

## Tests

```sh
python3 -B -m unittest discover -s tests -v
```
