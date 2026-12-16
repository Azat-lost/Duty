package dev.duty.local

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

data class Turn(val id: Long, val question: String, val answer: String?, val state: String)
data class ThreadInfo(val id: Long, val title: String)

/** Only the app's serial worker touches this store. No prompt or reply in logs. */
class ChatStore(context: Context) : SQLiteOpenHelper(context, "duty.db", null, 1) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE chats(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL)")
        db.execSQL("CREATE TABLE turns(id INTEGER PRIMARY KEY AUTOINCREMENT,chat INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,question TEXT NOT NULL,answer TEXT,state TEXT NOT NULL)")
        db.execSQL("CREATE INDEX turns_chat ON turns(chat,id)")
        db.execSQL("CREATE TABLE current_chat(singleton INTEGER PRIMARY KEY, chat INTEGER NOT NULL)")
    }
    override fun onConfigure(db: SQLiteDatabase) { db.setForeignKeyConstraintsEnabled(true) }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        error("Неизвестная версия базы диалогов")
    }
    private fun <T> tx(work: (SQLiteDatabase) -> T): T {
        val db = writableDatabase
        db.beginTransaction()
        return try {
            val result = work(db)
            db.setTransactionSuccessful()
            result
        } finally { db.endTransaction() }
    }
    private fun choose(db: SQLiteDatabase, id: Long) {
        db.execSQL("INSERT OR REPLACE INTO current_chat VALUES(1,?)", arrayOf(id))
    }
    fun select(id: Long) = tx { db ->
        db.rawQuery("SELECT 1 FROM chats WHERE id=?", arrayOf(id.toString())).use { check(it.moveToFirst()) }
        choose(db,id)
    }
    fun resume(): Long = tx { db ->
        db.execSQL("UPDATE turns SET state='interrupted' WHERE state='pending'")
        db.rawQuery("SELECT chat FROM current_chat WHERE singleton=1",null).use {
            if (it.moveToFirst()) it.getLong(0) else 0L
        }
    }
    fun clearSelection() = tx { choose(it,0L) }
    fun remove(id: Long) = tx { db ->
        db.delete("chats","id=?", arrayOf(id.toString()))
        choose(db,0L)
    }
    fun begin(chat: Long, text: String): Pair<Long, Long> = tx { db ->
        val id = if (chat != 0L) chat else db.insertOrThrow("chats",null,ContentValues().apply {
            put("title",text.replace(Regex("\\s+")," ").take(55))
        })
        choose(db,id)
        val row = db.insertOrThrow("turns",null,ContentValues().apply {
            put("chat",id)
            put("question",text)
            put("state","pending")
        })
        id to row
    }
    fun finish(id: Long, state: String, text: String?) = tx { db ->
        val n = db.update("turns", ContentValues().apply {
            put("state",state)
            if (text==null) putNull("answer") else put("answer",text)
        },"id=? AND state='pending'",arrayOf(id.toString()))
        check(n==1)
    }
    fun turns(id: Long): List<Turn> {
        val out=ArrayList<Turn>()
        readableDatabase.rawQuery("SELECT id,question,answer,state FROM turns WHERE chat=? ORDER BY id DESC LIMIT 40",arrayOf(id.toString())).use { c ->
            while(c.moveToNext()) out.add(Turn(c.getLong(0),c.getString(1),c.getString(2),c.getString(3)))
        }
        out.reverse()
        return out
    }
    fun chats(): List<ThreadInfo> {
        val out=ArrayList<ThreadInfo>()
        readableDatabase.rawQuery("SELECT id,title FROM chats ORDER BY id DESC",null).use { c ->
            while(c.moveToNext()) out.add(ThreadInfo(c.getLong(0),c.getString(1)))
        }
        return out
    }
}
