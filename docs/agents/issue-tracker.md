# Issue Tracker & PRs: GitHub (`gh` CLI)

Issues, specs, task graphs, and Pull Requests (PRs) for **modeSkills** live in GitHub (`modeyang/modeSkills`). Use the [`gh`](https://cli.github.com) CLI for all interactions.

## Repository Context

- **Remote**: `git@github.com:modeyang/modeSkills.git`
- **Default Branch**: `main`
- **CLI Tool**: `gh`

---

## Issue Operations

- **Create a Skill Proposal Issue**:
  ```bash
  gh issue create \
    --title "[Proposal]: <skill-name> - <summary>" \
    --body "..." \
    --label "lifecycle::proposed,type::skill,needs-triage"
  ```
- **Create a Skill Specification Issue**:
  ```bash
  gh issue create \
    --title "[Spec]: <skill-name> - <summary>" \
    --body "..." \
    --label "lifecycle::specified,type::skill,ready-for-agent"
  ```
- **Read an issue**:
  ```bash
  gh issue view <number> --comments
  ```
  Pass `--json title,body,comments,labels` for structured JSON output.
- **List issues by lifecycle state**:
  ```bash
  gh issue list --label "lifecycle::proposed"
  gh issue list --label "ready-for-agent"
  ```
- **Comment on an issue**:
  ```bash
  gh issue comment <number> --body "Investigation update: ..."
  ```
- **Update labels & assignee**:
  ```bash
  gh issue edit <number> --add-label "lifecycle::in-progress" --remove-label "lifecycle::specified" --add-assignee "@me"
  ```
- **Close an issue**:
  Post an explanation comment first, then close:
  ```bash
  gh issue comment <number> --body "Implemented in PR #<pr_number>. Verified in CI."
  gh issue close <number>
  ```

---

## Pull Request (PR) Operations

- **Create a PR**:
  ```bash
  gh pr create \
    --title "feat(<skill-id>): implement <short summary>" \
    --body "Closes #<issue_number>\n\n## Summary\n...\n\n## Evidence\n..." \
    --base main
  ```
- **Check PR status & CI checks**:
  ```bash
  gh pr status
  gh pr checks <number>
  ```
- **View review comments**:
  ```bash
  gh pr view <number> --comments
  ```
- **Merge PR**:
  ```bash
  gh pr merge <number> --squash --delete-branch
  ```

---

## Task Graph & Dependencies

For multi-ticket skill builds:
- Parent Issue: Holds the master spec and links to tracer-bullet child issues.
- Child Tickets: Carry `Part of #<parent_issue>` and declare blocking edges in the body:
  `Blocked by: #<ticket_a>, #<ticket_b>`
- Ready Frontier: Any open ticket whose blockers are all closed.
- Claim ticket: `gh issue edit <number> --add-assignee "@me" --add-label "lifecycle::in-progress"`.
