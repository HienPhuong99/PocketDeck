package com.pocketdeck.android.services

data class PhoneNotification(
    val op: String,
    val key: String,
    val packageName: String,
    val appName: String,
    val title: String,
    val text: String,
    val timestampMs: Long,
) {
    fun toPayload(): Map<String, Any?> = mapOf(
        "op" to op,
        "key" to key,
        "package" to packageName,
        "app_name" to appName.trim().take(60),
        "title" to title.trim().take(120),
        "text" to text.trim().take(300),
        "ts" to timestampMs,
    )
}

object NotificationFilter {
    fun shouldForward(
        enabled: Boolean,
        packageName: String,
        selfPackage: String,
        isOngoing: Boolean,
        isGroupSummary: Boolean,
        title: String,
        text: String,
    ): Boolean {
        if (!enabled) return false
        if (packageName.isBlank() || packageName == selfPackage) return false
        if (isOngoing || isGroupSummary) return false
        return title.isNotBlank() || text.isNotBlank()
    }
}
