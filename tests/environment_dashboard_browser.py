"""Owned headless Edge, local harness and real synthetic source. No external network."""
import argparse,asyncio,base64,json,os,shutil,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
import websockets


async def inspect(args):
    out=args.output;out.mkdir(parents=True,exist_ok=True)
    profile=Path(tempfile.mkdtemp(prefix='p33c-browser-',dir=out)).resolve()
    browser=subprocess.Popen([args.browser,'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check',
        '--disable-background-networking','--disk-cache-size=1048576','--remote-debugging-port=0',f'--user-data-dir={profile}','about:blank'],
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
            async def post(path,payload):
                return await ev(f"fetch({json.dumps(path)},{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({json.dumps(payload)})}}).then(r=>r.json())")
            async def choose(case,**kw):
                await post('/__environment',{'case':case,**kw});await asyncio.sleep(1.3)
            async def size(w,h):
                await call('Emulation.setDeviceMetricsOverride',dict(width=w,height=h,deviceScaleFactor=1,mobile=False));await asyncio.sleep(.1)
            async def shot(name,selector=None):
                clip=await ev(f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();return {{x:r.x+scrollX,y:r.y+scrollY,width:r.width,height:r.height,scale:1}}}})()") if selector else await ev('({x:0,y:0,width:innerWidth,height:document.documentElement.scrollHeight,scale:1})')
                result=await call('Page.captureScreenshot',dict(format='png',captureBeyondViewport=True,clip=clip))
                (out/f'{name}.png').write_bytes(base64.b64decode(result['data']))
            async def snap(name):
                row=await ev("({values:[...document.querySelectorAll('.environment-value')].map(e=>e.textContent),statuses:[...document.querySelectorAll('.environment-status')].map(e=>e.textContent),source:document.querySelector('#environment-source')?.textContent,api:document.querySelector('#environment-api')?.textContent,empty:document.querySelector('#environment-empty')?.textContent,clock:document.querySelector('#environment-clock')?.textContent,comparison:document.querySelector('#environment-comparison')?.textContent,coverage:[...document.querySelectorAll('[data-coverage]')].map(e=>e.textContent),occupancy:document.querySelector('#occupancy-effective')?.textContent,radar:document.querySelector('#diagnostic-state')?.textContent,trails:document.querySelectorAll('#trails path').length,controls:[...document.querySelectorAll('[data-simulation]')].some(e=>!e.hidden),nodes:document.getElementsByTagName('*').length,width:innerWidth,scrollWidth:document.documentElement.scrollWidth})")
                row['case']=name;rows.append(row);assert row['scrollWidth']<=row['width'],row;return row
            await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Performance.enable')
            await call('Page.addScriptToEvaluateOnNewDocument',{'source':'''window.p33Times=[];window.p33Costs=[];window.p33Fetch=[];
const nativeFetch=window.fetch;window.fetch=async(...a)=>{const t=performance.now();const r=await nativeFetch(...a);p33Fetch.push({url:String(a[0]),at:t,ms:performance.now()-t});if(p33Fetch.length>2000)p33Fetch.shift();return r;};
window.WebSocket=class extends WebSocket{set onmessage(fn){super.onmessage=function(e){const t=performance.now();fn.call(this,e);p33Costs.push(performance.now()-t);p33Times.push(t);if(p33Times.length>1000)p33Times.shift();if(p33Costs.length>1000)p33Costs.shift();};}};'''})
            await size(1366,768);await call('Page.navigate',{'url':args.url});await asyncio.sleep(2)
            if args.benchmark:
                await choose('benchmark',occupancy='benchmark');await asyncio.sleep(3)
                await ev('p33Times.length=0;p33Costs.length=0;p33Fetch.length=0')
                before={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                await asyncio.sleep(12)
                after={x['name']:x['value'] for x in (await call('Performance.getMetrics'))['metrics']}
                result=await ev('({costs:p33Costs,intervals:p33Times.slice(1).map((t,i)=>t-p33Times[i]),requests:p33Fetch,nodes:document.getElementsByTagName("*").length})')
                result['delta']={k:after[k]-before[k] for k in ('ScriptDuration','TaskDuration','LayoutDuration','RecalcStyleDuration','LayoutCount')}
                result.update(heap_before=before['JSHeapUsedSize'],heap_after=after['JSHeapUsedSize'],evidence='Identical local synthetic workload; Windows headless Edge; 12 seconds')
                (out/'benchmark.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            elif args.actual_replay:
                await post('/api/replay/start',{})
                for _ in range(250):
                    runtime=await ev("fetch('/api/runtime').then(r=>r.json())")
                    if runtime['phase']=='complete':break
                    assert runtime['phase']!='error',runtime
                    await asyncio.sleep(.1)
                assert runtime['phase']=='complete',runtime
                await asyncio.sleep(1.5)
                r=await snap('actual-combined-replay');assert r['values']==['150,5 lx'] and not r['controls'] and 'común verificado' in r['comparison'],r
                await shot('actual-combined-replay');await shot('actual-replay-timeline','#environment-temporal')
                before=r;await asyncio.sleep(1.5);r=await snap('actual-replay-eof-frozen');assert r['clock']==before['clock']
                snapshots=await ev("Promise.all(['/api/environment','/api/occupancy','/api/runtime'].map(u=>fetch(u).then(r=>r.json())))")
                (out/'api.json').write_text(json.dumps(snapshots,indent=2),encoding='utf-8')
            elif args.actual:
                r=await snap('actual-synthetic');assert r['controls'] and 'SINTÉTICOS' in r['source'],r
                await ev("document.querySelector('[data-simulation]').open=true")
                for action,expected in [('darkness','0 lx'),('high','1200,5 lx'),('low','15,5 lx')]:
                    await ev(f"document.querySelector('[data-action={action}]').click()")
                    await asyncio.sleep(1.4);r=await snap('control-'+action);assert r['values']==[expected],r;await shot('control-'+action,'#environment-panel')
                await ev("document.querySelector('[data-action=loss]').click()")
                await asyncio.sleep(11);r=await snap('actual-loss');assert r['values']==['—'] and r['statuses']==['Caducada'],r
                await shot('actual-loss','#environment-panel')
                await ev("document.querySelector('[data-action=recover]').click()")
                await asyncio.sleep(1.4);r=await snap('actual-recovery');assert r['statuses']==['Vigente'];await shot('actual-recovery','#environment-panel')
                await post('/api/simulation/pause',{});await asyncio.sleep(1.3)
                before=await snap('actual-paused');await asyncio.sleep(1.4);after=await snap('actual-frozen');assert before['clock']==after['clock']
                await post('/api/simulation/speed',{'speed_factor':3});await post('/api/simulation/resume',{});await asyncio.sleep(1.5)
                after=await snap('actual-resumed-3x');assert after['clock']!=before['clock']
            else:
                for case,value,status in [('not-configured',None,None),('waiting','—','Esperando mediciones'),('low','15,5 lx','Vigente'),('high','1200,5 lx','Vigente'),('zero','0 lx','Vigente'),('stale','—','Caducada'),('disconnected','—','Adquisición desconectada'),('recovered','220,5 lx','Vigente'),('invalid','185,4 lx','Vigente')]:
                    await choose(case);r=await snap(case)
                    if value is None:assert r['values']==[] and r['empty']=='Sin sensores ambientales configurados' and not r['controls'],r
                    else:assert r['values']==[value] and r['statuses']==[status],r
                    await shot(case,'#environment-panel')
                await choose('multiple');r=await snap('multiple');assert len(r['values'])==2;await shot('multiple','#environment-panel')
                await choose('stale',occupancy='occupied');r=await snap('occupied-environment-stale');assert 'OCUPADO' in r['occupancy'] and r['values']==['—'];await shot('occupied-environment-stale')
                await choose('low',occupancy='vacant');r=await snap('vacant-environment-fresh');assert 'DESOCUPADO' in r['occupancy'] and r['values']==['15,5 lx'];await shot('vacant-environment-fresh')
                await ev("window.savedFloor=document.querySelector('#floor');window.savedCard=document.querySelector('.environment-card');document.querySelector('.environment-card summary').focus();document.querySelector('.environment-card details').open=true;window.savedFocus=document.activeElement")
                await asyncio.sleep(1.5);assert await ev("savedFloor===document.querySelector('#floor')&&savedCard===document.querySelector('.environment-card')&&document.activeElement===savedFocus&&document.querySelector('.environment-card details').open")
                assert r['trails']==18
                for failure in ('api-error','malformed','slow'):
                    await choose(failure);await asyncio.sleep(2.5 if failure=='slow' else .1)
                    r=await snap(failure);assert r['values']==['—'] and 'no disponible' in r['api'],r;assert 'OCUPADO' in r['occupancy'],r
                    await shot(failure,'#environment-panel');await choose('low');await asyncio.sleep(1.3);r=await snap(failure+'-recovery');assert r['values']==['15,5 lx'],r
                await choose('replay',time=12);r=await snap('combined-replay-stale');assert r['values']==['—'] and 'común verificado' in r['comparison'],r
                before=r;await asyncio.sleep(1.3);r=await snap('combined-replay-paused');assert r['clock']==before['clock'];await shot('combined-replay-stale','#environment-temporal')
                await choose('replay',time=16);r=await snap('combined-replay-recovery');assert r['values']==['150,5 lx'],r;await shot('combined-replay','#environment-temporal')
                await choose('replay',time=0);r=await snap('replay-restart');assert 't=0 s' in r['clock'],r
                for seconds in ('60','900','300'):
                    await ev(f"document.querySelector('#environment-window').value='{seconds}';document.querySelector('#environment-window').dispatchEvent(new Event('change'))")
                    await snap('window-'+seconds)
                await choose('low')
                for w,h in ((1920,1080),(1366,768),(768,1024),(390,844)):
                    await size(w,h);r=await snap(f'responsive-{w}');await shot(f'dashboard-{w}x{h}')
                    assert await ev("(()=>{const m=document.querySelector('#floor').getScreenCTM();return Math.abs(m.a-m.d)<1e-8})()")
                    assert await ev("[...document.querySelectorAll('.environment-chart')].every(e=>e.getBoundingClientRect().width>240)")
                assert await ev("document.querySelector('#environment-window').value==='300'")
            (out/'results.json').write_text(json.dumps(dict(rows=rows,exceptions=errors,evidence='Local synthetic fixture or explicit actual synthetic app; not physical measurements'),indent=2,ensure_ascii=False),encoding='utf-8')
            assert not errors,errors
            print(json.dumps(dict(checks=len(rows),exceptions=len(errors),output=str(out))),flush=True)
            await call('Browser.close')
    finally:
        try:browser.wait(timeout=5)
        except subprocess.TimeoutExpired:browser.terminate();browser.wait(timeout=5)
        # Only the profile created by this invocation, under its explicit output root.
        assert profile.parent==out.resolve() and profile.name.startswith('p33c-browser-')
        shutil.rmtree(profile,ignore_errors=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8033');p.add_argument('--output',type=Path,required=True)
    p.add_argument('--browser',default=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe');p.add_argument('--benchmark',action='store_true');p.add_argument('--actual',action='store_true');p.add_argument('--launch-lab',action='store_true');p.add_argument('--launch-synthetic',action='store_true');p.add_argument('--frontend',type=Path)
    p.add_argument('--actual-replay',action='store_true')
    args=p.parse_args();server=None
    try:
        if args.launch_lab or args.launch_synthetic:
            from urllib.parse import urlparse
            env=os.environ.copy();env.update(SMARTSPACE_SOURCE='simulator',SMARTSPACE_ENVIRONMENT_CONFIG='[]')
            env.pop('SMARTSPACE_ENVIRONMENT_FIXTURE',None)
            if args.launch_synthetic:
                env['SMARTSPACE_ENVIRONMENT_FIXTURE']='low'
                command=[sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(urlparse(args.url).port),'--log-level','warning']
            else:
                command=[sys.executable,'-m','tests.environment_dashboard_lab','--port',str(urlparse(args.url).port)]
                if args.frontend:command+=['--frontend',str(args.frontend)]
            server=subprocess.Popen(command,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            for _ in range(80):
                try:urllib.request.urlopen(args.url+'/api/room',timeout=1).close();break
                except OSError:time.sleep(.1)
        asyncio.run(inspect(args))
    finally:
        if server:server.terminate();server.wait(timeout=5)


if __name__=='__main__':main()
