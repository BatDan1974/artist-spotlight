# BatDan Artist Spotlight

A daily Instagram post for **@batdan_d**, built and published by GitHub Actions.

| Day | Post |
| --- | --- |
| Mon | Brian Bolland |
| Tue | Jock |
| Wed | Frank Miller |
| Thu | Mike Allred |
| Fri | Neal Adams |
| Sat | Norm Breyfogle |
| Sun | Lee Bermejo |

Each day, a random cover by that day's artist is picked from Comic Vine. A cover isn't repeated until every one of that artist's covers has been used. Each day the workflow:

1. builds a branded card (same look as the Hellblazer countdown) and a caption
2. commits both to `public/posts/`
3. publishes to Instagram, if a token is set up; if not, it stops there and you post `NEXT_POST.md` by hand, like Hellblazer

It runs every morning at 05:37 UTC (about 5:30am in winter, 6:30am in summer UK time). You can change the time in `.github/workflows/daily.yml`.

Every Sunday, straight after Sunday's card is built, it also makes a weekly YouTube Short of all seven posts in `public/shorts/` (`spotlight-YYYY-MM-DD.mp4`, about 42 seconds, ending with the BatDan Like/Subscribe outro from your design system). Only the outro has sound, so add music in the YouTube app when you upload. Next to it, a `.txt` file has a ready-to-paste title, description and tags.

## One-time setup

### 1. Create the repo
Create a **public** repo called `artist-spotlight` under BatDan1974 and upload everything in this folder. It has to be public because Instagram downloads the card from `raw.githubusercontent.com`.

### 2. Comic Vine key
Sign up at comicvine.gamespot.com, get a free key at comicvine.gamespot.com/api, then add it under the repo's **Settings → Secrets and variables → Actions** as `COMICVINE_API_KEY`.

The key is for non-commercial use. Every caption credits Comic Vine.

### 3. Instagram auto-publishing (optional; without it you post by hand)
This uses **Instagram API with Instagram Login**, which doesn't need a Facebook Page or business portfolio.

1. At developers.facebook.com create an app, and choose the use case for managing messages and content on Instagram (*Instagram API with Instagram login*).
2. In the app's Instagram settings, add @batdan_d. If it's listed as an Instagram tester, accept the invite in the Instagram app under Settings → Website permissions → Tester invites.
3. Generate an access token for @batdan_d with the `instagram_business_basic` and `instagram_business_content_publish` permissions.
4. Add it as the repo secret `IG_ACCESS_TOKEN`. Optionally also add your Instagram user ID as `IG_USER_ID`; if you don't, the script looks it up.

The app can stay in development mode, because it only ever posts to your own account.

### 4. Keep the token alive
Instagram tokens expire after 60 days. `refresh-token.yml` renews the token on the 1st of every month and saves the new one back into the secret. For that to work it needs a GitHub fine-grained personal access token for this repo with **Secrets: read and write**, saved as the secret `GH_PAT`.

## Sunday collection
Put photos or scans in `collection/` and add a row for each one to `collection/collection.csv`:

```
file,title,artist,type,year,notes
mignola-hellboy.jpg,Hellboy commission,Mike Mignola,Sketch cover,2019,Got this at Thought Bubble.
```

Pieces go out in the order they're listed. When every piece has been shown, it starts again from the top. If the folder is empty, nothing is posted that Sunday.

## Changing artists
Edit `schedule` in `config.json`. If Comic Vine picks the wrong person for a name, set `comicvine_id` to the number in the artist's Comic Vine URL (for example `4040-12345` → `12345`).

## Testing a layout locally
```
pip install -r requirements.txt
python spotlight.py preview --date 2026-12-14 --cover-file some-cover.jpg
```
