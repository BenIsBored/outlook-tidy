# Gmail tidy (one-off, Apps Script)

Gives Gmail the same labels as the Outlook folders, files the inbox backlog into them, and creates Gmail filters so new mail from the same senders sorts itself. It runs in your own Google account, so there's no app or sign-in to set up and nothing to maintain. It never deletes: "archive" only takes the Inbox label off. Senders not in `RULES` (real people, for example) stay in the inbox.

## Run it (about 3 minutes)

1. Open <https://script.google.com>, signed in as the Gmail account, and click **New project**.
2. Replace the code with the contents of `tidy.gs`.
3. In the left bar, **Services → +**, pick **Gmail API**, then **Add**. (Filters need it.)
4. Pick `preview` in the function menu and click **Run**. Approve the permissions when asked. The log shows how many threads each rule would file. Nothing changes.
5. Pick `run` and click **Run**. The log lists what was filed and which filters were created.

Re-running `run` is safe: labels and filters that already exist are skipped.

## Changing it

Edit `RULES`: each has a Gmail search `query` and a `label` (or `null` to archive with no label). Filters created earlier aren't updated, so delete the old one in Gmail settings → Filters before re-running with a changed query.
