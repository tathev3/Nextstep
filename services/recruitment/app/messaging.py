import json
import logging
import os
from datetime import datetime, timezone
from threading import Event, Thread
from uuid import uuid4

from confluent_kafka import Producer
from sqlalchemy import select

from .database import OutboxEvent, SessionLocal

logger = logging.getLogger(__name__)


def queue_application_event(db, application, job):
    event_id = str(uuid4())
    db.add(OutboxEvent(id=event_id, payload={
        'event_id': event_id,
        'event_type': 'application.submitted',
        'version': 1,
        'occurred_at': datetime.now(timezone.utc).isoformat(),
        'application_id': application.id,
        'employer_id': job.employer_id,
        'job_title': job.title,
        'candidate_name': application.candidate_name,
    }))


class ApplicationPublisher:
    def __init__(self):
        self.stopped = Event()
        self.thread = Thread(target=self.run, name='application-publisher', daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopped.set()
        self.thread.join(timeout=10)

    def run(self):
        producer = Producer({
            'bootstrap.servers': os.environ['KAFKA_BOOTSTRAP_SERVERS'],
            'enable.idempotence': True,
            'acks': 'all',
            'message.timeout.ms': 5000,
        })
        topic = os.getenv('KAFKA_APPLICATION_TOPIC', 'nextstep.applications.v1')
        while not self.stopped.is_set():
            try:
                with SessionLocal.begin() as db:
                    event = db.scalar(select(OutboxEvent)
                                      .where(OutboxEvent.published_at.is_(None))
                                      .order_by(OutboxEvent.created_at, OutboxEvent.id)
                                      .with_for_update(skip_locked=True).limit(1))
                    if event is None:
                        self.stopped.wait(1)
                        continue
                    event_id = event.id
                    delivery = []
                    producer.produce(topic, key=str(event.payload['employer_id']),
                                     value=json.dumps(event.payload).encode(),
                                     on_delivery=lambda error, message, result=delivery: result.append(error))
                    remaining = producer.flush(timeout=6)
                    if remaining or not delivery or delivery[0] is not None:
                        raise RuntimeError('Kafka has not acknowledged the application event.')
                    event.published_at = datetime.now(timezone.utc)
                logger.info('Published application event %s', event_id)
            except Exception:
                logger.exception('Application event publication failed; retrying')
                self.stopped.wait(2)
        producer.flush(timeout=1)
