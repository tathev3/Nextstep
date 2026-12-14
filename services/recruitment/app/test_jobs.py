import os
import json
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from sqlalchemy import create_engine, delete, select, text

from .database import Job, OutboxEvent, SessionLocal


class JobFlowTest(unittest.TestCase):
    def setUp(self):
        self.user_ids = []
        self.addCleanup(self.cleanup_accounts)
        self.owner, self.owner_id = self.account('employer')
        self.other, _ = self.account('employer')
        self.seeker, self.seeker_id = self.account('seeker')
        self.stranger, _ = self.account('seeker')
        self.job_data = dict(title='Integration Engineer', location='Yerevan, Armenia',
                             mode='Hybrid', type='Full-time', level='Mid-level', salary='$2,000',
                             skills='Python, PostgreSQL', description='Build useful services with a collaborative team.')
        code, self.job, _ = self.call(self.owner, '/jobs', 'POST', self.job_data)
        self.assertEqual(code, 201)

    def cleanup_accounts(self):
        with SessionLocal() as db:
            db.execute(delete(OutboxEvent).where(OutboxEvent.payload['employer_id'].as_integer().in_(self.user_ids)))
            db.execute(delete(Job).where(Job.employer_id.in_(self.user_ids)))
            db.commit()
        legacy = create_engine(os.environ["LEGACY_DATABASE_URL"])
        try:
            with legacy.begin() as db:
                db.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": self.user_ids})
        finally:
            legacy.dispose()

    def call(self, client, path, method='GET', data=None, raw=None, content_type=None):
        req = Request(os.getenv('TEST_API_BASE', 'http://frontend/api')+path, method=method,
                      data=raw if raw is not None else json.dumps(data).encode() if data is not None else None,
                      headers={'Content-Type': content_type or 'application/json', 'Origin': os.getenv('TEST_ORIGIN', 'http://localhost:8080')})
        try:
            response=client.open(req)
        except HTTPError as error:
            response=error
        body=response.read()
        if response.headers.get_content_type()=='application/json':
            body=json.loads(body) if body else None
        return response.status, body, response.headers

    def account(self, role):
        client=build_opener(HTTPCookieProcessor(CookieJar()))
        status, user, _=self.call(client, '/auth/register', 'POST', dict(
            name='Integration Test', email=f'jobs-test-{secrets.token_hex(8)}@example.com',
            password=secrets.token_urlsafe(20), role=role,
            company_name='Integration Studio' if role=='employer' else None))
        self.assertEqual(status,201)
        self.user_ids.append(user['id'])
        return client,user['id']

    def apply(self, client=None, payload=b'%PDF-1.4\nTest document\n%%EOF'):
        boundary='nextstep-test-boundary'
        raw=(f'--{boundary}\r\nContent-Disposition: form-data; name="note"\r\n\r\nHello team\r\n'
             f'--{boundary}\r\nContent-Disposition: form-data; name="cv"; filename="test.pdf"\r\n'
             'Content-Type: application/pdf\r\n\r\n').encode()+payload+f'\r\n--{boundary}--\r\n'.encode()
        return self.call(client or self.seeker, f"/jobs/{self.job['id']}/applications", 'POST',
                         raw=raw, content_type=f'multipart/form-data; boundary={boundary}')

    def test_full_flow_and_private_cv(self):
        code, application, _=self.apply()
        self.assertEqual(code,201)
        self.assertEqual(application['stage'],'Applied')
        self.assertEqual(application['job']['id'],self.job['id'])
        app_id=application['id']
        self.assertEqual(self.apply()[0],409)
        self.assertEqual(len(self.call(self.owner,'/applications')[1]),1)
        self.assertEqual(self.call(self.other,'/applications')[1],[])
        self.assertEqual(self.call(self.stranger,'/applications')[1],[])
        for client in [self.owner,self.seeker]:
            status,cv,headers=self.call(client,f'/applications/{app_id}/cv')
            self.assertEqual(status,200)
            self.assertTrue(cv.startswith(b'%PDF-'))
            self.assertIn('attachment',headers['Content-Disposition'])
        self.assertEqual(self.call(self.other,f'/applications/{app_id}/cv')[0],404)
        self.assertEqual(self.call(self.stranger,f'/applications/{app_id}/cv')[0],404)
        update=dict(stage='Interview',interview_at='2026-11-20T14:00:00+04:00')
        self.assertEqual(self.call(self.seeker,f'/applications/{app_id}','PATCH',update)[0],403)
        self.assertEqual(self.call(self.other,f'/applications/{app_id}','PATCH',update)[0],404)
        self.assertEqual(self.call(self.owner,f'/applications/{app_id}','PATCH',dict(stage='Interview'))[0],422)
        self.assertEqual(self.call(self.owner,f'/applications/{app_id}','PATCH',update)[0],200)
        record=self.call(self.seeker,'/applications')[1][0]
        self.assertEqual(record['stage'],'Interview')
        self.assertIsNotNone(record['interview_at'])
        code,record,_=self.call(self.owner,f'/applications/{app_id}','PATCH',dict(stage='Offer'))
        self.assertEqual(code,200)
        self.assertIsNone(record['interview_at'])

    def test_job_permissions_edit_close_and_validation(self):
        path=f"/jobs/{self.job['id']}"
        self.assertEqual(self.call(build_opener(),'/jobs','POST',self.job_data)[0],401)
        self.assertEqual(self.call(self.seeker,'/jobs','POST',self.job_data)[0],403)
        self.assertEqual(self.call(self.other,path,'PUT',self.job_data)[0],404)
        updated={**self.job_data,'title':'Updated Engineer'}
        self.assertEqual(self.call(self.owner,path,'PUT',updated)[1]['title'],'Updated Engineer')
        self.assertEqual(self.call(self.owner,'/jobs','POST',{**self.job_data,'title':'  '})[0],422)
        self.assertEqual(self.call(self.owner,path+'/status','PATCH',{'is_open':False})[0],200)
        self.assertNotIn(self.job['id'],[j['id'] for j in self.call(self.seeker,'/jobs')[1]])
        self.assertEqual(self.apply()[0],409)
        self.assertIn(self.job['id'],[j['id'] for j in self.call(self.owner,'/employer/jobs')[1]])
        self.assertEqual(self.call(self.owner,path+'/status','PATCH',{'is_open':True})[0],200)
        self.assertEqual(self.apply(payload=b'not a PDF')[0],422)
        self.assertEqual(self.apply(payload=b'%PDF-'+b'x'*(5*1024*1024))[0],413)

    def test_concurrent_duplicate_applications(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes=list(pool.map(lambda _:self.apply()[0],range(2)))
        self.assertEqual(sorted(codes),[201,409])
        with SessionLocal() as db:
            events = db.scalars(select(OutboxEvent).where(OutboxEvent.payload['employer_id'].as_integer() == self.owner_id)).all()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].payload['event_type'], 'application.submitted')
