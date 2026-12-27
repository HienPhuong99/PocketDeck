package com.pocketdeck.android.services

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PasswordTypingTest {
    @Test
    fun `dots never end up in the password`() {
        assertEquals("", textBehindDots("", "old"))
        assertEquals("abc", textBehindDots("•••", "abc"))
        assertEquals("abc", textBehindDots("••c", "abc")) // Android shows the last letter for a moment
        assertNull(textBehindDots("•••", ""))
        assertNull(textBehindDots("••••", "abc"))
        assertEquals("abcd", textBehindDots("abcd", ""))
    }
}
