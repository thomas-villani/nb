# Sync

`nb sync` keeps the notes under home base the same on several devices, through a private git
repository. It needs git 2.38 or later, signed in to wherever the repository is.

## Set up

Create an empty **private** repository, for example with `gh repo create notes --private`. Then
on every device, with the same address:

```bash
nb sync init https://github.com/you/notes.git
```

It shows what would be sent and asks before sending anything. The first device fills the
repository; the next ones receive its notes and notebooks, and add their own.

## Every day

```bash
nb sync              # send your changes, receive the others'
nb sync --dry-run    # what would be sent, and what is left out
```

Run it when you sit down at a device and when you leave it. Offline, your changes are committed
on the device and the next `nb sync` sends them.

## What is synced

- **Yes**: markdown, text, source files (`.py`, `.js`, `.ts`, `.sql`, `.toml`, ...) and text data
  (`.json`, `.jsonl`, `.csv`, `.htm`, `.html`, `.xml`, `.svg`, `.bib`) up to 10 MB each, and each
  notebook's `.nb.toml`.
- **No**: media, office documents, PDFs, databases, logs; dependency and build folders (`node_modules`,
  `.venv`, ...); git repositories inside home base; whatever `.gitignore`, `.nbignore` or `ignore`
  excludes; notebooks and added files that live outside home base.
- **Never**: `.env` and key files, and `.nb/` (config, API keys, index, recordings).

To include more (other types, or a file over the size limit), or leave something out, add a
`sync` list to the notebook's `.nb.toml`. It uses gitignore syntax, and `!` excludes:

```toml
name = "personal"
sync = ["My Library.bib", "figures/*.png", "!scratch/*.json"]
```

A file that was synced once stays synced until you delete it; deleting it deletes it everywhere.

If a changed file seems to contain an API key, nothing is synced until you take it out (or pass
`--allow-secrets` after a false alarm).

## Changes on two devices

Different files, or different parts of one file, merge by themselves. In `todo.md` and dailies,
where both devices add lines, both sides are kept. Now and then a line comes out twice, so
`nb sync` lists the files that changed on both devices.

For a real conflict in another note, `nb sync` stops without touching your files, and prints the
git commands to merge it by hand.

Clip history and `nb history` are kept per device.
