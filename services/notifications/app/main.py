import logging
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from .consumer import NotificationConsumer
from .identity import Identity, current_user
from .store import initialize, list_notifications


@asynccontextmanager
async def lifespan(app):
    logging.basicConfig(level=logging.INFO)
    initialize()
    consumer = NotificationConsumer()
    app.state.consumer = consumer
    consumer.start()
    try:
        yield
    finally:
        consumer.stop()


app = FastAPI(title='Nextstep Notifications API', lifespan=lifespan)


@app.get('/health')
def health():
    running = app.state.consumer.thread.is_alive()
    return JSONResponse({'status': 'ok' if running else 'error', 'service': 'nextstep-notifications'},
                        status_code=200 if running else 503)


@app.get('/notifications')
def notifications(user: Annotated[Identity, Depends(current_user)]):
    return JSONResponse(list_notifications(user.id), headers={'Cache-Control': 'no-store'})
