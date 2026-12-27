package com.pocketdeck.android.ui

import android.graphics.Bitmap
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter

// Three colors: paper, ink and one clay accent. The rest are tints of the first two.
val Paper = Color(0xFFFAF9F5)
val CardWhite = Color(0xFFFFFFFF)
val Sand = Color(0xFFF0EEE6)
val Line = Color(0xFFE3E0D6)
val Ink = Color(0xFF1F1E1B)
val InkSoft = Color(0xFF6E6B63)
val Clay = Color(0xFFB5532F)

// Every slot the widgets use is set, or Material falls back to its own purple tints.
private val PocketDeckColorScheme = lightColorScheme(
    primary = Clay,
    onPrimary = CardWhite,
    primaryContainer = Sand,
    onPrimaryContainer = Ink,
    secondary = InkSoft,
    onSecondary = CardWhite,
    secondaryContainer = Sand,
    onSecondaryContainer = Ink,
    tertiary = Clay,
    onTertiary = CardWhite,
    background = Paper,
    onBackground = Ink,
    surface = CardWhite,
    onSurface = Ink,
    surfaceVariant = Sand,
    onSurfaceVariant = InkSoft,
    surfaceTint = CardWhite,
    surfaceContainerLowest = CardWhite,
    surfaceContainerLow = CardWhite,
    surfaceContainer = CardWhite,
    surfaceContainerHigh = CardWhite,
    surfaceContainerHighest = Sand,
    inverseSurface = Ink,
    inverseOnSurface = Paper,
    inversePrimary = Paper,
    outline = Color(0xFFA8A498),
    outlineVariant = Line,
    error = Clay,
    onError = CardWhite,
)

val TabularTextStyle = TextStyle(
    fontFamily = FontFamily.Monospace,
    fontFeatureSettings = "tnum",
)

private val PocketDeckTypography = Typography(
    headlineSmall = TextStyle(fontFamily = FontFamily.Serif, fontWeight = FontWeight.Medium, fontSize = 22.sp, lineHeight = 28.sp),
    titleMedium = TextStyle(fontWeight = FontWeight.SemiBold, fontSize = 16.sp, lineHeight = 22.sp),
    bodyMedium = TextStyle(fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 20.sp),
    bodySmall = TextStyle(fontWeight = FontWeight.Normal, fontSize = 12.sp, lineHeight = 17.sp),
    labelMedium = TextStyle(fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp),
)

@Composable
fun PocketDeckTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = PocketDeckColorScheme,
        typography = PocketDeckTypography,
        content = content,
    )
}

@Composable
fun rememberQrBitmap(content: String, sizePx: Int = 512): ImageBitmap? {
    return remember(content, sizePx) {
        if (content.isBlank()) return@remember null
        runCatching {
            val hints = mapOf(
                EncodeHintType.CHARACTER_SET to "UTF-8",
                EncodeHintType.MARGIN to 1,
            )
            val matrix = QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, sizePx, sizePx, hints)
            val pixels = IntArray(sizePx * sizePx)
            val black = 0xFF1F1E1B.toInt()
            val white = 0xFFFFFFFF.toInt()
            for (y in 0 until sizePx) {
                val offset = y * sizePx
                for (x in 0 until sizePx) {
                    pixels[offset + x] = if (matrix.get(x, y)) black else white
                }
            }
            Bitmap.createBitmap(pixels, sizePx, sizePx, Bitmap.Config.ARGB_8888).asImageBitmap()
        }.getOrNull()
    }
}

fun formatBytes(bytes: Long): String {
    if (bytes < 1024L) return "$bytes B"
    val kb = bytes / 1024.0
    if (kb < 1024.0) return String.format(java.util.Locale.US, "%.1f KB", kb)
    val mb = kb / 1024.0
    if (mb < 1024.0) return String.format(java.util.Locale.US, "%.1f MB", mb)
    val gb = mb / 1024.0
    return String.format(java.util.Locale.US, "%.2f GB", gb)
}

fun formatSpeed(bps: Double): String {
    if (bps <= 1.0) return "0 KB/s"
    return "${formatBytes(bps.toLong())}/s"
}

fun formatEta(seconds: Double?): String {
    if (seconds == null || seconds.isNaN() || seconds.isInfinite()) return "--:--"
    val s = seconds.toInt().coerceAtLeast(0)
    val m = s / 60
    val rem = s % 60
    return "%02d:%02d".format(m, rem)
}
