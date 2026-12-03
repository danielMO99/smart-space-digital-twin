"""Owned headless browser checks for P3.2. Test fixtures are synthetic, never production.

Optionally --launch-lab owns a local test server; --benchmark compares identical fixtures.
"""
import argparse,asyncio,base64,json,os,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
import websockets


async def inspect(args):
    out=args.output;out.mkdir(parents=True,exist_ok=True)
    profile=Path(tempfile.mkdtemp(prefix='p32-browser-'))
    browser=subprocess.Popen([args.browser,'--headless=new','--disable-gpu','--no-first-run',
        '--no-default-browser-check','--remote-debugging-port=0',f'--user-data-dir={profile}','about:blank'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for _ in range(100):
            if (profile/'DevToolsActivePort').exists():break
            await asyncio.sleep(.1)
        port=(profile/'DevToolsActivePort').read_text().splitlines()[0]
        tabs=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list'))
        address=next(t['webSocketDebuggerUrl'] for t in tabs if t['type']=='page')
        async with websockets.connect(address,max_size=32_000_000) as ws:
            sequence=0;errors=[];rows=[]
            async def call(method,params=None):
                nonlocal sequence
                sequence+=1;await ws.send(json.dumps(dict(id=sequence,method=method,params=params or {})))
                while True:
                    result=json.loads(await asyncio.wait_for(ws.recv(),30))
                    if result.get('method')=='Runtime.exceptionThrown':errors.append(result)
                    if result.get('id')==sequence:
                        if 'error' in result:raise RuntimeError(result['error'])
                        return result.get('result',{})
            async def ev(js):
                result=await call('Runtime.evaluate',dict(expression=js,returnByValue=True,awaitPromise=True))
                if 'exceptionDetails' in result:raise RuntimeError(result['exceptionDetails'])
                return result.get('result',{}).get('value')
            async def size(w,h):
                await call('Emulation.setDeviceMetricsOverride',dict(width=w,height=h,deviceScaleFactor=1,mobile=False));await asyncio.sleep(.15)
            async def shot(name,selector=None):
                if selector:
                    clip=await ev(f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return {{x:r.x+scrollX,y:r.y+scrollY,width:r.width,height:r.height,scale:1}}}})()")
                else:
                    clip=await ev('({x:0,y:0,width:innerWidth,height:document.documentElement.scrollHeight,scale:1})')
                result=await call('Page.captureScreenshot',dict(format='png',captureBeyondViewport=True,clip=clip))
                (out/f'{name}.png').write_bytes(base64.b64decode(result['data']))
            async def select(case='occupied',**extra):
                payload={'case':case,**extra}
                req=urllib.request.Request(args.url+'/__occupancy',json.dumps(payload).encode(),{'Content-Type':'application/json'},method='POST')
                urllib.request.urlopen(req,timeout=10).close();await asyncio.sleep(.8)
            async def snap(name):
                row=await ev("({label:document.querySelector('#occupancy-effective')?.textContent,internal:document.querySelector('#occupancy-internal')?.textContent,raw:document.querySelector('#occupancy-raw')?.textContent,remaining:document.querySelector('#occupancy-remaining')?.textContent,progressVisible:document.querySelector('.occupancy-progress')?.hidden===false,events:document.querySelectorAll('#occupancy-events li').length,source:document.querySelector('#occupancy-source')?.textContent,coverage:document.querySelector('#occupancy-coverage')?.textContent,markers:[...document.querySelectorAll('#markers>g')].map(e=>e.getAttribute('display')),nodes:document.getElementsByTagName('*').length,width:innerWidth,scrollWidth:document.documentElement.scrollWidth})")
                row['case']=name;rows.append(row);assert row['scrollWidth']<=row['width'],row
                return row
            await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Performance.enable')
            await call('Page.addScriptToEvaluateOnNewDocument',{'source':'''window.p32Times=[];window.p32Costs=[];window.p32Fetch=[];
const nativeFetch=window.fetch;window.fetch=async(...a)=>{const t=performance.now();const r=await nativeFetch(...a);p32Fetch.push({url:String(a[0]),at:t,ms:performance.now()-t});if(p32Fetch.length>2000)p32Fetch.shift();return r;};
window.WebSocket=class extends WebSocket{set onmessage(fn){super.onmessage=function(e){const t=performance.now();fn.call(this,e);p32Costs.push(performance.now()-t);p32Times.push(t);if(p32Times.length>1000)p32Times.shift();if(p32Costs.length>1000)p32Costs.shift();};}};'''})
            await size(1366,768)
            if not args.actual:await select('benchmark' if args.benchmark else 'occupied')
            await call('Page.navigate',{'url':args.url});await asyncio.sleep(2)
            if args.benchmark:
                await asyncio.sleep(10)
                await ev('p32Times.length=0;p32Costs.length=0;p32Fetch.length=0')
                before={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                await asyncio.sleep(12)
                after={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                result=await ev('({costs:p32Costs,intervals:p32Times.slice(1).map((t,i)=>t-p32Times[i]),requests:p32Fetch,nodes:document.getElementsByTagName("*").length})')
                result['delta']={k:after[k]-before[k] for k in ('ScriptDuration','TaskDuration','LayoutDuration','RecalcStyleDuration','LayoutCount')}
                result.update(heap_before=before['JSHeapUsedSize'],heap_after=after['JSHeapUsedSize'],evidence='Synthetic identical local fixture; Windows headless browser')
                (out/'benchmark.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            elif args.actual:
                row=await snap('actual-app');assert row['label'] and 'NO DISPONIBLE' not in row['label'];await shot('actual-app')
                runtime=json.load(urllib.request.urlopen(args.url+'/api/runtime'))
                if runtime['mode']=='simulator':
                    async def targets(n):
                        await ev(f"document.querySelector('#target-count').value='{n}';document.querySelector('#target-count').dispatchEvent(new Event('change'))")
                        await asyncio.sleep(1)
                    await targets(0);row=await snap('actual-detection-loss')
                    assert row['raw']=='0' and row['label']=='● OCUPADO' and row['progressVisible'],row
                    assert all(m=='none' for m in row['markers']);await shot('actual-absence-pending')
                    await targets(1);row=await snap('actual-recovery');assert row['label']=='● OCUPADO' and not row['progressVisible']
                    await targets(0);await asyncio.sleep(30)
                    row=await snap('actual-vacant');assert row['label']=='○ DESOCUPADO',row;await shot('actual-vacant')
                elif runtime['mode']=='replay':
                    await ev("document.querySelector('#replay-start').click()")
                    await asyncio.sleep(.8);await snap('actual-replay-started');await shot('actual-replay-started')
                    for _ in range(120):
                        phase=json.load(urllib.request.urlopen(args.url+'/api/runtime'))['phase']
                        if phase in ('complete','error'):break
                        await asyncio.sleep(.1)
                    assert phase=='complete',phase
                    await asyncio.sleep(.6);before=await snap('actual-replay-eof')
                    await asyncio.sleep(1.2);after=await snap('actual-replay-eof-frozen')
                    assert before['coverage']==after['coverage'] and before['remaining']==after['remaining']
                await shot('actual-timeline','#occupancy-temporal')
                (out/'occupancy.json').write_text(json.dumps(json.load(urllib.request.urlopen(args.url+'/api/occupancy')),indent=2),encoding='utf-8')
            else:
                for case,state in [('unknown','UNKNOWN'),('presence','OCCUPANCY_PENDING'),('occupied','OCCUPIED'),('absence','VACANCY_PENDING'),('vacant','VACANT')]:
                    await select(case);row=await snap(case);assert state in row['internal'],row
                    await shot(case);await shot(case+'-card','#occupancy-panel')
                    if case=='absence':
                        assert row['raw']=='0' and 'OCUPADO' in row['label'] and row['progressVisible']
                        assert all(m=='none' for m in row['markers']),row
                    if case=='unknown':assert not row['progressVisible']
                await select('recovered');row=await snap('recovered');assert 'OCUPADO' in row['label'] and not row['progressVisible']
                await select('initial_empty');row=await snap('initial-empty');assert 'DESCONOCIDO' in row['label'] and not row['progressVisible']
                await select('outside');row=await snap('outside');assert row['raw']=='1' and all(m=='none' for m in row['markers'])
                await select('stale');row=await snap('stale');assert row['raw']=='Desconocido' and 'DESCONOCIDO' in row['label'];await shot('stale')
                for error in ('api-error','malformed','slow'):
                    await select(error);await asyncio.sleep(2.4 if error=='slow' else .2)
                    row=await snap(error);assert 'NO DISPONIBLE' in row['label'] and not row['progressVisible'];await shot(error+'-card','#occupancy-panel')
                    await select('occupied')
                    # A timed-out request may still be unwinding; wait for the next serial poll.
                    for _ in range(30):
                        if 'OCUPADO' in (await ev("document.querySelector('#occupancy-effective').textContent")):break
                        await asyncio.sleep(.2)
                    recovered=await snap(error+'-recovery');assert 'OCUPADO' in recovered['label'],recovered
                # Preserve native focus/details, slot filters, trajectories and the map node.
                await ev("window.savedFloor=document.querySelector('#floor');window.savedHistory=document.querySelector('#occupancy-history-summary');savedHistory.focus();document.querySelector('#occupancy-panel details').open=true")
                await asyncio.sleep(1.2)
                assert await ev("document.activeElement===savedHistory&&savedFloor===document.querySelector('#floor')&&document.querySelector('#occupancy-panel details').open")
                await ev("document.querySelector('.target-visibility').click()")
                row=await snap('filtered');assert row['markers'][0]=='none' and 'OCUPADO' in row['label']
                await ev("document.querySelector('.target-visibility').click()")
                assert await ev("document.querySelectorAll('#trails path').length")==18
                for w,h in ((1920,1080),(1366,768),(768,1024),(390,844)):
                    await size(w,h);await select('absence');await snap(f'responsive-{w}');await shot(f'dashboard-{w}x{h}')
                    assert await ev("(()=>{const m=document.querySelector('#floor').getScreenCTM();return Math.abs(m.a-m.d)<1e-8})()")
                await size(1366,768)
                from tests.occupancy_lab import synthetic_scenarios
                for scenario in synthetic_scenarios():
                    await select(scenario=scenario,paused=True);row=await snap('scenario-'+scenario)
                    assert row['label'] and 'NO DISPONIBLE' not in row['label'],row
                await select(scenario='loss_10s',source='replay',index=50,paused=True)
                before=await snap('replay-paused');await asyncio.sleep(1.3);after=await snap('replay-still-paused')
                assert before['remaining']==after['remaining'] and before['coverage']==after['coverage'];await shot('replay-paused')
                await select('trace',reset=False,paused=False,speed=10);await snap('replay-10x');await shot('replay-10x')
                await select('trace',reset=False,paused=True);paused=await snap('replay-resumed-paused');await asyncio.sleep(1.1);assert (await snap('replay-frozen'))['remaining']==paused['remaining']
                await select(scenario='loss_10s',source='replay',index=1,paused=True);await snap('replay-restarted');await shot('replay-restarted')
                await select('occupied')
                for seconds in ('300','900','60'):
                    await ev(f"document.querySelector('#occupancy-window').value='{seconds}';document.querySelector('#occupancy-window').dispatchEvent(new Event('change'))")
                    await snap('window-'+seconds)
                await select(scenario='loss_31s',source='replay',index=1,paused=False,speed=10)
                await asyncio.sleep(3.5);await snap('timeline-accelerated-loss');await shot('timeline','#occupancy-temporal')
                for name in ('P2-E03-A.mqtt.jsonl','P2-E03-B.mqtt.jsonl','P2-E03-C.mqtt.jsonl'):
                    if (Path(__file__).resolve().parents[1]/'captures'/name).exists():
                        await select(capture=name,index=400,paused=True);row=await snap(name);assert 'OCUPADO' in row['label'];await shot(name.replace('.mqtt.jsonl','')+'-representation')
            (out/'results.json').write_text(json.dumps(dict(rows=rows,exceptions=errors,
                evidence='Browser test fixture unless actual-app / physical replay explicitly indicated'),indent=2,ensure_ascii=False),encoding='utf-8')
            assert not errors,errors
            print(json.dumps(dict(checks=len(rows),exceptions=len(errors),output=str(out))),flush=True)
            await call('Browser.close')
    finally:
        try:browser.wait(timeout=5)
        except subprocess.TimeoutExpired:browser.terminate()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',default='http://127.0.0.1:8023');p.add_argument('--output',type=Path,required=True)
    p.add_argument('--browser',default=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe');p.add_argument('--benchmark',action='store_true');p.add_argument('--actual',action='store_true')
    p.add_argument('--launch-lab',action='store_true');p.add_argument('--frontend',type=Path)
    args=p.parse_args();server=None
    try:
        if args.launch_lab:
            from urllib.parse import urlparse
            command=[sys.executable,'-m','tests.occupancy_dashboard_lab','--port',str(urlparse(args.url).port)]
            if args.frontend:command+=['--frontend',str(args.frontend)]
            server=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            for _ in range(50):
                try:urllib.request.urlopen(args.url+'/api/room',timeout=1).close();break
                except OSError:time.sleep(.1)
        asyncio.run(inspect(args))
    finally:
        if server:server.terminate();server.wait(timeout=5)


if __name__=='__main__':main()
