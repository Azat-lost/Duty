package dev.duty.local

import android.app.Activity
import android.app.Instrumentation
import android.content.Intent
import android.os.Bundle
import android.os.SystemClock
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.TextView
import java.security.SecureRandom

// Separate test APK. Exercise the actual editor and button on the main thread.
class RussianProbe : Instrumentation() {
    override fun onCreate(arguments: Bundle?) {
        super.onCreate(arguments)
        if (arguments?.getString("synthetic") != "yes") {
            finish(Activity.RESULT_CANCELED, Bundle().apply {
                putString("result", "Dedicated synthetic target required")
            })
            return
        }
        start()
    }
    private fun find(root: View, key: String): View? {
        if (root.contentDescription?.toString() == key && root.isShown) return root
        if (root is ViewGroup) for (i in 0 until root.childCount) {
            val node = find(root.getChildAt(i), key)
            if (node != null) return node
        }
        return null
    }
    private fun waitFor(test: () -> Boolean) {
        val until = SystemClock.elapsedRealtime() + 600000L
        while (SystemClock.elapsedRealtime() < until) {
            var result = false
            var caught: Throwable? = null
            runOnMainSync {
                try { result = test() } catch (t: Throwable) { caught = t }
            }
            caught?.let { throw it }
            if (result) return
            SystemClock.sleep(250)
        }
        error("timeout")
    }
    override fun onStart() {
        val result = Bundle()
        try {
            val intent = Intent().setClassName(targetContext.packageName,"dev.duty.local.MainActivity")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            val activity = startActivitySync(intent)
            fun node(s: String) = find(activity.window.decorView, "duty_" + s)
            fun fresh() {
                waitFor {
                    check(node("missing") == null) { "model missing" }
                    check(node("error") == null) { "engine or previous inference failed" }
                    node("ready") != null && node("new")?.performClick() == true
                }
                waitFor { node("ready") != null && node("user") == null }
                runOnMainSync {
                    check(node("send")?.isEnabled == false) { "empty send is enabled" }
                }
            }
            fun ask(label: String, prompt: String): String {
                result.putString(label+"_question", prompt)
                val start = SystemClock.elapsedRealtime()
                waitFor {
                    if (node("ready") == null) return@waitFor false
                    (node("prompt") as EditText).setText(prompt)
                    val send = checkNotNull(node("send"))
                    check(send.isEnabled && send.performClick())
                    true
                }
                var text = ""
                waitFor {
                    check(node("error") == null) { "inference failed" }
                    if (node("ready") == null ||
                        (node("user") as? TextView)?.text?.toString() != prompt) return@waitFor false
                    text = (node("assistant") as? TextView)?.text?.toString().orEmpty()
                    text.isNotBlank()
                }
                result.putLong(label+"_elapsed_ms", SystemClock.elapsedRealtime()-start)
                result.putString(label+"_answer", text.take(1200))
                check(Regex("[а-яА-ЯёЁ]{3,}").containsMatchIn(text) && !text.contains(prompt)) { "check answer" }
                return text
            }
            fresh()
            val token = (SecureRandom().nextInt(80000) + 10000).toString()
            val first = ask("marker", "Придумай короткое приветствие на русском языке. В конце напиши код $token")
            check(Regex("(?<![0-9])$token(?![0-9])").containsMatchIn(first)) { "wrong marker" }
            fresh()
            ask("coffee", "Придумай название для кофейни у реки из четырёх слов и кратко объясни выбор.")
            ask("short", "Сократи его до двух слов. Напиши только новое название.")
            // A human or Codex must check that the two outputs make sense together.
            result.putString("review", "Inspect coffee_answer and short_answer for meaning.")
            result.putString("result", "DUTY_RUSSIAN_OK")
            finish(Activity.RESULT_OK, result)
        } catch (t: Throwable) {
            result.putString("result", "FAIL " + t.javaClass.simpleName + " " + t.message?.take(100))
            finish(Activity.RESULT_CANCELED, result)
        }
    }
}
