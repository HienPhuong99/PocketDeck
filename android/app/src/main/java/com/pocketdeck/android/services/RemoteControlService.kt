package com.pocketdeck.android.services

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Path
import android.graphics.Rect
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlin.math.hypot

/**
 * Android `AccessibilityService` executing remote touch, long-press, swipe, mouse-wheel scroll,
 * hardware Back/Home/Recents/Notifications, and full Vietnamese Unicode text input received over DeckLink.
 */
class RemoteControlService : AccessibilityService() {

    /** Last stroke sent for each finger that is still down, to continue it. */
    private val openStrokes = HashMap<Any, GestureDescription.StrokeDescription>()
    private val touch = LiveTouch(SystemClock::uptimeMillis, ::dispatchChunk)
    private var scrollBusy = false
    private var scrollDx = 0f
    private var scrollDy = 0f

    override fun onServiceConnected() {
        super.onServiceConnected()
        _instance.value = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Event listening kept minimal to avoid any battery or UI overhead
    }

    override fun onInterrupt() {}

    override fun onDestroy() {
        if (_instance.value === this) {
            _instance.value = null
        }
        super.onDestroy()
    }

    @Synchronized
    fun handleControlMessage(msg: Map<String, Any?>) {
        val (sw, sh) = realScreenSize(this)

        val action = msg["action"]?.toString() ?: return
        when (action) {
            "touch_down" -> {
                val (px, py) = resolveScreenCoords(msg, sw, sh)
                touch.down(pointerId(msg), px.toInt(), py.toInt())
            }
            "touch_move" -> {
                val (px, py) = resolveScreenCoords(msg, sw, sh)
                touch.move(pointerId(msg), px.toInt(), py.toInt())
            }
            "touch_up" -> {
                val (px, py) = resolveScreenCoords(msg, sw, sh)
                touch.up(pointerId(msg), px.toInt(), py.toInt())
            }
            "tap" -> {
                val (px, py) = resolveScreenCoords(msg, sw, sh)
                dispatchTapOrSwipe(listOf(px to py), 45L)
            }
            "scroll" -> {
                val (px, py) = resolveScreenCoords(msg, sw, sh)
                if (touch.isActive) return
                scrollDx += ((msg["hscroll"] as? Number)?.toFloat() ?: 0f) * sw * 0.16f
                scrollDy += ((msg["vscroll"] as? Number)?.toFloat() ?: 0f) * sh * 0.16f
                playScroll(px, py, sw, sh)
            }
            "key", "nav" -> {
                val key = (msg["key"] ?: msg["name"])?.toString()?.lowercase() ?: return
                when (key) {
                    "back" -> performGlobalAction(GLOBAL_ACTION_BACK)
                    "home" -> performGlobalAction(GLOBAL_ACTION_HOME)
                    "recents" -> performGlobalAction(GLOBAL_ACTION_RECENTS)
                    "notifications" -> performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS)
                    "power", "lock" -> {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                            performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN)
                        }
                    }
                    "enter" -> handleEnterKey()
                    "backspace" -> deleteNextToCursor(forward = false)
                    "delete" -> deleteNextToCursor(forward = true)
                    "left", "right", "up", "down" ->
                        moveCursor(key, extend = msg["shift"] == true, byWord = msg["ctrl"] == true)
                    "move_end" -> findFocusedEditable()?.let { n ->
                        val end = shownText(n).length
                        select(n, if (msg["shift"] == true) n.textSelectionStart.coerceIn(0, end) else end, end)
                    }
                    "select_all" -> findFocusedEditable()?.let { select(it, 0, shownText(it).length) }
                    "copy" -> copySelection(AccessibilityNodeInfo.ACTION_COPY)
                    "cut" -> copySelection(AccessibilityNodeInfo.ACTION_CUT)
                    "volume_up", "volume_down" -> (getSystemService(Context.AUDIO_SERVICE) as AudioManager)
                        .adjustSuggestedStreamVolume(
                            if (key == "volume_up") AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER,
                            AudioManager.STREAM_MUSIC,
                            AudioManager.FLAG_SHOW_UI,
                        )
                    "page_up", "page_down" -> if (!touch.isActive) {
                        scrollDy += (if (key == "page_up") 1 else -1) * sh * 0.35f
                        playScroll(sw / 2f, sh / 2f, sw, sh)
                    }
                }
            }
            "text" -> {
                val text = msg["text"]?.toString() ?: return
                if (text.isNotEmpty()) {
                    injectUnicodeText(text)
                }
            }
        }
    }

    /**
     * What the open windows show, top window first: kind, label, and the center as fractions of the screen.
     * Passwords and the keyboard are left out.
     */
    fun readScreen(): List<List<Any>> {
        // This service does not follow every change on the screen, so the system would answer from an old copy
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) clearCache() else serviceInfo = serviceInfo
        val (sw, sh) = realScreenSize(this)
        val out = ArrayList<List<Any>>()
        var visited = 0

        fun label(node: AccessibilityNodeInfo): String {
            if (node.isPassword) return node.hintText?.toString() ?: ""
            return (node.text?.takeIf { it.isNotBlank() } ?: node.contentDescription ?: node.hintText)?.toString()?.trim() ?: ""
        }

        fun innerText(node: AccessibilityNodeInfo): String = (0 until node.childCount).mapNotNull(node::getChild)
            .filter { it.isVisibleToUser && !it.isPassword && !it.isClickable }
            .map { label(it).ifEmpty { innerText(it) } }.filter { it.isNotEmpty() }.joinToString(", ")

        fun walk(node: AccessibilityNodeInfo, named: Boolean) {
            if (!node.isVisibleToUser || out.size >= MAX_ITEMS || visited++ > MAX_NODES) return
            val usable = node.isClickable || node.isEditable || node.isCheckable
            val text = label(node).ifEmpty { if (usable) innerText(node) else "" }
            if (usable || (text.isNotEmpty() && !named)) {
                val box = Rect().also(node::getBoundsInScreen)
                val kind = when {
                    node.isPassword -> "password field"
                    node.isEditable -> "text field"
                    node.isCheckable -> if (node.isChecked) "checked" else "unchecked"
                    usable -> "button"
                    else -> "text"
                } + (if (node.isFocused && node.isEditable) ", focused" else "") + (if (node.isEnabled) "" else ", disabled")
                if (box.intersect(0, 0, sw, sh)) {
                    out.add(listOf(kind, text.take(200), box.exactCenterX() / sw, box.exactCenterY() / sh))
                }
            }
            for (i in 0 until node.childCount) node.getChild(i)?.let { walk(it, named || usable) }
        }

        windows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION || it.isActive }
            .sortedByDescending { it.layer }
            .forEach { w -> w.root?.let { walk(it, false) } }
        return out
    }

    private fun resolveScreenCoords(msg: Map<String, Any?>, sw: Int, sh: Int): Pair<Float, Float> {
        val nx = (msg["nx"] as? Number)?.toFloat()
        val ny = (msg["ny"] as? Number)?.toFloat()
        if (nx != null && ny != null) {
            return (nx * sw).coerceIn(1f, sw - 2f) to (ny * sh).coerceIn(1f, sh - 2f)
        }
        val rx = (msg["x"] as? Number)?.toFloat() ?: (sw / 2f)
        val ry = (msg["y"] as? Number)?.toFloat() ?: (sh / 2f)
        val refW = (msg["screen_w"] as? Number)?.toFloat()?.takeIf { it > 0f } ?: sw.toFloat()
        val refH = (msg["screen_h"] as? Number)?.toFloat()?.takeIf { it > 0f } ?: sh.toFloat()
        return ((rx / refW) * sw).coerceIn(1f, sw - 2f) to ((ry / refH) * sh).coerceIn(1f, sh - 2f)
    }

    private fun pointerId(msg: Map<String, Any?>): Int = (msg["pointer"] as? Number)?.toInt() ?: 0

    /** Lifts every finger, so that a session that ends in the middle of a drag leaves nothing pressed. */
    @Synchronized
    fun releaseTouches() {
        touch.liftAll()
        secret = ""
    }

    private fun dispatchChunk(strokes: List<LiveTouch.Stroke>, durationMs: Long): Boolean {
        val builder = GestureDescription.Builder()
        val joining = strokes.any { !it.starts }
        for (s in strokes) {
            val path = Path()
            s.points.forEachIndexed { i, (x, y) ->
                if (i == 0) path.moveTo(x.toFloat(), y.toFloat()) else path.lineTo(x.toFloat(), y.toFloat())
            }
            val before = openStrokes.remove(s.finger)
            val stroke = before?.continueStroke(path, 0L, durationMs, !s.ends)
                // A finger that joins others already down must miss the first step, or Android drops the gesture
                ?: (if (joining) 1L else 0L).let { GestureDescription.StrokeDescription(path, it, durationMs - it, !s.ends) }
            if (!s.ends) openStrokes[s.finger] = stroke
            builder.addStroke(stroke)
        }
        val sent = runCatching { dispatchGesture(builder.build(), chunkCallback, null) }.getOrDefault(false)
        if (!sent) openStrokes.clear()
        return sent
    }

    private val chunkCallback = object : GestureResultCallback() {
        override fun onCompleted(gestureDescription: GestureDescription?) =
            synchronized(this@RemoteControlService) { touch.chunkDone() }

        override fun onCancelled(gestureDescription: GestureDescription?) =
            synchronized(this@RemoteControlService) {
                openStrokes.clear()
                touch.cancelled()
            }
    }

    /** Wheel steps that arrive while a scroll plays are added up: a new gesture would cut the running one short. */
    private fun playScroll(px: Float, py: Float, sw: Int, sh: Int) {
        if (scrollBusy) return
        val endX = (px + scrollDx.coerceIn(-sw * 0.35f, sw * 0.35f)).coerceIn(1f, sw - 2f)
        val endY = (py + scrollDy.coerceIn(-sh * 0.35f, sh * 0.35f)).coerceIn(1f, sh - 2f)
        scrollDx = 0f
        scrollDy = 0f
        if (hypot(endX - px, endY - py) < 4f) return
        scrollBusy = dispatchTapOrSwipe(listOf(px to py, endX to endY), 110L, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) = next()
            override fun onCancelled(gestureDescription: GestureDescription?) = next()
            private fun next() = synchronized(this@RemoteControlService) {
                scrollBusy = false
                playScroll(px, py, sw, sh)
            }
        })
    }

    private fun dispatchTapOrSwipe(
        points: List<Pair<Float, Float>>,
        durationMs: Long,
        callback: GestureResultCallback? = null,
    ): Boolean {
        if (points.isEmpty()) return false
        val path = Path()
        path.moveTo(points[0].first, points[0].second)
        for (i in 1 until points.size) {
            path.lineTo(points[i].first, points[i].second)
        }
        val stroke = GestureDescription.StrokeDescription(path, 0L, durationMs)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return runCatching { dispatchGesture(gesture, callback, null) }.getOrDefault(false)
    }

    // The field that the last key went to: walking a whole window for every key takes longer than the key itself.
    private var lastField: AccessibilityNodeInfo? = null

    // What the PC typed into a password field, which only shows dots. Kept in memory for a short while.
    private var secret = ""
    private var secretAt = 0L

    private fun findFocusedEditable(): AccessibilityNodeInfo? {
        lastField?.let {
            if (it.windowId == rootInActiveWindow?.windowId && it.refresh() && it.isFocused && it.isEditable) return it
        }
        secret = ""
        return locateEditable()?.apply { refresh() }.also { lastField = it }
    }

    /** The real text of [node], or null for a password field with text that did not come from the PC. */
    private fun realText(node: AccessibilityNodeInfo): String? {
        if (SystemClock.uptimeMillis() - secretAt > SECRET_MS) secret = ""
        return if (node.isPassword) textBehindDots(shownText(node), secret) else shownText(node)
    }

    private fun locateEditable(): AccessibilityNodeInfo? {
        val root = rootInActiveWindow ?: return null
        root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.let { if (it.isEditable) return it }
        // Jetpack Compose fields do not answer findFocus, so look through the window
        val queue = ArrayDeque(listOf(root))
        while (queue.isNotEmpty()) {
            val node = queue.removeFirst()
            if (node.isFocused && node.isEditable) return node
            for (i in 0 until node.childCount) node.getChild(i)?.let(queue::add)
        }
        return null
    }

    private fun injectUnicodeText(text: String) {
        val node = findFocusedEditable()
        if (node != null) {
            val current = realText(node)
            if (current != null) {
                val selStart = node.textSelectionStart.takeIf { it in 0..current.length } ?: current.length
                val selEnd = node.textSelectionEnd.takeIf { it in 0..current.length } ?: current.length
                val lo = minOf(selStart, selEnd)
                val hi = maxOf(selStart, selEnd)
                val updated = current.substring(0, lo) + text + current.substring(hi)

                if (replaceText(node, updated, lo + text.length)) return
            }
        }

        // Clipboard + ACTION_PASTE fallback for custom editors (e.g. WebViews / canvas inputs)
        runCatching {
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val before = node?.let { shownText(it).length }
            cm.setPrimaryClip(ClipData.newPlainText("PocketDeck", text))
            (node ?: rootInActiveWindow?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT))
                ?.performAction(AccessibilityNodeInfo.ACTION_PASTE)
            if (node?.isPassword == true) {
                // Web pages read the clipboard some time later, so neither the next key nor the clean-up may come first
                repeat(5) { await(node) { shownText(node).length != before } }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) cm.clearPrimaryClip()
            }
        }
    }

    private fun shownText(node: AccessibilityNodeInfo): String =
        if (node.isShowingHintText) "" else node.text?.toString() ?: ""

    private fun await(node: AccessibilityNodeInfo, done: () -> Boolean) {
        for (i in 1..5) {
            node.refresh()
            if (done()) return
            Thread.sleep(20)
        }
    }

    /**
     * Compose fields report their old text, and refuse a position in the new one, until they have drawn it. So this
     * waits up to 100 ms, or the next key would work on old text. A field that changes the text itself waits in vain.
     */
    private fun replaceText(node: AccessibilityNodeInfo, text: String, cursor: Int): Boolean {
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        }
        if (!node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) return false
        if (node.isPassword) {
            secret = text
            secretAt = SystemClock.uptimeMillis()
        }
        await(node) { if (node.isPassword) shownText(node).length == text.length else shownText(node) == text }
        select(node, cursor, cursor)
        return true
    }

    private fun select(node: AccessibilityNodeInfo, start: Int, end: Int) {
        val args = Bundle().apply {
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_START_INT, start)
            putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_SELECTION_END_INT, end)
        }
        repeat(5) {
            if (node.textSelectionStart == start && node.textSelectionEnd == end) return
            node.performAction(AccessibilityNodeInfo.ACTION_SET_SELECTION, args)
            node.refresh()
            if (node.textSelectionStart == start && node.textSelectionEnd == end) return
            Thread.sleep(20)
        }
    }

    private fun moveCursor(key: String, extend: Boolean, byWord: Boolean) {
        val node = findFocusedEditable() ?: return
        val back = key == "left" || key == "up"
        val unit = when {
            key == "up" || key == "down" -> AccessibilityNodeInfo.MOVEMENT_GRANULARITY_LINE
            byWord -> AccessibilityNodeInfo.MOVEMENT_GRANULARITY_WORD
            else -> AccessibilityNodeInfo.MOVEMENT_GRANULARITY_CHARACTER
        }
        val start = node.textSelectionStart
        val end = node.textSelectionEnd
        node.performAction(
            if (back) AccessibilityNodeInfo.ACTION_PREVIOUS_AT_MOVEMENT_GRANULARITY
            else AccessibilityNodeInfo.ACTION_NEXT_AT_MOVEMENT_GRANULARITY,
            Bundle().apply {
                putInt(AccessibilityNodeInfo.ACTION_ARGUMENT_MOVEMENT_GRANULARITY_INT, unit)
                putBoolean(AccessibilityNodeInfo.ACTION_ARGUMENT_EXTEND_SELECTION_BOOLEAN, extend)
            },
        )
        await(node) { node.textSelectionStart != start || node.textSelectionEnd != end }
    }

    /** Android 10+ hides the clipboard from background apps, so the text comes from the field itself. */
    private fun copySelection(action: Int) {
        val node = findFocusedEditable() ?: return
        if (node.isPassword) return
        val text = shownText(node)
        val a = node.textSelectionStart.coerceIn(0, text.length)
        val b = node.textSelectionEnd.coerceIn(0, text.length)
        if (a == b) return
        if (node.performAction(action)) onCopied?.invoke(text.substring(minOf(a, b), maxOf(a, b)))
    }

    private fun deleteNextToCursor(forward: Boolean) {
        val node = findFocusedEditable() ?: return
        // One dot cannot be removed without knowing the rest, so an unknown password is emptied
        val current = realText(node)
        if (current == null) {
            replaceText(node, "", 0)
            return
        }
        if (current.isEmpty()) return

        val selStart = node.textSelectionStart.takeIf { it in 0..current.length } ?: current.length
        val selEnd = node.textSelectionEnd.takeIf { it in 0..current.length } ?: current.length
        val lo = minOf(selStart, selEnd)
        val hi = maxOf(selStart, selEnd)
        val (updated, nextCursor) = if (lo != hi) {
            (current.substring(0, lo) + current.substring(hi)) to lo
        } else if (forward && lo < current.length) {
            val next = Character.offsetByCodePoints(current, lo, 1)
            (current.substring(0, lo) + current.substring(next)) to lo
        } else if (!forward && lo > 0) {
            val prev = Character.offsetByCodePoints(current, lo, -1)
            (current.substring(0, prev) + current.substring(lo)) to prev
        } else {
            return
        }

        replaceText(node, updated, nextCursor)
    }

    private fun handleEnterKey() {
        val node = findFocusedEditable() ?: return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            if (node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)) {
                return
            }
        }
        // Before Android 11 there is no Enter for a one-line field, and a line break would spoil its text.
        // Compose fields never say that they take several lines, and one-line ones keep the break unseen: no Enter there.
        if (!node.isPassword && node.isMultiLine) injectUnicodeText("\n")
    }

    companion object {
        private val _instance = MutableStateFlow<RemoteControlService?>(null)
        val instance: StateFlow<RemoteControlService?> = _instance.asStateFlow()

        /** Gets the text that a remote "copy" or "cut" took, to pass it on to the partner. */
        @Volatile
        var onCopied: ((String) -> Unit)? = null

        private const val SECRET_MS = 30_000L
        private const val MAX_ITEMS = 300
        private const val MAX_NODES = 4000
    }
}

/** The text of a password field that shows [shown], when the PC last left [typed] in it; null if that is not known. */
internal fun textBehindDots(shown: String, typed: String): String? = when {
    shown.isEmpty() -> ""
    shown.length == typed.length -> typed
    shown.none { it in "•●∙·*" } -> shown // the phone is set to read passwords out
    else -> null
}
