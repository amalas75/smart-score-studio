import os
import httpx
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OMR_WORKER_URL = os.environ["OMR_WORKER_URL"].rstrip("/")
STREAM_TIMEOUT = httpx.Timeout(connect=15.0, read=180.0, write=180.0, pool=15.0)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/upload/async")
async def upload_async(request: Request, file: UploadFile = File(...)):
    headers = {}
    if cf_token := request.headers.get("CF-Access-Jwt-Assertion"):
        headers["CF-Access-Jwt-Assertion"] = cf_token

    async def _chunk_gen():
        while True:
            chunk = await file.read(256 * 1024)  # 256KB씩만 읽음 (512MB 보호)
            if not chunk:
                break
            yield chunk

    try:
        async with httpx.AsyncClient(timeout=STREAM_TIMEOUT) as client:
            resp = await client.post(
                f"{OMR_WORKER_URL}/api/upload/async",
                content=_chunk_gen(),
                headers={
                    **headers,
                    "Content-Type": file.content_type or "application/octet-stream",
                    "X-Filename": file.filename or "score.png",
                },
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
        resp = await client.get(f"{OMR_WORKER_URL}/api/jobs/{job_id}")
    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "application/json"),
    )
