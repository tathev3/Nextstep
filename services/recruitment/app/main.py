import logging
from typing import Literal
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from .database import Base, engine
from .jobs import router as jobs_router
from .messaging import ApplicationPublisher


@asynccontextmanager
async def lifespan(app):
    logging.basicConfig(level=logging.INFO)
    Base.metadata.create_all(engine)
    publisher = ApplicationPublisher()
    publisher.start()
    try:
        yield
    finally:
        publisher.stop()

app = FastAPI(
    title="Nextstep Recruitment API",
    description="Recruitment service for Nextstep.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(jobs_router)


@app.middleware('http')
async def protect_browser_requests(request: Request, call_next):
    if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        origin = request.headers.get('origin')
        allowed = os.getenv('ALLOWED_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173').split(',')
        if (origin and origin not in allowed) or request.headers.get('sec-fetch-site') == 'cross-site':
            return JSONResponse({'detail': 'Request origin is not allowed.'}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith(('/auth', '/applications', '/employer')):
        response.headers['Cache-Control'] = 'no-store'
    return response


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="nextstep-recruitment")
