"""Provision a new, dedicated test target. Use Python 3.10+ and a verified debug APK."""
import argparse, hashlib, os, re, secrets, subprocess as sp, sys, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
APK = ROOT / 'android/app/build/outputs/apk/debug/app-debug.apk'
PROBE = ROOT / 'android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk'
MODEL = ROOT / 'models/gemma-4-E2B-it.litertlm'
SIZE = 2481831936
SHA = '3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415'
PKG = 'dev.duty.local'

def need(flag, detail):
    if not flag: raise ValueError(detail)

def check_apk(apk,abi):
    with zipfile.ZipFile(apk) as z:
        names=z.namelist()
        need('classes.dex' in names and 'AndroidManifest.xml' in names, 'Not a standalone APK')
        need(f'lib/{abi}/liblitertlm_jni.so' in names, 'LiteRT-LM JNI missing for '+abi)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--adb',default='adb')
    p.add_argument('--serial',required=True)
    p.add_argument('--apk',type=Path,default=APK)
    p.add_argument('--probe',type=Path,default=PROBE)
    p.add_argument('--model',type=Path,default=MODEL)
    p.add_argument('--synthetic-only',action='store_true',required=True)
    p.add_argument('--test-device',action='store_true',help='Specifically authorized physical test device')
    p.add_argument('--update-duty',action='store_true',help='Update same-signed previous build on the dedicated test device only')
    p.add_argument('--no-probe',action='store_true',help='Do not install optional test package')
    args=p.parse_args()
    need(re.fullmatch('[A-Za-z0-9_.:-]+',args.serial),'Unexpected serial')
    def adb(*cmd,timeout=120,source=None):
        r=sp.run([args.adb,'-s',args.serial,*map(str,cmd)],stdin=source if source else sp.DEVNULL,
                 stdout=sp.PIPE,stderr=sp.PIPE,timeout=timeout)
        if r.returncode: raise ValueError('adb failed: '+(r.stdout+r.stderr).decode(errors='replace')[-500:])
        return r.stdout.decode(errors='replace').strip()
    def sh(cmd):return adb('shell',cmd)
    need(adb('get-state')=='device','Device not ready')
    virtual=sh('getprop ro.kernel.qemu')=='1' or sh('getprop ro.boot.qemu')=='1'
    if virtual:
        need(re.fullmatch(r'emulator-\d+',args.serial),'Specify the serial of the new Duty emulator')
        name=adb('emu','avd','name').splitlines()[0].strip()
        need(re.fullmatch(r'Duty(?:35|36)_[a-f0-9]{10}',name),'Expected the isolated AVD created by avd.py')
    else: need(args.test_device,'Explicit permission for a dedicated physical test device is required')
    abi=sh('getprop ro.product.cpu.abi')
    need(abi in ('x86_64','arm64-v8a'),'Only x86_64 and arm64-v8a are supported for this test')
    need(int(sh('getprop ro.build.version.sdk'))>=31,'Android 12+ required')
    check_apk(args.apk,abi)
    need(args.no_probe or args.probe.is_file(),'Missing Android test APK')
    need(args.model.is_file() and not args.model.is_symlink() and args.model.stat().st_size==SIZE,'Incomplete model')
    digest=hashlib.sha256()
    with args.model.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):digest.update(b)
    need(digest.hexdigest()==SHA,'Model digest mismatch')
    listed=set(sh('pm list packages '+PKG).splitlines())
    jobs=[(PKG,args.apk)]
    if not args.no_probe:jobs.append((PKG+'.test',args.probe))
    for name,_ in jobs:
        need(args.update_duty or 'package:'+name not in listed,'Package exists. Preserve it, check origin and target before --update-duty.')
    for name,path in jobs:
        msg=adb('install',*(['-r'] if args.update_duty else []),'-t',path,timeout=300)
        need('Success' in msg,'Install failed: '+msg[-200:])
        need(sh('pm path '+name).startswith('package:'),'Package missing')
        print('Installed',name,flush=True)
    package=sh('dumpsys package '+PKG)
    need('Package ['+PKG+']' in package and 'android.permission.INTERNET' not in package,'No proof of offline manifest')
    sh('am force-stop '+PKG)
    def private(cmd,**kw):
        need("'" not in cmd,'Unexpected quote')
        return adb('shell','-T',"run-as "+PKG+" sh -c '"+cmd+"'",**kw)
    dest='files/model.litertlm'
    current=private('if [ -f '+dest+' ]; then sha256sum '+dest+'; fi',timeout=240)
    if current:
        need(current.split()[0]==SHA,'Existing model differs. Do not overwrite.')
    else:
        temp='files/import_'+secrets.token_hex(12)
        print('Streaming verified model to app-private directory...',flush=True)
        try:
            with args.model.open('rb') as f:
                private('mkdir -p files && umask 077 && cat > '+temp,source=f,timeout=1200)
            got=private('sha256sum '+temp,timeout=240)
            need(got and got.split()[0]==SHA,'Target hash mismatch')
            private('test ! -e '+dest+' && mv '+temp+' '+dest)
        finally:
            private('rm -f '+temp)
    print('Verified',SHA,abi,'Ready for acceptance. Inference has not been tested yet.')

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,sp.SubprocessError,zipfile.BadZipFile) as error:
        sys.exit(str(error))
