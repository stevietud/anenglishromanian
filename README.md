# An English Romanian

Life between England and Romania, from Tăbărăști near Buzău. Live at https://romanian.stevecunningham.org

- `index.html`: the whole page (weather from Open-Meteo, GBP↔RON from Frankfurter, both fetched in the browser)
- `phrases.json`: phrase list. Add a line and push, and the next deploy records the audio for it.
- `scripts/build.py`: builds `dist/`, fetches news headlines into `news.json`, and makes the Romanian MP3s with edge-tts
- `.github/workflows/deploy.yml`: deploys to Cloudflare Pages on every push to main and every 3 hours, which keeps the news fresh

Needs the `CLOUDFLARE_API_TOKEN` repo secret.
