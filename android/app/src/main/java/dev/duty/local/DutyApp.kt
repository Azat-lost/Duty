package dev.duty.local

import android.app.Application
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.io.File
import java.io.IOException
import java.util.concurrent.CancellationException
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

enum class Phase { INIT, MISSING, LOADING, READY, WRITING, SWITCHING, FAILED }

class DutyApp : Application() {
    private val worker = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())
    private val store by lazy { ChatStore(this) }
    private val brain by lazy { DutyBrain() }
    private val cancelFlag=AtomicBoolean()
    private var workerChat = 0L
    @Volatile private var engineReady=false
    var phase = Phase.INIT
        private set
    var notice = "Открываю историю…"
        private set
    var turns: List<Turn> = emptyList()
        private set
    var threads: List<ThreadInfo> = emptyList()
        private set
    var currentId = 0L
        private set
    var partial = ""
        private set
    var listener: (() -> Unit)? = null
    private fun signal(next:Phase, msg:String) {
        phase=next;notice=msg;listener?.invoke()
    }
    private fun snapshot(next:Phase, msg:String) {
        val rows=store.turns(workerChat)
        val all=store.chats()
        val id=workerChat
        ui.post {
            turns=rows;threads=all;currentId=id;partial=""
            signal(next,msg)
        }
    }
    private fun submit(block:()->Unit) {
        worker.execute {
            try { block() }
            catch(t: Throwable){
                if(t is ThreadDeath) throw t
                Log.e("DutyLocal","Failure: "+t.javaClass.simpleName)
                val msg = when(t) {
                    is IOException -> "Проверьте файл Gemma 4 E2B, его размер и свободное место."
                    is LinkageError -> "На этом устройстве не загрузилась нативная библиотека. Проверьте ABI и сборку."
                    is OutOfMemoryError -> "Не хватает оперативной памяти. Закройте другие приложения и перезапустите Duty."
                    else -> "Не удалось запустить Duty. Проверьте модель и устройство. Код "+t.javaClass.simpleName
                }
                ui.post { signal(Phase.FAILED,msg) }
            }
        }
    }
    override fun onCreate() {
        super.onCreate()
        submit { startEngine(null) }
    }
    private fun startEngine(source: Uri?) {
        workerChat=store.resume()
        val f=File(filesDir,ModelFile.FILE)
        if(source==null && !f.isFile){
            snapshot(Phase.MISSING,"Добавьте модель, чтобы начать чат.")
            return
        }
        if(engineReady){brain.close();engineReady=false}
        snapshot(Phase.LOADING,"Проверяю файл…")
        val report=ModelFile.Progress { p ->
            val prefix=if(source==null) "Проверяю" else "Копирую и проверяю"
            ui.post { signal(Phase.LOADING,"$prefix · $p%") }
        }
        if(source==null) ModelFile.check(f,report)
        else {
            val stream=contentResolver.openInputStream(source) ?: throw IOException()
            stream.use { ModelFile.install(filesDir,it,report) }
        }
        ui.post { signal(Phase.LOADING,"Загружаю Gemma 4 E2B…") }
        brain.open(f,cacheDir)
        engineReady=true
        snapshot(Phase.READY,"На устройстве")
    }
    fun load(uri:Uri?) {
        if (phase!=Phase.MISSING && phase!=Phase.FAILED) return
        signal(Phase.LOADING,"Открываю модель…")
        submit { startEngine(uri) }
    }
    fun select(id:Long,remove:Boolean=false) {
        if(phase!=Phase.READY) return
        signal(Phase.SWITCHING,"Открываю чат…")
        submit {
            when {
                remove -> store.remove(workerChat)
                id==0L -> store.clearSelection()
                else -> store.select(id)
            }
            workerChat=if(remove) 0L else id
            snapshot(Phase.READY,"На устройстве")
        }
    }
    fun stop(){
        if(phase==Phase.WRITING){
            cancelFlag.set(true)
            if(engineReady) brain.cancel()
            signal(Phase.WRITING,"Останавливаю…")
        }
    }
    fun send(text:String) {
        if(phase!=Phase.READY || text.isBlank() || text.length>1800) return
        cancelFlag.set(false)
        signal(Phase.WRITING,"Отвечаю…")
        submit {
            val history=store.turns(workerChat).filter { it.state=="done" && !it.answer.isNullOrBlank() }
                .takeLast(6).flatMap { listOf(true to it.question,false to it.answer.orEmpty()) }
            val (chat,id)=store.begin(workerChat,text)
            workerChat=chat
            snapshot(Phase.WRITING,"Отвечаю…")
            var lastUpdate=0L
            val result=try {
                brain.answer(history,text,emit={ s ->
                    val now=android.os.SystemClock.uptimeMillis()
                    if(now-lastUpdate>=60){
                        lastUpdate=now
                        ui.post { partial=s;listener?.invoke() }
                    }
                },shouldStop={cancelFlag.get()})
            } catch(_:CancellationException){
                store.finish(id,"cancelled",null)
                snapshot(Phase.READY,"На устройстве")
                return@submit
            } catch(e:Exception){
                Log.e("DutyLocal","Inference: "+e.javaClass.simpleName)
                store.finish(id,"failed",null)
                if(e is IllegalStateException && e.message?.contains("Полностью закройте")==true){
                    snapshot(Phase.FAILED,"Полностью закройте Duty и откройте снова.")
                } else snapshot(Phase.READY,"На устройстве")
                return@submit
            }
            store.finish(id,"done",result)
            snapshot(Phase.READY,"На устройстве")
        }
    }
}
