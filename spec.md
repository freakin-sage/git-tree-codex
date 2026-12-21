# git-tree: specification

Status: desktop implementation available as the `git-tree` skill and a shareable plugin.

## Problem

Git lets you create repos, branches and commits and move between them, but you only ever see parts of it. There is no whole picture of the tree and its history.

## Idea

A Codex plugin. Select the `git-tree` skill in the desktop composer and send it to open an interactive map of the current project in the right panel. Use `$git-tree` where dollar mentions are available, or select `git-tree` from the `@` picker.

## Audience and platform

- A shareable plugin, built for the author's own use first.
- For someone who knows basic git but cannot picture the whole tree.
- The desktop skill opens Codex's built-in browser in the right panel. Python 3.9+ and Git run locally. The skill starts a loopback service for the chosen worktree, with a private URL and a 30-minute idle timeout.

## Desktop implementation

The plugin entry is [plugin.json](plugin.json). The [skill](skills/git-tree/SKILL.md) also works independently when linked into a personal Codex skills directory. Launching the map reads repository state. Panel buttons call specific Git operations directly. The service checks the repository version before each change and refreshes the graph about every 2.4 seconds.

Git can attach HEAD to a branch at its tip. For earlier commits, git-tree checks out a detached HEAD and records the branch context in the worktree's Git metadata. The map uses that context for navigation and removal. New commits from this state require a new branch. Changes left at a commit are stored locally under `refs/git-tree/parked/<commit>` and restored with their staging state when returning.

Removing a middle commit replays later history in a temporary worktree before moving the branch. Git's usual reflog and object retention apply. A failed replay leaves the original branch intact. The panel blocks removal or deletion that would orphan saved work.

## The map

- Shows the whole history.
- Two map modes: local branches only, or local plus remote (GitHub) branches when a remote exists.
- Branches are lines, each with its own color. Commits are points on them.
- Every branch line is labeled with its name, in the same color.
- The main branch is clearly marked as main, so it can be told apart from side branches at a glance. After a Promote, the mark moves with the new main branch.
- The branch the user is currently on is highlighted.
- Shows where HEAD is.
- Three layouts the user can switch between, in this order: Branch columns (the default), Commit list, Metro map.
- Updates by itself within a few seconds when the repository changes outside the panel.
- In a folder with no git repository, the panel shows a "Create repository" button.
- Shared history is drawn on the main branch's line. Moving to a shared commit there moves onto the main branch.

## Design prototype

[prototype/git-tree-look.html](prototype/git-tree-look.html) shows the intended look. Open it in a browser. It uses made-up history and never touches git. It is a web page, so it does not prove the Codex panel can draw the same thing.

Panel, top to bottom:

- Title, with the two map mode buttons: "Local" and "Local + GitHub".
- A "you are on" line: current branch, commit, and whether there are uncommitted changes.
- A legend with one labeled chip per branch.
- A bar above the map: the selected commit, the action buttons (Go here, New commit, New branch, Remove commit, Merge, Promote, Delete), and the layout arrows.
- A one-line message about the last action, then the map. Only the map scrolls.

Map marks:

- The main branch has a star and a thicker line. The current branch's label is filled with its color.
- HEAD has a yellow ring. The selected commit has a dashed white ring.
- Uncommitted changes are a hollow dashed yellow point.
- Remote branches (GitHub) have dashed label outlines. Lines that exist only on GitHub are dashed.
- Confirmations and name or message inputs appear in a box over the panel.

Layouts:

1. **Branch columns** (default): one column per branch with its name on top, newest commit on top, a short commit code beside each point. The message shows on hover or selection.
2. **Commit list**: newest commit on top, one row per commit with its message, branch lines on the left.
3. **Metro map**: time runs left to right, one track per branch. Opens at the newest end.

The "fake an edit" and "Reset" buttons exist only in the prototype.

## Moving

- Clicking a commit selects it. A "Go here" button moves to it.
- Moving to a commit on a branch also moves onto that branch.
- With uncommitted changes, the user first chooses: move without committing, commit and move, or cancel.
- Moving without committing leaves the changes with the commit where they were made. The map shows them there as a hollow point, and they are restored on return.

## Actions

- **New branch**: always available. Asks for a name, starts at the commit HEAD is on, and moves onto it.
- **New commit**: available only when there are uncommitted changes. Commits all of them with a message the user types. On an old commit, it also asks for a name and puts the new commit on a new side branch.
- **Merge**: merges the selected branch into a clean, checked-out branch with `--no-ff`. Already merged branches report that they are up to date. On a conflict, "Ask Codex to resolve" prepares a prompt in a project chat for the user to send. After review, finish the merge or cancel it.
- **Remove**: permanently delete the commit the user is on, then move to the latest commit of the current branch. Not available while on uncommitted changes; they must be committed first. Removing a commit in the middle keeps the later ones; if that causes a conflict, the removal is cancelled and nothing changes. A commit with a branch coming directly out of it cannot be removed. Any other shared commit can be removed: only the current branch changes, the other branches keep the original history, and the map then shows them as separate lines. The first commit cannot be removed. A merge commit can be removed only if it is the latest one, which undoes the merge.
- **Delete side branch**: warns if the branch has commits that exist nowhere else. The main branch cannot be deleted.
- **Promote**: make a side branch the main branch. The promoted branch is renamed to `main`. The old main branch becomes a side branch named `old-main`, then `old-main-2`, `old-main-3` on later promotes.

Remove, Promote and Merge ask for confirmation, saying in one line what will change. Moving and creating do not.

Buttons run git directly. Codex is asked only when something needs judgment, such as a merge conflict.

## GitHub

Local + GitHub draws remote-tracking refs. Fetch refreshes the configured remote (preferring `origin`) on request. The panel compares local branches with the last fetched tips and warns about differences. The user handles all pushes.
