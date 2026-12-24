package com.pocketdeck.android.airplay

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.net.Socket
import java.nio.ByteBuffer

class BinaryPlistLimitTest {
    /** A plist of the given encoded objects; references take one byte, offsets two. */
    private fun plist(objects: List<ByteArray>): ByteArray {
        val out = ByteArrayOutputStream().apply { write("bplist00".toByteArray()) }
        val offsets = objects.map { o -> out.size().also { out.write(o) } }
        val table = out.size()
        offsets.forEach { out.write(it shr 8); out.write(it) }
        out.write(
            ByteBuffer.allocate(32).put(6, 2).put(7, 1)
                .putLong(8, objects.size.toLong()).putLong(16, 0).putLong(24, table.toLong()).array(),
        )
        return out.toByteArray()
    }

    private fun list(vararg refs: Int) = byteArrayOf((0xA0 or refs.size).toByte()) + refs.map { it.toByte() }
    private fun text(s: String) = byteArrayOf((0x50 or s.length).toByte()) + s.toByteArray()
    private fun refused(objects: List<ByteArray>) = runCatching { BinaryPlist.parse(plist(objects)) }.exceptionOrNull() is IllegalArgumentException

    /** {key: [list]} where 15 lists each name the next one 10 times: 10^15 objects once expanded. */
    private fun bomb(key: String) = listOf(byteArrayOf(0xD1.toByte(), 1, 2), text(key), list(3)) +
        List(15) { list(*IntArray(10) { _ -> it + 4 }) } + byteArrayOf(0x09)

    @Test(timeout = 5_000)
    fun smallBodiesThatExpandAreRefused() {
        assertTrue(refused(bomb("name")))
        // the same 4 KB text named 14 * 14 times
        val longText = byteArrayOf(0x5F, 0x11, 0x10, 0x00) + ByteArray(4096) { 'a'.code.toByte() }
        assertTrue(refused(listOf(list(*IntArray(14) { 1 }), list(*IntArray(14) { 2 }), longText)))
    }

    @Test(timeout = 5_000)
    fun loopsAndListsAsKeysAreRefused() {
        assertTrue(refused(listOf(list(0, 0))))
        assertTrue(refused(listOf(byteArrayOf(0xD1.toByte(), 1, 2), list(2), byteArrayOf(0x09))))
    }

    @Test(timeout = 5_000)
    fun ordinarySharingStillWorks() {
        assertEquals(listOf(listOf("a", "a"), listOf("a", "a")), BinaryPlist.parse(plist(listOf(list(1, 1), list(2, 2), text("a")))))
    }

    @Test(timeout = 20_000)
    fun receiverAnswersSuchARequest() {
        val rx = AirPlayReceiver(
            AirPlayServerIdentity.fromHexOrGenerate("11".repeat(32)).first, AirPlayConfig(), object : AirPlayEvents {},
        )
        val port = rx.start()
        try {
            Socket("127.0.0.1", port).use { s ->
                s.soTimeout = 15_000
                val body = plist(bomb("qualifier"))
                val head = "GET /info RTSP/1.0\r\nCSeq: 1\r\nContent-Type: application/x-apple-binary-plist\r\n" +
                    "Content-Length: ${body.size}\r\n\r\n"
                s.getOutputStream().write(head.toByteArray() + body)
                assertEquals("RTSP/1.0 200 OK", s.getInputStream().bufferedReader().readLine())
            }
        } finally {
            rx.stop()
        }
    }
}
