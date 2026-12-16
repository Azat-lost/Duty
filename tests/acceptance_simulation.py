import importlib.util,pathlib,random,re,tempfile,xml.etree.ElementTree as et,json,sys
from types import SimpleNamespace
target=pathlib.Path(__file__).resolve().parents[1]/"scripts/acceptance.py"
spec=importlib.util.spec_from_file_location("acceptance",target); a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def refuse(f,*args):
 try:f(*args)
 except a.Failure:return
 raise AssertionError((f,args))
package='Package [dev.duty.local] (4291)\n codePath=/test/'
a.inspect_package(package)
refuse(a.inspect_package,package+'\nandroid.permission.INTERNET: granted=true')
refuse(a.inspect_package,'Package [dev.duty.local.test] (4291)\n codePath=/test/')
a.inspect_airplane('1',' Active default network: none\nCurrent network preferences:')
for value in ['010','ethernet','1','','none connected']:refuse(a.inspect_airplane,'1','Active default network: '+value)
refuse(a.inspect_airplane,'0','Active default network: none')
print('PASS package and airplane checks incl. INTERNET, active Ethernet, incomplete output')
class Fake(a.Test):
 def __init__(self,n,weak=False):
  super().__init__(SimpleNamespace(app_offline_only=weak,out=pathlib.Path(n),timeout=5,serial='emulator-5454',test_device=False))
  self.prompt="";self.user="previous chat"; self.answer="previous chat";self.code=None;self.loaded=False;self.needs_load=False
 def xml(self):
  root=et.Element('hierarchy')
  def add(name,x,text='',p=a.PKG):
   et.SubElement(root,'node',{'package':p,'content-desc':'duty_'+name,'enabled':'true','bounds':f'[0,{x}][300,{x+40}]','text':text})
  add("prompt",230,self.prompt);add("send",300);add("new",70)
  if self.needs_load:add("load",5)
  else:add("ready",5)
  if self.user:add("user",120,self.user)
  if self.answer:add("assistant",175,self.answer)
  add("user",100,"unexpected external text",'foreign')
  return et.tostring(root)
 def adb(self,*args,allow_error=False,timeout=35):
  c=' '.join(args)
  if c=='get-state':return b'device'
  if c=='shell getprop ro.kernel.qemu':return b'1'
  if c=='shell dumpsys package '+a.PKG:return package.encode()
  if c=='shell settings get global airplane_mode_on':return b'1'
  if c=='shell dumpsys connectivity':return b'Active default network: none'
  if c.startswith('shell am start'):return b'Status: ok'
  if c=='shell dumpsys window windows':return b'mCurrentFocus=Window{21f33 u0 dev.duty.local/dev.duty.local.MainActivity}'
  if c.startswith('shell uiautomator dump '):return b'Success'
  if c=='exec-out cat '+self.dump_path:return self.xml()
  if c=='shell rm -f '+self.dump_path:return b''
  if c.startswith('shell input tap '):
   y=int(args[-1])
   if y==90:self.user='';self.answer=''
   elif y==320:
    self.user=self.prompt; self.prompt=''
    num=re.search(r'\d+$',self.user)[0]
    if self.code: self.answer=f'Привет! Коды {self.code} и {num}'
    else:self.code=num;self.answer='Привет! Код '+num
   elif y==25:self.needs_load=False
   else:assert y==250
   return b''
  if c.startswith('shell input text '):
   self.prompt=args[-1].replace('%s',' ');return b''
  if c=='exec-out screencap -p':return a.PNG+b'dummyIEND'
  if c.startswith('shell am force-stop '):self.needs_load=True;return b''
  if c.startswith('shell pidof '):return b''
  raise AssertionError(args)
a.time.sleep=lambda s:None
for weak in (False,True):
 with tempfile.TemporaryDirectory() as n:
  x=Fake(n,weak);x.run()
  assert len(list(x.a.out.glob('*.png')))==len(list(x.a.out.glob('*.xml')))==3
  assert all('unexpected' not in p.read_text() for p in x.a.out.glob('*.xml'))
  assert all('previous chat' not in p.read_text() for p in x.a.out.glob('*.xml'))
  assert x.result['scope']==('APP_NO_INTERNET_ONLY' if weak else 'AIRPLANE_AT_CHECKPOINTS')
  v=a.select(x.xml());v['assistant']['text']='Привет! Коды 0'
  refuse(a.check_answer,v,x.user,[x.code])
  v['assistant']['text']='Hello '+x.code
  refuse(a.check_answer,v,x.user,[x.code])
  v['assistant']['text']='Привет! Код 0'+x.code
  refuse(a.check_answer,v,x.user,[x.code])
  print('PASS synthetic two-turn conversation, context, restart, XML package filtering, evidence, marker matching',x.result['scope'])
print('Synthetic adb responses only. No device/emulator was tested.')
