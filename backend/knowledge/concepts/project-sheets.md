---
type: Concept
title: Project sheets
description: Per-project spreadsheets as project-scoped contents, creation through a one-time Google sign-in, and actor-based roles.
status: draft
tags: [cli, sync, drive, roles]
generated: { by: claude-code/sonnet-5.5, at: 2026-12-04T00:00:00Z }
---

# Project-scoped contents

A registry content with `scope: project` lives in the spreadsheet named by the project's row in the `Project` content. Its cache table is keyed by project and record. Create, update, delete, quarantine and two-way sync work as in the [write path](write-path.md); sync visits each active project and tracks freshness per project.

# Creating a project's spreadsheet

The service account has no storage quota, so it cannot create or copy files (403), and there are no shared drives. Folders and spreadsheets are therefore created as a person's Google account, connected once per machine with an OAuth sign-in limited to files Chakra creates; the refresh token is a secret. The spreadsheet is shared with the service account, which does all later reading and writing, and Chakra ensures the tabs and headers. Without a connected account creation fails with `signin_required`; an existing spreadsheet can be linked instead.

# Roles

The shell supplies the signed-in employee as `actorId`. A manager is the project's creator or a member flagged product owner; managers define the project's roles (its `Roles` tab, not a master list) and members. Other members may add tasks and log their own time. Moving a task to the archive is one cache transaction; the push appends to the archive before deleting from the backlog, and a task found in both after a pull keeps its archive row.

# Master membership and status

Who is in a project lives in master content `project_members` (`is_product_owner`, `allocation`, `status`), not in the project's sheet, so listing a person's projects needs only master data; the project's `Members` tab keeps just each person's role. A removed member stays as a `removed` row. `Project` carries `status` (`active` or `inactive`), `reason` and `comment`; an inactive project is read-only (`project_inactive`) except for a manager reopening it. Allocation is a whole percent from 25 to 100, required for a new member; `project.members` also reports the person's total over active projects. `task.claim` and `task.release` let members take and return unassigned tasks. Sheet tabs created by older versions gain missing header columns when the tab is ensured.
