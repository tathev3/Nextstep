import logging
import os
from datetime import datetime
from threading import Event, Thread
from typing import Literal
from uuid import UUID

from confluent_kafka import Consumer, KafkaException
from pydantic import BaseModel, Field, ValidationError, field_validator

from .store import reject_message, save_notification

logger = logging.getLogger(__name__)


class ApplicationSubmitted(BaseModel):
    event_id: UUID
    event_type: Literal['application.submitted']
    version: Literal[1]
    occurred_at: datetime
    application_id: int = Field(gt=0)
    employer_id: int = Field(gt=0)
    job_title: str = Field(min_length=1, max_length=120)
    candidate_name: str = Field(min_length=1, max_length=100)

    @field_validator('occurred_at')
    @classmethod
    def require_timezone(cls, value):
        if value.tzinfo is None:
            raise ValueError('An event timestamp must contain a timezone.')
        return value


class NotificationConsumer:
    def __init__(self):
        self.stopped = Event()
        self.thread = Thread(target=self.run, name='notification-consumer', daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopped.set()
        self.thread.join(timeout=15)

    def persist(self, message):
        try:
            event = ApplicationSubmitted.model_validate_json(message.value() or b'')
        except ValidationError as error:
            reject_message(message, str(error))
            logger.warning('Stored rejected event at offset %s', message.offset())
            return
        save_notification(event)
        logger.info('Processed application event %s', event.event_id)

    def run(self):
        while not self.stopped.is_set():
            consumer = None
            try:
                consumer = Consumer({
                    'bootstrap.servers': os.environ['KAFKA_BOOTSTRAP_SERVERS'],
                    'group.id': 'nextstep-notifications-v1',
                    'enable.auto.commit': False,
                    'enable.auto.offset.store': False,
                    'auto.offset.reset': 'earliest',
                    'session.timeout.ms': 10000,
                    'socket.timeout.ms': 5000,
                })
                consumer.subscribe([os.getenv('KAFKA_APPLICATION_TOPIC', 'nextstep.applications.v1')])
                while not self.stopped.is_set():
                    message = consumer.poll(timeout=1)
                    if message is None:
                        continue
                    if message.error():
                        raise KafkaException(message.error())
                    self.persist(message)
                    consumer.commit(message=message, asynchronous=False)
            except Exception:
                logger.exception('Notification consumption failed; reconnecting without advancing the offset')
                self.stopped.wait(2)
            finally:
                if consumer is not None:
                    consumer.close()
