package com.pocketdeck.android.airplay

import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer

class BinaryPlistSharingTest {
    /** A plist of the given encoded objects; references and offsets take one byte each. */
    private fun plist(objects: List<ByteArray>): ByteArray {
        val out = ByteArrayOutputStream().apply { write("bplist00".toByteArray()) }
        val offsets = objects.map { o -> out.size().also { out.write(o) } }
        val table = out.size()
        offsets.forEach { out.write(it) }
        out.write(
            ByteBuffer.allocate(32).put(6, 1).put(7, 1)
                .putLong(8, objects.size.toLong()).putLong(16, 0).putLong(24, table.toLong()).array(),
        )
        return out.toByteArray()
    }

    private fun list(vararg refs: Int) = byteArrayOf((0xA0 or refs.size).toByte()) + refs.map { it.toByte() }

    @Test(timeout = 5_000)
    fun aSmallRequestCannotGrowIntoMillionsOfObjects() {
        // 15 lists, each naming the next one 10 times: 10^15 objects when every reference is read anew
        val body = plist(List(15) { list(*IntArray(10) { _ -> it + 1 }) } + byteArrayOf(0x09))
        assertTrue(body.size < 256)
        val top = BinaryPlist.parse(body) as List<*>
        assertEquals(10, top.size)
        assertSame(top[0], top[9])
    }

    @Test(timeout = 5_000)
    fun loopsAndListsAsKeysAreRefused() {
        assertTrue(runCatching { BinaryPlist.parse(plist(listOf(list(0, 0)))) }.isFailure)
        val listAsKey = byteArrayOf(0xD1.toByte(), 1, 2)
        assertTrue(runCatching { BinaryPlist.parse(plist(listOf(listAsKey, list(2), byteArrayOf(0x09)))) }.isFailure)
    }
}
