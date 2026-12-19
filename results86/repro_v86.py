"""V8.6 re-run of the auditor's V8.5 probe (Ek A). Same synthetic cases; only change: calls that V8.6 now REFUSES are
wrapped so the refusal is recorded instead of stopping the script. No network or real customer data."""
import sys, tempfile, pathlib, json
sys.path.insert(0, sys.argv[1])
import club as C, inbox as I, security as S, adapters as A, founders as F
from test_v85 import paid, refund, ts, SECRET, V81
from test_founders import Clock
from migrations import connect
r={}
with tempfile.TemporaryDirectory() as tmp:
 p=lambda n:str(pathlib.Path(tmp)/n)
 clk=Clock(ts(2026,12,18))
 c=C.Club(p('club.db'),clock=clk)
 # Late paid webhook uses actual processed_at in synthetic fixture; no _paid_at helper.
 o=paid(1,7,100); o['processed_at']='2026-11-01T12:00:00-08:00'
 c.order_paid(o,'late')
 r['late_paid_real_timestamp']={'order_processed_at':o['processed_at'],'actual':c.balances(7),'expected_available':100}
 o=paid(2,8,120,financial_status='refunded')
 o['financial_status']='refunded'
 c.order_paid(o,'refunded')
 r['fully_refunded_snapshot']={'actual':c.balances(8),'expected_lifetime':0}
 c.order_paid(paid(3,9,100),'negative')
 try: c.refund_created(refund(3,3,-20),'negative-refund'); neg='accepted'
 except Exception as e: neg='%s:%s'%(type(e).__name__,getattr(e,'code',''))
 r['negative_refund_mints_points']={'refund_call':neg,'actual':c.balances(9),'quarantine':[q['reason'] for q in c.quarantine()],'expected_max_lifetime':100}
 # Queue: valid synthetic privacy event, no handler.
 q=I.Inbox(p('inbox.db'),SECRET,clock=clk)
 def send(topic, data, wid):
  b=json.dumps(data).encode()
  return q.receive(b,{'X-Shopify-Topic':topic,'X-Shopify-Webhook-Id':wid,'X-Shopify-Hmac-Sha256':I.sign(b,SECRET)})
 send('customers/redact',{'customer':{'id':7}},'missing-handler')
 r['unhandled_privacy_event']={'process':q.process({}),'status':q.status(),'dead_letters':q.dead_letters(),'expected':'pending/dead or handled, not done'}
 send('orders/paid',{'id':55},'lease-event')
 first=q._claim('first')
 clk.t+=I.LEASE+1
 second=q._claim('second')
 fin2=q._finish(second[0],True,second[3])
 fin1=q._finish(first[0],False,first[3],'stale_worker')
 db=connect(p('inbox.db'))
 r['lease_fence']={'first':first[3],'second':second[3],'row':db.execute("select status, attempts, next_try_at,last_error from inbox where webhook_id='lease-event'").fetchone(),'finish_second':fin2,'finish_first_stale':fin1,'expected':'done unchanged/no stale error'}
 db.close()
 # Trusted synthetic signer, different shop. No real requests are made.
 f=F.Founders(p('founders.db'),clock=clk,config=V81)
 g=S.MemberGateway(f,c,SECRET,S.RateLimiter(p('rl.db'),clock=clk),clock=clk)
 def query(shop):return A.sign_app_proxy({'shop':shop,'timestamp':str(clk.t),'path_prefix':'/apps/club','logged_in_customer_id':'7'},SECRET)
 r['signed_other_shop']={'http':g.handle('/apps/club/summary',query('different-test.myshopify.com'))[0],'expected':401}
 # owner setting validation missing; DB rejects nonpositive redemption on execution, but invalid config accepted.
 try: c.set_setting('redeem_catalog',{'invalid':-5},'staff:owner'); cfg='accepted'
 except Exception as e: cfg='%s:%s'%(type(e).__name__,getattr(e,'code',''))
 try: c.set_setting('points_redemption_live',True,'staff:owner'); live='accepted'
 except Exception as e: live='%s:%s'%(type(e).__name__,getattr(e,'code',''))
 try: c.redeem(7,'invalid','unique-key'); err='none'
 except Exception as e: err='%s:%s'%(type(e).__name__,getattr(e,'code',''))
 r['negative_approved_catalog']={'set_catalog':cfg,'set_live':live,'accepted_configuration':c.setting('redeem_catalog'),'redeem_error':err,'expected':'validation at configuration and no activation'}
 # OTP/identity scope and other live integration remain not tested.
print(json.dumps(r,indent=2))
