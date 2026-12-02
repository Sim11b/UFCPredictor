# UFC Fight Predictor

**v1.1, 2 Dec 2026**

An installable phone and laptop app for upcoming UFC fights. For every bout it shows both fighters' full UFC fight history, current form, style and skills, strengths and weaknesses, a tale of the tape and a predicted winner with the factors behind it. It is set up the same way as the Football Predictor: a GitHub Actions job refreshes the data in the cloud and Netlify serves the app, so nothing depends on the PC being switched on.

```
GitHub (private repo)                                   Netlify
  ├─ scrape.py         ESPN UFC data → web/data/data.json  ▲ serves /web
  ├─ web/              the app (index.html, sw.js …)       │ redeploys on every push
  └─ .github/workflows/refresh.yml ── Thursdays 07:17 UTC ─┘
```

## What's in this folder

| Path | What it does |
|---|---|
| `web/index.html` | The whole app: Fight cards, the fight breakdown and Compare any two |
| `web/sw.js`, `web/manifest.webmanifest`, `web/icons/` | Install to home screen and offline use |
| `web/data/data.json` | Data the app reads: upcoming events, bouts and every fighter's stats and UFC history |
| `scrape.py` | Reads ESPN's public UFC data and writes `web/data/data.json`. Refuses to overwrite good data if the scrape looks broken |
| `tests/` | Runs the scraper on saved ESPN responses for one bout, so a format change fails loudly instead of publishing bad data |
| `.github/workflows/refresh.yml` | Cloud refresh every Thursday, plus a Run workflow button |
| `netlify.toml` | Tells Netlify to publish `web/` with no build step |
| `preview_web.bat` | Refreshes the data on the PC and opens the app at localhost:8700 |

## How the prediction works

A simple weighted model of the fighters' UFCStats numbers: striking (landed minus absorbed per minute), grappling (takedowns against the opponent's takedown defence, plus submission attempts), finishing rate, durability, last-5 form, UFC experience, pro record, age over 31 and reach. The result is capped between 12% and 88%, and between 25% and 75% when either fighter has fewer than 3 UFC fights (shown as low confidence). It is a guide, not betting advice.

## One-off setup

1. **Make a private GitHub repo** called `UFCPredictor` and push this folder to it (GitHub Desktop is the easiest way).
2. **Netlify:** Add new site → Import an existing project → GitHub → pick `UFCPredictor`. `netlify.toml` already sets everything, so press Deploy. Rename the site under Site settings (e.g. `ufc-predictor.netlify.app`).
3. **First run:** in GitHub, open Actions → Refresh fight data → Run workflow.
4. **Phone:** open the Netlify address in Chrome, then menu → Add to home screen → Install. On a laptop, use the Install app button in the app or the install icon in the address bar.

No API keys or secrets are needed.

## Notes

- **Netlify credits:** each production deploy costs 15 credits on Netlify's credit-based plans, and the Free plan's 300 a month are shared with the Football Predictor (about 225 a month at its default setting). A weekly refresh adds about 65–75, so the two together sit close to the limit. Running the workflow by hand also deploys and costs 15 credits.
- **Data source:** ESPN's public UFC data (the same feeds espn.com uses). UFCStats.com was tried first, but it puts automated visitors through a browser check that GitHub's servers can't pass. Fight history covers UFC and Contender Series bouts; the full pro record is shown beside each name. Per-minute rates (strikes landed and absorbed, takedowns, submission attempts) are worked out from each fighter's last 10 UFC fights, and the history shows strike and takedown counts for those fights.
- **Workflow step name:** the Actions step is still called "Scrape UFCStats"; it runs the ESPN scraper.
- **The app updates itself:** it re-checks for data when reopened if its data is more than 3 hours old. Offline, it shows the last data it saved.
- **Changing the app:** bump `VERSION` in `web/sw.js` whenever `index.html` changes, so phones pick up the new version.

## Version log

| Version | Date | Change |
|---|---|---|
| 1.1 | 2026-12-02 | Switched the data source to ESPN so the GitHub refresh works. ESPN's fighting-style labels added to the style tags. |
| 1.0 | 2026-12-02 | First version: fight cards for the next 7 events, fight breakdown (prediction and factors, tale of the tape, form, style, strengths and weaknesses, full UFC history), your own picks, Compare any two. Weekly GitHub Actions refresh and Netlify hosting. |
