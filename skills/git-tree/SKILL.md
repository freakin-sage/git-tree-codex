---
name: git-tree
description: Open the interactive git-tree map of the current project in the Codex desktop right panel. Use for git-tree, a visual branch map, or opening the Git tree panel.
---

# git-tree

On invocation, open the live map immediately. Use the local project directory unless the user named another folder. The panel handles empty folders and Git actions.

1. Run `python3 -B "<skill directory>/scripts/launch.py" .` with the project as the working directory. Resolve the skill directory from this SKILL.md. When the sandbox protects the project's Git metadata from writes, request permission for that specific launcher and folder so the user's panel actions can update Git. If only read access is available, open the map in the sandbox and explain the limit. Use the printed loopback URL exactly, including the last slash. Keep the service running.
2. Call `mcp__codex_app__open_in_codex` with `{"placement":"right","target":{"type":"browser","url":"<printed URL>"}}`. Find the tool by name if deferred. If only queued, check the in-app browser tab list. If missing, open the URL with `cua.createBrowserTab("iab", url, {visible:true})`. For a new tab created via browser automation, mark it as the deliverable. Verify the git-tree page loaded.
3. Briefly confirm it opened. If desktop tools are unavailable, give the user the clickable local URL.

Opening the panel is read-only. Leave repository creation, commits, fetches, and branch changes to the user's controls. Never push. If explicitly asked for conflict resolution, inspect the current merge and preserve both sides' intent. Leave the resolved files for review unless the user requests completing the merge.
