# Setup

You need Git and Python 3.9 or newer. There is nothing else to install.

Tested on Windows, with Git and with the Git inside GitHub Desktop. It hasn't been tested on Mac or Linux yet.

## Without Claude

```
python gateway.py init  path/to/my-project
python gateway.py check path/to/my-project
python gateway.py build path/to/my-project
python gateway.py build path/to/my-project --approved
```

- `init` makes `my-project-public` next to your project and adds a push check to both. If either folder already has its own
  `pre-push` hook, it stops and leaves that hook alone.
- `check` shows how each file is labelled. Edit `gateway.json` until nothing is unlabelled.
- `build` shows what would go public. `--approved` writes it.

## gateway.json

| Key | Meaning |
|---|---|
| `public` | Files that may go public. An exact path here beats a private pattern. |
| `private` | Files that stay private |
| `never` | Files that must not be pushed anywhere. `.env` and key files are always on this list. |
| `private_words` | Words that must not appear in any public file |
| `trusted_private_remotes` | Private repos that aren't on GitHub. Their addresses can't be checked, so list them here. |

[gateway.example.json](../gateway.example.json) is the one this repo uses. Your own `gateway.json` is never copied to the public
folder, because it can list private words.

## What it contacts

Before a push from your private folder, it opens your repo's GitHub page without signing in, to see whether the public can.
It sends nothing else.

## Tests

```
python -m unittest
```
