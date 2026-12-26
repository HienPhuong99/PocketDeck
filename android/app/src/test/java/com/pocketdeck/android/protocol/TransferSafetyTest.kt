package com.pocketdeck.android.protocol

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeNoException
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.DataInputStream
import java.io.File
import java.net.Socket
import java.nio.file.Files
import java.util.Collections

/** Lost files, crashes and bypasses that a bad network, a bad request or an equal file name could cause. */
class TransferSafetyTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private suspend fun waitUntil(ms: Long = 8_000L, cond: () -> Boolean) = withTimeout(ms) { while (!cond()) delay(20) }

    private fun http(port: Int, head: String, body: String = ""): String = Socket("127.0.0.1", port).use { s ->
        s.soTimeout = 5_000
        s.getOutputStream().write("$head\r\n\r\n$body".toByteArray())
        s.shutdownOutput()
        s.getInputStream().readBytes().decodeToString().substringBefore("\r\n")
    }

    /** Host session, client session, server. The password is 111111. */
    private suspend fun connect(hostDir: File, hostCallbacks: SessionCallbacks = SessionCallbacks(), clientCallbacks: SessionCallbacks = SessionCallbacks()): Triple<DeckLinkSession, DeckLinkSession, DeckLinkHostServer> {
        val ref = CompletableDeferred<DeckLinkSession>()
        val server = DeckLinkHostServer(
            "123456789", "Host", { "111111" }, "127.0.0.1", 0,
            downloadDir = hostDir, sessionFactory = { hostCallbacks }, onSessionStarted = { ref.complete(it) },
        )
        val client = DeckLinkConnector.connect(
            "127.0.0.1", server.start(), "111111", "1", "Client", callbacks = clientCallbacks, downloadDir = tmp.newFolder(),
        )
        return Triple(ref.await(), client, server)
    }

    @Test
    fun webUploadNeverLosesAFile() {
        val dir = tmp.newFolder()
        val portal = WebFilePortal(dir, "127.0.0.1", 0, "1234")
        val port = portal.start()
        val photo = File(dir, "image.jpg").apply { writeText("first") }
        val post = "POST /api/upload?pin=1234&name=image.jpg HTTP/1.1"
        try {
            assertEquals("HTTP/1.1 400 Bad Request", http(port, "$post\r\nContent-Length: 1000", "cut")) // connection lost
            assertEquals("HTTP/1.1 400 Bad Request", http(port, post, "no length"))
            assertEquals("first", photo.readText())
            assertEquals("HTTP/1.1 200 OK", http(port, "$post\r\nContent-Length: 6", "second")) // iPhones name every photo so
            assertEquals("first", photo.readText())
            assertEquals("second", File(dir, "image (2).jpg").readText())
            assertEquals(2, dir.list()!!.size)
        } finally {
            portal.stop()
        }
    }

    @Test
    fun webPortalSurvivesBadRequests() {
        val uncaught = Collections.synchronizedList(mutableListOf<Throwable>())
        val before = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { _, e -> uncaught.add(e) } // on Android this ends the app
        val portal = WebFilePortal(tmp.newFolder(), "127.0.0.1", 0, "1234")
        val port = portal.start()
        try {
            http(port, "GET /?a=%zz HTTP/1.1")
            Socket("127.0.0.1", port).use { s ->
                s.setSoLinger(true, 0) // reset instead of a clean end
                s.getOutputStream().write("GET /api".toByteArray())
                Thread.sleep(100)
            }
            Thread.sleep(300)
            assertEquals("HTTP/1.1 200 OK", http(port, "GET /api/files?pin=1234 HTTP/1.1"))
            assertEquals(emptyList<Throwable>(), uncaught.toList())
        } finally {
            portal.stop()
            Thread.setDefaultUncaughtExceptionHandler(before)
        }
    }

    @Test
    fun lockHoldsForConnectionsOpenedBeforeIt() {
        val server = DeckLinkHostServer("123456789", "Host", { "000030" }, "127.0.0.1", 0, downloadDir = tmp.newFolder())
        val port = server.start()
        val open = (0 until 40).map { Socket("127.0.0.1", port).apply { soTimeout = 5_000 } }
        try {
            val accepted = open.withIndex().filter { (guess, s) ->
                runCatching {
                    val input = DataInputStream(s.getInputStream())
                    val hello = DeckLinkFraming.unpackJson(DeckLinkFraming.readFrame(input).payload)
                    val nonce = DeckLinkFraming.randomNonce()
                    val sid = DeckLinkFraming.fromHex(hello.strVal("server_nonce"))
                    val serverShare = DeckLinkFraming.fromHex(hello.strVal("share"))
                    val (scalar, share) = CPace.newShare("%06d".format(guess), sid)
                    val secret = CPace.sessionSecret(sid, CPace.scalarMult(scalar, serverShare), share, nonce, serverShare, sid)
                    val auth = mapOf(
                        "op" to "auth", "client_nonce" to DeckLinkFraming.toHex(nonce), "share" to DeckLinkFraming.toHex(share),
                        "proof" to DeckLinkFraming.computeAuthProof(secret, sid, nonce, "client"),
                    )
                    s.getOutputStream().write(DeckLinkFraming.packFrame(DeckLinkFraming.CH_AUTH, 0L, DeckLinkFraming.packJson(auth)))
                    DeckLinkFraming.unpackJson(DeckLinkFraming.readFrame(input).payload).strVal("op") == "auth_ok"
                }.getOrDefault(false)
            }
            assertEquals(0, accepted.size)
        } finally {
            open.forEach { it.close() }
            server.stop()
        }
    }

    @Test
    fun rateLimiterChecksNoGuessWhileLocked() {
        val limiter = AuthRateLimiter()
        repeat(5) { assertEquals(false, limiter.attempt("ip") { false }) }
        assertEquals(null, limiter.attempt("ip") { true })
        assertEquals(true, limiter.attempt("other") { true })
    }

    @Test
    fun remoteTouchesKeepTheirOrder() = runBlocking {
        val got = Collections.synchronizedList(mutableListOf<Int>())
        val (_, client, server) = connect(tmp.newFolder(), SessionCallbacks(onControl = { got.add((it["n"] as Number).toInt()) }))
        repeat(500) { client.postControl("touch_move", mapOf("n" to it)) }
        waitUntil { got.size == 500 }
        assertEquals((0 until 500).toList(), got.toList())
        server.stop()
    }

    @Test
    fun receivedFileKeepsAnotherOfThatName() = runBlocking {
        val dir = tmp.newFolder()
        val (_, client, server) = connect(dir)
        File(dir, "a.tar.gz").writeText("old")
        val src = File(tmp.newFolder(), "a.tar.gz").apply { writeText("new content") }
        repeat(2) { assertEquals("completed", client.files.sendItems(listOf(src)).single().status) }
        assertEquals("old", File(dir, "a.tar.gz").readText())
        assertEquals("new content", File(dir, "a.tar (2).gz").readText())

        val same = File(tmp.newFolder(), "a.tar.gz").apply { writeText("old") }
        client.files.sendItems(listOf(same)) // identical: no copy
        assertEquals(setOf("a.tar.gz", "a.tar (2).gz", "a.tar (3).gz"), dir.list()!!.toSet())
        server.stop()
    }

    @Test
    fun connectionLossEndsEveryTransfer() = runBlocking {
        val received = Collections.synchronizedList(mutableListOf<TransferProgress>())
        val sent = Collections.synchronizedList(mutableListOf<TransferProgress>())
        val (host, client, server) = connect(
            tmp.newFolder(), SessionCallbacks(onTransferProgress = { received.add(it) }),
            SessionCallbacks(onTransferProgress = { sent.add(it) }),
        )
        val big = File(tmp.newFolder(), "big.bin").apply { writeBytes(ByteArray(40 * CHUNK_SIZE)) }
        client.files.handleControl(mapOf("op" to "xfer_offer", "xfer_id" to "cd".repeat(16), "rel_path" to "in.bin", "size" to 9L))
        val job = async(kotlinx.coroutines.Dispatchers.Default) { client.files.sendItems(listOf(big)) }
        waitUntil { received.any { it.status == "active" } }
        client.files.pauseTransfer(received.first().xferId)
        host.close()
        assertEquals("error", withTimeout(5_000L) { job.await() }.single().status) // also when it was paused
        waitUntil { received.last().status == "error" && sent.any { it.filename == "in.bin" && it.status == "error" } }
        server.stop()
    }

    @Test
    fun tooMuchDataFailsOnlyThatFile() = runBlocking {
        val (host, client, server) = connect(tmp.newFolder())
        val id = "ab".repeat(16)
        host.files.handleControl(mapOf("op" to "xfer_offer", "xfer_id" to id, "rel_path" to "x.bin", "size" to 3L))
        host.files.handleData(DeckLinkFraming.packFileChunk(DeckLinkFraming.fromHex(id), 0L, ByteArray(10)))
        assertEquals("error", host.files.allTransfers().single { it.xferId == id }.status)
        assertEquals("completed", client.files.sendItems(listOf(tmp.newFile("ok.txt").apply { writeText("ok") })).single().status)
        server.stop()
    }

    @Test
    fun deleteAndRenameTellTheTruth() = runBlocking {
        val storage = tmp.newFolder("storage")
        val download = File(storage, "Download").apply { mkdirs() }
        val fs = AndroidLocalFileSystem(listOf(FsRoot("Storage", storage.path), FsRoot("Download", download.path)))
        val a = File(download, "a.txt").apply { writeText("a") }
        val b = File(download, "b.txt").apply { writeText("b") }

        for (root in listOf(download, storage, tmp.root)) assertTrue(root.path, runCatching { fs.delete(root.path) }.isFailure)
        assertTrue(runCatching { fs.delete(File(download, "missing").path) }.isFailure)
        assertTrue(runCatching { fs.rename(a.path, "b.txt") }.isFailure) // replaced b.txt on Android
        assertEquals("a", a.readText())
        assertEquals("b", b.readText())
        assertEquals("A.txt", File(fs.rename(a.path, "A.txt")).name)
        fs.delete(b.path)
        assertEquals(listOf("A.txt"), download.list()!!.toList())

        val lower = File(download, "a.txt").apply { if (!exists()) writeText("other") }
        if (download.list()!!.size == 2) { // the file system tells a.txt from A.txt (Android, Linux)
            assertTrue(runCatching { fs.rename(lower.path, "A.txt") }.isFailure)
            assertEquals("a", File(download, "A.txt").readText())
        }
    }

    @Test
    fun deletingALinkKeepsItsTarget() = runBlocking {
        val outside = tmp.newFolder("outside")
        val kept = File(outside, "photo.jpg").apply { writeText("photo") }
        val folder = tmp.newFolder("folder")
        val links = listOf(File(folder, "inside"), File(tmp.root, "direct"))
        try {
            links.forEach { Files.createSymbolicLink(it.toPath(), outside.toPath()) }
        } catch (e: Exception) {
            assumeNoException("Links need a privilege on Windows", e)
        }
        val fs = AndroidLocalFileSystem(listOf(FsRoot("Storage", tmp.newFolder().path)))
        fs.delete(links[1].path)
        fs.delete(folder.path)
        assertTrue(!folder.exists() && !Files.isSymbolicLink(links[1].toPath()))
        assertEquals("photo", kept.readText())
    }

    @Test
    fun secondCopyKeepsTheExtension() {
        val dir = tmp.newFolder()
        for ((name, second) in listOf(".nomedia" to ".nomedia (2)", "a.jpg" to "a (2).jpg", "README" to "README (2)")) {
            File(dir, name).writeText("old")
            assertEquals(second, moveKeepingBoth(tmp.newFile().apply { writeText("new") }, File(dir, name)).name)
        }
    }

    @Test
    fun controlsAreNeverWrittenOnTheCallersThread() {
        // Android throws NetworkOnMainThreadException when the UI thread writes to a socket.
        val writer = java.util.concurrent.CompletableFuture<Thread>()
        val out = object : java.io.OutputStream() {
            override fun write(b: Int) { writer.complete(Thread.currentThread()) }
        }
        val session = DeckLinkSession(
            java.net.Socket(), java.io.DataInputStream(java.io.ByteArrayInputStream(ByteArray(0))),
            java.io.BufferedOutputStream(out),
            SessionCipher(ByteArray(32), DeckLinkFraming.DIR_CLIENT_TO_SERVER, DeckLinkFraming.DIR_SERVER_TO_CLIENT),
            1L, 2L, PeerInfo("1", "PC", "windows", "127.0.0.1"),
            downloadDir = java.io.File(System.getProperty("java.io.tmpdir")!!),
        )
        session.postControl("touch_down", mapOf("nx" to 0.5))
        org.junit.Assert.assertNotSame(Thread.currentThread(), writer.get(5, java.util.concurrent.TimeUnit.SECONDS))
    }
}
