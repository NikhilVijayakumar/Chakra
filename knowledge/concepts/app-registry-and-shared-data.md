---
type: Concept
title: App registry and shared data
description: What Chakra remembers about each app and external program, and the one data folder the apps of a variant share.
status: draft
tags: [architecture, apps, data, registry]
generated: { by: claude-code/sonnet-5.5, at: 2026-12-05T00:00:00Z }
---

# Idea

Chakra knows every app it hosts and every external program it can start (ComfyUI, audio.cpp). It keeps that knowledge in its database, apart from the cache: the app's name and version, the command line it ships and the one the owner chose, and the external programs with their paths. Clearing the cache or rebuilding the cache's schema does not remove any of it, because the apps need it to start.

# The data folder

All apps of a variant share one data folder, written in OKF. Each app keeps its own files in a sub-folder named after it and may read the others'. An app cannot choose its data location. The owner can move the folder in Settings only while it is empty; Chakra never moves data for them, and says why when it refuses.

# The command line of an app

Each app runs the command line it ships, or another one the owner picks for that app alone. Chakra gives the app both the data folder and the command line when its tab opens. A chosen command line that no longer exists stops that app from opening and names the missing path.

# What the host passes to an app

The acting person, the app, its version, the data folder (as both the common and the app data folder) and the command line to run. A hosted page cannot read or change the registry.
