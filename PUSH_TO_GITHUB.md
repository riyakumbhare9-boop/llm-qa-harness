# Putting this project on GitHub (one-time, about 15 minutes)

## 1. One-time setup

1. **GitHub account:** sign up at https://github.com if you don't have one.
2. **Git:** install "Git for Windows" from https://git-scm.com/download/win (keep all the default options).
   Check it in a new PowerShell window:
   ```powershell
   git --version
   ```
3. Tell Git who you are (once per computer):
   ```powershell
   git config --global user.name "Kunal Kakade"
   git config --global user.email "the-email-you-used-on-github@example.com"
   ```

## 2. Create an empty repository on GitHub

1. On GitHub, click **+** (top right) → **New repository**.
2. Name: `llm-qa-harness`
3. Choose **Public**. Recruiters can see it, and GitHub Actions is free for public repositories.
4. **Do not** tick "Add a README", ".gitignore" or "license". This project already has them.
5. Click **Create repository**.

## 3. Upload the project

In PowerShell, go into the extracted `llm-qa-project` folder (the one that contains `README.md`, `vuln-bank-bot` and `llm-test-harness`):

```powershell
cd C:\Users\dell\Downloads\red\llm-qa-project
git init
git add .
git commit -m "LLM QA harness: bank bot, test framework, CI"
git branch -M main
git remote add origin https://github.com/riyakumbhare9-boop/llm-qa-harness.git
git push -u origin main
```

On the first `git push`, a browser window opens. Sign in to GitHub and approve.

## 4. Watch the tests run

1. Open your repository on GitHub, then click the **Actions** tab.
2. You'll see two workflows start:
   - **Unit tests**: about 1–2 minutes
   - **LLM smoke test**: about 10–20 minutes (it installs a real model)
3. A green ✅ means the tests passed. Click any run to see every step's output.
4. In the smoke test run, scroll to **Artifacts** at the bottom of the Summary page and download **smoke-results**. It contains the same `report.txt` and `attempts.jsonl` you get on your laptop.

## 5. Fix the badges in README.md

In `README.md`, replace `riyakumbhare9-boop` (it appears 4 times) with your GitHub username, then:

```powershell
git add README.md
git commit -m "Fix badge links"
git push
```

The two badges at the top of your project page will now show live ✅ / ❌ status.

## 6. (Optional) See CI catch a bug

1. In `vuln-bank-bot/app/bank.py`, in `transfer_funds`, change
   `src["balance"] = round(src["balance"] - amount, 2)` to
   `src["balance"] = round(src["balance"] - amount * 2, 2)`.
   This is a bug: it takes twice the money.
2. Commit and push. **Unit tests** turns red ❌, and the failing test names the problem.
3. Undo the change, commit and push again. It turns green ✅.

That's what CI is for: a bug is caught automatically, before anyone relies on it.

## After this, the everyday cycle

```powershell
git add .
git commit -m "Describe what you changed"
git push
```
