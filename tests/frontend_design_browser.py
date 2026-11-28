"""Headless Edge/Chrome checks for the synthetic frontend_design_lab only.
Use --url and --output; --baseline skips new UI assertions; --benchmark measures 12s.
Browser and backend run in isolated local processes. No production connection.
"""
import argparse,asyncio,base64,json,os,subprocess,tempfile,time,urllib.request
from pathlib import Path
import websockets

async def inspect(args):
    out=args.output;out.mkdir(parents=True,exist_ok=True)
    profile=Path(tempfile.mkdtemp(prefix='p13b-browser-'))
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
            async def select(case,count=3):
                req=urllib.request.Request(args.url+'/__lab',json.dumps({'case':case,'count':count}).encode(),{'Content-Type':'application/json'},method='POST')
                urllib.request.urlopen(req).close();await asyncio.sleep(1.2)
            async def snap(name):
                row=await ev("({source:document.querySelector('#source').textContent,count:document.querySelector('#count').textContent,diagnostic:document.querySelector('#diagnostics').dataset.state,simulation:!document.querySelector('#simulation-controls').hidden,replay:!document.querySelector('#replay-banner').hidden,markers:[...document.querySelectorAll('#markers>g')].map(x=>x.getAttribute('display')),cards:[...document.querySelectorAll('.target')].map(x=>({hidden:x.hidden,text:x.textContent})),width:innerWidth,scrollWidth:document.documentElement.scrollWidth,overflows:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().right>innerWidth+1).map(e=>e.id||e.tagName).slice(0,20)})")
                row['case']=name;rows.append(row);assert row['scrollWidth']<=row['width'],row
                assert not row['overflows'],row
                return row
            await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Performance.enable')
            await call('Page.addScriptToEvaluateOnNewDocument',{'source':'''window.labSockets=[];window.labTimes=[];window.labCosts=[];window.WebSocket=class extends WebSocket{constructor(...args){super(...args);labSockets.push(this);}set onmessage(fn){super.onmessage=function(e){const t=performance.now();fn.call(this,e);labCosts.push(performance.now()-t);labTimes.push(t);if(labCosts.length>1000)labCosts.shift();if(labTimes.length>1000)labTimes.shift();};}};'''})
            await size(1366,768);await select('benchmark' if args.benchmark else 'frames');await call('Page.navigate',{'url':args.url});await asyncio.sleep(1.7)
            assert await ev("document.querySelectorAll('.target').length")==3
            await ev("document.querySelector('#diagnostics').open=true")
            if args.benchmark:
                await asyncio.sleep(2)
                await ev('labCosts.length=0;labTimes.length=0')
                before={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                await asyncio.sleep(12)
                after={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                samples=await ev('({costs:labCosts,intervals:labTimes.slice(1).map((t,i)=>t-labTimes[i]),nodes:document.getElementsByTagName("*").length})')
                samples['delta']={key:after[key]-before[key] for key in ['ScriptDuration','TaskDuration','LayoutDuration','RecalcStyleDuration','LayoutCount','RecalcStyleCount']}
                samples['heap_before']=before['JSHeapUsedSize'];samples['heap_after']=after['JSHeapUsedSize']
                (out/'benchmark.json').write_text(json.dumps(samples,indent=2));print(json.dumps({'benchmark':str(out),'samples':len(samples['costs']),'delta':samples['delta']}),flush=True)
            else:
                for w,h in [(1920,1080),(1366,768),(768,1024),(390,844)]:
                    await size(w,h);await snap(f'frames-{w}');await shot(f'frames-{w}x{h}',True)
                    if not args.baseline:
                        assert await ev("(()=>{const m=document.querySelector('#floor').getScreenCTM();return Math.abs(m.a-m.d)<1e-8})()")
                if not args.baseline:
                    await size(1366,768)
                    for case in ['frames','legacy','simulator','replay-real','replay-synthetic','replay-unknown','unknown','outside','stale','disconnected','partial','nulls','service-error','api-error','frames']:
                        await select(case);row=await snap(case);await shot(case,True)
                        if case=='simulator':assert row['simulation'] and not row['replay']
                        elif case.startswith('replay'):assert row['replay'] and not row['simulation']
                        else:assert not row['simulation'] and not row['replay']
                        if case in ('stale','disconnected'):assert row['count']=='— / 3' and set(row['markers'])=={'none'}
                        if case=='service-error':
                            assert await ev("document.querySelector('#service-state').dataset.state")== 'error'
                            assert await ev("document.querySelector('#api-state').dataset.state")== 'live'
                        if case=='api-error':
                            assert row['count']=='3 / 3' and row['diagnostic']=='api-error'
                            assert await ev("document.querySelector('#kpi-age').textContent")=='—'
                        if case=='outside':assert 'Fuera' in row['cards'][2]['text'] and row['markers'][2]=='none'
                        if case=='legacy':assert 'Desconocida' in row['cards'][0]['text']
                        if case=='unknown':assert 'DESCONOCIDA' in row['source']
                        if case=='partial':assert await ev("document.querySelector('.diagnostic-chart path').getAttribute('d').split('M').length-1")==3
                    await size(390,844)
                    for case in ['simulator','replay-real','replay-synthetic','unknown','stale','api-error','partial','nulls']:
                        await select(case);await snap(f'mobile-{case}');await shot(f'mobile-{case}',True)
                    await size(1366,768)
                    for count in range(4):
                        await select('frames',count);row=await snap(f'count-{count}');assert row['count']==f'{count} / 3'
                        if count==2:assert row['markers']==['inline','none','inline'];await shot('slots-1-3',True)
                    await ev("document.querySelector('.target-visibility').click()")
                    row=await snap('filter');assert row['markers'][0]=='none' and not row['cards'][0]['hidden'] and 'Oculto por filtro' in row['cards'][0]['text'];await shot('filter',True)
                    # Native details preserve identity, open state and keyboard focus across polling.
                    await ev("window.savedSummary=document.querySelector('.technical-sections summary');savedSummary.focus()")
                    await call('Input.dispatchKeyEvent',{'type':'keyDown','key':'Enter','code':'Enter','windowsVirtualKeyCode':13,'text':'\r'});await call('Input.dispatchKeyEvent',{'type':'keyUp','key':'Enter','code':'Enter','windowsVirtualKeyCode':13})
                    await asyncio.sleep(1.3)
                    assert await ev("document.activeElement===savedSummary && savedSummary.parentElement.open && savedSummary===document.querySelector('.technical-sections summary')")
                    for w,h in [(1920,1080),(1366,768),(768,1024),(390,844)]:
                        await size(w,h);await ev("document.querySelectorAll('.technical-sections details').forEach(d=>d.open=true)");await snap(f'expanded-{w}');await shot(f'expanded-{w}x{h}',True)
                    await size(1366,768);await ev('window.scrollTo(0,0);labSockets.at(-1).close()');await asyncio.sleep(.1)
                    row=await snap('ws-error');assert row['count']=='— / 3';await shot('ws-error',True)
                    await asyncio.sleep(1.5);assert (await snap('ws-recovery'))['count']=='3 / 3'
                    await call('Network.setBlockedURLs',{'urls':['*/api/runtime']});await asyncio.sleep(1.4);row=await snap('runtime-error');assert 'DESCONOCIDA' in row['source'];await shot('runtime-error',True)
                    await call('Network.setBlockedURLs',{'urls':[]});await asyncio.sleep(1.4);assert 'DIRECTO' in (await snap('runtime-recovery'))['source']
                    await call('Emulation.setEmulatedMedia',{'features':[{'name':'prefers-reduced-motion','value':'reduce'}]});assert await ev("matchMedia('(prefers-reduced-motion: reduce)').matches")
                    assert not await ev("document.querySelector('#targets').closest('[aria-live], [role=status]')!==null")
                (out/'results.json').write_text(json.dumps({'rows':rows,'exceptions':errors,'fixture_evidence':'synthetic UI fixtures, not physical evidence'},indent=2,ensure_ascii=False),encoding='utf-8')
                print(json.dumps({'checks':len(rows),'exceptions':len(errors),'output':str(out)}),flush=True)
            assert not errors,errors
            await call('Browser.close')
    finally:
        try:browser.wait(timeout=5)
        except subprocess.TimeoutExpired:browser.terminate()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',default='http://127.0.0.1:8018');p.add_argument('--output',type=Path,required=True);p.add_argument('--browser',default=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe');p.add_argument('--baseline',action='store_true');p.add_argument('--benchmark',action='store_true');asyncio.run(inspect(p.parse_args()))

