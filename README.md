# outlook-tidy

A one-off clean-up for a personal Outlook.com / Hotmail / Live inbox.

It reads your inbox, summarises it **by sender**, lets you decide what happens to each sender in a simple CSV, then files mail into folders, archives the rest, and creates Outlook rules so new mail keeps sorting itself. Nothing is ever deleted, every move is logged, and any run can be undone.

```
analyse  →  edit plan.csv  →  apply (dry run)  →  apply --apply  →  rules --apply  →  unsubscribe
```

## What it does and doesn't do

| Does | Doesn't |
|---|---|
| Read the inbox and write CSV summaries (read-only) | Delete anything |
| Move mail to folders or Archive, per your plan | Move mail newer than 30 days, or anything flagged |
| Create Outlook server-side rules for future mail | Run in the background: rules do that afterwards |
| Build a page of unsubscribe links for you to click | Unsubscribe on your behalf |
| Log every change, and reverse a run with `undo` | Send your mail anywhere other than Microsoft Graph |

## Needs

- Python 3.11+ and [uv](https://docs.astral.sh/uv/) (`brew install uv`)
- A personal Microsoft account (Outlook.com, Hotmail, Live)
- A free app registration in Microsoft Entra so the tool can sign in as you (one-off, about 15 minutes, below)

## One-off setup

### 1. Register an app

1. Go to <https://entra.microsoft.com> and sign in with your Microsoft account.
   - If it says you need a directory or tenant, Microsoft no longer lets personal accounts register apps without one. Sign up for a free Azure account at <https://azure.microsoft.com/free> (it asks for a card to verify your identity but doesn't charge), then come back.
2. **Applications → App registrations → New registration**.
   - Name: `outlook-tidy`
   - Supported account types: **Personal Microsoft accounts only**
   - Redirect URI: leave blank
3. On the new app's **Overview**, copy the **Application (client) ID**.
4. **Authentication → Advanced settings → Allow public client flows: Yes → Save.** (This enables the device-code sign-in. There's no client secret.)
5. **API permissions → Add a permission → Microsoft Graph → Delegated**: add `Mail.ReadWrite` and `MailboxSettings.ReadWrite`. You'll consent to these when you first sign in.

### 2. Install and sign in

```bash
git clone https://github.com/BenIsBored/outlook-tidy && cd outlook-tidy
cp .env.example .env          # then paste your client ID into .env
uv sync
uv run outlook-tidy auth      # prints a code: open the link, enter it, sign in
```

The token is cached in `.cache/token.json` (git-ignored, readable only by you). Delete that file to sign out.

## Using it

### 1. Analyse (read-only)

```bash
uv run outlook-tidy analyse
```

This writes three files to `data/`:

- `senders.csv`: one row per sender, with count, unread, flagged, how many are recent, date range, sample subjects and unsubscribe link
- `domains.csv`: the same, rolled up by domain
- `messages.csv`: one row per message, with a short preview, for checking mixed senders

### 2. Write the plan

Create `data/plan.csv` (see [examples/plan.demo.csv](examples/plan.demo.csv)):

| Column | Meaning |
|---|---|
| `sender` | An address (`news@shop.example`) or a whole domain (`@shop.example`, which includes subdomains) |
| `subject_contains` | Optional. Terms separated by `\|`; any one matching counts (not case-sensitive) |
| `action` | `file` (move to `folder`), `archive` (Outlook's Archive folder) or `keep` (leave in inbox) |
| `folder` | Folder name for `file`. Top-level only; created if missing |
| `rule` | `y` to create an Outlook rule for this row |
| `note` | Anything you like; ignored |

Rows are checked **top to bottom, first match wins**, so put narrow rows (sender + subject) above broad ones. That's how a shop that sends both orders and marketing gets split. Senders not in the plan stay in the inbox.

For senders whose mail spans several topics (a partner forwarding everything from house paperwork to wedding quotes, say), add an optional `data/overrides.csv` with columns `id,action,folder,note`, where `id` comes from `messages.csv`. Overrides beat the plan and never create rules.

Tip: hand `senders.csv` to Claude (or any assistant) and ask it to draft the plan, then edit the result.

### 3. Dry run, then apply

```bash
uv run outlook-tidy apply              # dry run: prints a summary, writes data/dry-run.csv
uv run outlook-tidy apply --apply      # moves mail after you type the confirmation phrase
```

Mail newer than 30 days (`--keep-days` changes this) and flagged mail always stays put. Each run writes a log to `logs/`.

Start small: `apply --only some-sender.example --apply` moves just that sender's mail. Check in Outlook, try `undo`, then do the rest.

### 4. Undo a run

```bash
uv run outlook-tidy undo logs/20261201-101500-apply.jsonl
```

### Survey every folder (read-only)

```bash
uv run outlook-tidy survey
```

Walks every folder you've made, Inbox subfolders included (it skips Archive, Junk, Sent, Deleted, Drafts, Outbox and Sync Issues), and writes `data/folders.csv` (one row per folder: counts, dates, top senders and an empty `merge_into` column), `data/folder-senders.csv` and `data/folder-messages.csv`. Use it when two folder schemes need merging into one.

### Merge folders (dry run first)

Save `data/mapping.csv` with columns `from,to`: `from` is a path from `folders.csv`, `to` is where its mail should live (e.g. `House/83 Highburn`; missing folders, nested ones included, are created). A `to` that's empty, unchanged or starts with `(` such as `(leave)` moves nothing.

```bash
uv run outlook-tidy migrate            # dry run: prints from -> to counts, writes data/migrate-preview.csv
uv run outlook-tidy migrate --apply    # moves mail, logs every move
uv run outlook-tidy undo logs/<stamp>-migrate.jsonl
```

Old folders are left in place (empty) for you to remove in Outlook once you're happy.

### 5. Create rules for new mail

```bash
uv run outlook-tidy rules              # dry run
uv run outlook-tidy rules --apply
```

Neighbouring plan rows with the same destination (and no subject filter) are merged into one rule, so a plan of 150+ senders becomes a few dozen rules. Order is preserved, and each rule stops later rules running. Rules are named `outlook-tidy: <folder> <- <first sender> +N more` and show up in Outlook under **Settings → Mail → Rules**, where you can edit or delete them. Re-running skips rules that already exist (by name, so if you change the plan, delete the old `outlook-tidy:` rules first). Rules use Outlook's "sender contains" match, so `@shop.example` becomes "sender contains shop.example".

### 6. Unsubscribe list

```bash
uv run outlook-tidy unsubscribe        # writes data/unsubscribe.html
```

Open it in a browser. It lists every sender with an unsubscribe link, most emails first, with tick boxes to track your progress.

## Try it without an account

Every command takes `--demo`, which uses a made-up mailbox and plan (no sign-in, no network). Output goes to `demo-data/`.

```bash
uv run outlook-tidy --demo analyse
uv run outlook-tidy --demo apply
uv run outlook-tidy --demo unsubscribe
```

Example dry run:

```
Destination                     Move  Recent  Flagged
-----------------------------------------------------
Archive                          242      14        6
Newsletters                       54       2        1
Orders                            48       3        0
Fitness                           37       0        2
...
Inbox now: 520   to move: 450   stays in inbox: 70
```

## Logs and privacy

- `logs/*.jsonl` records every run: start, folders created, each message moved (id, sender, subject, from/to folder), rules created and any errors.
- `data/`, `logs/`, `.cache/` and `.env` are git-ignored. Your mail never goes into the repo.
- The tool only talks to Microsoft (sign-in and Graph). Any AI help with the plan is up to you.

## Development

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

GitHub Actions runs all three on every push to `main` and on every pull request.

Code lives in `src/outlook_tidy/`: `graph.py` (Graph client, retries, batching), `plan.py` (plan format and matching), `apply.py` (dry run, moves, undo), `rules.py`, `unsubscribe.py`, `fake.py` (demo mailbox) and `cli.py`.

## Limitations

- Inbox only; mail already sitting in other folders isn't touched.
- Top-level destination folders only.
- Rules match sender (and optionally subject) only.
