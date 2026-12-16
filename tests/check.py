"""Offline checks for the kit. Does not build the app or download anything."""
import json,os,re,sqlite3,subprocess,sys,xml.etree.ElementTree as ET
from pathlib import Path
if not __debug__:sys.exit('Use without -O')
root=Path(__file__).resolve().parents[1]
os.chdir(root)
main=Path('android/app/src/main')
src=main/'java/dev/duty/local'
scripts=Path('scripts')
read=lambda f:f.read_text(encoding='utf8')
def run(*args):
    subprocess.run(args,cwd=root,check=True)
for py in list(scripts.glob('*.py'))+list(Path('tests').glob('*.py')):
    compile(read(py),str(py),'exec')
for xml in main.rglob('*.xml'):ET.parse(xml)
manifest=ET.parse(main/'AndroidManifest.xml').getroot()
a='{http://schemas.android.com/apk/res/android}'
assert not any(e.get(a+'name') for e in manifest if 'uses-permission' in e.tag)
assert manifest.find('application').get(a+'allowBackup')=='false'
assert manifest.find('application/activity').get(a+'name')=='.MainActivity'
print('PASS scripts parse, XML, source manifest. Merged manifest still to check.',flush=True)
config=read(Path('android/app/build.gradle.kts'))
model=read(src/'ModelFile.java')
br=read(src/'DutyBrain.kt')
assert 'automaticToolCalling = false' in br and 'tools = emptyList()' in br
assert 'com.google.ai.edge.litertlm:litertlm-android:0.16.1' in config
assert 'WebView' not in ''.join(read(f) for f in src.iterdir())
for f in [model,read(scripts/'deploy.py'),read(scripts/'fetch_model.py')]:
    assert '2481831936' in f.replace('_','') and '3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415' in f
for desc in ['prompt','send','ready','new','user','assistant','error','missing']:
    assert '"duty_'+desc+'"' in read(src/'MainActivity.kt')
for script in ["start.ps1","setup-windows.ps1"]:
    setup=read(scripts/script)
    assert "[switch]$PrivateSdk" in setup and "[switch]$AndroidTermsAccepted" in setup
    assert setup.isascii()
probe=read(Path("android/app/src/androidTest/java/dev/duty/local/RussianProbe.kt"))
trial=read(scripts/"trial.py")
assert "DUTY_RUSSIAN_OK" in probe and "DUTY_RUSSIAN_OK" in trial and 'ask("coffee"' in probe and 'ask("short"' in probe
assert "dev.duty.local.RussianProbe" in config and "dev.duty.local.test/dev.duty.local.RussianProbe" in trial
assert 'model.litertlm' in model and "files/model.litertlm" in read(scripts/"deploy.py")
assert 'ee5aff3ceb300961612fa38b314dd4ff8dfabea0' in read(scripts/"fetch_model.py")
print('PASS model constants, offline engine declaration and native UI test identifiers.',flush=True)
# Exercise the production SQL literals on a file-backed temporary SQLite database.
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    dbfile=Path(tmp)/'duty.db'
    sql=read(src/'ChatStore.kt')
    statements=re.findall(r'(?:execSQL|rawQuery)\("([^"]+)"',sql)
    pick=lambda substring:next(x for x in statements if substring in x)
    c=sqlite3.connect(dbfile)
    c.execute('PRAGMA foreign_keys=ON')
    for s in statements:
        if s.startswith('CREATE '):c.execute(s)
    c.execute("insert into chats(title) values('Проба')")
    c.execute(pick('INSERT OR REPLACE'),(1,))
    c.execute("insert into turns(chat,question,answer,state) values(1,'Вопрос','Ответ','done')")
    c.execute("insert into turns(chat,question,state) values(1,'Ещё','pending')")
    c.commit();c.close()
    c=sqlite3.connect(dbfile);c.execute('PRAGMA foreign_keys=ON')
    c.execute(pick('UPDATE turns'))
    assert c.execute(pick('SELECT chat FROM current_chat')).fetchone()==(1,)
    rows=c.execute(pick('SELECT id,question,answer,state'),(1,)).fetchall()
    assert rows==[(2,'Ещё',None,'interrupted'),(1,'Вопрос','Ответ','done')]
    c.execute('DELETE FROM chats WHERE id=1')
    assert not c.execute('SELECT id FROM turns').fetchall()
    c.close()
print('PASS extracted SQL on temporary desktop SQLite file, reopen, interrupted turn, cascading delete.',flush=True)
for name in ['fetch_model','avd','acceptance']:
    run(sys.executable,'-B','-I','scripts/'+name+'.py','--self-test')
run(sys.executable,'-I','-B','tests/acceptance_simulation.py')
run('java','-Dfile.encoding=UTF-8','tests/VerifyModel.java')
print('PASS local preparation tests. NO APK BUILD, DEVICE OR MODEL INFERENCE.',flush=True)
