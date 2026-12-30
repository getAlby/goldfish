# Contributing

`master` takes changes only through pull requests with green CI. How the code is laid out, the commands to build and test it, and the rules it keeps are in [AGENTS.md](AGENTS.md), for people as much as for agents.

## Before you start

- One pull request, one change. A huge pull request, or one with several features, can't be reviewed and won't be merged: split it into pull requests that each stand on their own.
- Discuss a large feature in an issue first, to find out whether it fits the project.

## Pull requests

Say what the change is and why, concisely, for a human reviewer.

Before asking for review, read the list of changed files and account for each one, above all after a merge or rebase.

End the description with these checkboxes:

```markdown
- [ ] Tested by a human
- [ ] I am an active user of Goldfish
```

Tick the first only when a person has tried the change, and say on what: a board, the simulator, Dove, a browser. Green CI or an agent's own run is not a tick. An unticked box is fine: nobody has tried it yet, or there is nothing to try by hand, as with a bug or security fix that a test covers.

Tick the second if you use Goldfish yourself.

## Website and UI changes only

A pull request that changes how a website page, a Goldfish screen or Dove looks also shows before and after screenshots in its description. Other pull requests need none.

```markdown
| Before | After |
|---|---|
| <img src="…" width="240"> | <img src="…" width="240"> |
```

Goldfish's screens come from the simulator (`SIM_SHOTS`, in AGENTS.md).

### Uploading the pictures

Drag them into the description. An agent uploads them with the `gh` token and never commits them:

```bash
curl -sS -X POST "https://uploads.github.com/user-attachments/assets?name=x.jpg&content_type=image/jpeg&repository_id=$(gh api repos/getAlby/goldfish -q .id)" \
  -H "Authorization: Bearer $(gh auth token)" -H "Content-Type: image/jpeg" --data-binary @x.jpg
```

It returns the picture's URL. The endpoint is undocumented: if it stops working, find the call that works and open a pull request that updates this guide.
