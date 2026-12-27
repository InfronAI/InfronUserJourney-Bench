"""Read one Infron login mail in the private worker. The browser consumes the pipe directly."""
import imaplib,ssl,email,email.policy,email.utils,sys,os,time,re,html,json
from urllib.parse import urlsplit
from pathlib import Path
from gateway_bench.local_settings import Settings
from gateway_bench.local_vault import _security
from gateway_bench.connection_tests import GmailIMAP
_security()[0].SecKeychainSetUserInteractionAllowed(False)
def signed_in_link(role):
 assert role=='test'
 s=Settings();cfg,slot=s._mailbox(role,None);addr=cfg['address']
 root=Path('work/private-mail')
 assert json.loads((root/'defaults.json').read_text())['roles'][role]==cfg['profile']=='gettrust' and json.loads((root/(cfg['profile']+'.json')).read_text())['address']==addr
 key=s.vault.read(*slot);assert key and cfg['smtp']['SMTPServer']=='smtp.gmail.com'
 stamp=int(Path(__file__).parent.joinpath('at-test').read_text())//1000
 assert 0<=time.time()-stamp<900
 result={'matched':0,'originConfirmed':False}
 with GmailIMAP('imap.gmail.com',993,ssl_context=ssl.create_default_context(),timeout=14) as box:
  box.login(addr,key);assert box.select('INBOX',readonly=True)[0]=='OK'
  ok,ids=box.uid('SEARCH',None,'TO','"'+addr+'"','SINCE',time.strftime('%d-%b-%Y',time.gmtime(stamp-86400)),'OR','FROM','"infron"','SUBJECT','"Infron"')
  if ok!='OK':return result
  for uid in reversed(ids[0].split()[-8:]):
   ok,arr=box.uid('FETCH',uid,'(INTERNALDATE BODY.PEEK[HEADER.FIELDS (To From Date Subject)])')
   if ok!='OK':continue
   meta,b=arr[0];dt=time.mktime(imaplib.Internaldate2tuple(meta))
   if dt<stamp-2 or dt>time.time()+15:continue
   m=email.message_from_bytes(b,policy=email.policy.default)
   if addr.lower() not in [x.lower() for _,x in email.utils.getaddresses(m.get_all('to',[]))]:continue
   frm=email.utils.parseaddr(m['From'])[1].lower().split('@')[-1]
   if not (frm=='infron.ai' or frm.endswith('.infron.ai')): continue
   if not re.search(r'sign.in|login|log in|magic link|登录|登入|verification|verify|sign into',m['Subject'] or '',re.I):continue
   result['matched']+=1
   ok,items=box.uid('FETCH',uid,'(BODY.PEEK[])')
   if ok!='OK':continue
   msg=email.message_from_bytes(items[0][1],policy=email.policy.default)
   permitted=set()
   for part in msg.walk():
    if part.get_content_type() not in ['text/plain','text/html']:continue
    body=html.unescape(part.get_content())
    for raw in re.findall(r'https://[^\s<>"]+',body):
     url=raw.rstrip("')].,;");u=urlsplit(url)
     if not (u.scheme=='https' and u.hostname=='infron.ai' and not u.username and not u.password and u.port in (None,443)):continue
     if not re.search(r'verif|login|sign[-_]?in|confirm|magic|auth|ticket|token',u.path+'?'+u.query,re.I):continue
     if not (u.query or u.fragment or len(u.path)>48):continue
     permitted.add(url)
   if len(permitted)==1:
    result.update(originConfirmed=True)
    return next(iter(permitted))
 return result

if __name__ == '__main__':
    if not __debug__ or sys.stdout.isatty() or sys.argv[1:]!=['--pipe']:
        raise SystemExit(2)
    try:
        link = signed_in_link('test')
        if isinstance(link,str):
            sys.stdout.write(link)
    except Exception:
        raise SystemExit(1) from None
