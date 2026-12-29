import os,sys,subprocess,asyncio,logging,signal,json,re
from pathlib import Path
from datetime import timedelta
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

logging.disable(logging.CRITICAL)
ROOT=Path(__file__).resolve().parent
ENDPOINT="https://mcp.mcd.cn"
allowed=frozenset("available-coupons query-my-coupons auto-bind-coupons delivery-query-addresses delivery-query-stores query-store-coupons query-promotions query-meals query-meal-detail calculate-price".split())
def authorize():
    rd,wr=os.pipe()
    try:
        proc=subprocess.Popen([os.environ["MCD_PROMPT_PATH"],str(wr)],pass_fds=[wr],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        os.close(wr)
        with os.fdopen(rd,'rb') as src:
            value=src.read(8193)
        result=proc.wait(timeout=10)
        if result or not 18<=len(value)<=8192:
            print('授权输入已取消' if result==1 else '未取得有效的授权输入',flush=True)
            return None
        return value.decode("ascii")
    except Exception as ex:
        print("授权输入不可用",type(ex).__name__,flush=True)
        return None

def report(err):
    if hasattr(err,"exceptions"):
        for e in err.exceptions: report(e)
    elif isinstance(err, httpx.HTTPStatusError):
        print("麦当劳服务器HTTP状态",err.response.status_code,flush=True)
    else:
        print("连接或请求未完成",type(err).__name__,flush=True)

def clean(s):
    s=str(s)
    s=re.sub(r'(?is)<img\s[^>]+>|https?://[^\s<>"]+','',s)
    s=re.sub(r'(?i)(coupon(?:code|id)|token|traceId|addressId|phone|phoneNumber|mobile|userId|memberId|memberCode|fullAddress|contactName|realName|longitude|latitude|addressDetail|[手电]机号|联系电话|详细地址|券码|核销码)[" *]*\s*[:：=]\s*.*?(?=[\n,}]|$)',r'\1 [隐藏]',s)
    s=re.sub(r'[a-zA-Z0-9_\-.=]{22,}', '[隐藏]',s)
    s=re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)','[隐藏]',s)
    return re.sub(r"\bMCD[A-Z0-9_-]{8,}\b", "[隐藏]", s, flags=re.I)

def emit(label, data):
    print(label, clean(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False))[:9800],flush=True)

def body(result):
    parts=[c.text for c in result.content if getattr(c,'type','')=='text']
    raw=("\n".join(parts)).strip()
    v=result.structuredContent if result.structuredContent else raw
    if isinstance(v,str):
        try:v=json.loads(re.sub(r'^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$','',v.strip()))
        except ValueError:pass
    if result.isError or (isinstance(v,dict) and v.get("success") is False):
        print("官方请求未成功，请优先复核登录和餐品条件",flush=True)
        raise RuntimeError("tool failed")
    return v.get("data",v) if isinstance(v,dict) else v

def describe(c):
    return {k:c[k] for k in ("title","name","tradeDateTime","products","productName","productCode","endTime","startTime","couponName","couponTitle","price","currentPrice","promotionType","ruleCategory","ruleDetail") if k in c}

class Limited:
    def __init__(self,token):
        self.token=token
        self.attempted=False
        self.addresses=[]
        self.stores=[]
        self.coupons={}
        self.server=None
        self.seen=False
        self.known={}
    async def rpc(self, name, args=None):
        if name not in allowed:raise ValueError('tool forbidden')
        if name=='auto-bind-coupons':
            if not self.seen or self.attempted: raise ValueError('must check first / no second attempt')
            self.attempted=True
        async def invoke():
            async with httpx.AsyncClient(headers={'Authorization':'Bearer '+self.token},timeout=httpx.Timeout(18.0,connect=8.0),follow_redirects=False) as cli:
                async with streamable_http_client(ENDPOINT,http_client=cli) as (rx,tx,_):
                    async with ClientSession(rx,tx) as sess:
                        await sess.initialize()
                        if self.server is None:
                            tools=await sess.list_tools()
                            self.server={t.name:t.inputSchema for t in tools.tools if t.name in allowed}
                            print('麦当劳授权连接成功，可用操作', sorted(self.server.keys()),flush=True)
                        if name not in self.server:raise ValueError("unsupported")
                        params=dict(args or {})
                        fields=self.server[name].get("properties",{})
                        for k,v in params.items():
                            if isinstance(v,(str,int)) and not isinstance(v,bool):
                                if fields.get(k,{}).get("type")=="string":params[k]=str(v)
                                if fields.get(k,{}).get("type")=="integer":params[k]=int(v)
                        return body(await sess.call_tool(name,params,read_timeout_seconds=timedelta(seconds=17)))
        for attempt in range(2):
            try:return await asyncio.wait_for(invoke(),32)
            except Exception as err:
                def transient(e):
                    if getattr(e,"exceptions",None):return all(transient(x) for x in e.exceptions)
                    return isinstance(e,(httpx.ConnectError,httpx.ConnectTimeout,httpx.ReadTimeout,httpx.RemoteProtocolError,asyncio.TimeoutError))
                if name=='auto-bind-coupons' or attempt or not transient(err):raise
                await asyncio.sleep(0.4)
    async def command(self,c):
        op=c['op']
        if op=='available':
            a=await self.rpc('available-coupons')
            self.seen = isinstance(a,list) and any(isinstance(x,dict) and x.get("couponStatus")=="CAN_GET" for x in a)
            if not isinstance(a,list):
                print("响应格式有变，未开放领取",flush=True)
                return
            emit('麦麦省',[{k:x[k] for k in ("couponName","label","couponStatus") if k in x} for x in a if isinstance(x,dict)])
        elif op=='wallet':
            a=await self.rpc('query-my-coupons')
            rows=a.get("coupons") if isinstance(a,dict) else a
            if not isinstance(rows,list):
                print("钱包格式有变，未显示原始数据，请复核门店券",flush=True)
                return
            emit('钱包',[{**{k:x.get(k) for k in ("title","datetimeText","orderTypes","beTypes","receivedDaysMsg","totalCount")}, "discountValue":(x.get("discountInfo") or {}).get("discountValue")} for x in rows if isinstance(x,dict)])
        elif op=='claim':
            a=await self.rpc('auto-bind-coupons')
            if not isinstance(a,dict):
                print("请重新查领券状态和钱包",flush=True)
                return
            emit('领券回执',{**{k:a.get(k) for k in ('totalCount','successCount','failedCount')},'已领':[x.get('couponName') for x in a.get("successCoupons",[]) if isinstance(x,dict)]})
        elif op=='addresses':
            v=await self.rpc('delivery-query-addresses')
            self.addresses=v.get('addresses',[]) if isinstance(v,dict) else v if isinstance(v,list) else []
            print('已保存的送餐地址数量',len(self.addresses),'默认地址序号',[i for i,row in enumerate(self.addresses) if row.get('isDefault') is True or row.get('defaultFlag')==1],flush=True)
            if len(self.addresses)>1:
                a=[]
                for i,row in enumerate(self.addresses):
                    m=re.search(r'(?:(?:[\u4e00-\u9fff]{2,5}省)?([\u4e00-\u9fff]{2,6}市))?([^省市区县街道路镇乡村号楼栋室\s0-9]{1,5}[区县])',row.get("fullAddress",""))
                    a.append([i,"".join(t or "" for t in m.groups()) if m else '区域未显示'])
                emit('配送地区',a)
        elif op=='stores':
            self.coupons.clear()
            self.known.clear()
            self.stores=[]
            address=self.addresses[int(c["a"])]
            v=await self.rpc('delivery-query-stores',{'addressId':address['addressId'],'beType':2})
            self.stores=v if isinstance(v,list) else v.get('stores',[]) if isinstance(v,dict) else []
            emit('可配送门店',[[i,{k:s.get(k) for k in ("storeName","operatingStatus","open","businessStatus","isOpen","deliveryPrice","reservation") if k in s}] for i,s in enumerate(self.stores)])
        elif op=='schema':
            emit('参数',{k:self.server[k] for k in c.get('names',[]) if k in self.server})
        else:
            i=int(c['s'])
            s=self.stores[i]
            args={k:s[k] for k in ('storeCode','beCode') if s.get(k) is not None}
            args.update(orderType=2,beType=2)
            if op=='coupons':
                items=await self.rpc('query-store-coupons',args)
                if isinstance(items,dict):items=items.get("coupons",[])
                if not isinstance(items,list):
                    print("门店优惠券格式待核",flush=True)
                    return
                self.coupons[i]=items
                emit("可用外送券",[[j,describe(o)] for j,o in enumerate(items)])
            elif op=='promos':
                promos=await self.rpc('query-promotions',args)
                if isinstance(promos,list):
                    emit("门店优惠",[{k:r.get(k) for k in ('title','beTypes','ruleCategory','startTime','endTime','ruleDetail')} for r in promos if isinstance(r,dict) and (not r.get("beTypes") or "2" in map(str,r["beTypes"]))])
                else:print("该门店未返回可解析的促销列表",flush=True)
            elif op=='menu':
                items=await self.rpc('query-meals',args)
                if not isinstance(items,dict):
                    emit('菜单格式',str(type(items)))
                    return
                emit('菜单字段',list(items.keys()))
                for k,prods in items.items():
                    if isinstance(prods,dict):
                        self.known[i]=prods
                        p=[(code,item.get('name',''),item.get('currentPrice')) for code,item in prods.items() if isinstance(item,dict) and not item.get('withOrder') and any(w in item.get('name','') for w in c.get('find',['堡','麦香','随心配','1+1','一人','两件','2件','三件','3件']))]
                        emit('菜单',p[:90])
            elif op=='detail':
                args['code']=str(c['code'])
                detail=await self.rpc('query-meal-detail',args)
                if not isinstance(detail,dict):
                    print("未取得结构化详情",flush=True)
                    return
                emit("详情",{"name":detail.get("name"),"price":detail.get("price"),"rounds":[{**{k:part.get(k) for k in ("name","id","minQuantity","maxQuantity","quantity")},"choices":[{k:x.get(k) for k in ("name","code","quantity","isDefault","diffPrice")} for x in part.get("choices",[])]} for part in detail.get("rounds",[])]})
            elif op=='quote':
                items=[]
                for line in c['items']:
                    part={'productCode':str(line['code']),'quantity':int(line.get('qty',1))}
                    if 'coupon' in line:
                        cp=self.coupons[i][int(line['coupon'])]
                        part.update(couponId=cp['couponId'],couponCode=cp['couponCode'])
                    if 'rounds' in line:part['roundList']=line['rounds']
                    items.append(part)
                args.update(items=items,needTableware=False)
                cost=await self.rpc('calculate-price',args)
                if not isinstance(cost,dict) or "price" not in cost:
                    print("未取得含费总额，请重新核对商品和门店",flush=True)
                    return
                emit('本店试算',{**{k:cost.get(k) for k in ("price","discount","packingPrice","deliveryPrice","productPrice","tablewarePrice")},"商品":[{k:it.get(k) for k in ('productName','quantity','subtotal')} for it in cost.get('productList',[]) if it.get('productName')!='打包服务费']})
            else:raise ValueError("unsupported")

async def run():
    key=authorize()
    if not key:return
    print('本次授权已收到，正在连接麦当劳…',flush=True)
    client=Limited(key)
    del key
    signal.alarm(1800)
    try:
        await client.command({'op':'available'})
    except Exception as err:
        report(err)
    print('READY',flush=True)
    while True:
        line=sys.stdin.readline()
        if not line or line.strip()=='exit':return
        if len(line.encode()) > 1000:
            print("输入超过1000字节，请分行发送","READY",sep="\n",flush=True)
            continue
        try:
            data=json.loads(line)
            for command in (data if isinstance(data,list) else [data]):
                await client.command(command)
        except Exception as err:report(err)
        print('READY',flush=True)
if __name__=='__main__':
    try:asyncio.run(run())
    except BaseException as exc:report(exc)
