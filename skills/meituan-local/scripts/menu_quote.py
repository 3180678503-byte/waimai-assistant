#!/usr/bin/env python3
"""从同一门店的已确认餐品、可叠加的单张红包与凑单价中筛选值得到结算页复核的方案。
只读标准输入JSON。不联网、不读取账号，不假定门槛按原价计算。金额一律以元传入。
{
 "base":{"name":"堡和饮料","amount":"29.00","eligible":"29.00","packing":"1","delivery":"2"},
 "coupons":[{"name":"甲","min":25,"off":7,"stack":true},{"name":"乙","min":30,"off":10}],
 "allowance":{"name":"示例津贴","min":20,"off":"3.50","basis":"goods"},
 "extras":[{"name":"小份配餐","amount":2,"eligible":2,"packing":0}],
 "minimum":0, "reference":"22.80"
}
以上仅为假设。amount是扣完可保留优惠、尚未扣当前红包和津贴的价。eligible填页面显示的可用门槛金额。
仅填已经确认适用、可保留其他优惠的券和商品。最低起送额和券门槛口径不同时，
另填base和extras的start字段。每份配餐默认限1件，整单最多试2件。
allowance可省略。只填当前会场已确认的那一张津贴。basis必须明确，goods为红包后餐品，
packing为红包后餐品加包装，bill为红包后含包装和运费。具体以本单规则为准。
红包stack默认false，明确叠加才填true。未选红包也试津贴。如果平台强制选某张券，
必须按实际可选组合过滤。缺费方案不报含费价。只比较同规格，实际应付另用check.py复核。
"""
import sys, json
from decimal import Decimal, InvalidOperation, DecimalException

def amt(v):
    if isinstance(v,bool):
        raise ValueError("请填金额")
    a=Decimal(str(v))
    if not a.is_finite() or a<0 or a>100000 or a != a.quantize(Decimal('0.01')):
        raise ValueError("金额应为非负数，最多两位小数")
    return int(a*100)

def yuan(v):
    return f"{v//100}.{v%100:02d}" if v>=0 else "-"+yuan(-v)

def label(x):
    if not isinstance(x,str) or not x.strip() or len(x)>80 or not x.isprintable():
        raise ValueError("名称有误")
    return x.strip()

def verify_keys(row,allowed):
    if not isinstance(row,dict) or set(row)-set(allowed.split()):
        raise ValueError("字段无法识别，请按--help填写")

def line(row,base,requires_start):
    verify_keys(row,'name amount eligible packing start '+('delivery' if base else 'max'))
    qty=1 if base else row.get('max',1)
    if type(qty)!=int or not 1<=qty<=2:
        raise ValueError("每种加购限1或2件")
    if requires_start and 'start' not in row:
        raise ValueError('计入起送的金额必须逐项明确')
    return dict(name=label(row['name']),price=amt(row['amount']),eligible=amt(row['eligible']),
                start=amt(row.get('start',row['eligible'])),qty=qty,
                packing=None if row.get('packing') is None else amt(row['packing']))

def evaluate(data):
    verify_keys(data,'base coupons extras minimum reference allowance')
    coupons=data.get('coupons',[])
    extras=data.get('extras',[])
    if not isinstance(extras,list) or len(extras)>36 or not isinstance(coupons,list) or len(coupons)>50:
        raise ValueError("每次最多36个配餐和50张单券")
    alternate='start' in data['base'] or any('start' in a for a in extras)
    base=line(data['base'],True,alternate)
    delivery=data['base'].get('delivery')
    delivery=None if delivery is None else amt(delivery)
    minimum=amt(data.get('minimum',0))
    reference=amt(data['reference']) if data.get("reference") is not None else None
    options=[line(row,False,alternate) for row in extras]
    allowance=data.get("allowance")
    if allowance is not None:
        verify_keys(allowance,'name min off basis')
        basis=allowance['basis']
        if basis not in ('goods','packing','bill'):
            raise ValueError('请核实津贴门槛的计算范围')
        a_name,a_min,a_off=label(allowance['name']),amt(allowance['min']),amt(allowance['off'])
        if not a_off:
            raise ValueError('津贴减免必须大于零')
    offers=[('不用红包',0,0,True)]
    for x in coupons:
        verify_keys(x,'name min off stack')
        stack=x.get('stack',False)
        if type(stack)!=bool or amt(x['off'])<=0:
            raise ValueError('红包须有正面额，叠加状态须为布尔值')
        offers.append((label(x['name']),amt(x['min']),amt(x['off']),stack))
    def baskets():
        yield []
        for n,a in enumerate(options):
            yield [a]
            for b in options[(n if a['qty']==2 else n+1):]:
                yield [a,b]
    winners={}
    raw=None
    partial=[]
    for added in baskets():
        entries=[base]+added
        if sum(z['start'] for z in entries)<minimum:
            continue
        goods=sum(z['price'] for z in entries)
        eligible=sum(z['eligible'] for z in entries)
        item={'加购':[a['name'] for a in added],'计入门槛':yuan(eligible),'餐品小计':yuan(goods)}
        if delivery is None or any(z['packing'] is None for z in entries):
            if len(partial)<4:partial.append(item)
            continue
        pack=sum(z['packing'] for z in entries)
        for k,(name,floor,cut,stack) in enumerate(offers):
            if eligible<floor or cut>goods:
                continue
            extra=0
            if stack and allowance is not None:
                payable=goods-cut+{'goods':0,'packing':pack,'bill':pack+delivery}[basis]
                if payable>=max(a_min,a_off):
                    extra=a_off
            total=goods-cut+delivery+pack-extra
            result={**item,'红包':name,'红包减免':yuan(cut),'打包':yuan(pack),'配送':yuan(delivery),
                    '津贴':a_name if extra else '未计入','津贴减免':yuan(extra),
                    '含费预估':yuan(total)}
            if not added and (raw is None or total<raw):
                raw=total
            if k not in winners or (total,len(added))<(winners[k][0],len(winners[k][1]['加购'])):
                winners[k]=(total,result)
    best=[]
    for cost,item in sorted(winners.values(),key=lambda z:(z[0],len(z[1]['加购']))):
        if raw is not None:item['比不加购多花']=yuan(cost-raw)
        if reference is not None:item['比同规格参考多花']=yuan(cost-reference)
        best.append(item)
    return {'性质':'按已提供的规则试算，请用结算页复核','基础餐品':base['name'],
            '原单含费预估':yuan(raw) if raw is not None else None,
            '各可用优惠中较低的组合':best,'费用待确认示例':partial,
            '可用性':'有缺费方案，不能确定整体最低' if partial else ('按含费预估排序' if best else '尚无满足起送的组合')}

if __name__=='__main__':
    if sys.argv[1:] in (['--help'],['-h']): print(__doc__)
    elif len(sys.argv)>1:sys.exit("只支持从标准输入读JSON")
    else:
        try:print(json.dumps(evaluate(json.load(sys.stdin,parse_float=Decimal)),ensure_ascii=False,indent=2))
        except (DecimalException,KeyError,ValueError,TypeError,OverflowError) as e:sys.exit(f'无法核算，请检查输入。{e}')
