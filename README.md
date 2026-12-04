# iFunny Video Downloader

Paste a public iFunny video or GIF URL. By default, Playwright opens the post in Chromium and checks for a direct MP4 during playback. With `EMBEDEZ_API_KEY` configured, the app sends submitted post URLs to the [EmbedEZ API](https://embedez.com/docs) to look up the MP4. The app downloads the MP4 from the iFunny media host and provides an inline player and a download link.

## Use in iPhone Safari

Open the app over HTTPS, paste the link, and tap **Extract video**. When **Save to Photos** appears, tap it and choose **Save Video** in the iOS share sheet. If that action is unavailable, use **Download MP4**, open the video from Downloads in the Files app, and use **Share → Save Video**.

## Run locally

Run from a desktop session where Chromium can open a visible window.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python app.py
```

Open [the local downloader](http://127.0.0.1:8765/videoconversion/). Extracted files appear in `downloads/`.

```sh
python extract.py 'https://ifunny.co/video/LvLqFMxrD?s=cl'
```

If Chromium is already installed, set `VIDEO_CHROMIUM_EXECUTABLE` to its executable path. If the bundled Playwright driver cannot start, `PLAYWRIGHT_NODEJS_PATH` can point to a working Node.js executable.

## Publish to priormi.github.io/videodownloader

1. Create a GitHub repository named `videodownloader` under `priormi`. Put this project's source files at the repository root. The local `downloads/` folder and virtual environment are ignored by Git.
2. In Render, create a **Web Service** from `priormi/videodownloader`. Choose **Docker** and leave **Root Directory** blank. Use `./Dockerfile` if Render asks for a Dockerfile path.
3. Set these environment variables in Render. Substitute the actual hostname Render assigns.

   | Key | Value |
   | --- | --- |
   | `PORT` | `8765` |
   | `VIDEO_TRUSTED_HOSTS` | `YOUR-SERVICE.onrender.com` |
   | `VIDEO_PAGES_ORIGIN` | `https://priormi.github.io` |
   | `EMBEDEZ_API_KEY` | Optional server-side API key for EmbedEZ lookups |

4. Deploy on Render. Open `https://YOUR-SERVICE.onrender.com/videoconversion/` and extract the sample video to confirm Chromium can run on that host.
5. In `docs/config.js`, set `window.VIDEO_API_BASE` to `https://YOUR-SERVICE.onrender.com/videoconversion/`, including the trailing slash. Commit and push that change.
6. In GitHub, go to **Settings → Pages**. Choose **Deploy from a branch**, then **main** and **/docs**, and save.
7. Open [the downloader in Safari](https://priormi.github.io/videodownloader/). Extract the sample and try **Save to Photos**.

The Pages origin consists of the scheme and hostname. The `/videodownloader/` path goes in the browser address, while the Render config uses `https://priormi.github.io` by itself.

## Host at clubbinseals.com/videoconversion

The current domain uses GitHub Pages. Serve this app from a container-capable host and use an HTTPS reverse proxy that can route requests on `clubbinseals.com`. Route `/videoconversion` and `/videoconversion/*` to this app with their paths and Host header intact. The app redirects the bare path to the trailing-slash URL. The proxy can serve the existing GitHub Pages site for the remaining paths.

```sh
docker build -t videoconversion .
docker run --init --rm -p 127.0.0.1:8765:8765 videoconversion
```

The container runs Chromium in headless mode and serves HTTP with Gunicorn on the port set by `PORT` (default `8765`). Mount a writable volume at `/app/downloads` to retain MP4s across container replacement. For a personal installation, set access controls on the reverse proxy for both the page and its API, and apply your host’s disk limits or retention policy to the downloads volume.
