package com.pocketdeck.android.airplay

import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Test
import java.io.DataInputStream
import java.net.Socket
import java.util.Collections

class AirPlayTakeoverTest {
    private fun hex(s: String) = s.chunked(2).map { it.toInt(16).toByte() }.toByteArray()

    /** A phone that gets as far as an open mirror stream. */
    private inner class Phone(port: Int, val name: String) {
        private val rtsp = Socket("127.0.0.1", port).apply { soTimeout = 5_000 }
        private val input = DataInputStream(rtsp.getInputStream())
        val stream: Socket

        init {
            val vectors = javaClass.classLoader!!.getResource("fairplay_vectors.json")!!.readText()
            val (msg3, ekey) = Gson().fromJson(vectors, Array<Array<String>>::class.java)[0]
            request("POST /fp-setup", ByteArray(16).also { it[4] = 3; it[14] = hex(msg3)[12] })
            request("POST /fp-setup", hex(msg3))
            request("SETUP rtsp://x", BinaryPlist.encode(linkedMapOf("ekey" to hex(ekey), "eiv" to ByteArray(16), "name" to name)))
            val streams = listOf(linkedMapOf("type" to 110L, "streamConnectionID" to 1L))
            val reply = BinaryPlist.parseDict(request("SETUP rtsp://x", BinaryPlist.encode(linkedMapOf("streams" to streams))))
            val port110 = ((reply["streams"] as List<*>)[0] as Map<*, *>)["dataPort"] as Long
            stream = Socket("127.0.0.1", port110.toInt())
            Thread.sleep(150)
        }

        private fun request(line: String, body: ByteArray): ByteArray {
            rtsp.getOutputStream().write("$line RTSP/1.0\r\nCSeq: 1\r\nContent-Length: ${body.size}\r\n\r\n".toByteArray() + body)
            val head = StringBuilder()
            while (!head.endsWith("\r\n\r\n")) head.append(input.readByte().toInt().toChar())
            return ByteArray(Regex("Content-Length: (\\d+)").find(head)!!.groupValues[1].toInt()).also { input.readFully(it) }
        }

        fun leave() {
            stream.close()
            Thread.sleep(100)
            rtsp.close()
        }
    }

    @Test
    fun `a phone that takes over is not reported as disconnected`() {
        val events = Collections.synchronizedList(mutableListOf<String>())
        val receiver = AirPlayReceiver(
            AirPlayServerIdentity.fromHexOrGenerate("11".repeat(32)).first, AirPlayConfig(),
            object : AirPlayEvents {
                override fun onClientConnecting(clientName: String, model: String, osVersion: String, remoteIp: String) {
                    events.add(clientName)
                }
                override fun onClientDisconnected() {
                    events.add("gone")
                }
            },
        )
        val port = receiver.start()
        try {
            val a = Phone(port, "A")
            val b = Phone(port, "B")
            a.leave()
            Thread.sleep(300)
            assertEquals(listOf("A", "B"), events.toList())
            b.leave()
            Thread.sleep(300)
            assertEquals(listOf("A", "B", "gone"), events.toList())
        } finally {
            receiver.stop()
        }
    }
}
