import os
import re
import httpx
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OMR_WORKER_URL = os.environ["OMR_WORKER_URL"].rstrip("/")
STREAM_TIMEOUT = httpx.Timeout(connect=15.0, read=180.0, write=180.0, pool=15.0)


def _ascii_filename(filename: str | None) -> str:
    name = os.path.basename(filename or "score.png")
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return cleaned or "score.png"


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/upload/async")
async def upload_async(request: Request, file: UploadFile = File(...)):
    headers = {"ngrok-skip-browser-warning": "true"}
    if cf_token := request.headers.get("CF-Access-Jwt-Assertion"):
        headers["CF-Access-Jwt-Assertion"] = cf_token

    try:
        content = await file.read()
        safe_name = _ascii_filename(file.filename)
        content_type = file.content_type or "application/octet-stream"

        async with httpx.AsyncClient(timeout=STREAM_TIMEOUT) as client:
            resp = await client.post(
                f"{OMR_WORKER_URL}/api/upload/async",
                files={"file": (safe_name, content, content_type)},
                headers=headers,
            )
        return Response(
            content=resp.content,
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/json"),
        )
    finally:
        await file.close()


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        resp = await client.get(
            f"{OMR_WORKER_URL}/api/jobs/{job_id}",
            headers={"ngrok-skip-browser-warning": "true"},
        )
    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "application/json"),
    )
