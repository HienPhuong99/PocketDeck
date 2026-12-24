package com.pocketdeck.android.protocol

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.DataInputStream
import java.net.Socket

/** DeckLink v2 handshake: published CPace test vectors, wrong passwords, broken shares, and v1 peers. */
class CPaceTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private fun h(s: String) = DeckLinkFraming.fromHex(s)

    private val lowOrder = listOf(
        "00".repeat(32),
        "01" + "00".repeat(31),
        "ec" + "ff".repeat(30) + "7f",
        "e0eb7a7c3b41b8ae1656e3faf19fc46ada098deb9c32b1fd866205165f49b800",
        "5f9c95bca3508c24b1d0b1559c83ef5b04445cc4581c8e86d8224eddd09f1157",
        "ed" + "ff".repeat(30) + "7f",
        "ee" + "ff".repeat(30) + "7f",
    )

    /** draft-irtf-cfrg-cpace-20, appendix B.1. */
    @Test
    fun publishedVectors() {
        val sid = h("7e4b4791d6a8ef019b936c79fb7f2c57")
        val ya = h("21b4f4bd9e64ed355c3eb676a28ebedaf6d8f17bdc365995b319097153044080")
        val yb = h("848b0779ff415f0af4ea14df9dd1d3c29ac41d836c7808896c4eba19c51ac40a")
        val ci = byteArrayOf(11) + "A_initiator".toByteArray() + byteArrayOf(11) + "B_responder".toByteArray()
        val g = CPace.generator("Password".toByteArray(), ci, sid)
        assertArrayEquals(h("d04bf6d41f6a289632a2e929fa29bebd51092512a7829fdde7d314b62f05a73f"), g)
        val shareA = CPace.scalarMult(ya, g)
        val shareB = CPace.scalarMult(yb, g)
        assertArrayEquals(h("1d13c89278cdadd826f6d8d7f887701430f8380ddc17611cdd6dc989ce0c9f32"), shareA)
        assertArrayEquals(h("248cccf6d5cdc3646f0ad593f9e6cef4e69d4945f8372e623512ecea32185623"), shareB)
        val k = CPace.scalarMult(ya, shareB)
        assertArrayEquals(h("5b067effbdc0b2a0e1d907b21ebb25cfedb96a852179a847c37e43ee71322c6b"), k)
        assertArrayEquals(k, CPace.scalarMult(yb, shareA))
        assertEquals(
            "6e19b875f7a561d6b3ca3dbb9ef42ac55de3e717881018204b8922b4d5e53bb2" +
                "aa82c300bea7b65d2b671da71922ddf6472301b79bc270adfa8bf413285f2263",
            DeckLinkFraming.toHex(CPace.sessionSecret(sid, k, shareA, "ADa".toByteArray(), shareB, "ADb".toByteArray())),
        )
    }

    /** Same digest in test_cpace.py: both map branches and passwords of 0 to 398 bytes. */
    @Test
    fun generatorsMatchPython() {
        val sha = java.security.MessageDigest.getInstance("SHA-256")
        for (n in 0 until 200) sha.update(CPace.generator("ă".repeat(n).toByteArray(), "PocketDeck-v2".toByteArray(), ByteArray(32)))
        assertEquals("72aa2a71fe7f22bfc234b8e72d7d7e693fbcde3d77d9e898f5e85a1a91cd6942", DeckLinkFraming.toHex(sha.digest()))
    }

    @Test
    fun lowOrderPointsAreRefused() {
        val s = h("af46e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449aff")
        for (p in lowOrder) assertTrue(p, runCatching { CPace.scalarMult(s, h(p)) }.exceptionOrNull() is IllegalArgumentException)
        // bit 255 is ignored, as RFC 7748 asks
        assertEquals(
            "d8e2c776bbacd510d09fd9278b7edcd25fc5ae9adfba3b6e040e8d3b71b21806",
            DeckLinkFraming.toHex(CPace.scalarMult(s, h("da" + "ff".repeat(31)))),
        )
    }

    @Test
    fun wrongPasswordAndBrokenSharesAreRefusedThenLockedOut() = runBlocking {
        val server = DeckLinkHostServer("123456789", "Host", { " mật khẩu " }, "127.0.0.1", 0, downloadDir = tmp.newFolder())
        val port = server.start()
        suspend fun connect(password: String) =
            DeckLinkConnector.connect("127.0.0.1", port, password, "111111111", "Phone", downloadDir = tmp.newFolder())
        try {
            connect("mật khẩu").close("done")
            val wrong = runCatching { connect("123456") }.exceptionOrNull()
            assertTrue("$wrong", wrong is AuthenticationException && "Sai mật khẩu" in wrong.message!!)

            val good = mapOf("op" to "auth", "client_nonce" to "11".repeat(32), "share" to "09" + "00".repeat(31), "proof" to "00".repeat(32))
            for (change in listOf("share" to lowOrder[0], "share" to "09", "share" to "zz", "client_nonce" to "11")) {
                Socket("127.0.0.1", port).use { s ->
                    s.soTimeout = 5_000
                    val input = DataInputStream(s.getInputStream())
                    DeckLinkFraming.readFrame(input)
                    val body = DeckLinkFraming.packJson(good + change)
                    s.getOutputStream().write(DeckLinkFraming.packFrame(DeckLinkFraming.CH_AUTH, 0L, body))
                    assertEquals("$change", "auth_fail", DeckLinkFraming.unpackJson(DeckLinkFraming.readFrame(input).payload).strVal("op"))
                }
            }
            val locked = runCatching { connect("mật khẩu") }.exceptionOrNull()
            assertTrue("$locked", locked is AuthenticationException && "Quá nhiều lần" in locked.message!!)
        } finally {
            server.stop()
        }
    }

    @Test
    fun olderAppGetsAClearMessage() {
        val frame = DeckLinkFraming.packFrame(DeckLinkFraming.CH_AUTH, 0L, "{}".toByteArray()).also { it[2] = 1 }
        val e = runCatching { DeckLinkFraming.readFrame(DataInputStream(ByteArrayInputStream(frame))) }.exceptionOrNull()
        assertTrue("$e", e is ProtocolException && "cập nhật cả hai ứng dụng" in e.message!!)
    }
}
