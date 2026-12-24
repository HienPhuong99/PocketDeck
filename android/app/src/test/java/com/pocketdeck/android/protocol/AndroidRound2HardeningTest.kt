package com.pocketdeck.android.protocol

import com.pocketdeck.android.airplay.AirPlayConfig
import com.pocketdeck.android.airplay.AirPlayConstants
import com.pocketdeck.android.airplay.AirPlayEvents
import com.pocketdeck.android.airplay.AirPlayReceiver
import com.pocketdeck.android.airplay.AirPlayServerIdentity
import com.pocketdeck.android.airplay.BinaryPlist
import com.pocketdeck.android.airplay.MirrorTcpServer
import com.pocketdeck.android.airplay.RtspConnection
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayOutputStream
import java.io.File
import java.lang.management.ManagementFactory
import java.net.Socket
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.charset.StandardCharsets
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.CyclicBarrier
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

/** Offline hardening tests for Season 4 Round 2 android/ (not tested on a real Android device). */
class AndroidRound2HardeningTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private fun httpRaw(port: Int, raw: String): String = Socket("127.0.0.1", port).use { s ->
        s.soTimeout = 5_000
        s.getOutputStream().write(raw.toByteArray(StandardCharsets.UTF_8))
        s.shutdownOutput()
        s.getInputStream().readBytes().decodeToString()
    }

    private fun assertIllegalArg(label: String, block: () -> Unit) {
        try {
            block()
            fail("Expected IllegalArgumentException for $label")
        } catch (_: IllegalArgumentException) {
            // expected
        }
    }

    @Test
    fun binaryPlistRejectsMalformedTrailersAndObjects() {
        // Valid round-trip still works
        val valid = BinaryPlist.encode(linkedMapOf("name" to "PocketDeck", "fps" to 60L, "list" to listOf(1L, 2L)))
        val decoded = BinaryPlist.parseDict(valid)
        assertEquals("PocketDeck", decoded["name"])
        assertEquals(60L, decoded["fps"])
        assertEquals(listOf(1L, 2L), decoded["list"])

        fun makeBplist(body: ByteArray, offsetTable: ByteArray, offsetIntSize: Int, refSize: Int, numObjs: Long, topObj: Long, tableOff: Long): ByteArray {
            val out = ByteArray(8 + body.size + offsetTable.size + 32)
            "bplist00".toByteArray(StandardCharsets.US_ASCII).copyInto(out, 0)
            body.copyInto(out, 8)
            offsetTable.copyInto(out, 8 + body.size)
            val trailer = ByteBuffer.wrap(out, out.size - 32, 32).order(ByteOrder.BIG_ENDIAN)
            trailer.position(out.size - 32 + 6)
            trailer.put(offsetIntSize.toByte())
            trailer.put(refSize.toByte())
            trailer.putLong(numObjs)
            trailer.putLong(topObj)
            trailer.putLong(tableOff)
            return out
        }

        // Huge numObjects
        assertIllegalArg("huge numObjects") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0x09), byteArrayOf(8), 1, 1, 999_999L, 0L, 9L))
        }
        // Out-of-bounds offsetTableOffset
        assertIllegalArg("oob offsetTableOffset") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0x09), byteArrayOf(8), 1, 1, 1L, 0L, 999L))
        }
        // Invalid topObject
        assertIllegalArg("invalid topObject") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0x09), byteArrayOf(8), 1, 1, 1L, 2L, 9L))
        }
        // Offset pointing inside header
        assertIllegalArg("header offset") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0x09), byteArrayOf(0), 1, 1, 1L, 0L, 9L))
        }
        // Truncated data object length (claims 10 bytes, only 1 available)
        assertIllegalArg("truncated data length") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0x4A, 0x01), byteArrayOf(8), 1, 1, 1L, 0L, 10L))
        }
        // Truncated UTF-16BE string length
        assertIllegalArg("truncated utf16 string") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0x63, 0x00, 0x41), byteArrayOf(8), 1, 1, 1L, 0L, 11L))
        }
        // Truncated array refs
        assertIllegalArg("truncated array refs") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0xA4.toByte(), 0x00), byteArrayOf(8), 1, 1, 1L, 0L, 10L))
        }
        // Truncated dict refs
        assertIllegalArg("truncated dict refs") {
            BinaryPlist.parse(makeBplist(byteArrayOf(0xD2.toByte(), 0x00), byteArrayOf(8), 1, 1, 1L, 0L, 10L))
        }
    }

    @Test
    fun airPlayHardeningRejectsEmptyAvccBadContentLengthAndNonFiniteVolume() {
        assertNull(AirPlayConstants.avccToAnnexB(ByteArray(0)))

        val events = Collections.synchronizedList(mutableListOf<String>())
        val rx = AirPlayReceiver(
            AirPlayServerIdentity.fromHexOrGenerate("22".repeat(32)).first,
            AirPlayConfig(),
            object : AirPlayEvents {
                override fun onError(reason: String) {
                    events.add("error:$reason")
                }
            },
        )
        val port = rx.start()
        try {
            // Non-finite volumes are ignored (volumeDb stays 0.0)
            for (badVol in listOf("nan", "NaN", "Infinity", "-Infinity")) {
                val body = "volume: $badVol\r\n"
                val req = "SET_PARAMETER * RTSP/1.0\r\nCSeq: 1\r\nContent-Type: text/parameters\r\nContent-Length: ${body.length}\r\n\r\n$body"
                Socket("127.0.0.1", port).use { s ->
                    s.soTimeout = 3_000
                    s.getOutputStream().write(req.toByteArray(StandardCharsets.UTF_8))
                    s.shutdownOutput()
                    val resp = s.getInputStream().readBytes().decodeToString()
                    assertTrue(resp.startsWith("RTSP/1.0 200 OK"))
                }
                assertEquals(0.0, rx.volumeDb, 0.0)
            }

            // Invalid Content-Length closes cleanly without crashing receiver
            for (badLen in listOf("abc", "-1")) {
                Socket("127.0.0.1", port).use { s ->
                    s.soTimeout = 3_000
                    s.getOutputStream().write("GET /info RTSP/1.0\r\nCSeq: 2\r\nContent-Length: $badLen\r\n\r\n".toByteArray(StandardCharsets.UTF_8))
                    s.shutdownOutput()
                    assertEquals("", s.getInputStream().readBytes().decodeToString())
                }
            }

            // Receiver remains healthy afterwards
            Socket("127.0.0.1", port).use { s ->
                s.soTimeout = 3_000
                s.getOutputStream().write("OPTIONS * RTSP/1.0\r\nCSeq: 3\r\n\r\n".toByteArray(StandardCharsets.UTF_8))
                s.shutdownOutput()
                assertTrue(s.getInputStream().readBytes().decodeToString().startsWith("RTSP/1.0 200 OK"))
            }
            assertTrue(events.isEmpty())
        } finally {
            rx.stop()
        }
    }

    @Test
    fun webFilePortalRejectsUnterminatedHeaderBadUrlEncodingAndMissingLength() {
        val dir = tmp.newFolder()
        val portal = WebFilePortal(dir, "127.0.0.1", 0, "1234")
        val port = portal.start()
        try {
            // Unterminated >16KB header is dropped cleanly
            val big = "GET / HTTP/1.1\r\nX-Pad: " + "a".repeat(17_000)
            assertEquals("", httpRaw(port, big))

            // Malformed percent-encoding returns HTTP 400
            val badQuery = httpRaw(port, "GET /api/files?pin=%ZZ HTTP/1.1\r\n\r\n")
            assertTrue("expected 400, got: $badQuery", badQuery.startsWith("HTTP/1.1 400 Bad Request"))

            // Malformed X-File-Name returns HTTP 400 without leaving temp files
            val badHdrName = httpRaw(
                port,
                "POST /api/upload?pin=1234 HTTP/1.1\r\nX-File-Name: %ZZ\r\nContent-Length: 3\r\n\r\nabc",
            )
            assertTrue("expected 400, got: $badHdrName", badHdrName.startsWith("HTTP/1.1 400 Bad Request"))

            // Upload without Content-Length returns HTTP 400 and leaves zero temp files
            val noLen = httpRaw(port, "POST /api/upload?pin=1234&name=nolength.bin HTTP/1.1\r\n\r\nabc")
            assertTrue("expected 400, got: $noLen", noLen.startsWith("HTTP/1.1 400 Bad Request"))
            assertEquals(0, dir.listFiles()?.size ?: 0)
        } finally {
            portal.stop()
        }
    }

    @Test
    fun fileTransferRejectsBadOfferAndWakesPausedSenderOnError() = runBlocking {
        val dir = tmp.newFolder()
        val sent = Collections.synchronizedList(mutableListOf<Map<String, Any?>>())
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val engine = FileTransferEngine(
            scope = scope,
            sendCtrl = { sent.add(it) },
            sendData = {},
            localFs = AndroidLocalFileSystem(listOf(FsRoot("tmp", dir.absolutePath)), dir),
            defaultDownloadDir = dir,
        )
        try {
            // Non-hex xfer_id is rejected with xfer_error
            engine.handleControl(
                mapOf("op" to "xfer_offer", "xfer_id" to "z".repeat(32), "rel_path" to "a.txt", "size" to 10L)
            )
            assertEquals("xfer_error", sent.last()["op"])

            // Negative size is rejected before creating any file
            val validId = "a".repeat(32)
            engine.handleControl(
                mapOf("op" to "xfer_offer", "xfer_id" to validId, "rel_path" to "neg.txt", "size" to -5L)
            )
            assertEquals("xfer_error", sent.last()["op"])
            assertEquals(0, dir.listFiles()?.size ?: 0)

            // Non-finite mtime is sanitized to 0 and completes cleanly
            val validId2 = "b".repeat(32)
            engine.handleControl(
                mapOf(
                    "op" to "xfer_offer",
                    "xfer_id" to validId2,
                    "rel_path" to "nan-mtime.txt",
                    "size" to 3L,
                    "mtime" to Double.NaN,
                )
            )
            assertEquals("xfer_accept", sent.last()["op"])
            val uidBytes = DeckLinkFraming.fromHex(validId2)
            engine.handleData(DeckLinkFraming.packFileChunk(uidBytes, 0L, "abc".toByteArray()))
            engine.handleControl(mapOf("op" to "xfer_eof", "xfer_id" to validId2, "sha256" to ""))
            assertEquals("xfer_done", sent.last()["op"])
            assertTrue(File(dir, "nan-mtime.txt").isFile)

            // Paused sender wakes cleanly when xfer_error arrives
            val srcFile = File(tmp.newFolder(), "paused.bin").apply { writeBytes(ByteArray(CHUNK_SIZE * 2) { 7 }) }
            val sendJob = async { engine.sendItems(listOf(srcFile), dir.absolutePath) }
            var offerId: String? = null
            repeat(50) {
                offerId = sent.lastOrNull { it["op"] == "xfer_offer" }?.get("xfer_id") as? String
                if (offerId != null) return@repeat
                delay(10)
            }
            assertNotNull(offerId)
            engine.pauseTransfer(offerId!!)
            engine.handleControl(mapOf("op" to "xfer_accept", "xfer_id" to offerId!!, "resume_offset" to 0L))
            delay(40)
            engine.handleControl(mapOf("op" to "xfer_error", "xfer_id" to offerId!!, "error" to "peer boom"))
            val result = sendJob.await().first()
            assertEquals("error", result.status)
            assertEquals("peer boom", result.error)
        } finally {
            engine.close()
            scope.cancel()
        }
    }

    @Test
    fun airPlayClaimMirrorAndCleanupNeverDeadlock() {
        val rx = AirPlayReceiver(
            AirPlayServerIdentity.fromHexOrGenerate("22".repeat(32)).first,
            AirPlayConfig(),
            object : AirPlayEvents {},
        )
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        try {
            val iterations = 1_000
            val error = AtomicReference<Throwable?>(null)
            var cA = RtspConnection(rx, Socket(), scope)
            var cB = RtspConnection(rx, Socket(), scope)
            rx.claimMirror(cA)
            var iter = 0
            val ready = CyclicBarrier(2)
            val done = CyclicBarrier(2) {
                iter++
                if (iter < iterations) {
                    cA = RtspConnection(rx, Socket(), scope)
                    cB = RtspConnection(rx, Socket(), scope)
                    rx.claimMirror(cA)
                }
            }

            val tCleanup = Thread {
                try {
                    repeat(iterations) {
                        ready.await(5, TimeUnit.SECONDS)
                        cA.cleanup()
                        done.await(5, TimeUnit.SECONDS)
                    }
                } catch (t: Throwable) {
                    error.compareAndSet(null, t)
                }
            }.apply { isDaemon = true; name = "test-airplay-cleanup" }

            val tClaim = Thread {
                try {
                    repeat(iterations) {
                        ready.await(5, TimeUnit.SECONDS)
                        rx.claimMirror(cB)
                        done.await(5, TimeUnit.SECONDS)
                    }
                } catch (t: Throwable) {
                    error.compareAndSet(null, t)
                }
            }.apply { isDaemon = true; name = "test-airplay-claim" }

            tCleanup.start()
            tClaim.start()
            tCleanup.join(10_000)
            tClaim.join(10_000)

            assertNull("Deadlock detected: ${ManagementFactory.getThreadMXBean().findDeadlockedThreads()?.toList()}", ManagementFactory.getThreadMXBean().findDeadlockedThreads())
            assertFalse("Cleanup thread timed out", tCleanup.isAlive)
            assertFalse("Claim thread timed out", tClaim.isAlive)
            assertNull("Unexpected thread error: ${error.get()}", error.get())
        } finally {
            rx.stop()
            scope.cancel()
        }
    }

    @Test
    fun mirrorTcpServerIgnoresSubPixelAndOutOfRangeVideoDimensions() {
        val formats = Collections.synchronizedList(mutableListOf<Pair<Int, Int>>())
        val validSeen = CountDownLatch(2)
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val server = MirrorTcpServer(
            aesKey = ByteArray(16) { 1 },
            streamConnectionId = 1L,
            scope = scope,
            events = object : AirPlayEvents {
                override fun onVideoFormat(width: Int, height: Int) {
                    formats.add(width to height)
                    if (width == 1920 && height == 1080) {
                        validSeen.countDown()
                    }
                }
            },
        )
        val port = server.start()
        try {
            val h264Payload = byteArrayOf(
                0, 0, 0, 0, 0, 0,
                0, 2, 0x67, 0x42,
                0x01,
                0, 2, 0x68, 0xCE.toByte(),
            )
            val hevcPayload = ByteArrayOutputStream().apply {
                write(ByteArray(4))
                write("hvc1".toByteArray(StandardCharsets.US_ASCII))
                write("hvcC".toByteArray(StandardCharsets.US_ASCII))
                write(ByteArray(22))
                write(3) // numArrays
                write(byteArrayOf(32, 0, 1, 0, 1, 0x40))
                write(byteArrayOf(33, 0, 1, 0, 1, 0x42))
                write(byteArrayOf(34, 0, 1, 0, 1, 0x44))
            }.toByteArray()

            Socket("127.0.0.1", port).use { sock ->
                val out = sock.getOutputStream()
                fun sendType1(payload: ByteArray, w: Float, h: Float) {
                    val hdr = ByteArray(128)
                    val bb = ByteBuffer.wrap(hdr).order(ByteOrder.LITTLE_ENDIAN)
                    bb.putInt(0, payload.size)
                    hdr[4] = 1
                    bb.putFloat(56, w)
                    bb.putFloat(60, h)
                    out.write(hdr)
                    out.write(payload)
                }

                val badDims = listOf(
                    0.5f to 0.5f,
                    0.99f to 1080f,
                    Float.NaN to 1080f,
                    Float.POSITIVE_INFINITY to 1080f,
                    1e9f to 1080f,
                    -10f to 1080f,
                )
                for ((w, h) in badDims) {
                    sendType1(h264Payload, w, h)
                    sendType1(hevcPayload, w, h)
                }
                sendType1(h264Payload, 1920f, 1080f)
                sendType1(hevcPayload, 1920f, 1080f)
                out.flush()
                assertTrue("Timed out waiting for valid video formats", validSeen.await(5, TimeUnit.SECONDS))
            }
            assertEquals(listOf(1920 to 1080, 1920 to 1080), formats.toList())
        } finally {
            server.stop()
            scope.cancel()
        }
    }
}
