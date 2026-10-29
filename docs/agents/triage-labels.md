# Triage & Lifecycle Labels Taxonomy

This document maps all GitHub labels used across **modeSkills** for skill lifecycle management, triage, categorization, and prioritization.

## 1. Skill Lifecycle Labels

| Label | Color | Meaning |
| ----- | ----- | ------- |
| `lifecycle::proposed` | `#D4C5F9` | Proposal / RFC phase; gathering use cases & approval |
| `lifecycle::specified` | `#A2EEEF` | Specification drafted; interfaces and tasks defined |
| `lifecycle::in-progress` | `#BFD4F2` | Implementation underway on a feature branch |
| `lifecycle::verified` | `#0E8A16` | Automated tests pass; PR submitted for review |
| `lifecycle::active` | `#27AE60` | Released on main, registered, and deployed |
| `lifecycle::deprecated` | `#E99695` | Deprecated, superseded, or slated for uninstall |

---

## 2. Canonical Triage Roles

| Role | Label in GitHub | Color | Meaning |
| ---- | --------------- | ----- | ------- |
| `needs-triage` | `needs-triage` | `#D9534F` | Incoming item requiring review or assignment |
| `needs-info` | `needs-info` | `#5BC0DE` | Awaiting clarification from author |
| `ready-for-agent` | `ready-for-agent` | `#0E8A16` | Fully specified, ready for autonomous agent execution |
| `ready-for-human` | `ready-for-human` | `#F0AD4E` | Requires human implementation or credentials |
| `wontfix` | `wontfix` | `#FFFFFF` | Out of scope, rejected, or won't be actioned |

---

## 3. Skill Categories

| Label | Category Directory | Color |
| ----- | ------------------ | ----- |
| `cat::investment` | `skills-unified/01-investment/` | `#1F77B4` |
| `cat::content-extraction` | `skills-unified/02-content-extraction/` | `#FF7F0E` |
| `cat::agent-framework` | `skills-unified/03-agent-framework/` | `#2CA02C` |
| `cat::content-creation` | `skills-unified/04-content-creation/` | `#E377C2` |
| `cat::mcp-tools` | `skills-unified/05-mcp-tools/` | `#17BECF` |
| `cat::utilities` | `skills-unified/06-utilities/` | `#9467BD` |
| `cat::security` | `skills-unified/07-security/` | `#D62728` |

---

## 4. Types & Priorities

| Category | Label | Color | Description |
| -------- | ----- | ----- | ----------- |
| Type | `type::skill` | `#0075CA` | Individual Skill addition or enhancement |
| Type | `type::harness` | `#5319E7` | Harness CLI, control-plane, or profile changes |
| Type | `type::bug` | `#D73A4A` | Bug or defect in existing code |
| Type | `type::docs` | `#008672` | Documentation, handoffs, or ADRs |
| Priority | `priority::P0` | `#D9534F` | Blocker / immediate attention |
| Priority | `priority::P1` | `#F0AD4E` | High priority |
| Priority | `priority::P2` | `#5BC0DE` | Normal priority |
