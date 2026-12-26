package com.pocketdeck.android.services

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

class NotificationForwarderService : NotificationListenerService() {

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (!enabled || sbn == null) return
        val notification = sbn.notification ?: return
        val extras = notification.extras
        val title = extras?.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        val bigText = extras?.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString()
        val text = (bigText ?: extras?.getCharSequence(Notification.EXTRA_TEXT)?.toString()).orEmpty()
        val isGroupSummary = (notification.flags and Notification.FLAG_GROUP_SUMMARY) != 0

        if (!NotificationFilter.shouldForward(
                enabled = enabled,
                packageName = sbn.packageName.orEmpty(),
                selfPackage = packageName,
                isOngoing = sbn.isOngoing,
                isGroupSummary = isGroupSummary,
                title = title,
                text = text,
            )
        ) {
            return
        }

        val appName = runCatching {
            val info = packageManager.getApplicationInfo(sbn.packageName, 0)
            packageManager.getApplicationLabel(info).toString()
        }.getOrDefault(sbn.packageName)

        val payload = PhoneNotification(
            op = "posted",
            key = sbn.key.orEmpty(),
            packageName = sbn.packageName.orEmpty(),
            appName = appName,
            title = title,
            text = text,
            timestampMs = sbn.postTime,
        ).toPayload()
        onNotificationEvent?.invoke(payload)
    }

    override fun onNotificationRemoved(sbn: StatusBarNotification?) {
        if (!enabled || sbn == null) return
        val pkg = sbn.packageName.orEmpty()
        if (pkg.isBlank() || pkg == packageName) return
        onNotificationEvent?.invoke(
            mapOf(
                "op" to "removed",
                "key" to sbn.key.orEmpty(),
                "package" to pkg,
                "ts" to System.currentTimeMillis(),
            )
        )
    }

    companion object {
        @Volatile
        var enabled: Boolean = false

        @Volatile
        var onNotificationEvent: ((Map<String, Any?>) -> Unit)? = null
    }
}
