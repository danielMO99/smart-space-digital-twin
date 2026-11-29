"""Headless Edge/Chrome checks for the synthetic spatial_lab only.
Use --url and --output; --benchmark measures 12s after a full window warmup.
Browser and backend run in isolated local processes. No production connection.
"""
import argparse,asyncio,base64,json,os,subprocess,tempfile,time,urllib.request
from pathlib import Path
import websockets

async def inspect(args):
    out=args.output;out.mkdir(parents=True,exist_ok=True)
    (out/'results.json').unlink(missing_ok=True)
    profile=Path(tempfile.mkdtemp(prefix='p13c-browser-'))
    browser=subprocess.Popen([args.browser,'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-port=0',f'--user-data-dir={profile}','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for _ in range(100):
            if (profile/'DevToolsActivePort').exists():break
            await asyncio.sleep(.1)
        port=(profile/'DevToolsActivePort').read_text().splitlines()[0]
        tabs=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list'))
        url=next(t['webSocketDebuggerUrl'] for t in tabs if t['type']=='page')
        async with websockets.connect(url,max_size=32_000_000) as ws:
            seq=0;errors=[];rows=[]
            async def call(method,params=None):
                nonlocal seq
                seq+=1;await ws.send(json.dumps({'id':seq,'method':method,'params':params or {}}))
                while True:
                    r=json.loads(await asyncio.wait_for(ws.recv(),20))
                    if r.get('method')=='Runtime.exceptionThrown':errors.append(r)
                    if r.get('id')==seq:
                        if 'error' in r:raise RuntimeError(r['error'])
                        return r.get('result',{})
            async def ev(js):
                r=await call('Runtime.evaluate',{'expression':js,'returnByValue':True,'awaitPromise':True})
                if 'exceptionDetails' in r:raise RuntimeError(r['exceptionDetails'])
                return r.get('result',{}).get('value')
            async def size(w,h):
                await call('Emulation.setDeviceMetricsOverride',{'width':w,'height':h,'deviceScaleFactor':1,'mobile':False})
                await asyncio.sleep(.15)
            async def shot(name,full=False):
                opts={'format':'png','captureBeyondViewport':True}
                if full:
                    dims=await ev('({width:innerWidth,height:document.documentElement.scrollHeight})');opts['clip']={**dims,'x':0,'y':0,'scale':1}
                result=await call('Page.captureScreenshot',opts);(out/f'{name}.png').write_bytes(base64.b64decode(result['data']))
            async def select(case,count=3,**extra):
                req=urllib.request.Request(args.url+'/__lab',json.dumps({'case':case,'count':count,**extra}).encode(),{'Content-Type':'application/json'},method='POST')
                urllib.request.urlopen(req).close();await asyncio.sleep(1.2)
            async def snap(name):
                row=await ev("({source:document.querySelector('#source').textContent,count:document.querySelector('#count').textContent,diagnostic:document.querySelector('#diagnostics').dataset.state,simulation:!document.querySelector('#simulation-controls').hidden,replay:!document.querySelector('#replay-banner').hidden,markers:[...document.querySelectorAll('#markers>g')].map(x=>x.getAttribute('display')),cards:[...document.querySelectorAll('.target')].map(x=>({hidden:x.hidden,text:x.textContent})),width:innerWidth,scrollWidth:document.documentElement.scrollWidth,overflows:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().right>innerWidth+1).map(e=>e.id||e.tagName).slice(0,20)})")
                row['case']=name;rows.append(row);assert row['scrollWidth']<=row['width'],row
                assert not row['overflows'],row
                return row
            await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Performance.enable')
            await call('Page.addScriptToEvaluateOnNewDocument',{'source':'''window.labSockets=[];window.labTimes=[];window.labCosts=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);labSockets.push(this);}set onmessage(fn){super.onmessage=function(e){const t=performance.now();fn.call(this,e);window.lastFrame=JSON.parse(e.data);labCosts.push(performance.now()-t);labTimes.push(t);if(labCosts.length>1000)labCosts.shift();if(labTimes.length>1000)labTimes.shift();};}};'''})
            await size(1366,768)
            # Reset shared fixture state so repeat runs really exercise boot/restart.
            await select('benchmark' if args.benchmark else 'frames',boot='d421040d-993a-4eb2-9931-c26279ec87cd',generation=0,paused=False,freeze=False,speed=1)
            await call('Page.navigate',{'url':args.url});await asyncio.sleep(1.7)
            assert await ev("document.querySelectorAll('.target').length")==3
            await ev("document.querySelector('#diagnostics').open=true")
            if args.benchmark:
                if args.window != 10:
                    await ev(f"document.querySelector('#trail-window').value='{args.window}';document.querySelector('#trail-window').dispatchEvent(new Event('change'))")
                await asyncio.sleep(args.window+1)
                await ev('labCosts.length=0;labTimes.length=0')
                before={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                await asyncio.sleep(12)
                after={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                samples=await ev('({costs:labCosts,intervals:labTimes.slice(1).map((t,i)=>t-labTimes[i]),nodes:document.getElementsByTagName("*").length})')
                samples['delta']={key:after[key]-before[key] for key in ['ScriptDuration','TaskDuration','LayoutDuration','RecalcStyleDuration','LayoutCount','RecalcStyleCount']}
                samples['heap_before']=before['JSHeapUsedSize'];samples['heap_after']=after['JSHeapUsedSize']
                samples['window_seconds']=args.window
                samples['history']=await ev("document.querySelector('#trail-summary')?.textContent ?? null")
                (out/'benchmark.json').write_text(json.dumps(samples,indent=2));print(json.dumps({'benchmark':str(out),'samples':len(samples['costs']),'delta':samples['delta']}),flush=True)
            else:
                async def count():return await ev("Number(document.querySelector('#trail-summary').textContent.split(' ')[0])")
                async def click(id):await ev(f"document.getElementById('{id}').click()")
                await asyncio.sleep(2)
                assert await count()>15
                assert await ev("document.querySelectorAll('#trails path').length")==18
                await ev("document.querySelector('.spatial-details').open=true")
                await click('show-front-axis');await click('show-local-origin')
                assert await ev("document.querySelector('#spatial-reference').getBoundingClientRect().width>0")
                values=await ev("({local:document.querySelector('#inspect-local-x').textContent,raw:lastFrame.acquisition.report.slots[0].x_mm,distance:document.querySelector('#inspect-distance').textContent,global:lastFrame.targets[0]})")
                assert values['local']==str(values['raw'])+' mm'
                expected=((values['global']['x_m']-2)**2+(values['global']['y_m']-.6)**2)**.5
                assert abs(float(values['distance'].split()[0])-expected)<.011
                for w,h in [(1920,1080),(1366,768),(768,1024),(390,844)]:
                    await size(w,h);await snap(f'trails-{w}');await shot(f'trails-{w}x{h}',True)
                    assert await ev("(()=>{const m=document.querySelector('#floor').getScreenCTM();return Math.abs(m.a-m.d)<1e-8})()")
                await size(1366,768)
                await select('frames',freeze=True);start=await count();await asyncio.sleep(1.3);assert await count()==start
                await shot('repeated-report',True)
                await click('trail-clear');assert await count()==0;await asyncio.sleep(1.2);assert await count()==0
                await select('frames',freeze=False);assert await count()>0
                for n in [1,2,3]:
                    await select('frames',n);await snap(f'slots-{n}');await shot(f'slots-{n}',True)
                await select('frames',0);assert await ev("document.querySelector('#count').textContent")=='0 / 3'
                await select('frames',2);assert await ev("[...document.querySelectorAll('#markers>g')].map(g=>g.getAttribute('display'))")==['inline','none','inline'];await shot('reappearance-1-3',True)
                await ev("document.querySelector('.target-visibility').click()")
                assert await ev("document.querySelector('#trails>g').style.display")=='none'
                await shot('filter',True);await ev("document.querySelector('.target-visibility').click()")
                await click('trail-points');assert await ev("[...document.querySelectorAll('#trails [stroke]')].every(e=>e.style.display==='none')")
                await shot('points',True);await click('trail-points')
                await click('trail-enabled');assert await ev("document.querySelector('#trails').style.display")=='none';await click('trail-enabled')
                await select('outside');await snap('outside');await shot('outside',True)
                await select('stale');assert await ev("document.querySelector('#count').textContent")=='— / 3';assert await ev("document.querySelector('#inspect-distance').textContent")=='—';await shot('stale',True)
                await select('frames');await select('frames',boot='00000000-0000-0000-0000-000000000002');assert await count()<45;await shot('boot-change',True)
                await select('frames',generation=1);assert await count()<45;await shot('restart',True)
                await select('simulator');assert await ev("document.querySelector('#inspect-local-x').textContent")=='No disponible'
                await click('pause-btn');await asyncio.sleep(.3);paused_count=await count();await asyncio.sleep(1.2);assert await count()<=paused_count
                await shot('simulation-pause',True);await click('resume-btn');await asyncio.sleep(.5)
                for kind in ['replay-real','replay-synthetic']:
                    for speed in [.5,2,10]:
                        await select(kind,speed=speed);await snap(f'{kind}-{speed}');assert 'Replay' in await ev("document.querySelector('#trail-clock').textContent")
                    await shot(kind,True)
                    if kind=='replay-synthetic':
                        await size(390,844);await snap('mobile-replay-synthetic');await shot('mobile-replay-synthetic',True);await size(1366,768)
                await select('replay-synthetic',paused=True);paused_count=await count();await asyncio.sleep(1.2);assert await count()<=paused_count;await shot('replay-pause',True)
                await select('replay-synthetic',paused=False);await shot('replay-resume',True)
                await ev("document.querySelector('#trail-window').value='5';document.querySelector('#trail-window').dispatchEvent(new Event('change'))")
                await select('replay-synthetic',freeze=True);await asyncio.sleep(5.5);assert await count()==0;await shot('expired',True)
                await select('frames',freeze=False,speed=1);await shot('recovery',True)
                await ev("labSockets.at(-1).close()");await asyncio.sleep(.1);assert await ev("document.querySelector('#inspect-distance').textContent")=='—'
                await asyncio.sleep(1.5);assert await ev("document.querySelector('#count').textContent")=='3 / 3'
                await call('Network.setBlockedURLs',{'urls':['*/api/diagnostics']});await asyncio.sleep(1.3);assert await count()>0;assert await ev("document.querySelector('#diagnostics').dataset.state")=='api-error'
                await call('Network.setBlockedURLs',{'urls':[]});await asyncio.sleep(1.3)
                (out/'results.json').write_text(json.dumps({'rows':rows,'exceptions':errors,'spatial_assertions':'passed','fixture_evidence':'synthetic only'},indent=2,ensure_ascii=False),encoding='utf-8')
                print(json.dumps({'checks':len(rows),'spatial_assertions':'passed','exceptions':len(errors),'output':str(out)}),flush=True)
            assert not errors,errors
            await call('Browser.close')
    finally:
        try:browser.wait(timeout=5)
        except subprocess.TimeoutExpired:browser.terminate()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',default='http://127.0.0.1:8020');p.add_argument('--output',type=Path,required=True);p.add_argument('--browser',default=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe');p.add_argument('--window',type=int,choices=[5,10,15,30],default=10);p.add_argument('--benchmark',action='store_true');asyncio.run(inspect(p.parse_args()))



