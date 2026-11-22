# Branch workflow

## Active lines

- `main` is the stable integration line. Do not develop v2 changes directly on
  `main`.
- `codex/edgehunter-v2-research-core` is the active v2 development line. New
  v2 work belongs here unless the owner explicitly redirects it.
- Keep the production checkout and its running service separate from the v2
  development worktree. Never switch or restart the production checkout as
  part of ordinary v2 development.

## Change records

- Make each commit cover one coherent change and use a message that states the
  behavior changed.
- Add code comments when they explain a non-obvious invariant, safety boundary,
  or compatibility decision. Do not add comments that merely restate the code.
- Keep generated analysis output and temporary tooling artifacts out of source
  commits unless they are intentionally part of the deliverable.
- Preserve uncommitted work. Before integrating a branch, review its commits,
  working-tree changes, and generated files separately.

## Current checkout note

This document is maintained on `codex/edgehunter-v2-research-core`. The
repository currently has additional historical branches and worktrees; this
policy names the two active development lines and does not imply those archival
refs have been deleted.
