package com.pocketdeck.android.protocol

import org.bouncycastle.math.ec.rfc7748.X25519
import java.io.ByteArrayOutputStream
import java.math.BigInteger
import java.security.MessageDigest

/**
 * CPace password-authenticated key exchange, suite CPACE-X25519-SHA512 (draft-irtf-cfrg-cpace-20).
 * The byte-for-byte twin is `windows/pocketdeck/protocol/cpace.py`.
 */
object CPace {
    private val DSI = "CPace255".toByteArray()
    private val P = BigInteger.ONE.shiftLeft(255) - BigInteger.valueOf(19)
    private val A = BigInteger.valueOf(486662)
    private val CHANNEL = "PocketDeck-v2".toByteArray()

    /** Concatenates parts, each behind its LEB128 length. */
    private fun lv(vararg parts: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        for (part in parts) {
            var n = part.size
            while (n > 127) {
                out.write((n and 127) or 128)
                n = n ushr 7
            }
            out.write(n)
            out.write(part, 0, part.size)
        }
        return out.toByteArray()
    }

    private fun sha512(data: ByteArray) = MessageDigest.getInstance("SHA-512").digest(data)

    /** Maps the password to a curve point (Elligator2). */
    fun generator(password: ByteArray, channel: ByteArray, sid: ByteArray): ByteArray {
        // ponytail: BigInteger is not constant-time. Timing it over Wi-Fi is not practical; use a
        // native Elligator2 if BouncyCastle gains one.
        val pad = ByteArray(maxOf(0, 128 - 1 - lv(password).size - lv(DSI).size))
        val digest = sha512(lv(DSI, password, pad, channel, sid)).copyOf(32)
        val r = BigInteger(1, digest.reversedArray()).clearBit(255)
        var x = (-A * (BigInteger.ONE + BigInteger.valueOf(2) * r * r).modInverse(P)).mod(P)
        val square = (x * (x * x + A * x + BigInteger.ONE)).modPow(P.shiftRight(1), P)
        if (square == P - BigInteger.ONE) x = (-x - A).mod(P)
        val out = ByteArray(32)
        x.toByteArray().reversedArray().let { it.copyInto(out, 0, 0, minOf(32, it.size)) }
        return out
    }

    /** X25519; refuses a point of the wrong size or one that gives the all-zero result. */
    fun scalarMult(scalar: ByteArray, point: ByteArray): ByteArray {
        require(scalar.size == 32 && point.size == 32) { "X25519 needs 32 bytes" }
        val out = ByteArray(32)
        require(X25519.calculateAgreement(scalar, 0, point, 0, out, 0)) { "Low-order X25519 point" }
        return out
    }

    /** Returns (secret scalar, public share) for one connection. */
    fun newShare(password: String, sid: ByteArray): Pair<ByteArray, ByteArray> {
        val scalar = DeckLinkFraming.randomNonce(32)
        return scalar to scalarMult(scalar, generator(password.trim().toByteArray(Charsets.UTF_8), CHANNEL, sid))
    }

    /** The 64-byte ISK: equal on both sides only when both used the same password. */
    fun sessionSecret(
        sid: ByteArray,
        sharedPoint: ByteArray,
        clientShare: ByteArray,
        clientData: ByteArray,
        serverShare: ByteArray,
        serverData: ByteArray,
    ): ByteArray =
        sha512(lv(DSI + "_ISK".toByteArray(), sid, sharedPoint) + lv(clientShare, clientData) + lv(serverShare, serverData))
}
