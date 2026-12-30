import sys, json, subprocess, importlib.util
from pathlib import Path
from decimal import Decimal
p=(Path(__file__).resolve().parents[1]/'skills'/'waimai-deals')/'scripts'/'check.py'
mod=importlib.util.spec_from_file_location('checker',p)
checker=importlib.util.module_from_spec(mod)
mod.loader.exec_module(checker)
n=0
def run(rows,**kw):
    doc={'at':'2026-12-29T19:45:00+08:00','channel':'delivery','basis':'estimate','offers':rows}
    doc.update(kw)
    return checker.compare(doc)['offers']
def expect(row,expected,**kw):
    global n
    val=run([{'name':'试算',**row}],**kw)[0]
    assert val=={'name':'试算',**expected},(row,val,expected)
    n+=1
def invalid(row,**kw):
    global n
    try:run([{'name':'测试',**row}],**kw)
    except ValueError:n+=1;return
    raise AssertionError(row)
deal=dict(items=14.9,delivery=6,claim=['2026-12-07','2026-12-31'],use=['2026-12-14','2026-12-31'],dates=['2026-12-14','2026-12-15','2026-12-21','2026-12-22','2026-12-28','2026-12-29'])
expect(deal,dict(known='20.90',extra_unknown=['packing']))
expect(deal,dict(skip='不在指定核销日'),at='2026-12-30T12:20')
expect(deal,dict(skip='领取已结束'),at='2027-01-01T00:00')
expect(dict(deal,owned=True),dict(skip='核销已结束'),at='2027-01-01T00:00')
expect(dict(deal,channel='pickup'),dict(skip='渠道不同'))
expect(dict(deal,packing=1),dict(cost='21.90'),at='2026-12-29T15:59:59Z')
expect(dict(items=11.9,channel='pickup',packing=0,use=['2026-11-30','2026-12-31']),dict(cost='11.90'),channel='pickup')
expect(dict(items=11.9,channel='pickup',packing=0,use=['2026-11-30','2026-12-31']),dict(skip='渠道不同'))
expect(dict(items=59.9,use=['2026-12-23','2026-12-28']),dict(skip='核销已结束'))
expect(dict(claim=['2026-12-29T20:00','2026-12-29T23:00']),dict(skip='领取未开始'))
expect(dict(claim=['2026-12-28T20:00','2026-12-28T21:00'],use=['2026-12-29',None],total=21),dict(cost='21.00'),claim_at='2026-12-28T20:13')
expect(dict(owned=True,claim=['2026-12-28','2026-12-28'],use=['2026-12-29',None],total=13.9),dict(cost='13.90'))
expect(dict(items=21,eligible=19,threshold=20,cut=3.5,delivery=4,packing=1),dict(skip='未达门槛',gap='1.00'))
expect(dict(items=21,threshold=20,cut=3.5),dict(skip='门槛口径或达标金额待核'))
expect(dict(total=29.88,outside=1.5),dict(cost='31.38'),basis='checkout')
expect(dict(items=31),dict(known='31.00',extra_unknown=['delivery','packing']))
expect(dict(use=[None,'2026-12-31']),dict(skip='尚无报价'))
expect(dict(items='21.01',cut='3.50',packing=0,delivery=0),dict(cost='17.51'))
for row in [dict(total=19,cut=2),dict(items=-1),dict(delivry=1),dict(items=1,cut=2),dict(total='NaN'),dict(items='1.234'),dict(items=1,eligible=1),dict(items=True),dict(owned='否'),dict(use=['2026-12-30','2026-12-29'])]:invalid(row)
invalid(dict(items=1),basis='checkout')
invalid(dict(items=20,delivery=6),channel='pickup')
invalid(dict(total=17),at='2026-12-29T19:50',claim_at='2026-12-30T09:00')
invalid(dict(total=17),junk=True)
for basket,want in [
    ([(19,0),(21,3.5)],['1.50','0.00']),
    ([(40,20),(60,30)],['0.00','10.00']),
    ([(40,16),(50,18),(60,20)],['0.00','8.00','16.00']),
    ([(53,20),(62,30),(64,30)],['1.00','0.00','2.00']),
    ([(29.88,0),(25.88,0)],['4.00','0.00']),
]:
    result=run([dict(name='测试',items=a,eligible=a,threshold=a,delivery=0,packing=0,cut=b) for a,b in basket],basis='example')
    assert [x['above_lowest_complete'] for x in result]==want,result
    n+=1
print('verified',n,'cases')
cli=[sys.executable,'-ISB','-X','utf8',str(p)]
example=json.loads(subprocess.check_output([*cli,'--help'],encoding='utf-8').split('\n\n')[1])
out=json.loads(subprocess.check_output(cli,encoding='utf-8',input=json.dumps(example)))
assert out['offers'][1]['cost']=='17.50'
print('verified CLI on help example')
