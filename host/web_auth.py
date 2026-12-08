"""Persistent browser sessions and live presence for the desktop host."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import string
import tempfile
import threading
import time

from host.code_store import crypt


SESSION_COOKIE = 'nexus_session'
VISITOR_COOKIE = 'nexus_visitor'
COOKIE_AGE = 400 * 24 * 3600
LIVE_SECONDS = 45
DEFAULT_VISITOR_LIMIT = 5
KICK_SECONDS = 15 * 60


class WebAuth:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.live = {}
        self.kicked = {}
        self.exam = None
        if self.path.exists():
            self.data = json.loads(crypt(self.path.read_bytes(), unprotect=True))
        else:
            alphabet = string.ascii_letters + string.digits
            username = ''.join(secrets.choice(alphabet) for _ in range(16))
            password = ''.join(secrets.choice(alphabet) for _ in range(16))
            self.configure(username, password)

    def save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
            temporary = Path(file.name)
        try:
            temporary.write_bytes(crypt(json.dumps(data).encode()))
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        self.data = data

    def credentials(self):
        with self.lock:
            return self.data['username'], self.data['password']

    def configure(self, username, password):
        if not (1 <= len(username) <= 64 and 1 <= len(password) <= 256):
            raise ValueError('Enter a username (up to 64 characters) and password (up to 256 characters).')
        with self.lock:
            admin_password=getattr(self,'data',{}).get('admin_password','')
            if admin_password and secrets.compare_digest(password.encode(),admin_password.encode()):
                raise ValueError('Choose a password that differs from the administrator password.')
            self.save(dict(username=username, password=password, sessions={}, visitor_limit=self.visitor_limit(),
                           admin_password=admin_password))

    def visitor_limit(self):
        with self.lock:
            return getattr(self, 'data', {}).get('visitor_limit', DEFAULT_VISITOR_LIMIT)

    def set_visitor_limit(self, limit):
        if not 1 <= limit <= 100:
            raise ValueError('Choose a limit between 1 and 100 devices.')
        with self.lock:
            self.save({**self.data, 'visitor_limit': limit})

    def prune(self, now):
        self.live = {key: row for key, row in self.live.items() if now-row['seen'] <= LIVE_SECONDS}
        self.kicked = {key: until for key, until in self.kicked.items() if until > now}

    def admit(self, request, visitor, *, create=False, page='', details=None, verify_page=False, navigation=False):
        with self.lock:
            now = time.monotonic()
            self.prune(now)
            if visitor in self.kicked:
                return 'kicked'
            prior = self.live.get(visitor)
            if prior is None:
                if len(self.live) >= self.visitor_limit()+(4 if self.exam else 0):
                    return 'full'
                if not create:
                    return 'missing'
                prior = {}
            if verify_page:
                return 'ok' if page and prior.get('page') == page else 'duplicate'
            if navigation and prior.get('page'):
                return 'duplicate'
            if page and prior.get('page') and prior['page'] != page:
                return 'duplicate'
            if not prior or page:
                session = self.key(request.cookies.get(SESSION_COOKIE, ''))
                self.live[visitor] = {
                    **prior, **self.details(request), **(details or {}),
                    'page': page or prior.get('page', ''), 'seen': now, 'joined': prior.get('joined', now),
                    'session': session if session in self.data['sessions'] else '',
                }
            return 'ok'

    def release_page(self, visitor, page):
        with self.lock:
            if page and self.live.get(visitor, {}).get('page') == page:
                self.live.pop(visitor)
                if self.exam and self.exam[0]==visitor:
                    self.exam=(*self.exam[:2],time.monotonic()+5)

    def owns_page(self, visitor, page):
        with self.lock:
            row = self.live.get(visitor)
            return bool(row and page and row.get('page') == page
                        and time.monotonic()-row['seen'] <= LIVE_SECONDS)

    def keep_stream_page_alive(self, visitor, page, token):
        with self.lock:
            if not self.valid(token) or not self.owns_page(visitor, page):
                return False
            self.live[visitor]['seen'] = time.monotonic()
            return True

    def kick(self, visitor):
        with self.lock:
            row = self.live.get(visitor)
            if row is None:
                return
            if row['session']:
                self.revoke(row['session'])
            self.live.pop(visitor)
            self.kicked[visitor] = time.monotonic() + KICK_SECONDS

    @staticmethod
    def key(token):
        return hashlib.sha256(token.encode()).hexdigest() if token and len(token) <= 128 else ''

    def valid(self, token):
        with self.lock:
            return self.key(token) in self.data['sessions']

    def set_admin_password(self, password):
        if len(password)>256:
            raise ValueError('The administrator password must be at most 256 characters.')
        with self.lock:
            if password and secrets.compare_digest(password.encode(),self.data['password'].encode()):
                raise ValueError('Choose a password that differs from the site account password.')
            sessions={key: row for key,row in self.data['sessions'].items() if not row.get('admin')}
            self.save({**self.data,'admin_password':password,'sessions':sessions})

    def is_admin(self, token):
        with self.lock:
            return bool(self.data['sessions'].get(self.key(token),{}).get('admin'))

    def exam_blocks(self, token, visitor):
        with self.lock:
            if self.exam is None:return False
            owner, key, grace=self.exam
            self.prune(time.monotonic())
            if key not in self.data['sessions'] or (owner not in self.live and time.monotonic()>grace):
                self.exam=None
                return False
            return (visitor!=owner or self.key(token)!=key) and not self.is_admin(token)

    def end_exam(self, token,visitor):
        with self.lock:
            if self.exam and self.exam[:2]==(visitor,self.key(token)):
                self.exam=None

    def login(self, username, password, details, visitor, page, *, mode='nothing', name=''):
        if not isinstance(username, str) or not isinstance(password, str) or len(username)>64 or len(password)>256:
            return None
        with self.lock:
            if not self.owns_page(visitor,page):
                return None
            user_ok = secrets.compare_digest(username.encode(), self.data['username'].encode())
            pass_ok = secrets.compare_digest(password.encode(), self.data['password'].encode())
            admin_secret=self.data.get('admin_password','')
            admin=bool(admin_secret and not pass_ok and secrets.compare_digest(password.encode(),admin_secret.encode()))
            if not user_ok or not (pass_ok or admin):
                return None
            if not admin and self.exam_blocks('',visitor):
                return None
            token = secrets.token_urlsafe(32)
            sessions = dict(self.data['sessions'])
            if len(sessions) >= 250:
                exam_key=self.exam[1] if self.exam else None
                sessions.pop(next(key for key in sessions if key!=exam_key))
            key=self.key(token)
            sessions[key] = {**details,'name':name,'admin':admin,'login_at':time.time()}
            self.save({**self.data, 'sessions': sessions})
            self.live[visitor]['session'] = key
            if mode=='exam' and not admin:
                self.exam=(visitor,key,time.monotonic()+12)
            return token

    def revoke(self, key=None):
        with self.lock:
            sessions = dict(self.data['sessions'])
            if key is None:
                sessions.clear()
            else:
                sessions.pop(key, None)
            self.save({**self.data, 'sessions': sessions})

    @staticmethod
    def client_ip(request):
        ip = request.remote or ''
        # Cloudflared connects from localhost and supplies this header on public requests.
        if ip in ('127.0.0.1', '::1') and request.host.lower().split(':')[0].endswith('.trycloudflare.com'):
            try:
                ip = str(ipaddress.ip_address(request.headers.get('CF-Connecting-IP', '')))
            except ValueError:
                pass
        return ip

    @staticmethod
    def details(request):
        return {
            'ip': WebAuth.client_ip(request),
            'agent': request.headers.get('User-Agent', '')[:400],
            'language': request.headers.get('Accept-Language', '')[:120],
            'platform': request.headers.get('Sec-CH-UA-Platform', '')[:60].strip('"'),
        }

    def devices(self, active_token=''):
        with self.lock:
            self.prune(time.monotonic())
            sessions = self.data['sessions']
            active = self.key(active_token)
            rows = []
            online_sessions = set()
            for visitor, row in self.live.items():
                key = row['session'] if row['session'] in sessions else ''
                online_sessions.add(key)
                rows.append({**sessions.get(key, {}), **row, 'id': key, 'visitor': visitor,
                             'online': True, 'desktop': key == active and bool(key)})
            rows.extend({**row, 'id': key, 'online': False, 'desktop': False}
                        for key, row in sessions.items() if key not in online_sessions)
            return sorted(rows, key=lambda row: (not row['desktop'], not row['online'], row.get('joined', 0)))
