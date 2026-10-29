# Issue Tracker & MR: GitLab (`glab` CLI)

Issues, specs, task graphs, and Merge Requests (MRs) for this repo live in the project's internal GitLab instance. Use the [`glab`](https://gitlab.com/gitlab-org/cli) CLI for all interactions.

## Environment & Host Detection

- **Current Repository Context**: When running inside the git working tree, bind each command to the intended project using `--repo https://<host>/<namespace>/<project>`. Avoid printing remote URLs that contain credentials.
- **Self-Hosted Host**: If running outside the working tree or using multiple instances, pass `--repo https://<host>/<namespace>/<project>`; for `glab api`, use `--hostname <host>` and an encoded project path.
- **Authentication**: Check authentication via `glab auth status --hostname <host>`. Tokens can be provided via `GITLAB_TOKEN` environment variable or saved in system keyring.

---

## Issue Operations

- **Create an issue**:
  ```bash
  glab issue create --title "feat(core): describe issue" --description "..." --label "type::feature,workflow::triage,ready-for-agent"
  ```
  *Note*: For multi-line descriptions, use heredocs or standard stdin piping:
  ```bash
  cat <<'EOF' | glab issue create --title "..." --description-file -
  ## Context
  ...
  EOF
  ```
- **Read an issue**:
  ```bash
  glab issue view <iid> --comments
  ```
  Use `-F json` when JSON parsing is needed:
  ```bash
  glab issue view <iid> -F json
  ```
- **List issues**:
  ```bash
  glab issue list -O json --label "ready-for-agent"
  glab issue list --opened --label "workflow::in-progress"
  ```
- **Comment on an issue (GitLab Notes)**:
  ```bash
  glab issue note <iid> --message "Investigation findings: ..."
  ```
  *Rule*: GitLab refers to comments as "notes".
- **Assign an issue**:
  ```bash
  glab issue update <iid> --assignee @me
  ```
- **Update labels**:
  ```bash
  glab issue update <iid> --label "workflow::in-progress" --unlabel "ready-for-agent"
  ```
- **Close an issue**:
  Post an explanation note first, then close:
  ```bash
  glab issue note <iid> --message "Resolved via MR !<mr_iid>. All test criteria verified."
  glab issue close <iid>
  ```

---

## GitLab Quick Actions

Quick actions are slash commands included inside issue descriptions or notes. They execute atomically when posted:

- `/blocked_by #<iid>`: Sets a dependency where supported (Premium/Ultimate); on Free record `Blocked by: #<iid>` in the issue body and verify manually.
- `/assign @me`: Assigns the issue to the current logged-in user.
- `/label ~"label-name"`: Adds a label.
- `/unlabel ~"label-name"`: Removes a label.
- `/estimate 1d 4h`: Sets an issue time estimate.
- `/spend 2h`: Records time spent.
- `/milestone %"v1.0"`: Assigns to a milestone.
- `/close`: Closes the issue with the note.

*Example*: To link ticket #102 as blocked by #101:
```bash
glab issue note 102 --message "/blocked_by #101"
```

---

## Merge Request (MR) Operations

In GitLab, PRs are called **Merge Requests (MRs)**.

- **Create a Draft MR (WIP)**:
  ```bash
  glab mr create \
    --title "Draft: feat(auth): add token refresh" \
    --description "Closes #<issue_iid>\n\n## Summary\n...\n\n## Evidence\n..." \
    --target-branch <default-branch> \
    --remove-source-branch \
    --squash-before-merge
  ```
- **Read an MR**:
  ```bash
  glab mr view <mr_iid> --comments
  glab mr diff <mr_iid>
  ```
- **Comment / Respond to MR review**:
  ```bash
  glab mr note <mr_iid> --message "Addressed feedback in commit abc1234."
  ```
- **Mark MR Ready for Review**:
  ```bash
  glab mr update <mr_iid> --ready
  ```
- **Merge an MR only with explicit user authorization**:
  ```bash
  glab mr merge <mr_iid> --squash --remove-source-branch
  ```

---

## GitLab CI/CD Pipeline Verification

Before marking an MR ready or claiming an implementation task completed, verify pipeline health:

- **Check pipeline status**:
  ```bash
  glab ci status
  ```
- **View detailed pipeline overview**:
  ```bash
  glab ci view
  ```
- **Trace a failing job log**:
  ```bash
  glab ci trace <job_id>
  ```

If no pipeline exists, report CI as absent or unverified; never call it passing.

*Hard Rule*: Never mark an MR ready for human review while CI pipeline is failing. If CI fails, inspect logs via `glab ci trace`, fix the issue locally, and push an update.

---

## Merge Requests as a Triage Surface

**MRs as a request surface: no.** *(Set to `yes` if external contributor MRs are treated as feature requests for `/triage`)*

When enabled:
- List external MRs: `glab mr list -F json`
- Triage review diff: `glab mr diff <mr_iid>`
- Apply triage labels and notes: `glab mr update <mr_iid> --label "ready-for-agent"`

---

## Wayfinding & Task Graph Operations

For `/wayfinder`, `/to-tickets`, and `/implement-spec`:

- **The Map**: A parent issue labeled `wayfinder:map` (or GitLab Epic), containing the high-level roadmap, decisions, and links to child issues.
- **Child Tickets**: Created with `glab issue create --label "type::feature,ready-for-agent" --title "..."`. The top of the description must state:
  `Part of #<map_iid>`
- **Dependencies (DAG)**:
  - On Premium/Ultimate, add native blocking links: `glab issue note <child_iid> --message "/blocked_by #<blocker_iid>"`
  - Free-tier fallback: Include `Blocked by: #<iid>, #<iid>` at the top of the issue body.
- **Frontier Query**:
  Query open issues: `glab issue list -O json --label "ready-for-agent"`. On Premium/Ultimate inspect blocking links via `glab api projects/:id/issues/<iid>/links`; on Free inspect the recorded blockers manually. A ticket is ready only after every blocker is closed.
- **Claim Ticket**:
  ```bash
  glab issue update <iid> --assignee @me --label "workflow::in-progress" --unlabel "ready-for-agent"
  ```
- **Resolve Ticket**:
  Post closure note referencing the MR:
  ```bash
  glab issue note <iid> --message "Completed in !<mr_iid>. All acceptance criteria satisfied."
  glab issue close <iid>
  ```
