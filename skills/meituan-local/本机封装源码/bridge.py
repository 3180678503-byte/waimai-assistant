"""IPC between the signed local app and the original Meituan coupon scripts."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from receipt import check as compare, describe

root = Path(__file__).resolve().parent
cache = Path(os.environ['SKILL_CACHE_WORKSPACE']) / 'skills_local_cache'
auth_file = cache / '.shared/mt_auth_tokens.json'
ledger_file = cache / 'meituan-coupon/data/mt_ods_coupon_history.json'
phone_ledger = cache / 'meituan-coupon/data/mt_ods_coupon_phone_history.json'
key = 'meituan-c-user-auth'
fields = {'terms_accepted','user_token','device_token','authed_at','phone_masked'}
zone = dt.timezone(dt.timedelta(hours=8))

def day():
    return dt.datetime.now(zone).strftime('%Y%m%d')

def read_file(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))

def put(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with path.open('x', encoding='utf-8') as f:
        json.dump(obj, f, separators=(',',':'), ensure_ascii=False)

def cli(*args):
    p = subprocess.run([sys.executable, '-ISB', '-X', 'utf8', str(root/'transport.py')],
        input=json.dumps(args).encode(), cwd=root/'provider',
        capture_output=True, timeout=55, check=False)
    try:
        out = json.loads(p.stdout)
    except (ValueError, UnicodeDecodeError):
        return {}
    return out if isinstance(out,dict) and (p.returncode==0 or out.get("success") is False) else {}

def failure(where, msg):
    code = msg.get('code')
    if not isinstance(code, int) or not 1 <= code <= 99999:
        code = None
    result = {'state':'error', 'stage':where, 'code':code}
    if msg.get('reason')=='token_expired_or_invalid' and msg.get('check_mode')=='remote' and msg.get('valid') is False:
        result['state'] = 'expired'
    elif msg.get('error') in ('NETWORK_ERROR','TIMEOUT','TOKEN_VERIFY_ERROR'):
        result['state'] = 'network'
    if where=='sms' and code==20010 and isinstance(msg.get('redirect_url'),str):
        result.update(state='challenge',url=msg['redirect_url'])
    return result

def auth_snapshot():
    source = read_file(auth_file).get(key,{})
    return {k:v for k,v in source.items() if k in fields}

def authorized(auth):
    return (auth.get('terms_accepted') is True and
            isinstance(auth.get('user_token'),str) and 0<len(auth['user_token'])<=2048 and
            isinstance(auth.get('device_token'),str) and 0<len(auth['device_token'])<=512 and
            isinstance(auth.get('authed_at'),int) and
            bool(re.fullmatch(r'1[0-9]{2}\*{4}[0-9]{4}',str(auth.get('phone_masked','')))))

def remote(auth):
    reply=cli('auth.py','token-verify')
    if (authorized(auth) and reply.get('valid') is True and reply.get('success') is True and
        reply.get('check_mode')=='remote' and reply.get('user_token')==auth['user_token'] and
        reply.get('phone_masked')==auth['phone_masked'] and reply.get('device_token')==auth['device_token']):
        return {'state':'verified'}
    return failure('remote',reply)

def checks_empty():
    terms=cli('auth.py','terms-check')
    status=cli('auth.py','token-verify')
    return (terms.get('success') is True and terms.get('terms_accepted') is False and
            status.get('success') is True and status.get('valid') is False and status.get('reason')=='no_token')

def money(n):
    return ('%.2f'%(n/100)).rstrip('0').rstrip('.') if n is not None else '?'

def summarize(rows):
    lines=[]
    for r in rows:
        name,disc,limit,start,end=describe(r)
        if not name or '外卖' not in name:
            continue
        if not re.fullmatch(r'[\u3400-\u9fff·（）()\- /]{1,45}',name):
            name='外卖券'
        threshold=('无门槛' if limit==0 else ('满'+money(limit) if limit is not None else '门槛未明'))
        lines.append(name+'  '+threshold+'减'+money(disc)+'元  '+(start or '?')+'至'+(end or '?'))
    return lines

def record_valid(r):
    rows = r.get('coupons') if isinstance(r,dict) else None
    return (isinstance(rows,list) and len(rows)<=100 and r.get('coupon_count')==len(rows)
        and all(isinstance(c,dict) for c in rows))

def run(req):
    op=req['op']
    if op=='preflight':
        sys.path.insert(0,str(root/'deps'))
        import httpx,certifi,ssl
        ssl.create_default_context(cafile=certifi.where())
        if not checks_empty():
            return failure('preflight',{})
        return {'state':'ready'}
    if op=='sms':
        phone=req['phone']
        if not req.get('consent') is True or not re.fullmatch(r'1[3-9][0-9]{9}',phone):
            return failure('permission',{})
        if not checks_empty():
            return failure('preflight',{})
        if cli('auth.py','terms-accept').get('terms_accepted') is not True or cli('auth.py','terms-check').get('terms_accepted') is not True:
            return failure('permission',{})
        sent=cli('auth.py','send-sms','--phone',phone)
        a=auth_snapshot()
        if not a.get('device_token') or a.get('terms_accepted') is not True or a.get('user_token'):
            return failure('session',{})
        out={'state':'sent'} if sent.get('success') is True else failure('sms',sent)
        if out['state'] in ('sent','challenge'):
            out['auth']=a
        return out
    a=req['auth']
    if (not isinstance(a,dict) or not set(a).issubset(fields) or a.get('terms_accepted') is not True
        or not isinstance(a.get('device_token'),str) or not a.get('device_token')):
        return failure('session',{})
    put(auth_file, {key:a})
    if op=='verify':
        phone=req['phone']
        if (not re.fullmatch(r'1[3-9][0-9]{9}',phone) or not re.fullmatch(r'[0-9]{6}',req['code'])
                or a.get('user_token')):
            return failure('verify',{})
        v=cli('auth.py','verify','--phone',phone,'--code',req['code'])
        b=auth_snapshot()
        if (v.get('success') is not True or not authorized(b) or v.get('user_token')!=b['user_token'] or
            v.get('phone_masked')!=b['phone_masked'] or b['phone_masked']!=phone[:3]+'****'+phone[-4:] or
            a.get('device_token')!=b['device_token']):
            return failure('verify',v)
        result=remote(b)
        if result['state']=='verified':
            result['auth']=b
        return result
    if not authorized(a) or op not in ('status','issue','query'):
        return failure('session',{})
    if cli('auth.py','terms-check').get('terms_accepted') is not True:
        return failure('permission',{})
    if op=='status':
        return remote(a)
    # The parent has just verified this exact session remotely.
    args=['--token',a['user_token'],'--phone-masked',a['phone_masked']]
    date=req['date']
    if not re.fullmatch(r'[0-9]{8}',date):
        return failure('date',{})
    if op=='query':
        if not req.get('ledger'):
            return {'state':'noRecord'}
        put(ledger_file,req['ledger'])
        q=cli('query.py',*args,'--dates',date)
        if q.get('success') is not True or q.get('code')!=0:
            return failure('query',q)
        records = q.get('records',[])
        if not records and q.get('redeem_code_count')==0:
            return {'state':'noRecord'}
        if (not isinstance(records,list) or len(records)!=1 or not record_valid(records[0]) or
            not records[0].get('redeem_code') or not any(records[0]['redeem_code'] in
                ch.get(a['user_token'],{}).get(date,{}).get('coupon',[]) for ch in req['ledger'].values())):
            return failure('receipt',{})
        return {'state':'history','total':len(records[0]['coupons']),'rows':summarize(records[0]['coupons'])}
    if date!=day() or dt.datetime.now(zone).strftime('%H%M')=='2359' or req.get('reserved') is not True:
        return failure('date',{})
    if req.get('ledger'):
        for channel in req['ledger'].values():
            if channel.get(a['user_token'],{}).get(date,{}).get('coupon'):
                return {'state':'duplicate'}
    issued=cli('issue.py',*args)
    if issued.get('success') is not True or issued.get('code')!=0:
        return failure('issue',issued)
    if not record_valid(issued) or not issued.get('redeem_code'):
        return failure('receipt',{})
    out={'state':'issued' if issued.get('is_first_issue') is True else 'repeat',
         'total':len(issued['coupons']),'rows':summarize(issued['coupons'])}
    ledger=read_file(ledger_file)
    if any(ch.get(a['user_token'],{}).get(date,{}).get('coupon')==[issued['redeem_code']]
           for ch in ledger.values()):
        out['ledger']=ledger
    try:
        q=cli('query.py',*args,'--dates',date)
        out['comparison']=compare(issued,q)
        matched=[r for r in q.get('records',[]) if r.get('redeem_code')==issued['redeem_code']]
        if len(matched)==1 and record_valid(matched[0]):
            out['foodMatch']=sorted(summarize(issued['coupons']))==sorted(summarize(matched[0]['coupons']))
    except Exception:
        out['comparison']={'回查':'失败'}
    return out

if __name__=='__main__':
    try:
        response=run(json.load(sys.stdin))
        print(json.dumps(response, ensure_ascii=False, separators=(',',':')))
    except Exception:
        print('{"state":"error","stage":"local"}')
