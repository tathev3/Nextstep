import os
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch
from uuid import uuid4

from .consumer import ApplicationSubmitted, NotificationConsumer
from .store import connect, initialize, list_notifications, save_notification


class NotificationStorageTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(os.environ, {'NOTIFICATIONS_DATABASE': directory.name + '/notifications.sqlite3'})
        environment.start()
        self.addCleanup(environment.stop)
        initialize()

    def test_replayed_event_creates_one_private_notification(self):
        event = ApplicationSubmitted(
            event_id=uuid4(), event_type='application.submitted', version=1,
            occurred_at=datetime.now(timezone.utc), application_id=12,
            employer_id=7, job_title='Engineer', candidate_name='Test Candidate')
        save_notification(event)
        initialize()
        save_notification(event)
        self.assertEqual(len(list_notifications(7)), 1)
        self.assertEqual(list_notifications(8), [])
        self.assertEqual(list_notifications(7)[0]['application_id'], 12)

    def test_malformed_event_is_preserved_and_deduplicated(self):
        message = Mock()
        message.topic.return_value = 'nextstep.applications.v1'
        message.partition.return_value = 0
        message.offset.return_value = 10
        message.value.return_value = b'{invalid json'
        consumer = NotificationConsumer()
        consumer.persist(message)
        consumer.persist(message)
        with connect() as db:
            rows = db.execute('SELECT payload FROM rejected_events').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['payload'], '{invalid json')
        self.assertEqual(list_notifications(7), [])
