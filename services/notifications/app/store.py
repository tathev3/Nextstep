import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect():
    path = Path(os.getenv('NOTIFICATIONS_DATABASE', '/data/notifications.sqlite3'))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize():
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('''CREATE TABLE IF NOT EXISTS notifications (
            event_id TEXT PRIMARY KEY,
            recipient_id INTEGER NOT NULL,
            application_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        )''')
        db.execute('CREATE INDEX IF NOT EXISTS notification_recipient ON notifications(recipient_id)')
        db.execute('''CREATE TABLE IF NOT EXISTS rejected_events (
            topic TEXT NOT NULL,
            partition_id INTEGER NOT NULL,
            offset_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            payload TEXT NOT NULL,
            PRIMARY KEY (topic, partition_id, offset_id)
        )''')


def save_notification(event):
    with connect() as db:
        db.execute('''INSERT INTO notifications
            (event_id, recipient_id, application_id, message, created_at)
            VALUES (?, ?, ?, ?, ?) ON CONFLICT(event_id) DO NOTHING''',
            (str(event.event_id), event.employer_id, event.application_id,
             f'{event.candidate_name} applied for {event.job_title}.', event.occurred_at.isoformat()))


def reject_message(message, reason):
    with connect() as db:
        db.execute('''INSERT INTO rejected_events
            (topic, partition_id, offset_id, reason, payload)
            VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING''',
            (message.topic(), message.partition(), message.offset(), reason,
             (message.value() or b'').decode(errors='replace')))


def list_notifications(recipient_id):
    with connect() as db:
        return [dict(row) for row in db.execute('''SELECT event_id, application_id, message, created_at
            FROM notifications WHERE recipient_id = ? ORDER BY created_at DESC, event_id DESC LIMIT 100''',
            (recipient_id,))]
