#ifndef _WIN32
#define _POSIX_C_SOURCE 200809L
#endif
#define ZPHONE_ENGINE_EXPORTS

#include "zphone_engine.h"

#include <linphone/core.h>
#include <linphone/factory.h>
#include <linphone/callbacks.h>
#include <linphone/chat.h>
#include <linphone/call_params.h>
#if defined(__has_include)
  #if __has_include(<linphone/api/c-payload-type.h>)
    #include <linphone/api/c-payload-type.h>
  #elif __has_include(<linphone/payload_type.h>)
    #include <linphone/payload_type.h>
  #endif
#else
  #include <linphone/payload_type.h>
#endif
#include <linphone/api/c-account.h>
#include <linphone/api/c-account-params.h>
#include <linphone/api/c-address.h>
#include <linphone/api/c-audio-device.h>
#include <linphone/api/c-auth-info.h>
#include <linphone/api/c-call.h>
#include <linphone/api/c-call-log.h>
#include <linphone/api/c-call-stats.h>
#include <linphone/api/c-chat-message.h>
#include <linphone/api/c-chat-message-cbs.h>
#include <linphone/api/c-chat-room.h>
#include <linphone/api/c-chat-room-params.h>
#include <linphone/api/c-nat-policy.h>

#include <mediastreamer2/msfactory.h>
#include <mediastreamer2/msfilter.h>
#include <mediastreamer2/msinterfaces.h>
#include <mediastreamer2/msqueue.h>
#include <mediastreamer2/msvideo.h>
#include <mediastreamer2/allfilters.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef _WIN32
  #ifndef WIN32_LEAN_AND_MEAN
    #define WIN32_LEAN_AND_MEAN
  #endif
  #include <windows.h>
  #include <direct.h>
  typedef CRITICAL_SECTION ZMutex;
  static inline void zmutex_init(ZMutex *m)   { InitializeCriticalSection(m); }
  static inline void zmutex_lock(ZMutex *m)   { EnterCriticalSection(m); }
  static inline void zmutex_unlock(ZMutex *m) { LeaveCriticalSection(m); }
  static inline void zphone_mkdir(const char *p) { _mkdir(p); }
  static inline void zphone_localtime(const time_t *t, struct tm *out) { localtime_s(out, t); }
  static inline int  zphone_strcasecmp(const char *a, const char *b) { return _stricmp(a, b); }
#else
  #include <pthread.h>
  #include <strings.h>
  #include <sys/stat.h>
  #include <unistd.h>
  typedef pthread_mutex_t ZMutex;
  static inline void zmutex_init(ZMutex *m)   { pthread_mutex_init(m, NULL); }
  static inline void zmutex_lock(ZMutex *m)   { pthread_mutex_lock(m); }
  static inline void zmutex_unlock(ZMutex *m) { pthread_mutex_unlock(m); }
  static inline void zphone_mkdir(const char *p) { mkdir(p, 0700); }
  static inline void zphone_localtime(const time_t *t, struct tm *out) { localtime_r(t, out); }
  static inline int  zphone_strcasecmp(const char *a, const char *b) { return strcasecmp(a, b); }
#endif

#define MAX_ACCOUNTS 32
#define MAX_CALLS    32

/* =========================================================================
 * Double-buffered RGB24 video slots shared safely between MSTicker & GTK
 * ========================================================================= */
typedef struct {
    ZMutex   lock;
    uint8_t *rgb;
    size_t   capacity;
    int      width;
    int      height;
    int      stride;
    uint64_t seq;
} VideoSlot;

static VideoSlot g_video_slots[2];
static int       g_video_slots_init = 0;

static void video_slots_ensure_init(void) {
    if (g_video_slots_init) return;
    for (int i = 0; i < 2; i++) {
        zmutex_init(&g_video_slots[i].lock);
        g_video_slots[i].rgb = NULL;
        g_video_slots[i].capacity = 0;
        g_video_slots[i].width = 0;
        g_video_slots[i].height = 0;
        g_video_slots[i].stride = 0;
        g_video_slots[i].seq = 0;
    }
    g_video_slots_init = 1;
}

static inline uint8_t clamp_u8(int v) {
    if (v < 0) return 0;
    if (v > 255) return 255;
    return (uint8_t)v;
}

/* Convert YUV420P MSPicture -> RGB24 into VideoSlot[slot_idx] */
static void video_slot_push_yuv(int slot_idx, const MSPicture *pic) {
    if (slot_idx < 0 || slot_idx > 1 || !pic || pic->w <= 0 || pic->h <= 0) return;
    if (!pic->planes[0] || !pic->planes[1] || !pic->planes[2]) return;

    int w = pic->w;
    int h = pic->h;
    int stride = w * 3;
    size_t needed = (size_t)stride * (size_t)h;

    VideoSlot *slot = &g_video_slots[slot_idx];
    zmutex_lock(&slot->lock);

    if (slot->capacity < needed) {
        uint8_t *nbuf = (uint8_t *)realloc(slot->rgb, needed);
        if (!nbuf) {
            zmutex_unlock(&slot->lock);
            return;
        }
        slot->rgb = nbuf;
        slot->capacity = needed;
    }

    const uint8_t *y_plane = pic->planes[0];
    const uint8_t *u_plane = pic->planes[1];
    const uint8_t *v_plane = pic->planes[2];
    int y_stride = pic->strides[0];
    int u_stride = pic->strides[1];
    int v_stride = pic->strides[2];

    for (int y = 0; y < h; y++) {
        const uint8_t *y_row = y_plane + y * y_stride;
        const uint8_t *u_row = u_plane + (y >> 1) * u_stride;
        const uint8_t *v_row = v_plane + (y >> 1) * v_stride;
        uint8_t *dst = slot->rgb + y * stride;

        for (int x = 0; x < w; x++) {
            int Y = (int)y_row[x] - 16;
            int U = (int)u_row[x >> 1] - 128;
            int V = (int)v_row[x >> 1] - 128;
            if (Y < 0) Y = 0;

            int C = 298 * Y;
            int r = (C + 409 * V + 128) >> 8;
            int g = (C - 100 * U - 208 * V + 128) >> 8;
            int b = (C + 516 * U + 128) >> 8;

            dst[0] = clamp_u8(r);
            dst[1] = clamp_u8(g);
            dst[2] = clamp_u8(b);
            dst += 3;
        }
    }

    slot->width = w;
    slot->height = h;
    slot->stride = stride;
    slot->seq++;

    zmutex_unlock(&slot->lock);
}

/* =========================================================================
 * Custom Mediastreamer2 video display sink ("ZPhoneVideoSink")
 * Works natively on both Wayland and X11 without X11 window reparenting
 * ========================================================================= */
typedef struct {
    uintptr_t window_id;
    int       show_video;
} ZPhoneSinkState;

static void zsink_init(MSFilter *f) {
    ZPhoneSinkState *s = (ZPhoneSinkState *)ms_new0(ZPhoneSinkState, 1);
    s->window_id = 1;
    s->show_video = 1;
    f->data = s;
}

static void zsink_uninit(MSFilter *f) {
    if (f->data) {
        ms_free(f->data);
        f->data = NULL;
    }
}

static void zsink_drain_pin(MSQueue *q, int slot_idx) {
    if (!q) return;
    mblk_t *latest = NULL;
    mblk_t *m = NULL;
    while ((m = ms_queue_get(q)) != NULL) {
        if (latest) freemsg(latest);
        latest = m;
    }
    if (latest) {
        MSPicture pic;
        if (ms_yuv_buf_init_from_mblk(&pic, latest) == 0) {
            video_slot_push_yuv(slot_idx, &pic);
        }
        freemsg(latest);
    }
}

static void zsink_process(MSFilter *f) {
    ZPhoneSinkState *s = (ZPhoneSinkState *)f->data;
    if (!s || !s->show_video) {
        if (f->inputs[0]) ms_queue_flush(f->inputs[0]);
        if (f->inputs[1]) ms_queue_flush(f->inputs[1]);
        return;
    }

    /* window_id == 2 is assigned to preview; window_id == 1 to remote display */
    int pin0_slot = (s->window_id == 2) ? ZPHONE_VIDEO_PREVIEW : ZPHONE_VIDEO_REMOTE;
    if (f->inputs[0]) {
        zsink_drain_pin(f->inputs[0], pin0_slot);
    }
    /* Pin 1 on remote display receives local camera PiP during a video call */
    if (f->inputs[1]) {
        zsink_drain_pin(f->inputs[1], ZPHONE_VIDEO_PREVIEW);
    }
}

static int zsink_set_native_window_id(MSFilter *f, void *arg) {
    ZPhoneSinkState *s = (ZPhoneSinkState *)f->data;
    if (s && arg) {
        s->window_id = *(uintptr_t *)arg;
    }
    return 0;
}

static int zsink_get_native_window_id(MSFilter *f, void *arg) {
    ZPhoneSinkState *s = (ZPhoneSinkState *)f->data;
    if (s && arg) {
        *(uintptr_t *)arg = s->window_id;
    }
    return 0;
}

static int zsink_show_video(MSFilter *f, void *arg) {
    ZPhoneSinkState *s = (ZPhoneSinkState *)f->data;
    if (s && arg) {
        s->show_video = *(bool_t *)arg ? 1 : 0;
    }
    return 0;
}

static int zsink_noop(MSFilter *f, void *arg) {
    (void)f;
    (void)arg;
    return 0;
}

static MSFilterMethod zsink_methods[] = {
    { MS_VIDEO_DISPLAY_SET_NATIVE_WINDOW_ID,     zsink_set_native_window_id },
    { MS_VIDEO_DISPLAY_GET_NATIVE_WINDOW_ID,     zsink_get_native_window_id },
    { MS_VIDEO_DISPLAY_SHOW_VIDEO,               zsink_show_video },
    { MS_VIDEO_DISPLAY_ENABLE_AUTOFIT,           zsink_noop },
    { MS_VIDEO_DISPLAY_SET_LOCAL_VIEW_MODE,      zsink_noop },
    { MS_VIDEO_DISPLAY_ENABLE_MIRRORING,         zsink_noop },
    { MS_VIDEO_DISPLAY_SET_LOCAL_VIEW_SCALEFACTOR, zsink_noop },
    { MS_VIDEO_DISPLAY_SET_BACKGROUND_COLOR,     zsink_noop },
    { MS_VIDEO_DISPLAY_SET_DEVICE_ORIENTATION,   zsink_noop },
    { MS_VIDEO_DISPLAY_SET_MODE,                 zsink_noop },
    { 0, NULL }
};

static MSFilterDesc zphone_video_sink_desc = {
    .id         = MS_FILTER_PLUGIN_ID,
    .name       = "ZPhoneVideoSink",
    .text       = "ZPhone thread-safe RGB24 video sink",
    .category   = MS_FILTER_OTHER,
    .enc_fmt    = NULL,
    .ninputs    = 2,
    .noutputs   = 0,
    .init       = zsink_init,
    .preprocess = NULL,
    .process    = zsink_process,
    .postprocess = NULL,
    .uninit     = zsink_uninit,
    .methods    = zsink_methods,
    .flags      = 0
};

/* =========================================================================
 * Engine state & ID mapping tables
 * ========================================================================= */
typedef struct {
    int              account_id;
    LinphoneAccount *account;
} AccountSlot;

typedef struct {
    int           call_id;
    int           account_id;
    LinphoneCall *call;
    char          record_path[512];
} CallSlot;

struct ZPhoneEngine {
    LinphoneCore    *core;
    LinphoneCoreCbs *core_cbs;
    ZPhoneCallbacks  cb;
    char             config_dir[512];
    char             recordings_dir[512];

    AccountSlot      accounts[MAX_ACCOUNTS];
    CallSlot         calls[MAX_CALLS];
    int              next_call_id;
    int              next_msg_id;
    unsigned int     next_record_id;
    int              started;
};

/* =========================================================================
 * String / Enum conversion helpers
 * ========================================================================= */
static const char *reg_state_to_str(LinphoneRegistrationState st) {
    switch (st) {
        case LinphoneRegistrationNone:     return "none";
        case LinphoneRegistrationProgress: return "progress";
        case LinphoneRegistrationOk:       return "ok";
        case LinphoneRegistrationCleared:  return "cleared";
        case LinphoneRegistrationFailed:   return "failed";
        default:                           return "unknown";
    }
}

static const char *call_state_to_str(LinphoneCallState st) {
    switch (st) {
        case LinphoneCallStateIdle:               return "idle";
        case LinphoneCallStateIncomingReceived:   return "incoming";
        case LinphoneCallStatePushIncomingReceived: return "incoming";
        case LinphoneCallStateOutgoingInit:       return "outgoing_init";
        case LinphoneCallStateOutgoingProgress:   return "outgoing_progress";
        case LinphoneCallStateOutgoingRinging:    return "ringing";
        case LinphoneCallStateOutgoingEarlyMedia: return "early_media";
        case LinphoneCallStateConnected:          return "connected";
        case LinphoneCallStateStreamsRunning:     return "streams_running";
        case LinphoneCallStatePausing:            return "pausing";
        case LinphoneCallStatePaused:             return "paused";
        case LinphoneCallStateResuming:           return "resuming";
        case LinphoneCallStateReferred:           return "referred";
        case LinphoneCallStateError:              return "error";
        case LinphoneCallStateEnd:                return "end";
        case LinphoneCallStatePausedByRemote:     return "paused_by_remote";
        case LinphoneCallStateUpdatedByRemote:    return "updated_by_remote";
        case LinphoneCallStateIncomingEarlyMedia: return "incoming_early_media";
        case LinphoneCallStateUpdating:           return "updating";
        case LinphoneCallStateReleased:           return "released";
        default:                                  return "unknown";
    }
}

static const char *enc_to_str(LinphoneMediaEncryption enc) {
    switch (enc) {
        case LinphoneMediaEncryptionSRTP: return "SRTP";
        case LinphoneMediaEncryptionZRTP: return "ZRTP";
        case LinphoneMediaEncryptionDTLS: return "DTLS";
        default:                          return "None";
    }
}

static LinphoneMediaEncryption int_to_enc(int enc) {
    switch (enc) {
        case ZPHONE_ENC_SRTP: return LinphoneMediaEncryptionSRTP;
        case ZPHONE_ENC_ZRTP: return LinphoneMediaEncryptionZRTP;
        case ZPHONE_ENC_DTLS: return LinphoneMediaEncryptionDTLS;
        default:              return LinphoneMediaEncryptionNone;
    }
}

static const char *msg_state_to_str(LinphoneChatMessageState st) {
    switch (st) {
        case LinphoneChatMessageStateIdle:            return "idle";
        case LinphoneChatMessageStateInProgress:      return "in_progress";
        case LinphoneChatMessageStateDelivered:       return "delivered";
        case LinphoneChatMessageStateNotDelivered:    return "not_delivered";
        case LinphoneChatMessageStateDeliveredToUser: return "delivered_to_user";
        case LinphoneChatMessageStateDisplayed:       return "displayed";
        default:                                      return "unknown";
    }
}

static AccountSlot *find_account_slot(ZPhoneEngine *eng, int account_id) {
    for (int i = 0; i < MAX_ACCOUNTS; i++) {
        if (eng->accounts[i].account && eng->accounts[i].account_id == account_id) {
            return &eng->accounts[i];
        }
    }
    return NULL;
}

static int find_account_id_for_address(ZPhoneEngine *eng, const LinphoneAddress *addr) {
    if (!addr) return 0;
    int match = 0;
    const char *u = linphone_address_get_username(addr);
    const char *d = linphone_address_get_domain(addr);
    for (int i = 0; i < MAX_ACCOUNTS; i++) {
        if (!eng->accounts[i].account) continue;
        const LinphoneAccountParams *p = linphone_account_get_params(eng->accounts[i].account);
        const LinphoneAddress *id_addr = p ? linphone_account_params_get_identity_address(p) : NULL;
        if (!id_addr) continue;
        const char *au = linphone_address_get_username(id_addr);
        const char *ad = linphone_address_get_domain(id_addr);
        if (u && au && d && ad && strcmp(u, au) == 0 && strcmp(d, ad) == 0) {
            if (match) return 0;
            match = eng->accounts[i].account_id;
        }
    }
    return match;
}

static CallSlot *find_call_slot_by_id(ZPhoneEngine *eng, int call_id) {
    for (int i = 0; i < MAX_CALLS; i++) {
        if (eng->calls[i].call && eng->calls[i].call_id == call_id) {
            return &eng->calls[i];
        }
    }
    return NULL;
}

static CallSlot *find_or_register_call(ZPhoneEngine *eng, LinphoneCall *call, int account_id_hint) {
    for (int i = 0; i < MAX_CALLS; i++) {
        if (eng->calls[i].call == call) {
            if (account_id_hint > 0) {
                eng->calls[i].account_id = account_id_hint;
            }
            return &eng->calls[i];
        }
    }
    for (int i = 0; i < MAX_CALLS; i++) {
        if (!eng->calls[i].call) {
            eng->calls[i].call = call;
            eng->calls[i].call_id = ++eng->next_call_id;
            eng->calls[i].account_id = account_id_hint;
            eng->calls[i].record_path[0] = '\0';
            if (account_id_hint == 0) {
                const LinphoneCallParams *params = linphone_call_get_params(call);
                LinphoneAccount *account = params ? linphone_call_params_get_account(params) : NULL;
                if (account) {
                    eng->calls[i].account_id = (int)(intptr_t)linphone_account_get_user_data(account);
                } else {
                    const LinphoneCallLog *clog = linphone_call_get_call_log(call);
                    const LinphoneAddress *local_addr = clog
                        ? linphone_call_log_get_local_address(clog)
                        : linphone_call_get_to_address(call);
                    eng->calls[i].account_id = find_account_id_for_address(eng, local_addr);
                }
            }
            return &eng->calls[i];
        }
    }
    return NULL;
}

static void unregister_call(ZPhoneEngine *eng, LinphoneCall *call) {
    for (int i = 0; i < MAX_CALLS; i++) {
        if (eng->calls[i].call == call) {
            eng->calls[i].call = NULL;
            eng->calls[i].call_id = 0;
            eng->calls[i].account_id = 0;
            eng->calls[i].record_path[0] = '\0';
            break;
        }
    }
}

/* =========================================================================
 * Liblinphone Callbacks
 * ========================================================================= */
static void cb_account_registration_state(
    LinphoneCore *core,
    LinphoneAccount *account,
    LinphoneRegistrationState state,
    const char *message
) {
    ZPhoneEngine *eng = (ZPhoneEngine *)linphone_core_get_user_data(core);
    if (!eng || !eng->cb.on_registration_state) return;

    int account_id = (int)(intptr_t)linphone_account_get_user_data(account);
    eng->cb.on_registration_state(
        account_id,
        reg_state_to_str(state),
        message ? message : "",
        eng->cb.user_data
    );
}

static void emit_encryption_update(ZPhoneEngine *eng, CallSlot *slot) {
    if (!eng || !slot || !slot->call || !eng->cb.on_call_encryption) return;

    const LinphoneCallParams *cp = linphone_call_get_current_params(slot->call);
    LinphoneMediaEncryption enc = cp ? linphone_call_params_get_media_encryption(cp)
                                     : LinphoneMediaEncryptionNone;
    const char *sas = linphone_call_get_authentication_token(slot->call);
    int verified = linphone_call_get_authentication_token_verified(slot->call) ? 1 : 0;

    char cipher[64] = "";
    char key_ag[64] = "";
    LinphoneCallStats *astats = linphone_call_get_audio_stats(slot->call);
    if (astats) {
        const char *c = linphone_call_stats_get_zrtp_cipher_algo(astats);
        const char *k = linphone_call_stats_get_zrtp_key_agreement_algo(astats);
        if (c) snprintf(cipher, sizeof(cipher), "%s", c);
        if (k) snprintf(key_ag, sizeof(key_ag), "%s", k);
        linphone_call_stats_unref(astats);
    }

    int encrypted = (enc != LinphoneMediaEncryptionNone) ? 1 : 0;
    eng->cb.on_call_encryption(
        slot->call_id,
        enc_to_str(enc),
        encrypted,
        sas ? sas : "",
        verified,
        cipher,
        key_ag,
        eng->cb.user_data
    );
}

static void cb_call_state_changed(
    LinphoneCore *core,
    LinphoneCall *call,
    LinphoneCallState state,
    const char *message
) {
    ZPhoneEngine *eng = (ZPhoneEngine *)linphone_core_get_user_data(core);
    if (!eng) return;

    CallSlot *slot = find_or_register_call(eng, call, 0);
    if (!slot) return;

    const LinphoneAddress *rem = linphone_call_get_remote_address(call);
    char *rem_uri = rem ? linphone_address_as_string_uri_only(rem) : NULL;
    const char *rem_disp = rem ? linphone_address_get_display_name(rem) : NULL;
    if ((!rem_disp || !rem_disp[0]) && rem) {
        rem_disp = linphone_address_get_username(rem);
    }

    const char *dir = (linphone_call_get_dir(call) == LinphoneCallIncoming)
                        ? "incoming" : "outgoing";

    const LinphoneCallParams *cur = linphone_call_get_current_params(call);
    const LinphoneCallParams *rparams = linphone_call_get_remote_params(call);
    int has_video = (cur && linphone_call_params_video_enabled(cur)) ? 1 : 0;
    int remote_video = (rparams && linphone_call_params_video_enabled(rparams)) ? 1 : 0;

    if (eng->cb.on_call_state) {
        eng->cb.on_call_state(
            slot->call_id,
            slot->account_id,
            call_state_to_str(state),
            dir,
            rem_uri ? rem_uri : "",
            rem_disp ? rem_disp : "",
            has_video,
            remote_video,
            message ? message : "",
            eng->cb.user_data
        );
    }

    if (rem_uri) bctbx_free(rem_uri);

    if (state == LinphoneCallStateStreamsRunning || state == LinphoneCallStateConnected) {
        emit_encryption_update(eng, slot);
    }

    if (state == LinphoneCallStateReleased) {
        unregister_call(eng, call);
    }
}

static void cb_call_encryption_changed(
    LinphoneCore *core,
    LinphoneCall *call,
    bool_t media_encryption_enabled,
    const char *authentication_token
) {
    (void)media_encryption_enabled;
    (void)authentication_token;
    ZPhoneEngine *eng = (ZPhoneEngine *)linphone_core_get_user_data(core);
    if (!eng) return;

    CallSlot *slot = find_or_register_call(eng, call, 0);
    if (slot) {
        emit_encryption_update(eng, slot);
    }
}

static void cb_call_stats_updated(
    LinphoneCore *core,
    LinphoneCall *call,
    const LinphoneCallStats *stats
) {
    ZPhoneEngine *eng = (ZPhoneEngine *)linphone_core_get_user_data(core);
    if (!eng || !stats || !eng->cb.on_call_stats) return;
    if (linphone_call_stats_get_type(stats) != LinphoneStreamTypeAudio) return;

    CallSlot *slot = find_or_register_call(eng, call, 0);
    if (!slot) return;

    int dur = linphone_call_get_duration(call);
    float rtt_ms = linphone_call_stats_get_round_trip_delay(stats) * 1000.0f;
    float loss = linphone_call_stats_get_receiver_loss_rate(stats);
    float jitter = linphone_call_stats_get_receiver_interarrival_jitter(stats) * 1000.0f;
    float down = linphone_call_stats_get_download_bandwidth(stats);
    float up = linphone_call_stats_get_upload_bandwidth(stats);
    const char *cipher = linphone_call_stats_get_zrtp_cipher_algo(stats);
    const char *key_ag = linphone_call_stats_get_zrtp_key_agreement_algo(stats);

    eng->cb.on_call_stats(
        slot->call_id,
        dur,
        rtt_ms,
        loss,
        jitter,
        down,
        up,
        cipher ? cipher : "",
        key_ag ? key_ag : "",
        eng->cb.user_data
    );
}

static void cb_message_received(
    LinphoneCore *core,
    LinphoneChatRoom *chat_room,
    LinphoneChatMessage *message
) {
    (void)chat_room;
    ZPhoneEngine *eng = (ZPhoneEngine *)linphone_core_get_user_data(core);
    if (!eng || !message || !eng->cb.on_message_received) return;

    if (linphone_chat_message_is_outgoing(message)) return;

    const char *text = linphone_chat_message_get_utf8_text(message);
    if (!text) return;

    const LinphoneAddress *from = linphone_chat_message_get_from_address(message);
    const LinphoneAddress *to = linphone_chat_message_get_to_address(message);

    char *from_uri = from ? linphone_address_as_string_uri_only(from) : NULL;
    char *to_uri = to ? linphone_address_as_string_uri_only(to) : NULL;
    const char *from_disp = from ? linphone_address_get_display_name(from) : NULL;
    if ((!from_disp || !from_disp[0]) && from) {
        from_disp = linphone_address_get_username(from);
    }

    int acc_id = find_account_id_for_address(eng, to);
    int64_t ts = (int64_t)linphone_chat_message_get_time(message);
    if (ts <= 0) ts = (int64_t)time(NULL);

    eng->cb.on_message_received(
        acc_id,
        from_uri ? from_uri : "",
        from_disp ? from_disp : "",
        to_uri ? to_uri : "",
        text,
        ts,
        eng->cb.user_data
    );

    if (from_uri) bctbx_free(from_uri);
    if (to_uri) bctbx_free(to_uri);
}

static void cb_dtmf_received(LinphoneCore *core, LinphoneCall *call, int dtmf) {
    ZPhoneEngine *eng = (ZPhoneEngine *)linphone_core_get_user_data(core);
    if (!eng || !eng->cb.on_dtmf_received) return;

    CallSlot *slot = find_or_register_call(eng, call, 0);
    if (slot) {
        eng->cb.on_dtmf_received(slot->call_id, (char)dtmf, eng->cb.user_data);
    }
}

typedef struct {
    ZPhoneEngine *eng;
    int           msg_id;
} MsgTrackCtx;

static void cb_chat_msg_state_changed(LinphoneChatMessage *msg, LinphoneChatMessageState state) {
    LinphoneChatMessageCbs *cbs = linphone_chat_message_get_current_callbacks(msg);
    MsgTrackCtx *ctx = cbs ? (MsgTrackCtx *)linphone_chat_message_cbs_get_user_data(cbs) : NULL;
    if (!ctx) return;

    if (ctx->eng && ctx->eng->cb.on_message_state) {
        ctx->eng->cb.on_message_state(ctx->msg_id, msg_state_to_str(state), ctx->eng->cb.user_data);
    }

    if (state == LinphoneChatMessageStateDelivered ||
        state == LinphoneChatMessageStateNotDelivered ||
        state == LinphoneChatMessageStateDeliveredToUser ||
        state == LinphoneChatMessageStateDisplayed) {
        linphone_chat_message_cbs_set_user_data(cbs, NULL);
        free(ctx);
    }
}

/* =========================================================================
 * JSON escaping helper for device listing
 * ========================================================================= */
typedef struct {
    char  *data;
    size_t len;
    size_t cap;
} StrBuf;

static void sb_append(StrBuf *sb, const char *s) {
    size_t slen = strlen(s);
    if (sb->len + slen + 1 > sb->cap) {
        size_t ncap = (sb->cap == 0) ? 512 : sb->cap * 2;
        while (ncap < sb->len + slen + 1) ncap *= 2;
        char *ndata = (char *)realloc(sb->data, ncap);
        if (!ndata) return;
        sb->data = ndata;
        sb->cap = ncap;
    }
    memcpy(sb->data + sb->len, s, slen);
    sb->len += slen;
    sb->data[sb->len] = '\0';
}

static void sb_append_json_str(StrBuf *sb, const char *s) {
    sb_append(sb, "\"");
    if (s) {
        char tmp[8];
        for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
            if (*p == '"')       sb_append(sb, "\\\"");
            else if (*p == '\\') sb_append(sb, "\\\\");
            else if (*p == '\n') sb_append(sb, "\\n");
            else if (*p == '\r') sb_append(sb, "\\r");
            else if (*p == '\t') sb_append(sb, "\\t");
            else if (*p < 0x20) {
                snprintf(tmp, sizeof(tmp), "\\u%04x", *p);
                sb_append(sb, tmp);
            } else {
                tmp[0] = (char)*p;
                tmp[1] = '\0';
                sb_append(sb, tmp);
            }
        }
    }
    sb_append(sb, "\"");
}

/* =========================================================================
 * Public API Implementation
 * ========================================================================= */
ZPhoneEngine *zphone_engine_create(
    const char *config_dir,
    const char *zrtp_secrets_path,
    const ZPhoneCallbacks *callbacks
) {
    video_slots_ensure_init();

    ZPhoneEngine *eng = (ZPhoneEngine *)calloc(1, sizeof(ZPhoneEngine));
    if (!eng) return NULL;

    if (callbacks) {
        eng->cb = *callbacks;
    }

    if (config_dir && config_dir[0]) {
        snprintf(eng->config_dir, sizeof(eng->config_dir), "%.450s", config_dir);
        snprintf(eng->recordings_dir, sizeof(eng->recordings_dir), "%.450s/recordings", eng->config_dir);
        zphone_mkdir(eng->config_dir);
        zphone_mkdir(eng->recordings_dir);
    }

    char lp_rc[600];
    if (eng->config_dir[0]) {
        snprintf(lp_rc, sizeof(lp_rc), "%s/linphonerc", eng->config_dir);
    } else {
        lp_rc[0] = '\0';
    }

    LinphoneFactory *factory = linphone_factory_get();
    if (eng->config_dir[0]) {
        linphone_factory_set_data_dir(factory, eng->config_dir);
    }
#ifdef _WIN32
    {
        HMODULE hm = NULL;
        char mod_path[MAX_PATH] = {0};
        if (GetModuleHandleExA(
                GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                (LPCSTR)&zphone_engine_create,
                &hm) &&
            GetModuleFileNameA(hm, mod_path, MAX_PATH) > 0) {
            char *slash = strrchr(mod_path, '\\');
            if (!slash) slash = strrchr(mod_path, '/');
            if (slash) {
                *slash = '\0';
                char share_dir[MAX_PATH + 32];
                snprintf(share_dir, sizeof(share_dir), "%s\\share", mod_path);
                DWORD attr = GetFileAttributesA(share_dir);
                if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY)) {
                    linphone_factory_set_top_resources_dir(factory, share_dir);
                }
                char plugins_dir[MAX_PATH + 64];
                snprintf(plugins_dir, sizeof(plugins_dir), "%s\\lib\\mediastreamer\\plugins", mod_path);
                attr = GetFileAttributesA(plugins_dir);
                if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY)) {
                    linphone_factory_set_msplugins_dir(factory, plugins_dir);
                }
            }
        }
    }
#else
    const char *resources = getenv("ZPHONE_SDK_RESOURCES");
    if (!resources || !resources[0]) resources = "/usr/share";
    char grammar_path[1024];
    int grammar_len = snprintf(grammar_path, sizeof(grammar_path), "%s/belr/grammars/vcard_grammar", resources);
    if (grammar_len < 0 || (size_t)grammar_len >= sizeof(grammar_path) || access(grammar_path, R_OK) != 0) {
        fprintf(stderr, "ZPhone: could not read vcard_grammar in %s\n", resources);
        free(eng);
        return NULL;
    }
    linphone_factory_set_top_resources_dir(factory, resources);
    const char *plugins_dir = getenv("ZPHONE_SDK_PLUGINS");
    if (plugins_dir && plugins_dir[0] && access(plugins_dir, R_OK) == 0) {
        linphone_factory_set_msplugins_dir(factory, plugins_dir);
    }
#endif
    eng->core = linphone_factory_create_core_3(
        factory,
        lp_rc[0] ? lp_rc : NULL,
        NULL,
        NULL
    );
    if (!eng->core) {
        free(eng);
        return NULL;
    }

    linphone_core_set_user_data(eng->core, eng);
    /* Clear any stale accounts/auth loaded from linphonerc; SQLite is the single source of truth */
    linphone_core_clear_accounts(eng->core);
    linphone_core_clear_all_auth_info(eng->core);
#ifdef _WIN32
    linphone_core_set_user_agent(eng->core, "ZPhone-Windows", "1.2.38");
#else
    linphone_core_set_user_agent(eng->core, "ZPhone-Linux", "1.2.38");
#endif
    linphone_core_enable_dns_srv(eng->core, TRUE);
    linphone_core_enable_echo_cancellation(eng->core, TRUE);

    /* Register callbacks */
    eng->core_cbs = linphone_factory_create_core_cbs(factory);
    linphone_core_cbs_set_account_registration_state_changed(eng->core_cbs, cb_account_registration_state);
    linphone_core_cbs_set_call_state_changed(eng->core_cbs, cb_call_state_changed);
    linphone_core_cbs_set_call_encryption_changed(eng->core_cbs, cb_call_encryption_changed);
    linphone_core_cbs_set_call_stats_updated(eng->core_cbs, cb_call_stats_updated);
    linphone_core_cbs_set_message_received(eng->core_cbs, cb_message_received);
    linphone_core_cbs_set_dtmf_received(eng->core_cbs, cb_dtmf_received);
    linphone_core_add_callbacks(eng->core, eng->core_cbs);

    /* Configure SIP transports on random local ports (UDP, TCP, TLS) */
    LinphoneTransports *tr = linphone_core_get_transports(eng->core);
    if (tr) {
        linphone_transports_set_udp_port(tr, LC_SIP_TRANSPORT_RANDOM);
        linphone_transports_set_tcp_port(tr, LC_SIP_TRANSPORT_RANDOM);
        linphone_transports_set_tls_port(tr, LC_SIP_TRANSPORT_RANDOM);
        linphone_core_set_transports(eng->core, tr);
    }

    /* Configure ZRTP secrets cache & default ZRTP encryption */
    if (zrtp_secrets_path && zrtp_secrets_path[0]) {
        linphone_core_set_zrtp_secrets_file(eng->core, zrtp_secrets_path);
    } else if (eng->config_dir[0]) {
        char zrtp_path[600];
        snprintf(zrtp_path, sizeof(zrtp_path), "%s/zrtp_secrets.db", eng->config_dir);
        linphone_core_set_zrtp_secrets_file(eng->core, zrtp_path);
    }
    linphone_core_set_media_encryption(eng->core, LinphoneMediaEncryptionZRTP);
    linphone_core_set_media_encryption_mandatory(eng->core, FALSE);

    /* Register custom Wayland/X11-safe RGB video sink */
    MSFactory *msf = linphone_core_get_ms_factory(eng->core);
    if (msf) {
        ms_factory_register_filter(msf, &zphone_video_sink_desc);
        linphone_core_set_video_display_filter(eng->core, "ZPhoneVideoSink");
    }
    linphone_core_set_native_video_window_id(eng->core, (void *)(uintptr_t)1);
    linphone_core_set_native_preview_window_id(eng->core, (void *)(uintptr_t)2);

    /* Enable video capture, display & self-view; auto-accept incoming video, don't force video on audio calls */
    linphone_core_enable_video_capture(eng->core, TRUE);
    linphone_core_enable_video_display(eng->core, TRUE);
    linphone_core_enable_self_view(eng->core, TRUE);
    /* Cap video bitrate & framerate to avoid 30KB UDP micro-bursts that drop IDR keyframes over NAT/mobile */
    linphone_core_set_upload_bandwidth(eng->core, 512);
    linphone_core_set_download_bandwidth(eng->core, 1024);
    linphone_core_set_preferred_framerate(eng->core, 15.0f);
    /* Enable RFC 4585/5104 implicit RTCP-FB (PLI/FIR/TMMBR) inside RTP/AVP so remote clients
       (Groundwire, FreeSWITCH, mobile) get instant IDR keyframes on PLI/FIR and macroblocks clear immediately. */
    {
        LinphoneConfig *cfg = linphone_core_get_config(eng->core);
        if (cfg) {
            linphone_config_set_int(cfg, "rtp", "rtcp_fb_implicit_rtcp_fb", 1);
        }
    }

    /* Prioritize H264 and VP8 ahead of software AV1 (libaom CPU encoding is too slow
       for real-time calls and can stall remote decoders; users can still enable AV1 in Settings). */
    {
        bctbx_list_t *vpts = linphone_core_get_video_payload_types(eng->core);
        if (vpts) {
            bctbx_list_t *reordered = NULL;
            const char *prio[] = { "H264", "VP8" };
            for (size_t i = 0; i < sizeof(prio) / sizeof(prio[0]); i++) {
                for (const bctbx_list_t *it = vpts; it != NULL; it = it->next) {
                    LinphonePayloadType *pt = (LinphonePayloadType *)it->data;
                    const char *m = pt ? linphone_payload_type_get_mime_type(pt) : NULL;
                    if (m && zphone_strcasecmp(m, prio[i]) == 0) {
                        if (zphone_strcasecmp(m, "H264") == 0) {
                            const char *rf = linphone_payload_type_get_recv_fmtp(pt);
                            if (!rf || !strstr(rf, "packetization-mode=")) {
                                linphone_payload_type_set_recv_fmtp(
                                    pt, "profile-level-id=42801F;packetization-mode=1"
                                );
                            }
                        }
                        reordered = bctbx_list_append(reordered, pt);
                    }
                }
            }
            for (const bctbx_list_t *it = vpts; it != NULL; it = it->next) {
                LinphonePayloadType *pt = (LinphonePayloadType *)it->data;
                const char *m = pt ? linphone_payload_type_get_mime_type(pt) : NULL;
                if (!m) continue;
                if (zphone_strcasecmp(m, "H264") != 0 && zphone_strcasecmp(m, "VP8") != 0) {
                    if (zphone_strcasecmp(m, "AV1") == 0) {
                        linphone_payload_type_enable(pt, FALSE);
                    }
                    reordered = bctbx_list_append(reordered, pt);
                }
            }
            if (reordered) {
                linphone_core_set_video_payload_types(eng->core, reordered);
                bctbx_list_free(reordered);
            }
            bctbx_list_free_with_data(vpts, (bctbx_list_free_func)linphone_payload_type_unref);
        }
    }

    LinphoneVideoActivationPolicy *vpol = linphone_factory_create_video_activation_policy(factory);
    if (vpol) {
        linphone_video_activation_policy_set_automatically_accept(vpol, TRUE);
        linphone_video_activation_policy_set_automatically_initiate(vpol, FALSE);
        linphone_core_set_video_activation_policy(eng->core, vpol);
        linphone_video_activation_policy_unref(vpol);
    }

    return eng;
}

int zphone_engine_start(ZPhoneEngine *engine) {
    if (!engine || !engine->core) return -1;
    if (engine->started) return 0;
    LinphoneStatus st = linphone_core_start(engine->core);
    if (st == 0) {
        engine->started = 1;
    }
    return (int)st;
}

void zphone_engine_iterate(ZPhoneEngine *engine) {
    if (!engine || !engine->core || !engine->started) return;
    linphone_core_iterate(engine->core);
}

void zphone_engine_destroy(ZPhoneEngine *engine) {
    if (!engine) return;
    if (engine->core) {
        if (engine->core_cbs) {
            linphone_core_remove_callbacks(engine->core, engine->core_cbs);
        }
        linphone_core_set_user_data(engine->core, NULL);
        if (engine->started) {
            linphone_core_stop(engine->core);
            engine->started = 0;
        }
        for (int i = 0; i < MAX_ACCOUNTS; i++) {
            if (engine->accounts[i].account) {
                linphone_account_unref(engine->accounts[i].account);
                engine->accounts[i].account = NULL;
                engine->accounts[i].account_id = 0;
            }
        }
        if (engine->core_cbs) {
            linphone_core_cbs_unref(engine->core_cbs);
            engine->core_cbs = NULL;
        }
        linphone_core_unref(engine->core);
        engine->core = NULL;
    }
    free(engine);
}

void zphone_engine_set_media_encryption(ZPhoneEngine *engine, int encryption, int mandatory) {
    if (!engine || !engine->core) return;
    linphone_core_set_media_encryption(engine->core, int_to_enc(encryption));
    linphone_core_set_media_encryption_mandatory(engine->core, mandatory ? TRUE : FALSE);
}

void zphone_engine_set_nat_policy(ZPhoneEngine *engine, const char *stun_server, int ice_enabled) {
    if (!engine || !engine->core) return;
    LinphoneNatPolicy *nat = linphone_core_create_nat_policy(engine->core);
    if (!nat) return;
    if (stun_server && stun_server[0]) {
        linphone_nat_policy_set_stun_server(nat, stun_server);
        linphone_nat_policy_enable_stun(nat, TRUE);
    } else {
        linphone_nat_policy_enable_stun(nat, FALSE);
    }
    linphone_nat_policy_enable_ice(nat, ice_enabled ? TRUE : FALSE);
    linphone_core_set_nat_policy(engine->core, nat);
    linphone_nat_policy_unref(nat);
}

void zphone_engine_set_ringtone(ZPhoneEngine *engine, const char *ring_path) {
    if (!engine || !engine->core) return;
    linphone_core_set_ring(engine->core, (ring_path && ring_path[0]) ? ring_path : NULL);
}

void zphone_engine_set_recordings_dir(ZPhoneEngine *engine, const char *recordings_dir) {
    if (!engine || !recordings_dir || !recordings_dir[0]) return;
    snprintf(engine->recordings_dir, sizeof(engine->recordings_dir), "%s", recordings_dir);
    zphone_mkdir(engine->recordings_dir);
}

int zphone_engine_sync_account(
    ZPhoneEngine *engine,
    int account_id,
    const char *display_name,
    const char *username,
    const char *auth_user,
    const char *password,
    const char *domain,
    int port,
    int transport,
    const char *outbound_proxy,
    const char *stun_server,
    int ice_enabled,
    int register_enabled,
    int expires,
    int is_default
) {
    if (!engine || !engine->core || !username || !domain || !username[0] || !domain[0]) {
        return -1;
    }

    /* Remove previous instance of this account_id if present */
    zphone_engine_remove_account(engine, account_id);

    /* Find free slot */
    AccountSlot *slot = NULL;
    for (int i = 0; i < MAX_ACCOUNTS; i++) {
        if (!engine->accounts[i].account) {
            slot = &engine->accounts[i];
            break;
        }
    }
    if (!slot) return -2;

    LinphoneFactory *factory = linphone_factory_get();

    /* Add auth credentials */
    const char *uid = (auth_user && auth_user[0]) ? auth_user : username;
    LinphoneAuthInfo *auth = linphone_factory_create_auth_info(
        factory,
        username,
        uid,
        password ? password : "",
        NULL,
        NULL,
        domain
    );
    if (auth) {
        linphone_core_add_auth_info(engine->core, auth);
        linphone_auth_info_unref(auth);
    }

    /* Identity URI */
    char id_buf[512];
    snprintf(id_buf, sizeof(id_buf), "sip:%s@%s", username, domain);
    LinphoneAddress *identity = linphone_factory_create_address(factory, id_buf);
    if (!identity) return -3;
    if (display_name && display_name[0]) {
        linphone_address_set_display_name(identity, display_name);
    }

    /* Server URI + transport + port */
    char srv_buf[512];
    snprintf(srv_buf, sizeof(srv_buf), "sip:%s", domain);
    LinphoneAddress *server = linphone_factory_create_address(factory, srv_buf);
    if (!server) {
        linphone_address_unref(identity);
        return -4;
    }
    if (port > 0) {
        linphone_address_set_port(server, port);
    }
    LinphoneTransportType tr = LinphoneTransportUdp;
    if (transport == ZPHONE_TRANSPORT_TCP) tr = LinphoneTransportTcp;
    else if (transport == ZPHONE_TRANSPORT_TLS) tr = LinphoneTransportTls;
    linphone_address_set_transport(server, tr);

    LinphoneAccountParams *params = linphone_core_create_account_params(engine->core);
    linphone_account_params_set_identity_address(params, identity);
    linphone_account_params_set_server_address(params, server);
    linphone_account_params_set_register_enabled(params, register_enabled ? TRUE : FALSE);
    linphone_account_params_set_expires(params, expires > 0 ? expires : 3600);

    if (outbound_proxy && outbound_proxy[0]) {
        const char *p = outbound_proxy;
        while (*p == ' ' || *p == '\t') p++;
        if (*p) {
            char proxy_buf[512];
            int has_scheme = (
                (p[0] == 's' || p[0] == 'S') &&
                (p[1] == 'i' || p[1] == 'I') &&
                (p[2] == 'p' || p[2] == 'P') &&
                (p[3] == ':' || ((p[3] == 's' || p[3] == 'S') && p[4] == ':'))
            );
            if (has_scheme) {
                snprintf(proxy_buf, sizeof(proxy_buf), "%s", p);
            } else {
                snprintf(proxy_buf, sizeof(proxy_buf), "sip:%s", p);
            }
            LinphoneAddress *route = linphone_factory_create_address(factory, proxy_buf);
            if (route) {
                if (!strstr(proxy_buf, "transport=") && !strstr(proxy_buf, "TRANSPORT=")) {
                    linphone_address_set_transport(route, tr);
                }
                bctbx_list_t *routes = bctbx_list_append(NULL, route);
                linphone_account_params_set_routes_addresses(params, routes);
                linphone_account_params_set_outbound_proxy_enabled(params, TRUE);
                bctbx_list_free(routes);
                linphone_address_unref(route);
            }
        }
    } else {
        /* Route outgoing calls through the registered SIP server & transport (matches Android) */
        linphone_account_params_set_outbound_proxy_enabled(params, TRUE);
    }

    {
        LinphoneNatPolicy *nat = linphone_core_create_nat_policy(engine->core);
        if (nat) {
            if (stun_server && stun_server[0]) {
                linphone_nat_policy_set_stun_server(nat, stun_server);
                linphone_nat_policy_enable_stun(nat, TRUE);
            } else {
                linphone_nat_policy_enable_stun(nat, FALSE);
            }
            linphone_nat_policy_enable_ice(nat, ice_enabled ? TRUE : FALSE);
            linphone_account_params_set_nat_policy(params, nat);
            linphone_nat_policy_unref(nat);
        }
    }

    LinphoneAccount *acc = linphone_core_create_account(engine->core, params);
    linphone_account_params_unref(params);
    linphone_address_unref(identity);
    linphone_address_unref(server);

    if (!acc) return -5;

    linphone_account_set_user_data(acc, (void *)(intptr_t)account_id);
    linphone_core_add_account(engine->core, acc);
    if (is_default || !linphone_core_get_default_account(engine->core)) {
        linphone_core_set_default_account(engine->core, acc);
    }

    slot->account_id = account_id;
    slot->account = acc; /* keep reference until remove */
    return 0;
}

int zphone_engine_remove_account(ZPhoneEngine *engine, int account_id) {
    if (!engine || !engine->core) return -1;
    AccountSlot *slot = find_account_slot(engine, account_id);
    if (!slot) return 0;

    linphone_core_remove_account(engine->core, slot->account);
    linphone_account_unref(slot->account);
    slot->account = NULL;
    slot->account_id = 0;
    return 0;
}

int zphone_engine_set_default_account(ZPhoneEngine *engine, int account_id) {
    if (!engine || !engine->core) return -1;
    AccountSlot *slot = find_account_slot(engine, account_id);
    if (!slot) return -1;
    linphone_core_set_default_account(engine->core, slot->account);
    return 0;
}

void zphone_engine_refresh_registers(ZPhoneEngine *engine) {
    if (!engine || !engine->core) return;
    for (int i = 0; i < MAX_ACCOUNTS; i++) {
        if (engine->accounts[i].account) {
            linphone_account_refresh_register(engine->accounts[i].account);
        }
    }
}

static void prepare_default_record_path(ZPhoneEngine *engine, char *buf, size_t sz) {
    struct timespec timestamp = {0};
    timespec_get(&timestamp, TIME_UTC);
    time_t now = timestamp.tv_sec;
    struct tm tm_now;
    zphone_localtime(&now, &tm_now);
    const char *dir = engine->recordings_dir[0] ? engine->recordings_dir : ".";
    snprintf(
        buf, sz,
        "%.420s/call_%04d%02d%02d_%02d%02d%02d_%09ld_%u.mkv",
        dir,
        (tm_now.tm_year + 1900) % 10000,
        (tm_now.tm_mon + 1) % 100,
        tm_now.tm_mday % 100,
        tm_now.tm_hour % 100,
        tm_now.tm_min % 100,
        tm_now.tm_sec % 100,
        timestamp.tv_nsec,
        ++engine->next_record_id
    );
}

int zphone_engine_call(
    ZPhoneEngine *engine,
    int account_id,
    const char *target_uri,
    int with_video,
    int encryption
) {
    int mandatory = engine && engine->core && linphone_core_is_media_encryption_mandatory(engine->core);
    return zphone_engine_call_v2(engine, account_id, target_uri, with_video, encryption, mandatory);
}

int zphone_engine_call_v2(
    ZPhoneEngine *engine,
    int account_id,
    const char *target_uri,
    int with_video,
    int encryption,
    int mandatory
) {
    if (!engine || !engine->core || !target_uri || !target_uri[0]) return -1;

    AccountSlot *aslot = (account_id > 0) ? find_account_slot(engine, account_id) : NULL;
    if (account_id > 0 && !aslot) return -1;

    LinphoneAddress *addr = linphone_core_create_address(engine->core, target_uri);
    if (!addr) {
        /* Try interpreting bare extension/username using default account's domain */
        LinphoneAccount *acc = aslot ? aslot->account : NULL;
        const LinphoneAccountParams *ap = acc ? linphone_account_get_params(acc) : NULL;
        const LinphoneAddress *id_addr = ap ? linphone_account_params_get_identity_address(ap) : NULL;
        const char *dom = id_addr ? linphone_address_get_domain(id_addr) : NULL;
        if (dom && dom[0]) {
            char full[512];
            snprintf(full, sizeof(full), "sip:%s@%s", target_uri, dom);
            addr = linphone_core_create_address(engine->core, full);
        }
    }
    if (!addr) return -2;

    LinphoneAccount *saved_default = linphone_core_get_default_account(engine->core);
    if (saved_default) {
        linphone_account_ref(saved_default);
    }
    linphone_core_set_default_account(engine->core, aslot ? aslot->account : NULL);
    LinphoneCallParams *params = linphone_core_create_call_params(engine->core, NULL);
    if (!params) {
        linphone_core_set_default_account(engine->core, saved_default);
        if (saved_default) {
            linphone_account_unref(saved_default);
        }
        linphone_address_unref(addr);
        return -3;
    }
    linphone_call_params_enable_audio(params, TRUE);
    linphone_call_params_enable_video(params, with_video ? TRUE : FALSE);
#ifndef _WIN32
    linphone_call_params_enable_implicit_rtcp_fb(params, TRUE);
#endif
    linphone_call_params_set_video_direction(
        params,
        with_video ? LinphoneMediaDirectionSendRecv : LinphoneMediaDirectionInactive
    );
    if (encryption >= 0) {
        linphone_call_params_set_media_encryption(params, int_to_enc(encryption));
    }
    linphone_call_params_enable_mandatory_media_encryption(params, mandatory ? TRUE : FALSE);
    if (aslot) {
        linphone_call_params_set_account(params, aslot->account);
    } else {
        linphone_call_params_set_from_header(params, linphone_core_get_primary_contact(engine->core));
    }
    {
        const LinphoneAudioDevice *def_in = linphone_core_get_default_input_audio_device(engine->core);
        const LinphoneAudioDevice *def_out = linphone_core_get_default_output_audio_device(engine->core);
        if (def_in) linphone_call_params_set_input_audio_device(params, (LinphoneAudioDevice *)def_in);
        if (def_out) linphone_call_params_set_output_audio_device(params, (LinphoneAudioDevice *)def_out);
    }

    char rec_path[512];
    prepare_default_record_path(engine, rec_path, sizeof(rec_path));
    linphone_call_params_set_record_file(params, rec_path);

    LinphoneCall *call = linphone_core_invite_address_with_params(engine->core, addr, params);
    linphone_core_set_default_account(engine->core, saved_default);
    if (saved_default) {
        linphone_account_unref(saved_default);
    }
    linphone_call_params_unref(params);
    linphone_address_unref(addr);

    if (!call) return -3;

    LinphoneCallState st = linphone_call_get_state(call);
    if (st == LinphoneCallStateError || st == LinphoneCallStateEnd || st == LinphoneCallStateReleased) {
        return -4;
    }

    CallSlot *slot = find_or_register_call(engine, call, account_id);
    if (slot) {
        snprintf(slot->record_path, sizeof(slot->record_path), "%s", rec_path);
        return slot->call_id;
    }
    return -4;
}

int zphone_engine_accept_call(ZPhoneEngine *engine, int call_id, int with_video) {
    int mandatory = engine && engine->core && linphone_core_is_media_encryption_mandatory(engine->core);
    return zphone_engine_accept_call_v2(engine, call_id, with_video, -1, mandatory);
}

int zphone_engine_accept_call_v2(ZPhoneEngine *engine, int call_id, int with_video, int encryption, int mandatory) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;

    linphone_core_stop_ringing(engine->core);

    LinphoneCallParams *params = linphone_core_create_call_params(engine->core, slot->call);
    if (!params) return -1;
    linphone_call_params_enable_audio(params, TRUE);
    linphone_call_params_enable_video(params, with_video ? TRUE : FALSE);
#ifndef _WIN32
    linphone_call_params_enable_implicit_rtcp_fb(params, TRUE);
#endif
    linphone_call_params_set_video_direction(
        params,
        with_video ? LinphoneMediaDirectionSendRecv : LinphoneMediaDirectionInactive
    );
    if (encryption >= 0) {
        linphone_call_params_set_media_encryption(params, int_to_enc(encryption));
    }
    linphone_call_params_enable_mandatory_media_encryption(params, mandatory ? TRUE : FALSE);
    {
        const LinphoneAudioDevice *def_in = linphone_core_get_default_input_audio_device(engine->core);
        const LinphoneAudioDevice *def_out = linphone_core_get_default_output_audio_device(engine->core);
        if (def_in) linphone_call_params_set_input_audio_device(params, (LinphoneAudioDevice *)def_in);
        if (def_out) linphone_call_params_set_output_audio_device(params, (LinphoneAudioDevice *)def_out);
    }

    char rec_path[512];
    prepare_default_record_path(engine, rec_path, sizeof(rec_path));
    linphone_call_params_set_record_file(params, rec_path);
    snprintf(slot->record_path, sizeof(slot->record_path), "%s", rec_path);

    int rc = (int)linphone_call_accept_with_params(slot->call, params);
    linphone_call_params_unref(params);
    if (rc != 0 && !mandatory) {
        rc = (int)linphone_call_accept(slot->call);
    }
    return rc;
}

int zphone_engine_decline_call(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    return (int)linphone_call_decline(slot->call, LinphoneReasonDeclined);
}

int zphone_engine_hangup_call(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    return (int)linphone_call_terminate(slot->call);
}

int zphone_engine_pause_call(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    return (int)linphone_call_pause(slot->call);
}

int zphone_engine_resume_call(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    return (int)linphone_call_resume(slot->call);
}

int zphone_engine_set_call_video(ZPhoneEngine *engine, int call_id, int enable_video) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;

    LinphoneCallParams *params = linphone_core_create_call_params(engine->core, slot->call);
    linphone_call_params_enable_video(params, enable_video ? TRUE : FALSE);
#ifndef _WIN32
    linphone_call_params_enable_implicit_rtcp_fb(params, TRUE);
#endif
    linphone_call_params_set_video_direction(
        params,
        enable_video ? LinphoneMediaDirectionSendRecv : LinphoneMediaDirectionInactive
    );
    linphone_call_enable_camera(slot->call, enable_video ? TRUE : FALSE);
    int rc = (int)linphone_call_update(slot->call, params);
    linphone_call_params_unref(params);
    return rc;
}

int zphone_engine_set_camera_enabled(ZPhoneEngine *engine, int call_id, int enable) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    linphone_call_enable_camera(slot->call, enable ? TRUE : FALSE);
    return 0;
}

int zphone_engine_send_dtmf(ZPhoneEngine *engine, int call_id, char dtmf) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    return (int)linphone_call_send_dtmf(slot->call, dtmf);
}

int zphone_engine_blind_transfer(ZPhoneEngine *engine, int call_id, const char *target_uri) {
    if (!engine || !engine->core || !target_uri || !target_uri[0]) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;

    LinphoneAddress *addr = linphone_core_create_address(engine->core, target_uri);
    if (!addr) return -2;
    int rc = (int)linphone_call_transfer_to(slot->call, addr);
    linphone_address_unref(addr);
    return rc;
}

int zphone_engine_attended_transfer(ZPhoneEngine *engine, int call_id, int dest_call_id) {
    if (!engine || !engine->core) return -1;
    CallSlot *src = find_call_slot_by_id(engine, call_id);
    CallSlot *dst = find_call_slot_by_id(engine, dest_call_id);
    if (!src || !src->call || !dst || !dst->call) return -1;
    return (int)linphone_call_transfer_to_another(src->call, dst->call);
}

int zphone_engine_start_recording(ZPhoneEngine *engine, int call_id, const char *filepath) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;

    if (!slot->record_path[0] || (filepath && filepath[0] && strcmp(filepath, slot->record_path) != 0)) return -2;
    if (linphone_call_get_state(slot->call) != LinphoneCallStateStreamsRunning) return -3;

    linphone_call_start_recording(slot->call);
    /* Check the media recorder itself. CallParams.isRecording reflects the SDP recording state. */
    return linphone_call_is_recording(slot->call) ? 0 : -4;
}

int zphone_engine_stop_recording(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    linphone_call_stop_recording(slot->call);
    return linphone_call_is_recording(slot->call) ? -2 : 0;
}

int zphone_engine_set_zrtp_verified(ZPhoneEngine *engine, int call_id, int verified) {
    if (!engine || !engine->core) return -1;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1;
    linphone_call_set_authentication_token_verified(slot->call, verified ? TRUE : FALSE);
    emit_encryption_update(engine, slot);
    return 0;
}

void zphone_engine_set_mic_muted(ZPhoneEngine *engine, int muted) {
    if (!engine || !engine->core) return;
    linphone_core_enable_mic(engine->core, muted ? FALSE : TRUE);
}

int zphone_engine_is_mic_muted(ZPhoneEngine *engine) {
    if (!engine || !engine->core) return 0;
    return linphone_core_mic_enabled(engine->core) ? 0 : 1;
}

void zphone_engine_set_video_preview(ZPhoneEngine *engine, int enabled) {
    if (!engine || !engine->core) return;
    linphone_core_enable_video_preview(engine->core, enabled ? TRUE : FALSE);
}

int zphone_engine_send_message(
    ZPhoneEngine *engine,
    int account_id,
    const char *peer_uri,
    const char *text
) {
    if (!engine || !engine->core || !peer_uri || !peer_uri[0] || !text || !text[0]) {
        return -1;
    }

    AccountSlot *aslot = (account_id > 0) ? find_account_slot(engine, account_id) : NULL;
    if (account_id > 0 && !aslot) return -1;
    LinphoneAccount *acc = aslot ? aslot->account : NULL;
    const LinphoneAccountParams *ap = acc ? linphone_account_get_params(acc) : NULL;
    LinphoneAddress *direct_addr = acc ? NULL : linphone_core_create_primary_contact_parsed(engine->core);
    const LinphoneAddress *local_addr = ap ? linphone_account_params_get_identity_address(ap) : direct_addr;

    LinphoneAddress *peer = linphone_core_create_address(engine->core, peer_uri);
    if (!peer && local_addr) {
        const char *dom = linphone_address_get_domain(local_addr);
        if (dom && dom[0]) {
            char full[512];
            snprintf(full, sizeof(full), "sip:%s@%s", peer_uri, dom);
            peer = linphone_core_create_address(engine->core, full);
        }
    }
    if (!peer) {
        if (direct_addr) linphone_address_unref(direct_addr);
        return -2;
    }

    LinphoneAccount *saved_default = acc ? NULL : linphone_core_get_default_account(engine->core);
    if (saved_default) {
        linphone_account_ref(saved_default);
        linphone_core_set_default_account(engine->core, NULL);
    }

    LinphoneChatRoomParams *cr_params = linphone_core_create_default_chat_room_params(engine->core);
    linphone_chat_room_params_set_backend(cr_params, LinphoneChatRoomBackendBasic);
    linphone_chat_room_params_enable_group(cr_params, FALSE);
    linphone_chat_room_params_enable_encryption(cr_params, FALSE);

    bctbx_list_t *participants = bctbx_list_append(NULL, peer);
    LinphoneChatRoom *room = linphone_core_search_chat_room(
        engine->core, cr_params, local_addr, peer, NULL
    );
    if (!room) {
        room = linphone_core_create_chat_room_6(
            engine->core, cr_params, local_addr, participants
        );
    }

    bctbx_list_free(participants);
    linphone_chat_room_params_unref(cr_params);
    linphone_address_unref(peer);
    if (direct_addr) linphone_address_unref(direct_addr);

    LinphoneChatMessage *msg = room ? linphone_chat_room_create_message_from_utf8(room, text) : NULL;
    if (!msg) {
        if (saved_default) {
            linphone_core_set_default_account(engine->core, saved_default);
            linphone_account_unref(saved_default);
        }
        return room ? -4 : -3;
    }

    int msg_id = ++engine->next_msg_id;
    LinphoneFactory *factory = linphone_factory_get();
    LinphoneChatMessageCbs *mcbs = linphone_factory_create_chat_message_cbs(factory);
    MsgTrackCtx *ctx = (MsgTrackCtx *)calloc(1, sizeof(MsgTrackCtx));
    if (mcbs && ctx) {
        ctx->eng = engine;
        ctx->msg_id = msg_id;
        linphone_chat_message_cbs_set_user_data(mcbs, ctx);
        linphone_chat_message_cbs_set_msg_state_changed(mcbs, cb_chat_msg_state_changed);
        linphone_chat_message_add_callbacks(msg, mcbs);
        linphone_chat_message_cbs_unref(mcbs);
    } else {
        free(ctx);
        if (mcbs) linphone_chat_message_cbs_unref(mcbs);
    }

    linphone_chat_message_send(msg);
    if (saved_default) {
        linphone_core_set_default_account(engine->core, saved_default);
        linphone_account_unref(saved_default);
    }
    linphone_chat_message_unref(msg);
    return msg_id;
}

char *zphone_engine_get_audio_devices_json(ZPhoneEngine *engine) {
    StrBuf sb = {0};
    sb_append(&sb, "[");
    if (engine && engine->core) {
        bctbx_list_t *devs = linphone_core_get_extended_audio_devices(engine->core);
        int first = 1;
        for (const bctbx_list_t *it = devs; it != NULL; it = it->next) {
            const LinphoneAudioDevice *dev = (const LinphoneAudioDevice *)it->data;
            if (!dev) continue;
            if (!first) sb_append(&sb, ",");
            first = 0;

            const char *id = linphone_audio_device_get_id(dev);
            const char *name = linphone_audio_device_get_device_name(dev);
            const char *driver = linphone_audio_device_get_driver_name(dev);
            int can_rec = linphone_audio_device_has_capability(dev, LinphoneAudioDeviceCapabilityRecord) ? 1 : 0;
            int can_play = linphone_audio_device_has_capability(dev, LinphoneAudioDeviceCapabilityPlay) ? 1 : 0;

            sb_append(&sb, "{\"id\":");
            sb_append_json_str(&sb, id ? id : "");
            sb_append(&sb, ",\"name\":");
            sb_append_json_str(&sb, name ? name : "");
            sb_append(&sb, ",\"driver\":");
            sb_append_json_str(&sb, driver ? driver : "");
            sb_append(&sb, ",\"can_capture\":");
            sb_append(&sb, can_rec ? "true" : "false");
            sb_append(&sb, ",\"can_play\":");
            sb_append(&sb, can_play ? "true" : "false");
            sb_append(&sb, "}");
        }
        bctbx_list_free_with_data(devs, (bctbx_list_free_func)linphone_audio_device_unref);
    }
    sb_append(&sb, "]");
    return sb.data;
}

static LinphoneAudioDevice *find_audio_device_by_id(LinphoneCore *core, const char *device_id) {
    if (!core || !device_id) return NULL;
    bctbx_list_t *devs = linphone_core_get_extended_audio_devices(core);
    LinphoneAudioDevice *found = NULL;
    for (const bctbx_list_t *it = devs; it != NULL; it = it->next) {
        LinphoneAudioDevice *dev = (LinphoneAudioDevice *)it->data;
        if (!dev) continue;
        const char *id = linphone_audio_device_get_id(dev);
        if (id && strcmp(id, device_id) == 0) {
            found = linphone_audio_device_ref(dev);
            break;
        }
    }
    bctbx_list_free_with_data(devs, (bctbx_list_free_func)linphone_audio_device_unref);
    return found;
}

int zphone_engine_set_audio_input(ZPhoneEngine *engine, const char *device_id) {
    if (!engine || !engine->core || !device_id) return -1;
    LinphoneAudioDevice *dev = find_audio_device_by_id(engine->core, device_id);
    if (!dev) return -2;
    linphone_core_set_default_input_audio_device(engine->core, dev);
    linphone_core_set_input_audio_device(engine->core, dev);
    linphone_audio_device_unref(dev);
    return 0;
}

int zphone_engine_set_audio_output(ZPhoneEngine *engine, const char *device_id) {
    if (!engine || !engine->core || !device_id) return -1;
    LinphoneAudioDevice *dev = find_audio_device_by_id(engine->core, device_id);
    if (!dev) return -2;
    linphone_core_set_default_output_audio_device(engine->core, dev);
    linphone_core_set_output_audio_device(engine->core, dev);
    linphone_audio_device_unref(dev);
    return 0;
}

int zphone_engine_set_ringer_device(ZPhoneEngine *engine, const char *device_id) {
    if (!engine || !engine->core || !device_id) return -1;
    return (int)linphone_core_set_ringer_device(engine->core, device_id);
}

char *zphone_engine_get_video_devices_json(ZPhoneEngine *engine) {
    StrBuf sb = {0};
    sb_append(&sb, "[");
    if (engine && engine->core) {
        bctbx_list_t *devs = linphone_core_get_video_devices_list(engine->core);
        int first = 1;
        for (const bctbx_list_t *it = devs; it != NULL; it = it->next) {
            const char *name = (const char *)it->data;
            if (!name) continue;
            if (!first) sb_append(&sb, ",");
            first = 0;
            sb_append_json_str(&sb, name);
        }
        bctbx_list_free(devs);
    }
    sb_append(&sb, "]");
    return sb.data;
}

int zphone_engine_set_video_device(ZPhoneEngine *engine, const char *device_name) {
    if (!engine || !engine->core || !device_name) return -1;
    return (int)linphone_core_set_video_device(engine->core, device_name);
}

char *zphone_engine_get_codecs_json(ZPhoneEngine *engine, int is_video) {
    StrBuf sb = {0};
    sb_append(&sb, "[");
    if (engine && engine->core) {
        bctbx_list_t *pts = is_video
            ? linphone_core_get_video_payload_types(engine->core)
            : linphone_core_get_audio_payload_types(engine->core);
        int first = 1;
        char num_buf[64];
        for (const bctbx_list_t *it = pts; it != NULL; it = it->next) {
            const LinphonePayloadType *pt = (const LinphonePayloadType *)it->data;
            if (!pt) continue;
            const char *mime = linphone_payload_type_get_mime_type(pt);
            if (!mime || !mime[0]) continue;
            int rate = linphone_payload_type_get_clock_rate(pt);
            int ch = linphone_payload_type_get_channels(pt);
            int enabled = linphone_payload_type_enabled(pt) ? 1 : 0;
            const char *desc = linphone_payload_type_get_description(pt);

            if (!first) sb_append(&sb, ",");
            first = 0;

            sb_append(&sb, "{\"mime\":");
            sb_append_json_str(&sb, mime);
            snprintf(num_buf, sizeof(num_buf), ",\"clock_rate\":%d,\"channels\":%d,\"enabled\":%s,\"description\":",
                     rate, ch, enabled ? "true" : "false");
            sb_append(&sb, num_buf);
            sb_append_json_str(&sb, desc ? desc : "");
            sb_append(&sb, "}");
        }
        bctbx_list_free_with_data(pts, (bctbx_list_free_func)linphone_payload_type_unref);
    }
    sb_append(&sb, "]");
    return sb.data;
}

int zphone_engine_set_codec_enabled(
    ZPhoneEngine *engine,
    int is_video,
    const char *mime,
    int clock_rate,
    int channels,
    int enabled
) {
    if (!engine || !engine->core || !mime || !mime[0]) return -1;
    bctbx_list_t *pts = is_video
        ? linphone_core_get_video_payload_types(engine->core)
        : linphone_core_get_audio_payload_types(engine->core);
    int found = -2;
    for (const bctbx_list_t *it = pts; it != NULL; it = it->next) {
        LinphonePayloadType *pt = (LinphonePayloadType *)it->data;
        if (!pt) continue;
        const char *m = linphone_payload_type_get_mime_type(pt);
        int r = linphone_payload_type_get_clock_rate(pt);
        int c = linphone_payload_type_get_channels(pt);
        if (m && zphone_strcasecmp(m, mime) == 0 &&
            (clock_rate <= 0 || r == clock_rate) &&
            (channels <= 0 || c == channels)) {
            found = linphone_payload_type_enable(pt, enabled ? TRUE : FALSE);
            break;
        }
    }
    bctbx_list_free_with_data(pts, (bctbx_list_free_func)linphone_payload_type_unref);
    return found;
}

void zphone_engine_set_audio_ptime(ZPhoneEngine *engine, int upload_ptime, int download_ptime) {
    if (!engine || !engine->core) return;
    if (upload_ptime < 0) upload_ptime = 0;
    if (download_ptime < 0) download_ptime = 0;
    linphone_core_set_upload_ptime(engine->core, upload_ptime);
    linphone_core_set_download_ptime(engine->core, download_ptime);
}

void zphone_engine_set_opus_params_v2(
    ZPhoneEngine *engine,
    int max_rate_hz,
    int use_fec,
    int use_dtx,
    int use_dred,
    int dred_duration_ms,
    int bitrate_kbps,
    int packet_loss_perc,
    int voip_mode
) {
    if (!engine || !engine->core) return;
    if (packet_loss_perc < 0) packet_loss_perc = 0;
    if (packet_loss_perc > 100) packet_loss_perc = 100;
    if (bitrate_kbps < 0) bitrate_kbps = 0;
    if (bitrate_kbps > 510) bitrate_kbps = 510;
    int dur10 = dred_duration_ms / 10;
    if (dur10 < 1) dur10 = 10;
    if (dur10 > 104) dur10 = 104;

    char fmtp[448];
    int n = snprintf(
        fmtp, sizeof(fmtp),
        "useinbandfec=%d;usedtx=%d;packetlosspercentage=%d;opus_voip=%d",
        use_fec ? 1 : 0, use_dtx ? 1 : 0, packet_loss_perc, voip_mode ? 1 : 0
    );
    if (bitrate_kbps > 0 && n > 0 && (size_t)n < sizeof(fmtp)) {
        n += snprintf(fmtp + n, sizeof(fmtp) - (size_t)n, ";maxaveragebitrate=%d", bitrate_kbps * 1000);
    }
    if (max_rate_hz > 0 && n > 0 && (size_t)n < sizeof(fmtp)) {
        n += snprintf(
            fmtp + n, sizeof(fmtp) - (size_t)n,
            ";maxplaybackrate=%d;sprop-maxcapturerate=%d",
            max_rate_hz, max_rate_hz
        );
    }
    if (zphone_engine_has_opus_dred() && n > 0 && (size_t)n < sizeof(fmtp)) {
        if (use_dred) {
            snprintf(fmtp + n, sizeof(fmtp) - (size_t)n, ";usedred=1;dred_duration=%d", dur10);
        } else {
            snprintf(fmtp + n, sizeof(fmtp) - (size_t)n, ";usedred=0");
        }
    }

    bctbx_list_t *pts = linphone_core_get_audio_payload_types(engine->core);
    for (const bctbx_list_t *it = pts; it != NULL; it = it->next) {
        LinphonePayloadType *pt = (LinphonePayloadType *)it->data;
        if (!pt) continue;
        const char *m = linphone_payload_type_get_mime_type(pt);
        if (m && zphone_strcasecmp(m, "opus") == 0) {
            linphone_payload_type_set_recv_fmtp(pt, fmtp);
            linphone_payload_type_set_send_fmtp(pt, fmtp);
        }
    }
    bctbx_list_free_with_data(pts, (bctbx_list_free_func)linphone_payload_type_unref);
}

void zphone_engine_set_opus_params_ex(
    ZPhoneEngine *engine,
    int max_rate_hz,
    int use_fec,
    int use_dtx,
    int use_dred,
    int dred_duration_ms,
    int bitrate_kbps,
    int packet_loss_perc
) {
    zphone_engine_set_opus_params_v2(
        engine, max_rate_hz, use_fec, use_dtx, use_dred, dred_duration_ms, bitrate_kbps, packet_loss_perc, 1
    );
}

void zphone_engine_set_opus_params(ZPhoneEngine *engine, int max_rate_hz, int use_fec, int use_dtx) {
    zphone_engine_set_opus_params_v2(engine, max_rate_hz, use_fec, use_dtx, 0, 100, 0, 10, 1);
}

int zphone_engine_has_opus_dred(void) {
#ifdef ZPHONE_OPUS_DRED
    return 1;
#elif defined(_WIN32)
    static const char *const kMods[] = {
        "mediastreamer.dll", "mediastreamer2.dll", "opus.dll", "libopus.dll"
    };
    for (size_t i = 0; i < sizeof(kMods) / sizeof(kMods[0]); i++) {
        HMODULE h = GetModuleHandleA(kMods[i]);
        if (h && GetProcAddress(h, "opus_dred_parse") != NULL) return 1;
    }
    return 0;
#else
    return 0;
#endif
}

float zphone_engine_get_call_sender_loss_rate(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return -1.0f;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return -1.0f;
    LinphoneCallStats *astats = linphone_call_get_audio_stats(slot->call);
    if (!astats) return -1.0f;
    float loss = linphone_call_stats_get_sender_loss_rate(astats);
    linphone_call_stats_unref(astats);
    return loss;
}

char *zphone_engine_get_call_record_path(ZPhoneEngine *engine, int call_id) {
    StrBuf sb = {0};
    if (engine && engine->core) {
        CallSlot *slot = find_call_slot_by_id(engine, call_id);
        if (slot && slot->record_path[0]) {
            sb_append(&sb, slot->record_path);
        }
    }
    if (!sb.data) sb_append(&sb, "");
    return sb.data;
}

int zphone_engine_is_call_using_opus(ZPhoneEngine *engine, int call_id) {
    if (!engine || !engine->core) return 0;
    CallSlot *slot = find_call_slot_by_id(engine, call_id);
    if (!slot || !slot->call) return 0;
    const LinphoneCallParams *cp = linphone_call_get_current_params(slot->call);
    if (!cp) return 0;
    const LinphonePayloadType *pt = linphone_call_params_get_used_audio_payload_type(cp);
    if (!pt) return 0;
    const char *m = linphone_payload_type_get_mime_type(pt);
    return (m && zphone_strcasecmp(m, "opus") == 0) ? 1 : 0;
}

char *zphone_engine_get_call_codecs_json(ZPhoneEngine *engine, int call_id) {
    StrBuf sb = {0};
    sb_append(&sb, "{");
    if (engine && engine->core) {
        CallSlot *slot = find_call_slot_by_id(engine, call_id);
        if (slot && slot->call) {
            const LinphoneCallParams *cp = linphone_call_get_current_params(slot->call);
            if (cp) {
                const LinphonePayloadType *apt = linphone_call_params_get_used_audio_payload_type(cp);
                if (apt) {
                    const char *mime = linphone_payload_type_get_mime_type(apt);
                    int clk = linphone_payload_type_get_clock_rate(apt);
                    int ch = linphone_payload_type_get_channels(apt);
                    const char *fmtp = linphone_payload_type_get_send_fmtp(apt);
                    if (!fmtp || !fmtp[0]) fmtp = linphone_payload_type_get_recv_fmtp(apt);
                    char numbuf[128];
                    sb_append(&sb, "\"audio_codec\":");
                    sb_append_json_str(&sb, mime ? mime : "");
                    snprintf(numbuf, sizeof(numbuf), ",\"audio_clock\":%d,\"audio_channels\":%d,\"audio_fmtp\":", clk, ch);
                    sb_append(&sb, numbuf);
                    sb_append_json_str(&sb, fmtp ? fmtp : "");
                } else {
                    sb_append(&sb, "\"audio_codec\":\"\",\"audio_clock\":0,\"audio_channels\":0,\"audio_fmtp\":\"\"");
                }
                const LinphonePayloadType *vpt = linphone_call_params_get_used_video_payload_type(cp);
                if (vpt) {
                    const char *vmime = linphone_payload_type_get_mime_type(vpt);
                    int vclk = linphone_payload_type_get_clock_rate(vpt);
                    char vbuf[64];
                    sb_append(&sb, ",\"video_codec\":");
                    sb_append_json_str(&sb, vmime ? vmime : "");
                    snprintf(vbuf, sizeof(vbuf), ",\"video_clock\":%d", vclk);
                    sb_append(&sb, vbuf);
                } else {
                    sb_append(&sb, ",\"video_codec\":\"\",\"video_clock\":0");
                }
            }
        }
    }
    sb_append(&sb, "}");
    return sb.data;
}

void zphone_engine_free_string(char *str) {
    free(str);
}

int zphone_engine_poll_video_frame(
    ZPhoneEngine *engine,
    int stream_kind,
    uint8_t *out_buf,
    int max_buf_size,
    int *out_width,
    int *out_height,
    int *out_stride,
    uint64_t *in_out_seq
) {
    (void)engine;
    if (!g_video_slots_init || stream_kind < 0 || stream_kind > 1) return 0;
    if (!out_buf || max_buf_size <= 0 || !out_width || !out_height || !out_stride || !in_out_seq) {
        return 0;
    }

    VideoSlot *slot = &g_video_slots[stream_kind];
    zmutex_lock(&slot->lock);

    if (slot->seq == 0 || slot->seq == *in_out_seq || !slot->rgb || slot->width <= 0 || slot->height <= 0) {
        zmutex_unlock(&slot->lock);
        return 0;
    }

    size_t sz = (size_t)slot->stride * (size_t)slot->height;
    if ((size_t)max_buf_size < sz) {
        zmutex_unlock(&slot->lock);
        return -1;
    }

    memcpy(out_buf, slot->rgb, sz);
    *out_width = slot->width;
    *out_height = slot->height;
    *out_stride = slot->stride;
    *in_out_seq = slot->seq;

    zmutex_unlock(&slot->lock);
    return 1;
}
