package org.zphone.android

import android.app.Application
import org.zphone.android.sip.SipCoreManager

class ZPhoneApp : Application() {
    lateinit var sipManager: SipCoreManager
        private set

    override fun onCreate() {
        super.onCreate()
        sipManager = SipCoreManager(this)
    }
}
