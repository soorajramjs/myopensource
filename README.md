<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <img src="docs/assets/banner-light.svg" alt="Gateway: open source used to have people in it" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://myopensource.vercel.app"><img src="https://img.shields.io/badge/website-MyOpenSource-1d4fa3?style=flat-square" alt="Website: MyOpenSource"></a>
  <img src="https://img.shields.io/badge/Claude-skill-0b0b0b?style=flat-square" alt="Claude skill">
  <img src="https://img.shields.io/badge/Python-3.9%2B-0b0b0b?style=flat-square" alt="Python 3.9 or newer">
  <img src="https://img.shields.io/badge/installs-none-0b0b0b?style=flat-square" alt="No other installs">
  <img src="https://img.shields.io/badge/license-MIT-0b0b0b?style=flat-square" alt="MIT license">
</p>

<p align="center">
  <b>Put your work out there. Keep the thinking that makes it yours.</b><br>
  For people who code, and people who vibe code.
</p>

<p align="center">
  <a href="https://myopensource.vercel.app">Website</a> ·
  <a href="#why">Why</a> ·
  <a href="#caveats">Caveats</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#run-it">Run it</a>
</p>

<br>

## What is this

A Claude skill, plus one small Python file. It splits your project into two folders: one the world can see, and one that
stays private. Then it checks every push, so the private half doesn't go out by mistake.

Gateway is the tool behind [MyOpenSource](https://myopensource.vercel.app), where I explain why I think this matters.

## Why

I pushed a project to a public repo. Within 5 hours, it had been cloned.

The AI wrote that code, so the code wasn't the problem. The problem was everything behind it: the logic, the prompts and the
data I had collected and indexed. Push all of that, and someone else's AI starts where you finished.

I still want people to see what I build and ask me about it. This lets me do both.

## Caveats

- **It lowers the risk. It doesn't remove it.** Claude can label a file wrongly, so read the list before you say yes.
- **It can't stop bots.** Anything public can be copied. Gateway helps you decide what's public.
- **It can't take copies back.** If your repo was already public, treat what was in it as out.
- **It only checks pushes from your computer,** in folders where you ran `init`. Uploads on github.com skip it.
- **Browser code is never private.** Anything your page runs in the browser can be read by a visitor.

## How it works

```
my-project/                 private: you work here
├── index.html              design   ────────────►  my-project-public/index.html
├── logic/score.js          your rules (stays)
├── data/                   your data  (stays)
├── gateway.json            what is public, private or never
└── _public/
    ├── logic/score.js      a stand-in with sample answers  ──►  my-project-public/logic/score.js
    └── README.md           ────────────────────────────────►  my-project-public/README.md
```

1. **It sorts.** Claude labels each file. A file with no label stops the build.
2. **You decide.** You see the list of what's going public. Nothing is written until you say yes.
3. **It checks every push.** The check uses no AI and runs on your computer.

## What you get

| | |
|---|---|
| **A public repo that runs** | The real design, with sample answers where your logic would be |
| **A wrong-repo check** | Stops your private folder from being pushed to a public GitHub repo |
| **A history check** | Finds private files in earlier commits you're about to push, even if you deleted them |
| **A key check** | Blocks common types of keys and passwords, even on the way to a private repo |
| **Private words** | A list of names that must never appear in public |

## Run it

```
git clone https://github.com/soorajramjs/myopensource ~/.claude/skills/gateway
```

Then tell Claude: *"Use gateway on this project."* To run it without Claude, see [docs/setup.md](docs/setup.md).

## Files that matter

| File | What it does |
|---|---|
| [SKILL.md](SKILL.md) | How Claude decides what is public and what is private |
| [gateway.py](gateway.py) | Makes the public folder and checks each push |
| [test_gateway.py](test_gateway.py) | Runs real pushes on throwaway projects |

## License

[MIT](LICENSE). This one is meant to be used and improved, so all of it is open.
