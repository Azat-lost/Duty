package dev.duty.local

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.text.Editable
import android.text.InputFilter
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.*

class MainActivity : Activity() {
    private val duty get()=application as DutyApp
    private val ink=Color.rgb(26,30,29)
    private val faded=Color.rgb(89,99,96)
    private val mint=Color.rgb(14,96,77)
    private val paper=Color.rgb(252,252,250)
    private val fog=Color.rgb(240,242,239)
    private val full=ViewGroup.LayoutParams.MATCH_PARENT
    private val fit=ViewGroup.LayoutParams.WRAP_CONTENT
    private lateinit var scroll:ScrollView
    private lateinit var feed:LinearLayout
    private lateinit var prompt:EditText
    private lateinit var send:Button
    private lateinit var status:TextView
    private lateinit var composer:LinearLayout
    private lateinit var history:Button
    private lateinit var fresh:Button
    private var streaming:TextView?=null
    private var shown:List<Turn>?=null
    private var panel=""
    private val onUpdate:()->Unit={render()}
    private fun dp(n:Int)=(n*resources.displayMetrics.density+.5f).toInt()
    private fun line(w:Int=full,h:Int=fit,weight:Float=0f)=LinearLayout.LayoutParams(w,h,weight)
    private fun column()=LinearLayout(this).apply{ orientation=LinearLayout.VERTICAL }
    private fun row()=LinearLayout(this).apply{ orientation=LinearLayout.HORIZONTAL;gravity=Gravity.CENTER_VERTICAL }
    private fun pill(color:Int,r:Int,stroke:Boolean=false)=GradientDrawable().apply {
        setColor(color);cornerRadius=dp(r).toFloat()
        if(stroke)setStroke(dp(1),Color.rgb(225,229,225))
    }
    private fun label(s:String,sp:Int,color:Int=ink,bold:Boolean=false)=TextView(this).apply {
        text=s;textSize=sp.toFloat();setTextColor(color)
        if(bold)typeface=Typeface.create("sans-serif-medium",Typeface.NORMAL)
        includeFontPadding=false
        setLineSpacing(dp(3).toFloat(),1f)
    }
    private fun action(s:String,tag:String,perform:()->Unit)=Button(this).apply {
        text=s;isAllCaps=false;contentDescription=tag;textSize=15f
        setTextColor(mint);gravity=Gravity.CENTER
        minWidth=0;minHeight=0;minimumWidth=0;minimumHeight=0
        setPadding(dp(10),0,dp(10),0);background=pill(Color.TRANSPARENT,24)
        stateListAnimator=null;setOnClickListener{perform()}
    }
    override fun onCreate(savedInstanceState:Bundle?) {
        super.onCreate(savedInstanceState)
        if(!BuildConfig.DEBUG)window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        window.setDecorFitsSystemWindows(false)
        val root=column().apply{setBackgroundColor(paper)}
        root.setOnApplyWindowInsetsListener{v,i->
            val b=i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime() or WindowInsets.Type.displayCutout())
            v.setPadding(b.left,b.top,b.right,b.bottom)
            i
        }
        val bar=row().apply{ setPadding(dp(6),dp(4),dp(6),dp(4)) }
        history=action("История","duty_history"){showHistory()}
        fresh=action("＋ Чат","duty_new"){prompt.setText("");duty.select(0L)}
        bar.addView(history,line(0,dp(48),1f))
        val title=column().apply{gravity=Gravity.CENTER}
        title.addView(label("Duty",19,ink,true))
        status=label("",11,mint).apply{gravity=Gravity.CENTER;maxLines=2}
        title.addView(status)
        bar.addView(title,line(0,fit,1.4f))
        bar.addView(fresh,line(0,dp(48),1f))
        root.addView(bar)
        scroll=ScrollView(this).apply { isFillViewport=true;isVerticalScrollBarEnabled=false }
        feed=column().apply{setPadding(dp(18),dp(12),dp(18),dp(12))}
        scroll.addView(feed,FrameLayout.LayoutParams(full,fit))
        scroll.addOnLayoutChangeListener { _,_,top,_,newBottom,_,oldTop,_,oldBottom->
            if(newBottom-top!=oldBottom-oldTop) bottom()
        }
        root.addView(scroll,line(full,0,1f))
        composer=row().apply{
            background=pill(Color.WHITE,26,true)
            setPadding(dp(14),dp(5),dp(5),dp(5));elevation=dp(2).toFloat()
        }
        prompt=EditText(this).apply{
            contentDescription="duty_prompt";hint="Написать Duty";textSize=17f
            setTextColor(ink);setHintTextColor(faded);maxLines=5;minLines=1
            filters=arrayOf(InputFilter.LengthFilter(1800))
            inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES or
                 InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            imeOptions=EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING or EditorInfo.IME_FLAG_NO_EXTRACT_UI
            background=null;setPadding(dp(3),dp(8),dp(8),dp(8))
            setText(savedInstanceState?.getString("draft").orEmpty())
        }
        send=action("↑","duty_send"){submit()}.apply{
            textSize=23f;background=pill(mint,22);setTextColor(Color.WHITE)
        }
        composer.addView(prompt,line(0,fit,1f))
        composer.addView(send,line(dp(44),dp(44)))
        root.addView(composer,line().apply{setMargins(dp(14),dp(6),dp(14),dp(14))})
        prompt.addTextChangedListener(object:TextWatcher {
            override fun beforeTextChanged(s:CharSequence?,start:Int,count:Int,after:Int){}
            override fun onTextChanged(s:CharSequence?,start:Int,before:Int,count:Int){}
            override fun afterTextChanged(s:Editable?){updateSend()}
        })
        setContentView(root)
    }
    override fun onStart(){super.onStart();duty.listener=onUpdate;render()}
    override fun onStop(){if(duty.listener===onUpdate)duty.listener=null;super.onStop()}
    override fun onSaveInstanceState(outState:Bundle) {
        outState.putString("draft",prompt.text.toString())
        super.onSaveInstanceState(outState)
    }
    private fun submit() {
        if(duty.phase==Phase.WRITING){duty.stop();return}
        val s=prompt.text.toString().trim()
        if(duty.phase!=Phase.READY || s.isBlank())return
        prompt.setText("")
        window.insetsController?.hide(WindowInsets.Type.ime())
        prompt.clearFocus()
        duty.send(s)
    }
    private fun updateSend(){
        val active=duty.phase==Phase.WRITING
        send.text=if(active)"■" else "↑"
        send.contentDescription=if(active)"duty_stop" else "duty_send"
        send.isEnabled=active || (duty.phase==Phase.READY && prompt.text.isNotBlank())
        send.alpha=if(send.isEnabled)1f else .35f
    }
    private fun render(){
        val phase=duty.phase
        status.text=duty.notice
        status.contentDescription=when(phase){
            Phase.READY->"duty_ready"
            Phase.FAILED->"duty_error"
            Phase.MISSING->"duty_missing"
            else->"duty_busy"
        }
        fresh.isEnabled=phase==Phase.READY
        history.isEnabled=phase==Phase.READY && duty.threads.isNotEmpty()
        for(b in listOf(history,fresh))b.alpha=if(b.isEnabled)1f else .45f
        val next=when(phase){
            Phase.MISSING->"import"
            Phase.FAILED->"failure"
            Phase.LOADING,Phase.INIT->"loading"
            else->"chat"
        }
        composer.visibility=if(next=="chat")View.VISIBLE else View.GONE
        prompt.isEnabled=phase==Phase.READY
        updateSend()
        if(panel!=next || shown!==duty.turns) {
            panel=next;shown=duty.turns;streaming=null
            feed.removeAllViews()
            feed.gravity=if(next=="chat" && duty.turns.isNotEmpty())Gravity.TOP else Gravity.CENTER
            when(next){
                "import","failure"->setupPage(next=="failure")
                "loading"->intro("Duty","Подготовка локальной модели")
                else->messages()
            }
            bottom()
        }
        if(phase==Phase.WRITING){
            val nearEnd=feed.height-scroll.scrollY-scroll.height<dp(110)
            streaming?.text=duty.partial.ifEmpty{"…"}
            if(nearEnd)bottom()
        }
    }
    private fun bottom(){scroll.post{scroll.scrollTo(0, maxOf(0, feed.height-scroll.height))}}
    private fun intro(header:String,info:String){
        feed.addView(ImageView(this).apply{setImageResource(R.drawable.duty_mark)},line(dp(52),dp(52)))
        feed.addView(label(header,27,ink,true).apply{gravity=Gravity.CENTER},line().apply{topMargin=dp(21)})
        feed.addView(label(info,15,faded).apply{gravity=Gravity.CENTER;setLineSpacing(dp(5).toFloat(),1f)},line().apply{topMargin=dp(10)})
    }
    private fun setupPage(failure:Boolean) {
        intro(if(failure)"Нужна проверка" else "Знакомьтесь, Duty",if(failure)duty.notice else
            "Выберите на телефоне файл Gemma 4 E2B. Duty проверит его и сохранит копию для общения без интернета.")
        feed.addView(label("gemma-4-E2B-it.litertlm   ·   2,48 ГБ",13,mint).apply{gravity=Gravity.CENTER},line().apply{topMargin=dp(18)})
        feed.addView(action("Выбрать модель","duty_import"){pick()}.apply{
            background=pill(mint,26);setTextColor(Color.WHITE)
        },line(fit,dp(50)).apply{topMargin=dp(22)})
        if(failure) feed.addView(action("Повторить","duty_load"){duty.load(null)},line(fit,dp(48)))
    }
    private fun pick() {
        try{
            startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply{
                addCategory(Intent.CATEGORY_OPENABLE);type="*/*";putExtra(Intent.EXTRA_LOCAL_ONLY,true)
            },12)
        }catch(_:android.content.ActivityNotFoundException){
            Toast.makeText(this,"Системный выбор файлов недоступен.",Toast.LENGTH_LONG).show()
        }
    }
    @Deprecated("Platform Activity result API")
    override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if(requestCode==12 && resultCode==RESULT_OK) data?.data?.let { if(it.scheme=="content")duty.load(it) }
    }
    private fun messages() {
        if(duty.turns.isEmpty()){intro("Чем помочь?","Я отвечаю на этом устройстве.\nДиалог сохраняется здесь.");return}
        duty.turns.forEachIndexed { index,turn->
            val last=index==duty.turns.lastIndex
            val q=label(turn.question,17).apply{
                background=pill(fog,22);setPadding(dp(16),dp(12),dp(16),dp(12))
                maxWidth=(resources.displayMetrics.widthPixels*.80f).toInt()
                setTextIsSelectable(true)
                if(last)contentDescription="duty_user"
            }
            feed.addView(q,line(fit,fit).apply{gravity=Gravity.END;topMargin=dp(12)})
            feed.addView(label("Duty",13,mint,true),line().apply{topMargin=dp(19)})
            val body=when(turn.state){
                "done"->turn.answer.orEmpty()
                "pending"->duty.partial.ifEmpty{"…"}
                "cancelled"->"Ответ остановлен."
                "interrupted"->"Приложение закрылось до окончания ответа."
                else->"Не удалось получить ответ. Попробуйте сократить сообщение."
            }
            val a=label(body,17).apply{
                setLineSpacing(dp(5).toFloat(),1f)
                setTextIsSelectable(turn.state=="done")
                if(last && turn.state=="done")contentDescription="duty_assistant"
                if(last && turn.state=="failed")contentDescription="duty_error"
            }
            if(last && turn.state=="pending")streaming=a
            feed.addView(a,line().apply{topMargin=dp(7);bottomMargin=dp(17)})
            if(last && turn.state !in setOf("done","pending")){
                feed.addView(action("Вернуть вопрос","duty_retry"){prompt.setText(turn.question);prompt.setSelection(prompt.length());prompt.requestFocus()},line(fit,dp(48)))
            }
        }
    }
    private fun showHistory(){
        val items=duty.threads
        if(items.isEmpty())return
        val dialog=AlertDialog.Builder(this).setTitle("Мои чаты")
            .setItems(items.map{it.title}.toTypedArray()){_,i->prompt.setText("");duty.select(items[i].id)}
            .setNegativeButton("Закрыть",null)
        if(duty.currentId!=0L)dialog.setNeutralButton("Удалить текущий"){_,_->
            AlertDialog.Builder(this).setTitle("Удалить этот диалог?")
                .setMessage("Восстановить его в Duty будет нельзя.")
                .setPositiveButton("Удалить"){_,_->prompt.setText("");duty.select(0L,true)}
                .setNegativeButton("Отмена",null).show()
        }
        dialog.show()
    }
}
