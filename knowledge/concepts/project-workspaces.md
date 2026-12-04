---
type: Concept
title: Project workspaces
description: Projects, sprints, tasks and time logs kept in one Google spreadsheet per project, planned in Yojana and worked in Kaala.
status: draft
tags: [product, projects, sprints, timelog]
generated: { by: claude-code/sonnet-5.5, at: 2026-12-04T00:00:00Z }
---

# Idea

A project is a Drive folder and a spreadsheet owned by Chakra's data model, not by an app. The master spreadsheet lists the projects; each project's own spreadsheet holds its members and roles, its sprints (start, end, goal), its backlog, its archive of completed tasks and its time log.

# Rules people see

- The person who creates a project chooses its Product Owner, who may be someone else. The creator and the Product Owner are the managers: they define the project's own roles (for example Developer, Artist), add people from the system with those roles, and manage sprints and the sprint plan.
- Any member adds tasks and logs their own hours against a task for a day.
- A task is in the backlog until planned into a sprint; the sprint it belongs to is a tag on the task. Completed tasks move to the archive and keep the sprint tag.
- Only one sprint is active at a time.
- Creating a project's folder and spreadsheet needs a Google account to be connected once on the computer (Settings); after that nobody signs in to use projects.
- Everything works offline and is sent to the sheet on the next sync.
- The master spreadsheet also lists who is in each project, with a time allocation from 25 to 100 percent; a person's allocations across their active projects are added up so over-booking is visible.
- A project is active or inactive. Inactive means completed, on hold or abandoned, with an optional comment, and an inactive project can be read but not changed until a manager reopens it.
- Kaala shows a person only their active projects, with a switch to include inactive ones.
- A manager can give a task to a role or to a person, and a member can take an unassigned task themselves (a task meant for a role only by someone with that role) or hand their own back.
