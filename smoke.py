"""ORVIL public CPU smoke test. No provider API, secret inputs or private suites."""
from pathlib import Path
import hashlib, json, os, re, subprocess as sp, tempfile, time
from urllib.request import urlopen

MODEL='Qwen/Qwen2.5-Coder-0.5B-Instruct'
REV='02009fa1aabb7b520f1bbedcd7e2869c748b4bb9'
PROMPT="""Write one Rust function with exactly this signature.
fn field(s: &str, sep: &str, n: i64) -> Option<String>
Implement SQL SPLIT_PART. Split at nonoverlapping literal separators from left to right, preserving empty fields. An empty separator means one field. Positive n counts from 1. Negative n counts from the right with -1 the final field. Return None for zero, Some(empty string) for any out-of-range position including i64::MIN. Support Unicode. Only Rust standard library. Return just the function in a rust code block. No examples or tests."""
CASES=[
    ("left|right","|",1,"left"),("cababaX","aba",2,"baX"),
    ("A+B+C","+",-1,"C"),("A+B+C","+",-2,"B"),("A+B+C","+",-3,"A"),
    ("cababaX","aba",-1,"baX"),("test#","#",-1,""),("to🦀go","🦀",-2,"to"),
    ("hello","",-1,"hello"),("hello","",-2,""),("p~q","~",-99,""),
    ("row:two",":",0,None),("word",":",-(2**63),"")]
DRIVER=r"""
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let db = stoolap::Database::open("memory://orvil_smoke").unwrap();
    match db.query_one::<String, _>(&args[1], ()) {
        Ok(v) => println!("V{v}"),
        Err(e) if e.to_string().to_lowercase().contains("split_part position") => println!("E"),
        Err(_) => println!("?"),
    }
}
"""
def fetch():
    with urlopen('https://huggingface.co/api/models/'+MODEL,timeout=60) as f:
        revision=json.load(f)['sha']
    assert re.fullmatch('[0-9a-f]{40}',revision)
    print('Local inference',MODEL,revision,flush=True)
    folder=Path('model')
    folder.mkdir()
    for name in ('config.json','tokenizer.json','tokenizer_config.json','model.safetensors'):
        sp.run(['curl','--fail','--silent','--show-error','--location','--retry','3','--max-time','280',
                'https://huggingface.co/'+MODEL+'/resolve/'+revision+'/'+name,'-o',str(folder/name)],check=True)
    return revision

def generate():
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM
    torch.set_num_threads(min(4,os.cpu_count() or 2))
    tokenizer=AutoTokenizer.from_pretrained('./model',local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained('./model',use_safetensors=True,local_files_only=True,trust_remote_code=False).eval()
    token=tokenizer.apply_chat_template([{'role':'user','content':PROMPT}],tokenize=True,add_generation_prompt=True,return_tensors='pt')
    for seed in [113,227,331,449]:
        torch.manual_seed(seed)
        with torch.inference_mode():
            out=model.generate(token,attention_mask=torch.ones_like(token),max_new_tokens=360,do_sample=True,temperature=0.65,top_p=0.93,pad_token_id=tokenizer.eos_token_id)
        raw=tokenizer.decode(out[0,token.shape[1]:],skip_special_tokens=True)
        code=re.search(r'(?:pub\s+)?fn\s+field\s*\(',raw)
        body=''
        if code:
            fragment=raw[code.start():].split('```')[0]
            depth=0
            for i,c in enumerate(fragment):
                if c=='{':depth+=1
                if c=='}':
                    depth-=1
                    if depth==0:body=fragment[:i+1];break
        print('Sample',seed,'tokens',out.shape[1]-token.shape[1],flush=True)
        yield seed,hashlib.sha256(raw.encode()).hexdigest()[:16],body

def evaluate(samples):
    original=Path('engine/src/functions/scalar/string.rs').read_text()
    i=original.index('        if n <= 0 {',original.index('impl ScalarFunction for SplitPartFunction'))
    j=original.index('\n    }\n\n    fn clone_box',i)
    Path('engine/src/bin/orvil_public.rs').write_text(DRIVER)
    img=sp.check_output(['docker','image','inspect','-f','{{.Id}}','rust:1-bookworm'],text=True).strip()
    assert img.startswith('sha256:')
    print('Rust image',img,flush=True)
    # Only the unmodified, pinned public source is present when fetching packages.
    sp.run(['docker','run','--rm','-v',str(Path('engine').resolve())+':/source:ro','-v','orvil_deps:/usr/local/cargo/registry','-w','/source',img,'cargo','fetch','--locked','--quiet'],check=True)
    base=['docker','run','--rm','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--network=none','--memory=6g','--pids-limit=180','--cpus=3',f'--user={os.getuid()}:{os.getgid()}','--tmpfs','/tmp:rw,exec,size=1g,mode=1777','-e','HOME=/tmp']
    # The model sees only the prompt. Output is never interpreted by a host shell.
    build=['cargo','build','--frozen','-j','3','--no-default-features','--bin','orvil_public']
    with tempfile.TemporaryDirectory(dir='.') as tmp:
        target=Path(tmp).resolve()
        target.chmod(0o700)
        cmd=base+['-v',str(Path('engine').resolve())+':/src:ro','-v','orvil_deps:/usr/local/cargo/registry:ro','-v',str(target)+':/target','-w','/src','-e','STOOLAP_GIT_COMMIT='+REV,'-e','CARGO_PROFILE_DEV_DEBUG=0','-e','CARGO_TARGET_DIR=/target',img]
        def compile_engine():
            result=sp.run(cmd+build,stdout=sp.DEVNULL,stderr=sp.PIPE,timeout=840)
            if result.returncode in (125,126,127,137):raise RuntimeError('Container unavailable')
            return result
        clean=compile_engine()
        if clean.returncode:raise RuntimeError(clean.stderr.decode(errors='replace')[-900:])
        binary=target/'debug/orvil_public'
        def check(s,d,n):
            index='(-9223372036854775807 - 1)' if n==-2**63 else str(n)
            sql=f"SELECT SPLIT_PART('{s}','{d}',{index})"
            run=base+['-v',str(binary)+':/probe:ro',img,'/probe',sql]
            try:r=sp.run(run,stdout=sp.PIPE,stderr=sp.DEVNULL,timeout=10)
            except sp.TimeoutExpired:return 'timeout'
            if r.returncode in (125,126,127,137):raise RuntimeError('Probe infrastructure error')
            if r.returncode:return 'runtime'
            return r.stdout.decode(errors='replace').removesuffix('\n')
        if check(*CASES[0][:3])!='Vleft' or check(*CASES[2][:3])!='E':raise RuntimeError('Baseline mismatch')
        print('Pinned database baseline confirmed.',flush=True)
        for seed,signature,body in samples:
            row={'seed':seed,'generation':signature,'state':'format review'}
            if body:
                adapter='\n        match field(s.as_str(), delimiter.as_str(), n) {\n            Some(v) => Ok(Value::Text(SmartString::from(v.as_str()))),\n            None => Err(Error::invalid_argument("SPLIT_PART position is invalid")),\n        }'
                Path('engine/src/functions/scalar/string.rs').write_text(original[:i]+'        '+body+adapter+original[j:])
                result=compile_engine()
                if result.returncode:
                    errors=re.findall(r'error\[(E[0-9]{4})\]',result.stderr.decode(errors='ignore'))
                    row.update(state='compile review',errors=sorted(set(errors)))
                else:
                    first=[check(s,d,n) for s,d,n,_ in CASES]
                    again=[check(s,d,n) for s,d,n,_ in CASES]
                    expected=['E' if v is None else 'V'+v for _,_,_,v in CASES]
                    if first!=again or any(x in ('timeout','runtime') for x in first):row.update(state='runtime review')
                    else:row.update(state='public replay',passed=sum(a==b for a,b in zip(first,expected)),total=len(CASES),misses=[k+1 for k,(a,b) in enumerate(zip(first,expected)) if a!=b])
            print(json.dumps(row),flush=True)
            yield row
if __name__=='__main__':
    revision=fetch()
    samples=list(generate())
    assert len(samples)==4
    rows=list(evaluate(samples))
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
        print('## Public SQL smoke test\n',MODEL,revision,'\n\nFour seeded generations. Public probes only. Scores exclude compile and runtime reviews. This run cannot qualify a task for release.\n\nSeed | Output ID | State | SQL checks\n--- | --- | --- | ---',file=out)
        for r in rows: print(r['seed'],r['generation'],r['state'],str(r.get('passed','–'))+' / '+str(r.get('total','–')),sep=' | ',file=out)

