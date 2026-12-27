package com.pocketdeck.android.services

/**
 * Turns touch_down / touch_move / touch_up messages into gesture chunks that follow the finger live.
 *
 * Android plays one gesture at a time, so while a chunk plays, newer points wait and go out together in the
 * next chunk. A finger that rests sends nothing: the system keeps it pressed between chunks, so long-press works.
 * Coordinates are whole pixels: each chunk must start exactly where the previous one ended.
 *
 * Not thread-safe; the caller serialises all calls.
 */
internal class LiveTouch(
    private val clock: () -> Long,
    private val dispatch: (List<Stroke>, Long) -> Boolean,
) {
    /** One finger's part of a chunk. The first point is where it already is (or lands, when [starts]). */
    data class Stroke(val finger: Any, val points: List<Pair<Int, Int>>, val starts: Boolean, val ends: Boolean)

    private class Finger(val id: Int, var at: Pair<Int, Int>) {
        val pending = ArrayList<Pair<Int, Int>>()
        var started = false
        var lifted = false
    }

    private val fingers = ArrayList<Finger>()
    private var busy = false
    private var sentAt = 0L

    val isActive: Boolean get() = fingers.isNotEmpty()

    fun down(id: Int, x: Int, y: Int) {
        if (busy && clock() - sentAt > STUCK_MS) cancelled() // the system never reported back
        fingers.filter { it.id == id }.forEach { it.lifted = true }
        fingers.add(Finger(id, x to y))
        pump()
    }

    fun move(id: Int, x: Int, y: Int) {
        val f = held(id) ?: return
        if ((f.pending.lastOrNull() ?: f.at) == x to y) return
        f.pending.add(x to y)
        pump()
    }

    /** Returns false when no such finger is down. */
    fun up(id: Int, x: Int, y: Int): Boolean {
        val f = held(id) ?: return false
        if ((f.pending.lastOrNull() ?: f.at) != x to y) f.pending.add(x to y)
        f.lifted = true
        pump()
        return true
    }

    fun liftAll() {
        fingers.forEach { it.lifted = true }
        pump()
    }

    fun chunkDone() {
        busy = false
        pump()
    }

    /** The system dropped the gesture (e.g. a real finger touched the screen): those fingers are up now. */
    fun cancelled() {
        busy = false
        fingers.removeAll { it.started }
        pump()
    }

    private fun held(id: Int) = fingers.lastOrNull { it.id == id && !it.lifted }

    private fun pump() {
        if (busy) return
        // A second tap waits until the first one with the same id has been lifted.
        val ready = fingers.filter { f -> fingers.first { it.id == f.id } === f }
        if (ready.none { !it.started || it.lifted || it.pending.isNotEmpty() }) return

        val now = clock()
        val tap = ready.any { !it.started && it.lifted }
        val duration = if (tap) TAP_MS else (now - sentAt).coerceIn(MIN_CHUNK_MS, MAX_CHUNK_MS)
        // Every finger that is down must be in the chunk, or the system drops the whole gesture.
        val strokes = ready.map { Stroke(it, listOf(it.at) + it.pending, !it.started, it.lifted) }
        ready.forEach {
            it.at = it.pending.lastOrNull() ?: it.at
            it.pending.clear()
            it.started = true
        }
        fingers.removeAll { it.started && it.lifted }
        busy = true
        sentAt = now
        if (!dispatch(strokes, duration)) {
            busy = false
            fingers.clear()
        }
    }

    private companion object {
        const val MIN_CHUNK_MS = 8L
        const val MAX_CHUNK_MS = 40L
        const val TAP_MS = 45L
        const val STUCK_MS = 1_500L
    }
}
