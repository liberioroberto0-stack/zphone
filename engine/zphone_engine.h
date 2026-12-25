#ifndef ZPHONE_ENGINE_H
#define ZPHONE_ENGINE_H

#include <stdint.h>

#ifdef _WIN32
  #ifdef ZPHONE_ENGINE_EXPORTS
    #define ZPHONE_API __declspec(dllexport)
  #else
    #define ZPHONE_API __declspec(dllimport)
  #endif
#else
  #define ZPHONE_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* Transport types */
#define ZPHONE_TRANSPORT_UDP 0
#define ZPHONE_TRANSPORT_TCP 1
#define ZPHONE_TRANSPORT_TLS 2

/* Media encryption modes */
#define ZPHONE_ENC_NONE 0
#define ZPHONE_ENC_SRTP 1
#define ZPHONE_ENC_ZRTP 2
#define ZPHONE_ENC_DTLS 3

/* Video stream slots */
#define ZPHONE_VIDEO_REMOTE  0
#define ZPHONE_VIDEO_PREVIEW 1

/* Callbacks invoked on the thread running zphone_engine_iterate() */
typedef void (*zphone_reg_state_cb)(
    int account_id,
    const char *state,
    const char *message,
    void *user_data
);

typedef void (*zphone_call_state_cb)(
    int call_id,
    int account_id,
    const char *state,
    const char *direction,
    const char *remote_uri,
    const char *remote_display,
    int has_video,
    int remote_video,
    const char *message,
    void *user_data
);

typedef void (*zphone_encryption_cb)(
    int call_id,
    const char *encryption_mode,
    int encrypted,
    const char *sas_token,
    int sas_verified,
    const char *cipher_algo,
    const char *key_agreement,
    void *user_data
);

typedef void (*zphone_call_stats_cb)(
    int call_id,
    int duration_sec,
    float rtt_ms,
    float loss_rate,
    float jitter_ms,
    float down_kbps,
    float up_kbps,
    const char *cipher_algo,
    const char *key_agreement,
    void *user_data
);

typedef void (*zphone_message_received_cb)(
    int account_id,
    const char *from_uri,
    const char *from_display,
    const char *to_uri,
    const char *text,
    int64_t timestamp,
    void *user_data
);

typedef void (*zphone_message_state_cb)(
    int msg_id,
    const char *state,
    void *user_data
);

typedef void (*zphone_dtmf_received_cb)(
    int call_id,
    char dtmf,
    void *user_data
);

typedef struct {
    zphone_reg_state_cb        on_registration_state;
    zphone_call_state_cb       on_call_state;
    zphone_encryption_cb       on_call_encryption;
    zphone_call_stats_cb       on_call_stats;
    zphone_message_received_cb on_message_received;
    zphone_message_state_cb    on_message_state;
    zphone_dtmf_received_cb    on_dtmf_received;
    void                      *user_data;
} ZPhoneCallbacks;

typedef struct ZPhoneEngine ZPhoneEngine;

/* Lifecycle */
ZPHONE_API ZPhoneEngine *zphone_engine_create(
    const char *config_dir,
    const char *zrtp_secrets_path,
    const ZPhoneCallbacks *callbacks
);
ZPHONE_API int  zphone_engine_start(ZPhoneEngine *engine);
ZPHONE_API void zphone_engine_iterate(ZPhoneEngine *engine);
ZPHONE_API void zphone_engine_destroy(ZPhoneEngine *engine);

/* Global encryption / NAT / ringtone settings */
ZPHONE_API void zphone_engine_set_media_encryption(ZPhoneEngine *engine, int encryption, int mandatory);
ZPHONE_API void zphone_engine_set_nat_policy(ZPhoneEngine *engine, const char *stun_server, int ice_enabled);
ZPHONE_API void zphone_engine_set_ringtone(ZPhoneEngine *engine, const char *ring_path);
ZPHONE_API void zphone_engine_set_recordings_dir(ZPhoneEngine *engine, const char *recordings_dir);

/* Multi-account management */
ZPHONE_API int zphone_engine_sync_account(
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
);
ZPHONE_API int  zphone_engine_remove_account(ZPhoneEngine *engine, int account_id);
ZPHONE_API int  zphone_engine_set_default_account(ZPhoneEngine *engine, int account_id);
ZPHONE_API void zphone_engine_refresh_registers(ZPhoneEngine *engine);

/* Call control */
ZPHONE_API int  zphone_engine_call(ZPhoneEngine *engine, int account_id, const char *target_uri, int with_video, int encryption);
ZPHONE_API int  zphone_engine_call_v2(ZPhoneEngine *engine, int account_id, const char *target_uri, int with_video, int encryption, int mandatory);
ZPHONE_API int  zphone_engine_accept_call(ZPhoneEngine *engine, int call_id, int with_video);
ZPHONE_API int  zphone_engine_accept_call_v2(ZPhoneEngine *engine, int call_id, int with_video, int encryption, int mandatory);
ZPHONE_API int  zphone_engine_decline_call(ZPhoneEngine *engine, int call_id);
ZPHONE_API int  zphone_engine_hangup_call(ZPhoneEngine *engine, int call_id);
ZPHONE_API int  zphone_engine_pause_call(ZPhoneEngine *engine, int call_id);
ZPHONE_API int  zphone_engine_resume_call(ZPhoneEngine *engine, int call_id);
ZPHONE_API int  zphone_engine_set_call_video(ZPhoneEngine *engine, int call_id, int enable_video);
ZPHONE_API int  zphone_engine_is_camera_enabled(ZPhoneEngine *engine, int call_id);
ZPHONE_API int  zphone_engine_set_camera_enabled(ZPhoneEngine *engine, int call_id, int enable);
ZPHONE_API int  zphone_engine_send_dtmf(ZPhoneEngine *engine, int call_id, char dtmf);
ZPHONE_API int  zphone_engine_blind_transfer(ZPhoneEngine *engine, int call_id, const char *target_uri);
ZPHONE_API int  zphone_engine_attended_transfer(ZPhoneEngine *engine, int call_id, int dest_call_id);
ZPHONE_API int  zphone_engine_start_recording(ZPhoneEngine *engine, int call_id, const char *filepath);
ZPHONE_API int  zphone_engine_stop_recording(ZPhoneEngine *engine, int call_id);
ZPHONE_API int  zphone_engine_set_zrtp_verified(ZPhoneEngine *engine, int call_id, int verified);

/* Mic & video preview */
ZPHONE_API void zphone_engine_set_mic_muted(ZPhoneEngine *engine, int muted);
ZPHONE_API int  zphone_engine_is_mic_muted(ZPhoneEngine *engine);
ZPHONE_API void zphone_engine_set_video_preview(ZPhoneEngine *engine, int enabled);

/* SIP MESSAGE */
ZPHONE_API int zphone_engine_send_message(
    ZPhoneEngine *engine,
    int account_id,
    const char *peer_uri,
    const char *text
);

/* Audio & Video Devices */
ZPHONE_API char *zphone_engine_get_audio_devices_json(ZPhoneEngine *engine);
ZPHONE_API int   zphone_engine_set_audio_input(ZPhoneEngine *engine, const char *device_id);
ZPHONE_API int   zphone_engine_set_audio_output(ZPhoneEngine *engine, const char *device_id);
ZPHONE_API int   zphone_engine_set_ringer_device(ZPhoneEngine *engine, const char *device_id);
ZPHONE_API char *zphone_engine_get_video_devices_json(ZPhoneEngine *engine);
ZPHONE_API int   zphone_engine_set_video_device(ZPhoneEngine *engine, const char *device_name);

/* Audio & Video Codecs */
ZPHONE_API char *zphone_engine_get_codecs_json(ZPhoneEngine *engine, int is_video);
ZPHONE_API int   zphone_engine_set_codec_enabled(
    ZPhoneEngine *engine,
    int is_video,
    const char *mime,
    int clock_rate,
    int channels,
    int enabled
);
ZPHONE_API void  zphone_engine_set_audio_ptime(ZPhoneEngine *engine, int upload_ptime, int download_ptime);
ZPHONE_API void  zphone_engine_set_opus_params(ZPhoneEngine *engine, int max_rate_hz, int use_fec, int use_dtx);
ZPHONE_API void  zphone_engine_set_opus_params_ex(
    ZPhoneEngine *engine,
    int max_rate_hz,
    int use_fec,
    int use_dtx,
    int use_dred,
    int dred_duration_ms,
    int bitrate_kbps,
    int packet_loss_perc
);
ZPHONE_API void  zphone_engine_set_opus_params_v2(
    ZPhoneEngine *engine,
    int max_rate_hz,
    int use_fec,
    int use_dtx,
    int use_dred,
    int dred_duration_ms,
    int bitrate_kbps,
    int packet_loss_perc,
    int voip_mode
);
ZPHONE_API int   zphone_engine_has_opus_dred(void);
ZPHONE_API int   zphone_engine_is_call_using_opus(ZPhoneEngine *engine, int call_id);
ZPHONE_API float zphone_engine_get_call_sender_loss_rate(ZPhoneEngine *engine, int call_id);
ZPHONE_API char *zphone_engine_get_call_record_path(ZPhoneEngine *engine, int call_id);
ZPHONE_API char *zphone_engine_get_call_codecs_json(ZPhoneEngine *engine, int call_id);

ZPHONE_API void  zphone_engine_free_string(char *str);

/* Thread-safe RGB24 video frame polling (works on Wayland, X11, and Windows) */
ZPHONE_API int zphone_engine_poll_video_frame(
    ZPhoneEngine *engine,
    int stream_kind,
    uint8_t *out_buf,
    int max_buf_size,
    int *out_width,
    int *out_height,
    int *out_stride,
    uint64_t *in_out_seq
);

#ifdef __cplusplus
}
#endif

#endif /* ZPHONE_ENGINE_H */
