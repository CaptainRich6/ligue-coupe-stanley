# Ligue de COUPE STANLEY: setup guide (about 40 minutes, once, free)

What you end up with: a website your friends open from a link. Every morning a free GitHub job reads your private
ESPN league and the NHL standings, rebuilds the data, and republishes the site. The only thing you enter by hand is
ESPN's rest-of-season rankings (about once a month).

## Part A. Create a GitHub account (5 min)
1. Go to github.com and click **Sign up**.
2. Enter your email, a password and a **username**. The username becomes part of your site's address, so pick one you like.
3. Confirm your email with the code GitHub sends you. Choose the **Free** plan.

## Part B. Create the project (2 min)
1. Click the **+** at the top right, then **New repository**.
2. Repository name: `ligue-coupe-stanley`.
3. Choose **Public** (free website hosting requires it). Leave "Add a README" unticked.
4. Click **Create repository**.

## Part C. Upload the files (3 min)
1. Unzip `ligue-coupe-stanley-site.zip` on your computer.
2. On the new, empty repository page click **uploading an existing file**.
3. Drag in the **docs** folder, the **scripts** folder, and the files **rankings.txt** and **README.md**.
   Do not upload `workflow-daily.yml` here; it goes in Part D.
4. Wait for the files to list, then click **Commit changes**.

## Part D. Add the daily job (3 min)
1. Click **Add file**, then **Create new file**.
2. In the file-name box type exactly: `.github/workflows/daily.yml`  (typing the slashes creates the folders).
3. Open `workflow-daily.yml` from the unzipped folder, copy everything, paste it into the large box.
4. Click **Commit changes**, then **Commit changes** again in the window.

## Part E. Give the job your ESPN login (10 min)
The job needs two values from your browser, `espn_s2` and `SWID`. They are what tells ESPN the request comes from a
member of your league. You can reuse the two values you already sent Claude (copy them from that message), or copy fresh ones:
1. On a computer, open espn.com in Chrome or Edge and make sure you are logged in.
2. Right-click the page, choose **Inspect** (or press F12; on a Mac, Cmd+Option+I).
3. At the top of the panel click **Application** (click » if you do not see it).
4. On the left open **Storage, then Cookies, then https://www.espn.com**.
5. Click the row `espn_s2`. Copy the whole text in the **Value** box at the bottom.
6. Click the row `SWID` and copy its value, including the curly braces `{ }`.
   (Safari: Develop menu, Show Web Inspector, Storage tab. Firefox: Inspect, Storage tab.)

Save them in GitHub, in your repository:
7. Click **Settings**, then **Secrets and variables**, then **Actions**, then **New repository secret**.
8. Name: `ESPN_S2`. Secret: the espn_s2 value. Click **Add secret**.
9. **New repository secret** again. Name: `ESPN_SWID`. Secret: the SWID value (with braces). **Add secret**.
Type the two names exactly as shown. Only put these values in these two boxes, never in a file: the project is public.

## Part F. Turn on the website (1 min)
1. In the repository click **Settings**, then **Pages** (left side).
2. Under **Build and deployment**, set **Source** to **GitHub Actions**.

## Part G. First run (5 min)
1. Click the **Actions** tab. If GitHub asks, click **I understand my workflows, go ahead and enable them**.
2. Click **Daily refresh** on the left, then **Run workflow**, leave "debug" as true, click the green **Run workflow**.
3. Wait about a minute, refresh the page, and click the new run, then **refresh**, then the step **Refresh data**.
4. Success: the text ends with `wrote docs/data.json`, and the last step shows your site link.
5. Failure: select all the text in the **Refresh data** step and send it to Claude. It contains no cookies or personal details.

## Part H. Share it
Your site is at `https://YOUR-USERNAME.github.io/ligue-coupe-stanley/`. Send that link to your friends.

## Part I. Every month: new ESPN rankings
1. Copy ESPN's new "Top 250" list ("1. Connor McDavid, Edmonton Oilers, C1" and so on).
2. In the repository click **rankings.txt**, then the **pencil** icon.
3. Delete the old text, paste the new list, keep a first line like `# date: Jan 8` and change the date.
4. Click **Commit changes**. The site rebuilds in about two minutes.

## Troubleshooting
| Message in the Refresh data step | What to do |
|---|---|
| ESPN refused the request / not authorized | The cookies expired or were pasted wrong. Redo Part E steps 1 to 9. |
| The ESPN_S2 and ESPN_SWID secrets are not set | The secret names are misspelled. Redo Part E steps 7 to 9. |
| Could not identify the games-played stat | Send the log to Claude. |
| Nothing at the site link | Check Part F (Source must be GitHub Actions) and that a run finished successfully. |

The job runs at 11:30 UTC (6:30 am Montreal in winter, 7:30 am once daylight saving starts). GitHub can start it up to
30 minutes late. To test the job offline without cookies: `python scripts/test_refresh.py`.
