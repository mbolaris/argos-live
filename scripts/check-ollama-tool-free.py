"""Offline parser/HTTP regression against pinned Ollama source; never contacts a test machine.

Requires Go1.26.10 on PATH (or --go). Downloads pinned public source/modules only.
No model is downloaded or executed. Work output must be a new directory.
"""
import argparse,hashlib,io,json,os,pathlib,shutil,subprocess,sys,urllib.request,zipfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
COMMIT='f067033f9126993b6172bdfffa71a74ad693fda4'
ARCHIVE_SHA='59f02c1b0123da1694b667b194923ad1a3382f11794ee0cca787e96104fb8d87'
GO_VERSION='go1.26.10'
VERSION='0.40.12'
BUILD_VERSION=VERSION+'-argos-tool-free1'
PATCH=ROOT/'patches/ollama/0.40.12-qwen35-tool-free.patch'
FIXTURES=ROOT/'tests/fixtures/ollama-tool-free'

def run(command,cwd,env,log):
    with log.open('w',encoding='utf-8',newline='\n') as f:
        p=subprocess.Popen(command,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        for line in p.stdout:
            f.write(line);print(line,end='',flush=True)
        return p.wait()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work-dir',type=pathlib.Path,required=True)
    ap.add_argument('--go',default='go')
    ap.add_argument('--server',action='store_true',help='Also test the real HTTP handlers; requires native CGO toolchain')
    ap.add_argument('--build-linux',action='store_true',help='Build review artifact on native Linux/amd64 with CGO; never install')
    args=ap.parse_args()
    args.go=shutil.which(args.go) or str(pathlib.Path(args.go).resolve(strict=True))
    assert 'OLLAMA_VERSION='+VERSION in (ROOT/'versions.env').read_text(encoding='utf-8').splitlines()
    version=subprocess.check_output([args.go,'version'],text=True).strip()
    if not version.startswith('go version '+GO_VERSION+' '):raise SystemExit('exact '+GO_VERSION+' compiler required')
    if args.build_linux and (sys.platform!='linux' or os.uname().machine!='x86_64'):
        raise SystemExit('binary build requires native Linux/amd64 with CGO; cross-build is not acceptance')
    work=args.work_dir.resolve();work.mkdir(parents=True,exist_ok=False)
    raw=urllib.request.urlopen('https://codeload.github.com/ollama/ollama/zip/'+COMMIT,timeout=120).read()
    if hashlib.sha256(raw).hexdigest()!=ARCHIVE_SHA:raise SystemExit('upstream archive hash mismatch')
    prefix='ollama-'+COMMIT+'/'
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(x.file_size for x in z.infolist())>512*1024**2:raise SystemExit('source archive exceeds bound')
        for item in z.infolist():
            path=pathlib.PurePosixPath(item.filename)
            if not item.filename.startswith(prefix) or path.is_absolute() or '..' in path.parts or (item.external_attr>>16)&0o170000==0o120000:
                raise SystemExit('unsupported source archive member')
        z.extractall(work)
    source=work/prefix.rstrip('/')
    shutil.copyfile(FIXTURES/'parser_test.go',source/'model/parsers/argos_tool_free_test.go')
    if args.server:shutil.copyfile(FIXTURES/'server_test.go',source/'server/argos_tool_free_test.go')
    env=os.environ.copy();env.update(GOTOOLCHAIN='local',GIT_CEILING_DIRECTORIES=str(source.parent))
    # Never silently inherit cross-compilation settings for native verification.
    for key in ('GOOS','GOARCH','GOFLAGS','CGO_ENABLED'):env.pop(key,None)
    if args.server or args.build_linux:env['CGO_ENABLED']='1'
    code=run([args.go,'test','./model/parsers','-run','^TestArgosToolFreeQwenMarkup$','-count=1'],source,env,work/'baseline.log')
    baseline=(work/'baseline.log').read_text(encoding='utf-8')
    if code==0 or '--- FAIL: TestArgosToolFreeQwenMarkup' not in baseline or 'element <function> closed by </parameter>' not in baseline:
        raise SystemExit('baseline did not reproduce the required XML parser failure')
    subprocess.run(['git','apply','--check',str(PATCH)],cwd=source,env=env,check=True)
    subprocess.run(['git','apply',str(PATCH)],cwd=source,env=env,check=True)
    packages=['./model/parsers']+(['./server'] if args.server else [])
    if run([args.go,'test',*packages,'-json','-count=1'],source,env,work/'patched-tests.jsonl'):
        raise SystemExit('patched regression tests failed')
    events=[]
    for line in (work/'patched-tests.jsonl').read_text(encoding='utf-8').splitlines():
        try:events.append(json.loads(line))
        except ValueError:pass
    passed=[x['Package'] for x in events if x.get('Action')=='pass' and 'Test' not in x]
    expected=['github.com/ollama/ollama/'+x.removeprefix('./') for x in packages]
    if sorted(passed)!=sorted(expected):raise SystemExit('test result lacks required package receipts')
    receipt={'schema':'argos-ollama-parser-review/1','upstream_commit':COMMIT,'upstream_version':VERSION,
        'archive_sha256':ARCHIVE_SHA,'patch_sha256':hashlib.sha256(PATCH.read_bytes()).hexdigest(),
        'go_version':version,'baseline_reproduced':True,'passed_packages':passed,
        'passed_tests':sum(x.get('Action')=='pass' and 'Test' in x for x in events),
        'production_access':False,'models_downloaded':False,'installed':False}
    if args.build_linux:
        binary=work/'ollama-linux-amd64-tool-free1'
        command=[args.go,'build','-trimpath','-buildvcs=false','-buildmode=pie','-ldflags',
                 '-s -w -X github.com/ollama/ollama/version.Version='+BUILD_VERSION+' -X github.com/ollama/ollama/server.mode=release','-o',str(binary),'.']
        if run(command,source,env,work/'build.log'):raise SystemExit('backend review build failed')
        receipt['binary']={'file':binary.name,'sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'bytes':binary.stat().st_size,'version':BUILD_VERSION}
    (work/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps(receipt),flush=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
