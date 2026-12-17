# Adding to the knowledge map from an app

Put Markdown files in `<data folder>/riddhi/knowledge/apps/<app>/`. No code, nothing to declare.

- They appear in the map under Software > the product with the app's name, or as a branch under the company when there is none.
- Subfolders become deeper layers.
- Never put them in the app's repository: knowledge is data, not code.

Header (all optional):

```markdown
---
title: Channel rules
topics: [publishing, youtube]
status: draft
---
Text here.
```

`topics` links documents that share one. An app's code and agents always write `status: draft`: employees do not see a draft until a
person confirms it in the map (Confirm removes the line). The map cannot enforce who wrote a file, so this is a rule for apps to follow.

People do not need files: they add notes, or connect a folder, from the map in any Chakra app.
