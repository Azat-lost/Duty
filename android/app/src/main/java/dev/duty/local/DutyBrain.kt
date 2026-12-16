package dev.duty.local

import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.Conversation
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.Message
import com.google.ai.edge.litertlm.MessageCallback
import com.google.ai.edge.litertlm.ThinkingConfig
import java.io.File
import java.util.concurrent.CancellationException
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/** LiteRT-LM 0.16.1. Serialize open, answer and close on one worker. Only cancel is cross-thread. */
class DutyBrain : AutoCloseable {
    private var engine: Engine? = null
    @Volatile private var active: AtomicBoolean? = null
    // Never free a native handle while a stalled callback may still be using it.
    private var stalled: Conversation? = null
    private val restart = "Движок не завершил запрос. Полностью закройте приложение и откройте снова."

    fun open(model: File, cache: File) {
        check(stalled == null) { restart }
        require(model.isFile && model.length() > 0) { "Файл модели не найден." }
        require(cache.isDirectory || cache.mkdirs()) { "Не удалось создать каталог кеша." }
        close()
        val next = Engine(EngineConfig(
            modelPath = model.absolutePath,
            backend = Backend.CPU(),
            maxNumTokens = 4096,
            cacheDir = cache.absolutePath
        ))
        next.initialize()
        engine = next
    }

    fun cancel() { active?.set(true) }

    /** The current prompt is separate. Keep only a contiguous suffix of complete turns. */
    private fun recent(history: List<Pair<Boolean, String>>): List<Message> {
        var start = history.size
        var remaining = 900
        while (start >= 2 && history.size - start < 12) {
            val user = history[start - 2]
            val reply = history[start - 1]
            if (!user.first || reply.first || user.second.isBlank() || reply.second.isBlank()) break
            remaining -= user.second.length + reply.second.length
            if (remaining < 0) break
            start -= 2
        }
        return history.subList(start, history.size).map { (user, text) ->
            if (user) Message.user(text) else Message.model(text)
        }
    }

    fun answer(history: List<Pair<Boolean, String>>, prompt: String, emit: (String) -> Unit) =
        answer(history, prompt, emit, shouldStop = { false })

    fun answer(
        history: List<Pair<Boolean, String>>,
        prompt: String,
        emit: (String) -> Unit,
        shouldStop: () -> Boolean
    ): String {
        require(prompt.isNotBlank() && prompt.length <= 1800) { "Введите от 1 до 1800 символов." }
        check(stalled == null) { restart }
        val ready = checkNotNull(engine) { "Сначала загрузите модель." }
        val stop = AtomicBoolean()
        active = stop
        try {
            if (shouldStop()) throw CancellationException()
            val session = ready.createConversation(ConversationConfig(
                systemInstruction = Contents.of(
                    "Ты Duty, локальный помощник. Отвечай кратко, по умолчанию на русском. " +
                    "Есть только этот чат. Не утверждай, что совершил действия вне него."
                ),
                initialMessages = recent(history),
                tools = emptyList(),
                automaticToolCalling = false,
                maxOutputToken = 512,
                thinkingConfig = ThinkingConfig(enableThinking = false)
            ))
            try {
                if (stop.get() || shouldStop()) throw CancellationException()
                val events = LinkedBlockingQueue<Result<Message?>>()
                session.sendMessageAsync(prompt, object : MessageCallback {
                    override fun onMessage(message: Message) { events.add(Result.success(message)) }
                    override fun onDone() { events.add(Result.success(null)) }
                    override fun onError(throwable: Throwable) { events.add(Result.failure(throwable)) }
                })
                val answer = StringBuilder()
                var abort: Throwable? = null
                var lastEvent = System.nanoTime()
                var abortStarted = lastEvent
                while (true) {
                    val now = System.nanoTime()
                    if (abort == null) {
                        if (stop.get() || shouldStop()) abort = CancellationException()
                        else if (now - lastEvent > TimeUnit.MINUTES.toNanos(5)) {
                            abort = IllegalStateException("Модель не отвечает больше пяти минут.")
                        }
                        if (abort != null) {
                            abortStarted = now
                            try {
                                session.cancelProcess()
                            } catch (error: Exception) {
                                abort.addSuppressed(error)
                            }
                        }
                    } else if (now - abortStarted > TimeUnit.SECONDS.toNanos(20)) {
                        stalled = session
                        throw IllegalStateException(restart, abort)
                    }
                    val event = try {
                        events.poll(100, TimeUnit.MILLISECONDS)
                    } catch (_: InterruptedException) {
                        stop.set(true)
                        continue
                    } ?: continue
                    lastEvent = System.nanoTime()
                    val piece = event.getOrNull()
                    if (piece == null) {
                        abort?.let { throw it }
                        if (stop.get() || shouldStop()) throw CancellationException()
                        event.exceptionOrNull()?.let { throw it }
                        break
                    }
                    if (abort != null) continue
                    try {
                        check(piece.toolCalls.isEmpty()) { "Вызов внешних инструментов запрещён." }
                        val text = piece.contents.toString()
                        if (text.isNotEmpty()) emit(answer.append(text).toString())
                    } catch (error: Exception) {
                        // Drain the terminal event before releasing the native conversation.
                        abort = error
                        abortStarted = System.nanoTime()
                        runCatching { session.cancelProcess() }
                    }
                }
                return answer.toString().trim().also { check(it.isNotEmpty()) { "Модель вернула пустой ответ." } }
            } finally {
                if (stalled == null) session.close()
            }
        } finally {
            active = null
        }
    }

    override fun close() {
        if (stalled != null) return
        val old = engine
        engine = null
        old?.close()
    }
}
