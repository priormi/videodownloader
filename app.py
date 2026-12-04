import os
import re
from pathlib import Path
from threading import Lock

from flask import Flask, abort, jsonify, redirect, request, send_from_directory, url_for
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.wrappers import Response

from extract import DOWNLOADS, ExtractionError, extract

app = Flask(__name__)
PAGES = Path(__file__).resolve().parent / "docs"
pages_origin = os.environ.get("VIDEO_PAGES_ORIGIN")
cors_endpoints = {"extract_video", "download"}
trusted_hosts = os.environ.get(
    "VIDEO_TRUSTED_HOSTS", "127.0.0.1,localhost,clubbinseals.com,www.clubbinseals.com"
).split(",")
if render_hostname := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    trusted_hosts.append(render_hostname)
app.config.update(
    TRUSTED_HOSTS=trusted_hosts,
    MAX_CONTENT_LENGTH=8192,
)
extraction_lock = Lock()


@app.get("/")
def index():
    return send_from_directory(PAGES, "index.html")


@app.get("/config.js")
def configuration():
    return Response('window.VIDEO_API_BASE = "./";', mimetype="text/javascript")


@app.after_request
def allow_pages(response):
    if request.endpoint not in cors_endpoints or not pages_origin:
        return response
    response.vary.add("Origin")
    if request.headers.get("Origin") == pages_origin:
        response.headers["Access-Control-Allow-Origin"] = pages_origin
        if request.method == "OPTIONS":
            response.headers["Access-Control-Allow-Methods"] = "GET, HEAD, POST"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Range"
    return response


@app.post("/extract")
def extract_video():
    if not request.is_json:
        return jsonify(error="Send an iFunny link through the form."), 415

    data = request.get_json(silent=True)
    url = data.get("url") if isinstance(data, dict) else None
    if not isinstance(url, str):
        return jsonify(error="Enter an iFunny video URL."), 400
    if not extraction_lock.acquire(blocking=False):
        return jsonify(error="An extraction is already running. Try again when it finishes."), 409
    try:
        result = extract(url)
        return jsonify(
            title=result["title"],
            duration=result["duration"],
            bytes=result["bytes"],
            file=result["file"],
            preview_url=url_for("download", filename=result["file"]),
            download_url=url_for("download", filename=result["file"], save=1),
        )
    except ExtractionError as exc:
        return jsonify(error=str(exc)), 422
    finally:
        extraction_lock.release()


@app.get("/downloads/<filename>")
def download(filename):
    if not re.fullmatch(r"[A-Za-z0-9]{9}\.mp4", filename):
        abort(404)
    return send_from_directory(
        DOWNLOADS, filename, mimetype="video/mp4",
        as_attachment=request.args.get("save") == "1",
    )


def mount_app(wsgi_app):
    mounted = DispatcherMiddleware(
        Response("Not found", status=404),
        {"/videoconversion": wsgi_app},
    )

    def dispatch(environ, start_response):
        if environ["PATH_INFO"] in ("/", "/videoconversion"):
            return redirect("/videoconversion/", code=308)(environ, start_response)
        return mounted(environ, start_response)

    return dispatch


application = mount_app(app.wsgi_app)

if __name__ == "__main__":
    app.wsgi_app = application
    app.run(host="127.0.0.1", port=8765)
