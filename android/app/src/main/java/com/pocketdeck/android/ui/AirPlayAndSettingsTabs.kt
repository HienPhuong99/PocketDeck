package com.pocketdeck.android.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.view.SurfaceHolder
import android.view.SurfaceView
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.CastConnected
import androidx.compose.material.icons.rounded.Fullscreen
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import com.pocketdeck.android.state.PocketDeckEngine

@Composable
fun AirPlayTab(onOpenFullscreenAirPlay: () -> Unit) {
    val settings by PocketDeckEngine.settings.collectAsState()
    val airPlay by PocketDeckEngine.airPlay.collectAsState()
    val primaryIp = settings.lanIps.firstOrNull() ?: "Chưa có Wi-Fi"

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = CardWhite),
            border = BorderStroke(1.dp, Line),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Nhận màn hình iPhone", style = MaterialTheme.typography.titleMedium)
                        Text(
                            text = "iPhone, iPad hoặc Mac chiếu lên máy này qua AirPlay.",
                            style = MaterialTheme.typography.bodySmall,
                            color = InkSoft,
                        )
                    }
                    Spacer(Modifier.width(12.dp))
                    Switch(
                        checked = airPlay.receiverEnabled,
                        onCheckedChange = { PocketDeckEngine.setAirPlayEnabled(it) },
                    )
                }

                HorizontalDivider(color = Line)

                Text(
                    text = if (airPlay.receiverEnabled) {
                        "Trên iPhone, chọn tên \"${settings.deviceName}\""
                    } else {
                        "Đang tắt"
                    },
                    style = TabularTextStyle.copy(fontSize = 12.sp),
                    color = InkSoft,
                )

                if (airPlay.streamingClientName.isNotEmpty()) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Button(onClick = onOpenFullscreenAirPlay, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Rounded.Fullscreen, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("Toàn màn hình / PiP", fontWeight = FontWeight.SemiBold)
                        }
                        FilledTonalButton(onClick = { PocketDeckEngine.toggleAirPlayMute() }) {
                            Icon(
                                if (airPlay.audioMuted) Icons.AutoMirrored.Rounded.VolumeOff else Icons.AutoMirrored.Rounded.VolumeUp,
                                contentDescription = "Âm thanh",
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                }
            }
        }

        if (airPlay.receiverEnabled) {
            val ratio = (airPlay.videoWidth.toFloat() / airPlay.videoHeight.coerceAtLeast(1).toFloat())
                .coerceIn(0.42f, 2.2f)

            Card(
                colors = CardDefaults.cardColors(containerColor = Color.Black),
                border = BorderStroke(1.dp, Line),
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .aspectRatio(ratio.coerceAtLeast(0.56f)),
                    contentAlignment = Alignment.Center,
                ) {
                    AndroidView(
                        factory = { ctx ->
                            SurfaceView(ctx).apply {
                                holder.addCallback(object : SurfaceHolder.Callback {
                                    override fun surfaceCreated(h: SurfaceHolder) {
                                        PocketDeckEngine.airPlayVideoDecoder.attachSurface(
                                            h.surface,
                                            airPlay.videoWidth,
                                            airPlay.videoHeight,
                                        )
                                    }

                                    override fun surfaceChanged(h: SurfaceHolder, format: Int, width: Int, height: Int) {}

                                    override fun surfaceDestroyed(h: SurfaceHolder) {
                                        PocketDeckEngine.airPlayVideoDecoder.detachSurface()
                                    }
                                })
                            }
                        },
                        modifier = Modifier.fillMaxSize().clip(RoundedCornerShape(16.dp)),
                    )

                    if (airPlay.streamingClientName.isEmpty()) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                            modifier = Modifier
                                .background(Paper.copy(alpha = 0.88f), RoundedCornerShape(12.dp))
                                .padding(20.dp),
                        ) {
                            Icon(Icons.Rounded.CastConnected, null, tint = Clay, modifier = Modifier.size(40.dp))
                            Text(
                                text = "Đang chờ kết nối từ iPhone / iPad...",
                                style = MaterialTheme.typography.titleMedium,
                            )
                            Text(
                                text = "1. Kết nối iPhone cùng mạng Wi-Fi ($primaryIp)\n" +
                                    "2. Mở Trung tâm điều khiển → Phản chiếu màn hình\n" +
                                    "3. Chọn \"${settings.deviceName}\"",
                                style = MaterialTheme.typography.bodySmall,
                                color = InkSoft,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun SettingsTab() {
    val context = LocalContext.current
    val current by PocketDeckEngine.settings.collectAsState()

    var name by rememberSaveable(current.deviceName) { mutableStateOf(current.deviceName) }
    var fixedPass by rememberSaveable(current.fixedPassword) { mutableStateOf(current.fixedPassword) }
    var maxDim by rememberSaveable(current.maxVideoDim) { mutableIntStateOf(current.maxVideoDim) }
    var bitrate by rememberSaveable(current.bitrateMbps) { mutableIntStateOf(current.bitrateMbps) }
    var fps by rememberSaveable(current.fps) { mutableIntStateOf(current.fps) }
    var shareAudio by rememberSaveable(current.shareInternalAudio) { mutableStateOf(current.shareInternalAudio) }
    var forwardNotifs by rememberSaveable(current.forwardNotifications) { mutableStateOf(current.forwardNotifications) }
    var airPlayHevc by rememberSaveable(current.airPlayHevc) { mutableStateOf(current.airPlayHevc) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = CardWhite),
            border = BorderStroke(1.dp, Line),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Máy này", style = MaterialTheme.typography.titleMedium)

                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text("Tên máy") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )

                OutlinedTextField(
                    value = fixedPass,
                    onValueChange = { fixedPass = it },
                    label = { Text("Mật khẩu cố định (không bắt buộc)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )

                HorizontalDivider(color = Line)

                Text("Hình và tiếng khi chiếu", style = MaterialTheme.typography.titleMedium)

                Text("Độ nét", style = MaterialTheme.typography.bodySmall, color = InkSoft)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(960 to "Thường", 1280 to "Nét", 1920 to "Rất nét").forEach { (v, label) ->
                        FilterChip(selected = maxDim == v, onClick = { maxDim = v }, label = { Text(label) })
                    }
                }

                Text("Băng thông (Mbps)", style = MaterialTheme.typography.bodySmall, color = InkSoft)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(2, 4, 8, 12).forEach { mb ->
                        FilterChip(selected = bitrate == mb, onClick = { bitrate = mb }, label = { Text("$mb") })
                    }
                }

                Text("Tốc độ khung hình", style = MaterialTheme.typography.bodySmall, color = InkSoft)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(30, 60).forEach { f ->
                        FilterChip(selected = fps == f, onClick = { fps = f }, label = { Text("$f FPS") })
                    }
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Gửi kèm tiếng của máy", style = MaterialTheme.typography.bodyMedium)
                        Text("Cần Android 10 trở lên", style = MaterialTheme.typography.bodySmall, color = InkSoft)
                    }
                    Switch(checked = shareAudio, onCheckedChange = { shareAudio = it })
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Hiện thông báo của máy này trên máy tính", style = MaterialTheme.typography.bodyMedium)
                        Text("Cần quyền đọc thông báo ở dưới", style = MaterialTheme.typography.bodySmall, color = InkSoft)
                    }
                    Switch(checked = forwardNotifs, onCheckedChange = { forwardNotifs = it })
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("AirPlay H.265 / 4K (thử nghiệm)", style = MaterialTheme.typography.bodyMedium)
                        Text("Tắt rồi bật lại đầu nhận AirPlay để áp dụng", style = MaterialTheme.typography.bodySmall, color = InkSoft)
                    }
                    Switch(checked = airPlayHevc, onCheckedChange = { airPlayHevc = it })
                }

                Button(
                    onClick = {
                        PocketDeckEngine.updateSettings(
                            deviceName = name,
                            fixedPassword = fixedPass,
                            maxVideoDim = maxDim,
                            bitrateMbps = bitrate,
                            fps = fps,
                            shareInternalAudio = shareAudio,
                            forwardNotifications = forwardNotifs,
                            airPlayHevc = airPlayHevc,
                        )
                    },
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(10.dp),
                ) {
                    Icon(Icons.Rounded.Save, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Lưu cài đặt", fontWeight = FontWeight.Bold)
                }
            }
        }

        Card(
            colors = CardDefaults.cardColors(containerColor = CardWhite),
            border = BorderStroke(1.dp, Line),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Quyền trên máy này", style = MaterialTheme.typography.titleMedium)

                OutlinedButton(
                    onClick = {
                        runCatching {
                            context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Trợ năng, để máy tính chạm và gõ")
                }

                OutlinedButton(
                    onClick = {
                        runCatching {
                            context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Đọc thông báo")
                }

                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                    OutlinedButton(
                        onClick = {
                            runCatching {
                                val uri = Uri.parse("package:${context.packageName}")
                                context.startActivity(Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, uri))
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text("Xem mọi tệp")
                    }
                }

                HorizontalDivider(color = Line)
                Text(
                    text = "PocketDeck v${com.pocketdeck.android.BuildConfig.VERSION_NAME}, mã nguồn mở GPL-3.0",
                    style = MaterialTheme.typography.bodySmall,
                    color = InkSoft,
                )
            }
        }
    }
}
