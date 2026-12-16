"""From the kit root, on a dedicated test target. Does not configure licenses or choose devices."""
from pathlib import Path
import argparse, datetime, hashlib, json, secrets, re, shutil, subprocess as sp, sys
ROOT=Path(__file__).resolve().parents[1]
PKG='dev.duty.local'
APK=ROOT/'android/app/build/outputs/apk/debug/app-debug.apk'
PROBE=ROOT/'android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk'
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):h.update(b)
    return h.hexdigest()

def checked(cmd,timeout):
    return sp.run(cmd,check=True,cwd=ROOT,timeout=timeout,capture_output=True).stdout.decode('utf8','replace').strip()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial',required=True)
    p.add_argument('--adb',default='adb')
    p.add_argument('--synthetic-only',action='store_true',required=True)
    p.add_argument('--update-duty',action='store_true')
    p.add_argument('--app-offline-only',action='store_true')
    p.add_argument('--test-device',action='store_true',help='Dedicated physical test device, airplane mode set by the owner')
    a=p.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.:-]+',a.serial):p.error('invalid serial')
    now=datetime.datetime.now(datetime.timezone.utc)
    out=ROOT/'run'/('test-'+now.strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(3))
    out.mkdir(exist_ok=False,parents=True)
    print('EVIDENCE',out,flush=True)
    def adb(*args,timeout=45):return checked([a.adb,'-s',a.serial,*args],timeout)
    def py(script,*args):sp.run([sys.executable,'-I','scripts/'+script+'.py',*map(str,args)],cwd=ROOT,check=True)
    params=['--serial',a.serial,'--adb',a.adb,'--synthetic-only']
    if a.test_device:params+=['--test-device']
    py('deploy',*params,*(['--update-duty'] if a.update_duty else []))
    if not a.test_device:
        name=adb('emu','avd','name').splitlines()[0]
        if not re.fullmatch(r'Duty(?:35|36)_[a-f0-9]{10}',name):raise RuntimeError('Unexpected AVD identity')
        if not a.app_offline_only:
            for command in ['cmd connectivity airplane-mode enable','svc wifi disable','svc data disable']:
                adb('shell',command)
        adb('shell','wm dismiss-keyguard')
    py('acceptance',*params,'--out',out/'conversation',*(['--app-offline-only'] if a.app_offline_only else []))
    record=json.loads((out/'conversation/result.json').read_text(encoding='utf8'))
    if record['status'] not in ['PASS_APP_ONLY','PASS_AIRPLANE_CHECKPOINTS']:raise ValueError('No conversation evidence')
    # Separate synthetic Russian input; no test hook is shipped in the application.
    reply=adb('shell','am','instrument','-w','-e','synthetic','yes',
              'dev.duty.local.test/dev.duty.local.RussianProbe',timeout=3000)
    (out/'russian.txt').write_text(reply+'\n',encoding='utf8')
    if not re.search(r'^INSTRUMENTATION_RESULT: result=DUTY_RUSSIAN_OK\s*$',reply,re.M) or not re.search(r'^INSTRUMENTATION_CODE: -1\s*$',reply,re.M):
        raise ValueError('Russian probe failed. Inspect russian.txt in the current test folder.')
    state=adb('shell','dumpsys package '+PKG)
    if 'Package ['+PKG+']' not in state or 'android.permission.INTERNET' in state:raise ValueError('Permission gate failed')
    if not a.app_offline_only:
        air=adb('shell','settings get global airplane_mode_on')
        net=adb('shell','dumpsys connectivity')
        if air!='1' or not re.search(r'^\s*Active default network:\s*(none|null)\s*$',net,re.M|re.I):
            raise ValueError('Missing final airplane check')
    result={'chat':record['status'],'russian':'DUTY_RUSSIAN_OK','device_kind':'test-device' if a.test_device else 'AVD',
            'abi':adb('shell','getprop ro.product.cpu.abi'),'sdk':adb('shell','getprop ro.build.version.sdk'),
            'model_sha256':sha(ROOT/'models/gemma-4-E2B-it.litertlm'),'apk_sha256':sha(APK),'probe_sha256':sha(PROBE),'timestamp':now.isoformat()}
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    dest=ROOT/'dist'/out.name
    dest.mkdir(parents=True,exist_ok=False)
    copy=dest/'Duty-0.1-debug.apk'
    shutil.copyfile(APK,copy)
    if sha(copy)!=result['apk_sha256']:raise IOError('Copied APK differs')
    (dest/'Duty-0.1-debug.apk.sha256').write_text(result['apk_sha256']+'  '+copy.name+'\n',encoding='ascii')
    shutil.copytree(out,dest/'evidence')
    print('DEVICE CHECKS',record['status'],'AND RUSSIAN PROBE COMPLETE. Inspect quality and evidence manually.',dest)
    adb('shell','am start -W -n dev.duty.local/.MainActivity',timeout=90)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,sp.SubprocessError,RuntimeError) as e:
        if isinstance(e,sp.CalledProcessError) and e.stderr:print(e.stderr.decode('utf8','replace')[-350:],file=sys.stderr)
        sys.exit('Incomplete device trial: '+str(e))
