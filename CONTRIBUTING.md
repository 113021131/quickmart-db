# How to work together on this repository

This guide assumes you've never used Git before. If you have, skim the "Rules" section at the end.

## One-time setup

1. **Accept the invite.** Kenly adds you as a collaborator, and GitHub emails you an invitation. Accept it, or open the repository page and click the banner.
2. **Install the tools:**
   - [GitHub Desktop](https://desktop.github.com/), the easiest way to use Git without the command line
   - MySQL 8.0 and MySQL Workbench
   - Python 3.10+, only if you work on the webpage
3. **Clone the repository.** In GitHub Desktop, choose File → Clone repository, pick this repository, and choose a folder on your computer.
4. **Load the database.** Follow "Quick start" in the README.

## Everyday workflow

Never work directly on `main`. Work on your own branch, then ask to merge it.

1. **Get the latest version:** in GitHub Desktop, click **Fetch origin**, then **Pull origin**.
2. **Make a branch:** Branch → New branch. Name it after the task, for example `query-q3-profit`, `webapp-checkout-page` or `slides-proposal`.
3. **Do your work** and save your files.
4. **Commit:** GitHub Desktop lists the files you changed. Write a short summary of what you did, for example "Add EXPLAIN results for Q3", then click **Commit**.
5. **Push:** click **Publish branch** (the first time) or **Push origin**.
6. **Open a pull request:** click **Create Pull Request**. It opens GitHub in your browser. Describe what changed and ask a teammate to review it.
7. **Merge:** after someone has looked at it, click **Merge pull request** on GitHub. Then switch back to `main` in GitHub Desktop and pull again.

## Who works where

To avoid two people editing the same file at once, each task lives in its own file or folder:

| Task | Where |
|---|---|
| Changing the database design | `database/schema.sql`, and regenerate `seed.sql` with `python generate_seed.py` (run it inside `database/`). Tell the team, because it affects everyone |
| Writing or improving a query | `queries/queries.sql`, one query per section |
| LLM comparison for one query | `llm-comparison/q<number>.md` (copy `TEMPLATE.md`) |
| Webpage | `webapp/` |
| Slides | `slides/` |
| Plans and explanations | `docs/` |

## Rules

- **Never commit passwords.** Put your MySQL password in `webapp/.env`. That file is in `.gitignore`, so Git never uploads it.
- **Test before you push.** If you changed SQL, run it on a fresh database: schema.sql → seed.sql → your query.
- **Keep the sample data fixed.** Don't edit `seed.sql` by hand. Change `generate_seed.py` and rerun it, so the data stays reproducible.
- **Record AI use.** If you used ChatGPT, Gemini, Claude or another AI tool, add a line to the "AI use" section of the README. The course requires it.
- **Big binary files** (like .pptx): only one person should edit a deck at a time, because Git can't merge them. Say in the group chat when you're editing one.
