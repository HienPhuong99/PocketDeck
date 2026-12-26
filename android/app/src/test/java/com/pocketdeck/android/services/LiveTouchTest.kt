package com.pocketdeck.android.services

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LiveTouchTest {
    private var now = 0L
    private val sent = ArrayList<List<LiveTouch.Stroke>>()
    private val touch = LiveTouch({ now }) { s, _ -> sent.add(s); true }

    @Test
    fun dragFollowsTheFingerBeforeItIsLifted() {
        touch.down(0, 10, 10)
        assertEquals(1, sent.size)
        touch.move(0, 10, 20)
        touch.move(0, 10, 30)
        assertEquals("one gesture plays at a time", 1, sent.size)
        touch.chunkDone()
        assertEquals(listOf(10 to 10, 10 to 20, 10 to 30), sent[1].single().points)
        assertFalse(sent[1].single().ends)
        touch.up(0, 10, 40)
        touch.chunkDone()
        assertEquals("starts where the last chunk ended", listOf(10 to 30, 10 to 40), sent[2].single().points)
        assertTrue(sent[2].single().ends)
        assertFalse(touch.isActive)
    }

    @Test
    fun restingFingerStaysDownWithoutNewGestures() {
        touch.down(0, 5, 5)
        touch.chunkDone()
        now += 900
        assertEquals(1, sent.size)
        assertTrue(touch.isActive)
        touch.up(0, 5, 5)
        assertTrue(sent[1].single().ends)
    }

    @Test
    fun secondTapWaitsForTheFirst() {
        touch.down(0, 1, 1)
        touch.up(0, 1, 1)
        touch.down(0, 2, 2)
        touch.up(0, 2, 2)
        touch.chunkDone()
        assertTrue(sent[1].single().ends)
        assertEquals(listOf(1 to 1), sent[1].single().points)
        touch.chunkDone()
        assertEquals(listOf(2 to 2), sent[2].single().points)
        assertTrue(sent[2].single().starts && sent[2].single().ends)
    }

    @Test
    fun restingFingerIsKeptInTheChunkOfTheOther() {
        touch.down(0, 1, 1)
        touch.chunkDone()
        touch.down(1, 9, 9)
        assertEquals(2, sent[1].size)
        touch.chunkDone()
        touch.move(1, 8, 8)
        assertEquals(listOf(listOf(1 to 1), listOf(9 to 9, 8 to 8)), sent[2].map { it.points })
    }

    @Test
    fun cancelDropsTheFingerAndLiftAllReleasesIt() {
        touch.down(0, 1, 1)
        touch.cancelled()
        touch.move(0, 3, 3)
        assertFalse(touch.up(0, 3, 3))
        assertEquals(1, sent.size)
        touch.down(0, 4, 4)
        touch.chunkDone()
        touch.liftAll()
        assertTrue(sent.last().single().ends)
    }
}
