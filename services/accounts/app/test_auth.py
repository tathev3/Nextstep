import os
import json
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from sqlalchemy import delete, select

from .auth import fingerprint, passwords
from .database import LoginSession, SessionLocal, User


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.email = f'auth-test-{secrets.token_hex(8)}@example.com'
        self.password = secrets.token_urlsafe(24)
        self.jar = CookieJar()
        self.client = build_opener(HTTPCookieProcessor(self.jar))

    def tearDown(self):
        with SessionLocal() as db:
            db.execute(delete(User).where(User.email == self.email))
            db.commit()

    def request(self, path, data=None, headers=None, client=None):
        req = Request(os.getenv('TEST_API_BASE', 'http://127.0.0.1:8000')+'/auth'+path,
                      data=json.dumps(data).encode() if data is not None else None,
                      headers={'Content-Type': 'application/json', 'Origin': os.getenv('TEST_ORIGIN', 'http://localhost:8080'), **(headers or {})})
        try:
            response = (client or self.client).open(req)
        except HTTPError as error:
            response = error
        body = response.read()
        return response.status, json.loads(body) if body else None, response.headers

    def registration(self, **kwargs):
        return {'name': 'Test Person', 'email': self.email,
                'password': self.password, 'role': 'seeker', **kwargs}

    def test_seeker_session_logout_and_login(self):
        status, user, headers = self.request('/register', self.registration())
        self.assertEqual(status, 201)
        self.assertEqual(user['role'], 'seeker')
        self.assertNotIn('password_hash', user)
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertIn('SameSite=lax', headers['Set-Cookie'])
        self.assertEqual(self.request('/me')[0], 200)
        old_cookie = '; '.join(f'{c.name}={c.value}' for c in self.jar)
        self.assertEqual(self.request('/logout', {})[0], 204)
        self.assertEqual(self.request('/me')[0], 401)
        self.assertEqual(self.request('/me', headers={'Cookie': old_cookie}, client=build_opener())[0], 401)
        self.assertEqual(self.request('/login', {'email':self.email.upper(),'password':self.password})[0], 200)
        with SessionLocal() as db:
            record = db.scalar(select(User).where(User.email == self.email))
            self.assertNotEqual(record.password_hash, self.password)
            self.assertTrue(passwords.verify(self.password, record.password_hash))

    def test_employer_and_company_validation(self):
        self.assertEqual(self.request('/register', self.registration(role='employer'))[0], 422)
        self.assertEqual(self.request('/register', self.registration(role='employer', company_name='  '))[0], 422)
        status, user, _ = self.request('/register', self.registration(role='employer',company_name=' Test Studio '))
        self.assertEqual(status, 201)
        self.assertEqual(user['company_name'], 'Test Studio')
        self.assertEqual(user['role'], 'employer')

    def test_duplicates_bad_credentials_and_validation(self):
        self.assertEqual(self.request('/register', self.registration())[0], 201)
        self.assertEqual(self.request('/register', self.registration(email=self.email.upper()))[0], 409)
        self.assertEqual(self.request('/login', {'email':self.email,'password':'wrong-password'})[0], 401)
        self.assertEqual(self.request('/login', {'email':'missing@example.com','password':'wrong-password'})[0], 401)
        self.assertEqual(self.request('/register', self.registration(role='admin'))[0], 422)
        self.assertEqual(self.request('/register', self.registration(password='short'))[0], 422)
        self.assertEqual(self.request('/register', self.registration(name='   '))[0], 422)

    def test_unauthorized_expired_and_cross_origin(self):
        self.assertEqual(self.request('/me')[0], 401)
        self.assertEqual(self.request('/register', self.registration(),headers={'Origin':'https://untrusted.example'})[0], 403)
        self.assertEqual(self.request('/register', self.registration())[0], 201)
        token = next(c.value for c in self.jar if c.name=='nextstep_session')
        with SessionLocal() as db:
            session=db.get(LoginSession, fingerprint(token))
            session.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
            db.commit()
        self.assertEqual(self.request('/me')[0], 401)


if __name__ == '__main__':
    unittest.main()
