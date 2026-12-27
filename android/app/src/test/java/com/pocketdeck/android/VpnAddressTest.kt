package com.pocketdeck.android

import com.pocketdeck.android.services.isVpnAddress
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VpnAddressTest {
    @Test
    fun onlyTheSharedRangeCounts() {
        assertTrue(isVpnAddress("100.64.0.1"))
        assertTrue(isVpnAddress("100.127.255.254"))
        assertFalse(isVpnAddress("100.63.0.1"))
        assertFalse(isVpnAddress("100.128.0.1"))
        assertFalse(isVpnAddress("192.168.1.10"))
        assertFalse(isVpnAddress("100"))
    }
}
