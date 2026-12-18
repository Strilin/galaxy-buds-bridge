"""Replays today's Samsung log on a virtual clock and prints what the bridge would speak.

Usage: python tools/replay_log.py [HH:MM]   (start time). Touches neither the app nor the earbuds.
"""
import sys,re; sys.path.insert(0,'.'); sys.stdout.reconfigure(encoding='utf-8')
import datetime
from galaxy_buds_bridge import gui,i18n,status_log as sl
for c in ('en','hu'):
    i18n.set_language(c)
    for p in ('left','right'):
        for k in ('in','out','in_case','charging','not_charging','out_of_case'): assert not gui.tr(f'wearing.{p}_{k}').startswith('wearing.')
    for k in ('charging','not_charging'): assert not gui.tr(f'wearing.case_{k}').startswith('wearing.')
class L:
    def read(s): return f.cur
class F:
    _places_of=staticmethod(gui.MainFrame._places_of); _speak_places=gui.MainFrame._speak_places; _watch_places=gui.MainFrame._watch_places; _note_percents=gui.MainFrame._note_percents
f=F(); f.cur=sl.Status(); f.status_log=L(); f.app=type('A',(),{'settings':{'announce_wearing':True}}); f._places=(None,)*3; f._places_wait=None; f._places_next=f._places; f._percents={}
f.speech=type('S',(),{'speak':lambda s,t,interrupt=True:print(now.strftime('%H:%M:%S.%f')[:-4],t)})()
# virtual clock in place of wx.CallLater
class CL:
    def __init__(s,ms,fn): s.at=now+datetime.timedelta(milliseconds=ms); s.fn=fn; timers.append(s)
    def Stop(s): timers.remove(s)
timers=[]; gui.wx.CallLater=CL
def due():
    for t in list(timers):
        if t.at<=now: timers.remove(t); t.fn()
ev=[]
log=sorted(sl.LOG_DIR.glob('GBlog*.log'))[-1]
for line in open(log,'rb'):
    t=re.search(rb'(\d\d:\d\d:\d\d\.\d{3})',line)
    if t and (sl._RX.search(line) or sl._LINK.search(line)): ev.append((datetime.datetime.strptime(t.group(1).decode(),'%H:%M:%S.%f'),line))
now=datetime.datetime.strptime(sys.argv[1] if len(sys.argv)>1 else '00:00','%H:%M'); end=ev[-1][0]+datetime.timedelta(seconds=3); i=0; shown=None
while now<end:
    while i<len(ev) and ev[i][0]<=now:
        m=sl._LINK.search(ev[i][1])
        if m: f.cur=sl.Status(connected=m.group(1)==b'connected')
        else: f.cur=sl.apply_message(f.cur,bytes.fromhex(sl._RX.search(ev[i][1]).group(1).decode().replace('-','')))
        i+=1
    f._note_percents(f.cur)
    due()
    if now.microsecond in (0,500000): f._watch_places(f.cur)
    x=(f.cur.left_charging,f.cur.right_charging,f.cur.case_charging)
    if x!=shown: print('          charging (left, right, case):',now.time(),x); shown=x
    now+=datetime.timedelta(milliseconds=100)
print(gui.StatusLog().read())
