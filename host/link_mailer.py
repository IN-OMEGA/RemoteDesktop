"""Private SMTP settings and link notifications. Never sends Windows credentials."""
import asyncio
from dataclasses import dataclass,asdict,field,replace
from email.message import EmailMessage
from email.utils import formatdate,make_msgid
from html import escape
import json
import logging
import os
from pathlib import Path
import re
import smtplib
import socket
import ssl
import tempfile
import urllib.request
from host.code_store import crypt

GMAIL_HOST='smtp.gmail.com'

def address(value):
    value=value.strip()
    if not re.fullmatch(r'[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+',value):raise ValueError('Invalid email address')
    return value


def addresses(value):
    if isinstance(value,str):value=re.split(r'[,;\n\r]+',value)
    if not isinstance(value,(list,tuple)):raise ValueError('Invalid address list')
    result=[];seen=set()
    for item in value:
        if not isinstance(item,str):raise ValueError('Invalid email address')
        if not item.strip():continue
        item=address(item)
        if item.casefold() not in seen:result.append(item);seen.add(item.casefold())
    return result


@dataclass(repr=False)
class MailSettings:
    username:str
    password:str
    recipients:list[str]=field(default_factory=list)
    host:str=GMAIL_HOST
    port:int=587
    configured_locally:bool=False

    @classmethod
    def load(cls,paths,cache):
        saved=None
        if cache.exists():
            try:
                values=json.loads(crypt(cache.read_bytes(),unprotect=True).decode('utf-8'))
                # Previous versions guessed a recipient from the sending account. Require
                # an explicit new list rather than silently retaining that old destination.
                values.pop('recipient',None)
                values['recipients']=addresses(values.get('recipients',[]))
                saved=cls(**values)
            except (OSError,ValueError,TypeError):pass
        if saved and saved.configured_locally:return saved
        for path in paths:
            if not path.is_file():continue
            values={}
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                match=re.match(r'^\s*(?:export\s+)?([\w]+)\s*=\s*(.*?)\s*$',line)
                if match:
                    value=match[2]
                    if value[:1] in ('"',"'") and value[-1:]==value[:1]:value=value[1:-1]
                    else:value=re.split(r'\s+#',value,maxsplit=1)[0].strip()
                    values[match[1].lower()]=value
            username=values.get('mailto_email','');password=values.get('mailto_key','')
            if not username or not password:continue
            username=address(username)
            recipients=list(saved.recipients) if saved and saved.username==username else []
            host=values.get('smtp_host',GMAIL_HOST)
            default_port=587 if host.casefold()==GMAIL_HOST else 465
            settings=cls(username,password.replace(' ',''),recipients,
                         host,int(values.get('smtp_port',default_port)))
            settings.save(cache);return settings
        return saved

    def save(self,cache):
        cache.parent.mkdir(parents=True,exist_ok=True)
        encrypted=crypt(json.dumps(asdict(self)).encode('utf-8'))
        with tempfile.NamedTemporaryFile(dir=cache.parent,delete=False) as file:
            temporary=Path(file.name);file.write(encrypted)
        try:os.replace(temporary,cache)
        finally:temporary.unlink(missing_ok=True)

    def message(self,url,code,recipient,user=None):
        if not re.fullmatch(r'https://[a-z0-9-]+\.trycloudflare\.com',url):raise ValueError('Invalid Cloudflare link')
        if code is not None and not re.fullmatch(r'[A-Za-z0-9_-]{24}',code):raise ValueError('Invalid Nexus code')
        msg=EmailMessage();msg['From']=self.username;msg['To']=address(recipient)
        msg['Subject']='Nexus View — your new connection link'
        msg['Date']=formatdate(localtime=True);msg['Message-ID']=make_msgid()
        hostname=socket.gethostname()
        if code is None:
            instructions='Sign in with the credentials configured under Devices on the host PC.'
            if user:
                instructions=f'Username: {user}. Enter the password provided by the host.'
            text_instructions=instructions+'\n'
            html_instructions=f'<p>{escape(instructions)}</p>'
        else:
            text_instructions=(f'Nexus connection code: {code}\n\n'
                               'Use the Nexus View code, not your Windows account password.\n'
                               'The previous link stops working once it is replaced.\n'
                               'Keep this message private: the link and code allow access to this PC.\n')
            html_instructions=(f'<p>Nexus connection code: <strong>{escape(code)}</strong></p>'
                               '<p>Use this code to connect to Nexus View. '
                               'Keep this message private and use the newest link.</p>')
        msg.set_content(f'Your Nexus View link is ready.\n\nPC: {hostname}\nLink: {url}\n\n{text_instructions}')
        msg.add_alternative(
            '<!doctype html><html lang="en"><body style="font-family:Arial,sans-serif;color:#172536">'
            '<h1 style="font-size:22px">Your Nexus View link is ready</h1>'
            f'<p>PC: {escape(hostname)}</p>'
            f'<p><a href="{escape(url)}" style="display:inline-block;padding:12px 20px;'
            'border-radius:6px;background:#135a86;color:#fff;font-weight:bold">Open Nexus View</a></p>'
            f'{html_instructions}</body></html>',
            subtype='html',
        )
        return msg

    def send(self,url,code,user=None):
        recipients=tuple(self.recipients)
        if not recipients:return {'sent':0,'failed':0}
        result={'sent':0,'failed':0}
        def deliver(smtp):
            smtp.login(self.username,self.password)
            for recipient in recipients:
                try:
                    smtp.send_message(self.message(url,code,recipient,user));result['sent']+=1
                except (smtplib.SMTPException,OSError):result['failed']+=1
        context=ssl.create_default_context()
        port=self.port
        if self.port==465:
            try:
                smtp=smtplib.SMTP_SSL(self.host,port,timeout=12,context=context)
            except ssl.SSLCertVerificationError:
                if self.host.casefold()!=GMAIL_HOST:raise
                port=587
            else:
                with smtp:
                    deliver(smtp)
                return result
        with smtplib.SMTP(self.host,port,timeout=12) as smtp:
            smtp.ehlo();smtp.starttls(context=context);smtp.ehlo()
            deliver(smtp)
        return result


class LinkMailer:
    def __init__(self,state,settings,cache):
        self.state,self.settings,self.cache=state,settings,cache
        self.tasks=set();self.seen=set()

    def set_recipients(self,value):
        settings=replace(self.settings,recipients=addresses(value))
        settings.save(self.cache);self.settings=settings

    def schedule(self,url):
        if not self.settings.recipients:
            self.state.mail_status='Add recipients under Connection to enable sending.';return
        if url in self.seen:return
        self.seen.add(url)
        task=asyncio.create_task(self.notify(url));self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def notify(self,url):
        self.state.mail_status='Link created · checking before sending…'
        for attempt in range(10):
            if self.state.public_url!=url:return
            def ready():
                request=urllib.request.Request(url,method='HEAD')
                with urllib.request.urlopen(request,timeout=5) as response:return response.status==200
            try:
                if await asyncio.to_thread(ready):break
            except OSError:pass
            await asyncio.sleep(min(5,attempt+1))
        else:
            self.state.mail_status='Sending paused: the public link is not responding yet.'
            self.seen.discard(url);return
        if self.state.public_url!=url or not self.settings.recipients:return
        self.state.mail_status='Sending email…'
        try:
            code=None if getattr(self.state,'web_auth',None) else self.state.token
            auth=getattr(self.state,'web_auth',None)
            args=(url,code,auth.credentials()[0]) if auth else (url,code)
            result=await asyncio.to_thread(self.settings.send,*args)
            if self.state.public_url==url:
                if result['failed']:self.state.mail_status=f"Partial delivery: {result['sent']} sent, {result['failed']} rejected."
                else:self.state.mail_status=f"Email sent to {result['sent']} recipient(s)"
        except smtplib.SMTPAuthenticationError:
            self.state.mail_status='Gmail rejected authentication. Check the app password under Connection.'
        except ssl.SSLCertVerificationError:
            self.state.mail_status='Could not verify the mail server’s TLS certificate.'
        except smtplib.SMTPResponseException as exc:
            self.state.mail_status=f'The mail server rejected the message (SMTP {exc.smtp_code}).'
        except (smtplib.SMTPException,OSError,ValueError) as exc:
            logging.warning('Envoi du lien impossible (%s)',type(exc).__name__)
            self.state.mail_status='Could not connect to the mail server. Check the server address and network connection.'

    async def close(self):
        for task in list(self.tasks):task.cancel()
        await asyncio.gather(*list(self.tasks),return_exceptions=True)
