"""Nexus View's host dashboard. Valid codes connect while the host allows connections."""
import ctypes
import os
from pathlib import Path
import sys
import threading
import tkinter as tk
import webbrowser
import customtkinter as ctk
from PIL import Image, ImageTk, ImageDraw
import pystray
from host.display import display_info,lan_addresses
from host.link_mailer import LinkMailer, MailSettings, address, addresses

BG,SIDE,CARD,FIELD='#090d13','#0d131d','#111b28','#0a121e'
EDGE,TEXT,MUTED,ACCENT='#233248','#eaf1fa','#8d9eb5','#64d4f3'
BASE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))


class HostUI:
    def __init__(self,state,port,start_hidden=False):
        self.state,self.port=state,port
        self.root=None
        self.stop_callback=None
        self.current='overview'
        self.connection_requests=True
        self.last_metrics={}
        self.last_refresh=0
        self.addresses=lan_addresses()
        self.start_hidden=start_hidden
        self.tray=None
        self.tray_ready=threading.Event()
        self.tray_error=None
        self.tray_active=None
        self.closing=False
        self.status_signature=None
        self.display=None
        self.display_thread=None
        self.device_signature=None

    async def approve(self,peer,profile):
        # The server validates the secret code before calling this gate.
        return self.connection_requests

    @staticmethod
    def label(parent,text='',size=13,color=TEXT,bold=False,**kw):
        return ctk.CTkLabel(parent,text=text,text_color=color,font=('Segoe UI',size,'bold' if bold else 'normal'),**kw)

    @staticmethod
    def button(parent,text,command,primary=False,**kw):
        return ctk.CTkButton(parent,text=text,command=command,height=38,corner_radius=7,
            fg_color=ACCENT if primary else '#1a293b',hover_color='#98e8fc' if primary else '#263c55',
            text_color='#061824' if primary else TEXT,font=('Segoe UI',12,'bold'),**kw)

    def card(self,page,title,description=''):
        outer=ctk.CTkFrame(self.pages[page],fg_color=CARD,border_color=EDGE,border_width=1,corner_radius=12)
        outer.pack(fill='x',padx=4,pady=(0,16))
        inner=ctk.CTkFrame(outer,fg_color='transparent');inner.pack(fill='x',padx=23,pady=21)
        self.label(inner,title,16,bold=True).pack(anchor='w')
        if description:self.label(inner,description,12,MUTED,wraplength=680,justify='left').pack(anchor='w',pady=(5,14))
        return inner

    def run(self):
        ctk.set_appearance_mode('dark')
        try:ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Nexus.View.Host.1')
        except OSError:pass
        root=self.root=ctk.CTk(fg_color=BG)
        root.title('Nexus View — Host PC')
        root.geometry('1100x800');root.minsize(960,680)
        root.grid_columnconfigure(1,weight=1);root.grid_rowconfigure(0,weight=1)
        self.logo=Image.open(BASE/'assets'/'nexus-emblem.png').convert('RGBA')
        self.icon=ImageTk.PhotoImage(self.logo.resize((64,64)));root.iconphoto(True,self.icon)
        try:root.iconbitmap(str(BASE/'assets'/'nexus.ico'))
        except tk.TclError:pass
        self.brand=ctk.CTkImage(self.logo,self.logo,size=(40,45))
        self.hero_image=ctk.CTkImage(self.logo,self.logo,size=(128,144))
        side=ctk.CTkFrame(root,width=222,fg_color=SIDE,corner_radius=0)
        side.grid(row=0,column=0,sticky='nsew');side.grid_propagate(False)
        identity=ctk.CTkFrame(side,fg_color='transparent');identity.pack(fill='x',padx=22,pady=(30,36))
        ctk.CTkLabel(identity,text='',image=self.brand).pack(side='left',padx=(0,11))
        self.label(identity,'NEXUS',21,bold=True).pack(anchor='w')
        self.label(identity,'VIEW / DESKTOP HOST',9,MUTED).pack(anchor='w')
        self.label(side,'WORKSPACE',10,'#61758e',True).pack(anchor='w',padx=24,pady=(0,12))
        self.navigation={}
        for key,title in [('overview','Overview'),('connection','Connection'),('display','Video & performance'),('permissions','Permissions'),('devices','Devices')]:
            button=ctk.CTkButton(side,text=title,anchor='w',height=43,corner_radius=7,
                fg_color='transparent',hover_color='#172536',text_color=MUTED,font=('Segoe UI',12),
                command=lambda key=key:self.select(key))
            button.pack(fill='x',padx=13,pady=3);self.navigation[key]=button
        bottom=ctk.CTkFrame(side,fg_color='transparent');bottom.pack(side='bottom',fill='x',padx=21,pady=24)
        self.side_status=self.label(bottom,'●  Host starting',11,ACCENT,True,wraplength=180,justify='left')
        self.side_status.pack(anchor='w',pady=(0,16))
        self.button(bottom,'Quit Nexus View',self.quit).pack(fill='x',pady=(0,15))
        self.label(bottom,'Nexus View  /  0.5.0',10,'#61758e').pack(anchor='w')
        self.label(bottom,'Windows • H.264 • WebRTC / HTTPS',9,'#61758e').pack(anchor='w',pady=(4,0))
        main=ctk.CTkFrame(root,fg_color=BG,corner_radius=0);main.grid(row=0,column=1,sticky='nsew')
        main.grid_columnconfigure(0,weight=1);main.grid_rowconfigure(1,weight=1)
        head=ctk.CTkFrame(main,fg_color='transparent');head.grid(row=0,column=0,sticky='ew',padx=28,pady=(28,20))
        self.eyebrow=self.label(head,'',10,ACCENT,True);self.eyebrow.pack(anchor='w')
        title=ctk.CTkFrame(head,fg_color='transparent');title.pack(fill='x',pady=(10,5))
        self.heading=self.label(title,'',29,bold=True);self.heading.pack(side='left')
        self.status=ctk.CTkLabel(title,text='STARTING',fg_color='#173044',text_color=ACCENT,
            corner_radius=7,height=28,font=('Segoe UI',10,'bold'))
        self.status.pack(side='right',padx=(8,0))
        self.subtitle=self.label(head,'',12,MUTED,wraplength=690,justify='left');self.subtitle.pack(anchor='w')
        container=ctk.CTkFrame(main,fg_color='transparent');container.grid(row=1,column=0,sticky='nsew',padx=(24,12))
        container.grid_columnconfigure(0,weight=1);container.grid_rowconfigure(0,weight=1)
        self.pages={key:ctk.CTkScrollableFrame(container,fg_color=BG,corner_radius=0) for key in self.navigation}
        for page in self.pages.values():page.grid(row=0,column=0,sticky='nsew')
        footer=ctk.CTkFrame(main,fg_color=SIDE,corner_radius=0,height=66)
        footer.grid(row=2,column=0,sticky='ew')
        self.label(footer,'Closing this window minimizes Nexus View to the system tray.',10,MUTED).pack(side='left',padx=25,pady=23)
        self.disconnect_button=self.button(footer,'Disconnect',self.disconnect,width=110)
        self.disconnect_button.pack(side='right',padx=(8,24),pady=14)
        self.button(footer,'Open browser',lambda:webbrowser.open(f'http://localhost:{self.port}'),primary=True,width=155).pack(side='right',pady=14)
        self.control=tk.BooleanVar(value=self.state.control_enabled)
        self.requests=tk.BooleanVar(value=True)
        self.notice=tk.StringVar(value='')
        self._overview();self._connection();self._display();self._permissions();self._devices()
        self.select('overview')
        self.start_tray()
        root.protocol('WM_DELETE_WINDOW',self.hide_to_tray)
        root.bind('<Unmap>',self.on_minimize,add='+')
        if self.start_hidden:root.after(200,self.hide_to_tray)
        root.after(150,self.poll);root.mainloop()

    def start_tray(self):
        self.idle_icon=self.logo.resize((64,64))
        self.active_icon=self.idle_icon.copy()
        ImageDraw.Draw(self.active_icon).ellipse((43,43,63,63),fill='#ef576e',outline='white',width=2)
        def dispatch(action):
            if not self.closing:self.root.after(0,action)
        self.tray=pystray.Icon('NexusView',self.idle_icon,'Nexus View — Standby',menu=pystray.Menu(
            pystray.MenuItem('Open Nexus View',lambda icon,item:dispatch(self.show_window),default=True),
            pystray.MenuItem('Copy code',lambda icon,item:dispatch(lambda:self.copy(self.state.token,'Code copied.'))),
            pystray.MenuItem('Copy public link',lambda icon,item:dispatch(self.copy_public_url)),
            pystray.MenuItem('New public link',lambda icon,item:dispatch(self.state.restart_public_tunnel)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem('Disconnect',lambda icon,item:dispatch(self.disconnect)),
            pystray.MenuItem('Quit Nexus View',lambda icon,item:dispatch(self.quit))))
        def worker():
            try:
                def ready(icon):
                    icon.visible=True;self.tray_ready.set()
                self.tray.run(setup=ready)
            except Exception as exc:
                self.tray_error=str(exc);self.state.error('Zone de notification : '+str(exc))
        threading.Thread(target=worker,name='NexusTray',daemon=True).start()

    def show_window(self):
        self.root.deiconify();self.root.state('normal');self.root.lift();self.root.focus_force()

    def hide_to_tray(self):
        if self.closing:return
        if self.tray_error:
            self.notice.set('System tray unavailable: '+self.tray_error)
            return
        if not self.tray_ready.is_set():
            self.root.after(200,self.hide_to_tray)
            return
        self.root.withdraw()

    def on_minimize(self,event):
        if event.widget is self.root and self.root.state()=='iconic':
            self.root.after(0,self.hide_to_tray)

    def _overview(self):
        hero=self.card('overview','Reach your PC through a private link.')
        artwork=ctk.CTkLabel(hero,text='',image=self.hero_image);artwork.pack(side='right',padx=(18,5))
        self.label(hero,'NEXUS VIEW',11,ACCENT,True).pack(anchor='w',pady=(10,4))
        self.label(hero,'One desktop. All your screens.',23,bold=True).pack(anchor='w')
        self.label(hero,'Native resolution, NVIDIA encoding, and control only when allowed.\nFind site credentials under Devices.',12,MUTED,justify='left').pack(anchor='w',pady=(10,20))
        self.button(hero,'Connect a device  →',lambda:self.select('connection'),primary=True,width=190).pack(anchor='w')
        session=self.card('overview','Session activity','An indicator stays visible while a device is viewing your desktop.')
        self.session_label=self.label(session,'No device connected',14,ACCENT,True);self.session_label.pack(anchor='w',pady=(0,15))
        row=ctk.CTkFrame(session,fg_color='transparent');row.pack(fill='x')
        self.stats={}
        for index,(key,title) in enumerate([('fps','FRAME RATE'),('encode','ENCODING'),('bitrate','BITRATE')]):
            box=ctk.CTkFrame(row,fg_color=FIELD,corner_radius=8);box.grid(row=0,column=index,sticky='nsew',padx=(0,9 if index<2 else 0))
            row.grid_columnconfigure(index,weight=1)
            self.label(box,title,9,MUTED,True).pack(anchor='w',padx=15,pady=(12,4))
            self.stats[key]=self.label(box,'—',24,bold=True);self.stats[key].pack(anchor='w',padx=15,pady=(0,12))
        health=self.card('overview','Host setup')
        self.health=self.label(health,'Checking the host PC…',12,MUTED,justify='left',wraplength=680);self.health.pack(anchor='w',pady=(10,4))

    def _connection(self):
        internet=self.card('connection','Public link · Cloudflare Try','A new link is created on each restart. Find credentials under Devices.')
        self.public_url_variable=tk.StringVar(value=self.state.public_url)
        self.public_status_variable=tk.StringVar(value=self.state.public_status)
        entry=ctk.CTkEntry(internet,textvariable=self.public_url_variable,height=40,font=('Consolas',12));entry.pack(fill='x',pady=(0,8));entry.configure(state='readonly')
        self.label(internet,textvariable=self.public_status_variable,size=11,color=MUTED,wraplength=650,justify='left').pack(anchor='w')
        row=ctk.CTkFrame(internet,fg_color='transparent');row.pack(fill='x',pady=(12,0))
        self.button(row,'Copy link',self.copy_public_url,primary=True,width=145).pack(side='left')
        self.button(row,'New public link',self.state.restart_public_tunnel,width=190).pack(side='left',padx=(12,0))
        mail=self.card('connection','Email notifications','Set up the sender account and choose who receives new links.')
        settings=self.state.link_mailer.settings if self.state.link_mailer else None
        self.mail_status_variable=tk.StringVar(value=self.state.mail_status)
        self.mail_sender=tk.StringVar(value=settings.username if settings else '')
        self.mail_key=tk.StringVar()
        for title, variable, mask in (
            ('Sender email', self.mail_sender, ''),
            ('App password', self.mail_key, '●'),
        ):
            self.label(mail,title,12,MUTED).pack(anchor='w')
            ctk.CTkEntry(mail,textvariable=variable,show=mask,height=36,fg_color=FIELD,border_color=EDGE).pack(fill='x',pady=(4,12))
        self.button(mail,'Create a Google app password',lambda:webbrowser.open('https://myaccount.google.com/apppasswords'),width=240).pack(anchor='w',pady=(0,14))
        self.label(mail,'Recipients · one address per line',12,MUTED).pack(anchor='w')
        self.mail_recipients=ctk.CTkTextbox(mail,height=105,fg_color=FIELD,border_color=EDGE,border_width=1,font=('Segoe UI',13))
        self.mail_recipients.pack(fill='x',pady=(4,8))
        if settings:self.mail_recipients.insert('1.0','\n'.join(settings.recipients))
        self.label(mail,textvariable=self.mail_status_variable,size=11,color=MUTED,wraplength=650,justify='left').pack(anchor='w')
        mail_buttons=ctk.CTkFrame(mail,fg_color='transparent');mail_buttons.pack(fill='x',pady=(12,0))
        self.button(mail_buttons,'Save',self.save_mail_recipients,primary=True,width=145).pack(side='left')
        self.button(mail_buttons,'Send current link',self.state.resend_link_email,width=170).pack(side='left',padx=(12,0))
        network=self.card('connection','Host addresses','On a phone or another computer, use a network address. Localhost always refers to the device you are using.')
        links=[('Sur ce PC',f'http://localhost:{self.port}')]
        if self.state.bind not in ('127.0.0.1','::1'):
            links.extend(('Local network',f'http://{ip}:{self.port}') for ip in self.addresses)
        for title,url in links:
            line=ctk.CTkFrame(network,fg_color=FIELD,corner_radius=7);line.pack(fill='x',pady=5)
            self.button(line,'Copy',lambda url=url:self.copy(url,'Address copied.'),width=70).pack(side='right',padx=10,pady=10)
            self.label(line,title,10,MUTED).pack(anchor='w',padx=14,pady=(9,0))
            self.label(line,url,12).pack(anchor='w',padx=14,pady=(0,9))
        if not self.addresses:self.label(network,'No LAN address found. Check your Wi-Fi or Ethernet connection.',12,'#efbf7c',wraplength=650).pack(anchor='w',pady=10)
        self.label(network,'A code is required. You can block new connections under Permissions.',11,MUTED,wraplength=660,justify='left').pack(anchor='w',pady=(12,0))
        self.label(self.pages['connection'],'',12,ACCENT,textvariable=self.notice).pack(anchor='w',padx=10)

    def _display(self):
        display=self.card('display','Native quality without upscaling')
        self.display_label=self.label(display,'',20,bold=True);self.display_label.pack(anchor='w',pady=(10,4))
        self.label(display,'The video cannot show more detail than the captured Windows desktop.',12,MUTED,wraplength=680,justify='left').pack(anchor='w',pady=(0,18))
        self.button(display,'Windows display settings',lambda:os.startfile('ms-settings:display'),width=235).pack(anchor='w')
        quality=self.card('display','Premium profiles','Choose a profile and bitrate in the browser before starting a session.')
        for title,description in [('Premium Auto','Up to native 4K • 120 FPS target • 60 Mb/s cap'),
                                  ('1080p Quality','25 Mb/s • NVENC P4 + AQ • 60 FPS target'),
                                  ('1080p Smooth','40 Mb/s • NVENC P3 • 120 FPS target'),
                                  ('Native 4K','Requires a 3840 × 2160 physical or virtual display • Check live FPS against the 60/120 target')]:
            self.label(quality,title,13,bold=True).pack(anchor='w',pady=(10,2))
            self.label(quality,description,11,MUTED,wraplength=680,justify='left').pack(anchor='w',pady=(0,5))
        self.label(quality,'Frame rate and bitrate are targets. Check live metrics for actual values.',11,'#efbf7c',wraplength=680).pack(anchor='w',pady=(14,0))
        diagnostic=self.card('display','Capture and encoding pipeline')
        self.pipeline=self.label(diagnostic,'Waiting for a session.',12,MUTED,wraplength=680,justify='left');self.pipeline.pack(anchor='w',pady=(8,0))

    def _permissions(self):
        permissions=self.card('permissions','You stay in control','The desktop opens after sign-in when sharing is enabled.')
        ctk.CTkSwitch(permissions,text='Allow desktop connections',variable=self.requests,command=self.toggle_requests,
            progress_color=ACCENT,font=('Segoe UI',13)).pack(anchor='w',pady=(8,16))
        ctk.CTkSwitch(permissions,text='Allow keyboard, mouse, and controller input',variable=self.control,command=self.toggle,
            progress_color=ACCENT,font=('Segoe UI',13)).pack(anchor='w',pady=(0,15))
        self.label(permissions,'Turning off controls keeps the video running in view-only mode.\nControls must also be enabled in the browser.',12,MUTED,justify='left',wraplength=670).pack(anchor='w',pady=(5,10))
        self.button(permissions,'End current session',self.disconnect,width=235).pack(anchor='w',pady=(12,0))
        security=self.card('permissions','Sharing safeguards')
        self.label(security,'• Manage credentials and revoke access under Devices\n• One active desktop session at a time\n• WebRTC or Cloudflare HTTPS tunnel\n• Windows display scaling restored on disconnect',12,MUTED,justify='left').pack(anchor='w',pady=(10,0))

    def select(self,key):
        self.current=key
        titles={'overview':('OVERVIEW','Your remote workspace','Live sharing status and activity for this PC.'),
                'connection':('CONNECTION','Connect your devices','This PC shares its desktop. The browser controls it.'),
                'display':('VIDEO & PERFORMANCE','Every detail counts.','High-quality streaming, live metrics, and native resolution.'),
                'permissions':('PERMISSIONS','Your PC. Your rules.','You decide who can connect and what they can control.'),
                'devices':('DEVICES','Site access','Current visitors and saved sessions.')}
        eye,title,subtitle=titles[key]
        self.eyebrow.configure(text='NEXUS VIEW  /  '+eye);self.heading.configure(text=title);self.subtitle.configure(text=subtitle)
        for name,page in self.pages.items():
            if name==key:page.grid()
            else:page.grid_remove()
            self.navigation[name].configure(fg_color='#142c3b' if name==key else 'transparent',text_color=ACCENT if name==key else MUTED)
        if key=='devices':self.refresh_devices()

    def _devices(self):
        auth=getattr(self.state,'web_auth',None)
        account=self.card('devices','Site account','Changes sign out all saved devices.')
        if not auth:return
        username,password=auth.credentials()
        self.web_username=tk.StringVar(value=username)
        self.web_password=tk.StringVar(value=password)
        self.label(account,'Username',12,MUTED).pack(anchor='w')
        ctk.CTkEntry(account,textvariable=self.web_username,width=320).pack(anchor='w',pady=(3,10))
        self.label(account,'Password',12,MUTED).pack(anchor='w')
        entry=ctk.CTkEntry(account,textvariable=self.web_password,width=320,show='●')
        entry.pack(anchor='w',pady=(3,8))
        shown=tk.BooleanVar(value=False)
        ctk.CTkCheckBox(account,text='Show password',variable=shown,
                       command=lambda:entry.configure(show='' if shown.get() else '●')).pack(anchor='w',pady=(0,10))
        buttons=ctk.CTkFrame(account,fg_color='transparent')
        buttons.pack(fill='x')
        self.button(buttons,'Save',self.save_web_credentials,primary=True).pack(side='left',padx=(0,8))
        self.button(buttons,'Revoke all sessions',lambda:self.revoke_web_session()).pack(side='left')
        self.label(account,'Administrator password',12,MUTED).pack(anchor='w',pady=(12,0))
        admin=ctk.CTkEntry(account,width=320,show='●',placeholder_text='New administrator password')
        admin.pack(anchor='w',pady=(4,8))
        def save_admin():
            try:
                auth.set_admin_password(admin.get())
                admin.delete(0,'end')
                self.web_notice.configure(text='Administrator access saved.')
            except (OSError,ValueError) as exc:
                self.web_notice.configure(text=str(exc))
        row=ctk.CTkFrame(account,fg_color='transparent');row.pack(anchor='w')
        self.button(row,'Save admin password',save_admin,width=240).pack(side='left',padx=(0,8))
        def disable_admin():
            admin.delete(0,'end')
            save_admin()
        self.button(row,'Disable',disable_admin,width=110).pack(side='left')
        self.web_notice=self.label(account,'',12,MUTED)
        self.web_notice.pack(anchor='w',pady=(8,0))
        visitors=self.card('devices','Devices and visitors','Visitors on the sign-in page also count toward the limit.')
        visitors.master.pack_configure(before=account.master)
        settings=ctk.CTkFrame(visitors,fg_color='transparent')
        settings.pack(fill='x',pady=(4,8))
        self.label(settings,'Concurrent device limit',12,MUTED).pack(side='left',padx=(0,8))
        self.visitor_limit=tk.StringVar(value=str(auth.visitor_limit()))
        ctk.CTkEntry(settings,textvariable=self.visitor_limit,width=62).pack(side='left',padx=(0,8))
        self.button(settings,'Apply',self.save_visitor_limit,width=95).pack(side='left')
        self.visitor_count=self.label(settings,'',13,ACCENT,bold=True)
        self.visitor_count.pack(side='right')
        self.visitor_notice=self.label(visitors,'',12,MUTED)
        self.visitor_notice.pack(anchor='w')
        self.device_list=ctk.CTkFrame(visitors,fg_color='transparent')
        self.device_list.pack(fill='x',pady=(8,0))

    def save_visitor_limit(self):
        try:
            value=self.visitor_limit.get().strip()
            if not value.isdecimal():raise ValueError('Choose a limit between 1 and 100 devices.')
            self.state.web_auth.set_visitor_limit(int(value))
            self.visitor_notice.configure(text='Limit saved. Current devices keep their spots.')
            self.refresh_devices()
        except (OSError,ValueError) as exc:
            self.visitor_notice.configure(text=str(exc))

    def kick_device(self,visitor):
        try:
            self.state.web_auth.kick(visitor)
            self.visitor_notice.configure(text='Device blocked for 15 minutes.')
            self.refresh_devices()
        except OSError as exc:
            self.visitor_notice.configure(text=str(exc))

    def save_web_credentials(self):
        try:
            self.state.web_auth.configure(self.web_username.get().strip(),self.web_password.get())
            self.web_notice.configure(text='Credentials saved. Previous sessions revoked.')
            self.refresh_devices()
        except (OSError,ValueError) as exc:
            self.web_notice.configure(text=str(exc))

    def revoke_web_session(self,key=None):
        try:
            self.state.web_auth.revoke(key)
            self.web_notice.configure(text='Session revoked.' if key else 'All sessions revoked.')
            self.refresh_devices()
        except OSError as exc:
            self.web_notice.configure(text=str(exc))

    def refresh_devices(self):
        auth=getattr(self.state,'web_auth',None)
        if not auth:return
        display_fields=('id','visitor','online','desktop','agent','platform','ip')
        rows=[{key:row[key] for key in display_fields if key in row}
              for row in auth.devices(self.state.web_session)]
        online=sum(device['online'] for device in rows)
        self.visitor_count.configure(text=f'{online} / {auth.visitor_limit()} online')
        if rows==self.device_signature:return
        self.device_signature=rows
        for child in self.device_list.winfo_children():child.destroy()
        if not rows:self.label(self.device_list,'No visitors or saved devices.',12,MUTED).pack(anchor='w')
        for device in rows:
            row=ctk.CTkFrame(self.device_list,fg_color=BG,corner_radius=10)
            row.pack(fill='x',pady=(0,8))
            row.grid_columnconfigure(0,weight=1)
            agent=device.get('agent','')
            browser=next((name for match,name in (
                ('Edg','Microsoft Edge'),('Firefox','Firefox'),('FxiOS','Firefox'),('CriOS','Chrome'),
                ('Chrome','Chrome'),('Safari','Safari')) if match in agent),'Browser')
            platform=next((name for match,name in (
                ('iPhone','iPhone'),('iPad','iPad'),('Android','Android'),('Windows','Windows'),
                ('Macintosh','Mac'),('Linux','Linux')) if match in agent),device.get('platform',''))
            title=' · '.join(filter(None,(browser,platform)))
            status=('Desktop open' if device['desktop'] else 'Signed in' if device['online'] and device['id']
                    else 'On the sign-in page' if device['online'] else 'Offline')
            self.label(row,title,14,bold=True).grid(row=0,column=0,sticky='w',padx=14,pady=(10,0))
            details=' · '.join(filter(None,(device.get('name'), 'Admin' if device.get('admin') else '', status,device.get('ip'))))
            self.label(row,details,12,ACCENT if device['online'] else MUTED).grid(
                row=1,column=0,sticky='w',padx=14,pady=(2,10))
            if device['online']:
                self.button(row,'Block',lambda visitor=device['visitor']:self.kick_device(visitor)).grid(
                    row=0,column=1,rowspan=2,padx=12,pady=8)
            elif device['id']:
                self.button(row,'Revoke',lambda key=device['id']:self.revoke_web_session(key)).grid(
                    row=0,column=1,rowspan=2,padx=12,pady=8)

    def copy_public_url(self):
        if self.state.public_url:self.copy(self.state.public_url,'Public link copied.')
        else:self.notice.set(self.state.public_status or 'The public link is not available yet.')

    def save_mail_recipients(self):
        try:
            mailer=self.state.link_mailer
            saved=mailer.settings if mailer else None
            username=address(self.mail_sender.get())
            password=self.mail_key.get().replace(' ','')
            if not password and saved and saved.username==username:
                password=saved.password
            if not password:
                raise ValueError('Enter the app password for this email address.')
            recipients=addresses(self.mail_recipients.get('1.0','end'))
            if saved and saved.username==username:
                settings=MailSettings(username,password,recipients,saved.host,saved.port,True)
            else:
                settings=MailSettings(username,password,recipients,configured_locally=True)
            settings.save(self.state.mail_cache)
            if mailer:
                mailer.settings=settings
            else:
                self.state.link_mailer=LinkMailer(self.state,settings,self.state.mail_cache)
            self.mail_key.set('')
            self.state.mail_status=f'Settings saved · {len(recipients)} recipient(s)'
        except (ValueError,OSError) as exc:
            self.state.mail_status=str(exc)

    def copy(self,text,note):
        self.root.clipboard_clear();self.root.clipboard_append(text);self.notice.set(note)

    def toggle(self):
        self.state.control_enabled=self.control.get()
        if getattr(self.state,'admin_state',None):self.state.admin_state.control_enabled=self.control.get()
        if not self.control.get():self.state.release_input()

    def toggle_requests(self):
        self.connection_requests=self.requests.get()

    def disconnect(self):self.state.request_disconnect()

    def quit(self):
        self.closing=True
        self.connection_requests=False;self.disconnect()
        if self.stop_callback:self.stop_callback()
        if self.tray:self.tray.stop()
        self.root.destroy()

    def poll(self):
        import time
        active=self.state.active
        for variable,value in ((self.public_url_variable,self.state.public_url),
                               (self.public_status_variable,self.state.public_status),
                               (self.mail_status_variable,self.state.mail_status)):
            if variable.get()!=value:
                variable.set(value)
        if self.tray_ready.is_set() and active!=self.tray_active:
            self.tray_active=active
            self.tray.icon=self.active_icon if active else self.idle_icon
            self.tray.title='Nexus View — '+('SHARING ACTIVE' if active else 'Standby')
        signature=(active,self.state.control_allowed,self.state.peer,self.state.server_error,self.state.server_ready)
        if signature!=self.status_signature:
            self.refresh_status(active)
            self.status_signature=signature
        if time.monotonic()-self.last_refresh>1:
            self.refresh_metrics(active,time.monotonic())
            if self.current=='devices':self.refresh_devices()
        self.root.after(150,self.poll)

    def refresh_status(self,active):
        if active:
            text='CONTROL ACTIVE' if self.state.control_allowed else 'VIEW ONLY'
            self.status.configure(text='  ● '+text+'  ',text_color='#ffb5bf',fg_color='#3a1d2b')
            self.side_status.configure(text='●  SHARING ACTIVE',text_color='#ffb5bf')
            self.session_label.configure(text='Device connected · '+self.state.peer,text_color='#ffb5bf')
        elif self.state.server_error:
            self.status.configure(text='  SERVER ERROR  ',text_color='#ffb5bf',fg_color='#3a1d2b')
            self.session_label.configure(text=self.state.server_error,text_color='#ffb5bf')
        else:
            ready=self.state.server_ready
            text='STANDBY' if ready else 'STARTING'
            self.status.configure(text='  ● '+text+'  ',text_color=ACCENT,fg_color='#173044')
            self.side_status.configure(text='●  '+('Host ready' if ready else 'Starting…'),text_color=ACCENT)
            self.session_label.configure(text='No device connected',text_color=ACCENT)
        self.disconnect_button.configure(state='normal' if active else 'disabled')

    def refresh_metrics(self,active,now):
        self.last_refresh=now
        if self.display_thread is None or not self.display_thread.is_alive():
            self.display_thread=threading.Thread(target=self.read_display,daemon=True)
            self.display_thread.start()
        m=self.state.metrics
        frames=m['frames'];previous=self.last_metrics
        fps=max(0,(frames-previous.get('frames',frames))/max(.1,self.last_refresh-previous.get('at',self.last_refresh)))
        self.last_metrics={'frames':frames,'at':self.last_refresh}
        self.stats['fps'].configure(text=(f'{fps:.0f} FPS' if active else '—'))
        self.stats['encode'].configure(text=(f"{m['encode_ms']:.1f} ms" if active else '—'))
        self.stats['bitrate'].configure(text=(f"{m.get('target_bitrate',0)/1e6:.0f} Mb/s" if active else '—'))
        d=self.display
        screen=f"{d['width']} × {d['height']} · {d['refresh_hz']} Hz" if d else '—'
        nvenc='NVENC available and tested' if self.state.nvenc['available'] else 'Software encoding · NVENC unavailable'
        self.health.configure(text=f'Primary display: {screen}\n{nvenc}\nNetwork: '+('LAN enabled' if self.state.bind!='127.0.0.1' else 'Localhost only'))
        self.display_label.configure(text=screen)
        self.pipeline.configure(text=('GPU NV12 conversion' if m.get('pixel_format')=='nv12' else 'DXGI capture / fallback conversion')+
            f"\nEncoder: {self.state.encoder} · H.264 profile {self.state.codec_profile}\nStream resolution: {m.get('resolution','—')}\n"+
            (self.state.errors[-1]['message'] if self.state.errors else 'No errors reported.'))

    def read_display(self):
        self.display=display_info()
