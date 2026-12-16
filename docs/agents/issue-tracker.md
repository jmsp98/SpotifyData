# Issue Tracker: GitHub

Issues and specs live in GitHub Issues for `jmsp98/SpotifyData`. Use `gh` for
all operations and check the target repository before creating issues.

## Operations

- Create: `gh issue create --title "..." --body "..."`.
- Read: `gh issue view <number> --json number,title,body,labels,comments`.
- List: `gh issue list --state open`, with label or JSON filters as needed.
- Comment: `gh issue comment <number> --body "..."`.
- Label: `gh issue edit <number> --add-label "..."` or `--remove-label "..."`.
- Close: comment with the explanation, then `gh issue close <number>`.

Make child issues sub-issues of their parent using `gh issue create --parent`
or `gh issue edit --add-sub-issue` when supported. Otherwise, link the parent in
the child body. Express blockers with native GitHub issue dependencies using
`gh issue create --blocked-by` or `gh issue edit --add-blocked-by` when
supported. Otherwise, list blockers in the issue body. A ticket is unblocked when
all its blockers are closed.

## Pull Requests as a Triage Surface

PRs as a request surface: no.

## Wayfinding Operations

A map is an issue labelled `wayfinder:map`; its tickets are child issues labelled
`wayfinder:<type>`. Use the sub-issue and blocker operations above. List open,
unassigned children with no open blockers to find the frontier. Claim a ticket
by assigning it before working. Resolve it by commenting, closing it, then
linking the decision from the map.
