# Running times

Every Monday, GitHub runs `check.py`. It reads the outdoor "All-time top 25" tables on Wikipedia, men's and women's, for: 100 m, 200 m, 400 m, 800 m, 1500 m, mile, 5000 m, 10,000 m, half marathon and marathon. The script compares them with last week's copy (`state.json`). If there's a new performance, it opens an issue in this repository, and GitHub emails you about it.

- Edits that don't change a performance (wording, links, references) are ignored.
- It reads each page as it was 24 hours ago, so vandalism has usually been undone by then.
- New entries dated within the last 10 days are listed as "New fast times". Older ones are listed separately, since they're usually corrections.

## Setting it up on GitHub (once)

1. Go to https://github.com/new and make a new repository called `running-times`. Private is fine. Don't tick any of the "Add a README / .gitignore / license" boxes.
2. In Terminal, run these, one line at a time:
   ```
   cd "/Users/georgeclements/Desktop/other software/running-times"
   git init -b main
   git add .
   git commit -m "Weekly running times check"
   git remote add origin https://github.com/georgec31/running-times.git
   git push -u origin main
   ```
3. Go to https://github.com/georgec31/running-times/actions, click "Weekly running times check" on the left, then **Run workflow**, then the green **Run workflow** button. After a minute it should show a green tick. Nothing new means no issue and no email.
4. Make sure GitHub emails you: at https://github.com/settings/notifications, under "Subscriptions", tick **Email** for "Watching". You watch your own repositories automatically.

## Changing what's checked

Edit the `EVENTS` list at the top of `check.py`. Each line is a name and the Wikipedia page's address after `/wiki/`. The page needs an "All-time top 25" section with "Men" and "Women" tables under it (indoor and road lists are skipped).

To check on a different day, change the `cron` line in `.github/workflows/weekly.yml`.
