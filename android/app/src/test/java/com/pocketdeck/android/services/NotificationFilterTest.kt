package com.pocketdeck.android.services

import com.pocketdeck.android.protocol.DeckLinkConnector
import com.pocketdeck.android.protocol.DeckLinkFraming
import com.pocketdeck.android.protocol.DeckLinkHostServer
import com.pocketdeck.android.protocol.SessionCallbacks
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class NotificationFilterTest {

    @get:Rule
    val tmp = TemporaryFolder()

    @Test
    fun testNotificationFilterAndPayloadTruncation() {
        assertFalse(
            NotificationFilter.shouldForward(
                enabled = false,
                packageName = "com.example.chat",
                selfPackage = "com.pocketdeck.android",
                isOngoing = false,
                isGroupSummary = false,
                title = "Hello",
                text = "World",
            )
        )
        assertFalse(
            NotificationFilter.shouldForward(
                enabled = true,
                packageName = "com.pocketdeck.android",
                selfPackage = "com.pocketdeck.android",
                isOngoing = false,
                isGroupSummary = false,
                title = "Self",
                text = "Ignored",
            )
        )
        assertFalse(
            NotificationFilter.shouldForward(
                enabled = true,
                packageName = "com.example.music",
                selfPackage = "com.pocketdeck.android",
                isOngoing = true,
                isGroupSummary = false,
                title = "Playing",
                text = "Song",
            )
        )
        assertFalse(
            NotificationFilter.shouldForward(
                enabled = true,
                packageName = "com.example.chat",
                selfPackage = "com.pocketdeck.android",
                isOngoing = false,
                isGroupSummary = true,
                title = "2 messages",
                text = "Summary",
            )
        )
        assertFalse(
            NotificationFilter.shouldForward(
                enabled = true,
                packageName = "com.example.chat",
                selfPackage = "com.pocketdeck.android",
                isOngoing = false,
                isGroupSummary = false,
                title = "  ",
                text = "",
            )
        )
        assertTrue(
            NotificationFilter.shouldForward(
                enabled = true,
                packageName = "com.example.chat",
                selfPackage = "com.pocketdeck.android",
                isOngoing = false,
                isGroupSummary = false,
                title = "Tin mới",
                text = "Xin chào",
            )
        )

        val payload = PhoneNotification(
            op = "posted",
            key = "k1",
            packageName = "com.example.chat",
            appName = "A".repeat(100),
            title = "T".repeat(200),
            text = "B".repeat(500),
            timestampMs = 1730000000000L,
        ).toPayload()
        assertEquals(60, (payload["app_name"] as String).length)
        assertEquals(120, (payload["title"] as String).length)
        assertEquals(300, (payload["text"] as String).length)
    }

    @Test
    fun testBroadcastNotificationOverDeckLink() = runBlocking {
        assertEquals(0x09, DeckLinkFraming.CH_NOTIFICATION)
        val received = CompletableDeferred<Map<String, Any?>>()
        val host = DeckLinkHostServer(
            deviceId = "111222333",
            deviceName = "Android",
            passwordProvider = { "654321" },
            bindHost = "127.0.0.1",
            requestedPort = 0,
            downloadDir = tmp.newFolder("host_dl"),
        )
        val port = host.start()
        try {
            val client = DeckLinkConnector.connect(
                host = "127.0.0.1",
                port = port,
                password = "654321",
                clientId = "444555666",
                clientName = "PC",
                platform = "windows",
                callbacks = SessionCallbacks(onNotification = { if (!received.isCompleted) received.complete(it) }),
                downloadDir = tmp.newFolder("client_dl"),
            )
            try {
                host.broadcastNotification(
                    PhoneNotification(
                        op = "posted",
                        key = "k2",
                        packageName = "com.example.chat",
                        appName = "Thử nghiệm",
                        title = "Tiêu đề",
                        text = "Nội dung có dấu tiếng Việt",
                        timestampMs = 1730000000001L,
                    ).toPayload()
                )
                val got = withTimeout(5_000L) { received.await() }
                assertEquals("posted", got["op"])
                assertEquals("k2", got["key"])
                assertEquals("Nội dung có dấu tiếng Việt", got["text"])
            } finally {
                client.close()
            }
        } finally {
            host.stop()
        }
    }
}
