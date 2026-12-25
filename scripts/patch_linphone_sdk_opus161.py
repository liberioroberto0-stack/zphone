#!/usr/bin/env python3
"""Patch linphone-sdk (5.3.x) to build with libopus 1.6.1 + DRED + Deep PLC
and patch mediastreamer2/src/audiofilters/msopus.c to use Opus DRED API.

Usage:
    python3 scripts/patch_linphone_sdk_opus161.py <linphone-sdk-dir> <opus-1.6.1-src-dir>
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise RuntimeError(f"Patch anchor not found ({label}): {old[:80]!r}")
    return text.replace(old, new, 1)


def patch_external_opus(sdk_dir: Path, opus_src_dir: Path) -> None:
    target_opus = sdk_dir / "external" / "opus"
    if target_opus.exists():
        shutil.rmtree(target_opus)
    shutil.copytree(opus_src_dir, target_opus)

    # Ensure both <opus.h> and <opus/opus.h> resolve cleanly during integrated build
    compat_dir = target_opus / "include_compat" / "opus"
    compat_dir.mkdir(parents=True, exist_ok=True)
    for hdr in (target_opus / "include").glob("*.h"):
        shutil.copy2(hdr, compat_dir / hdr.name)

    opus_cmake = target_opus / "CMakeLists.txt"
    cmake_txt = opus_cmake.read_text(encoding="utf-8")
    compat_snippet = (
        "\n# ZPhone: expose <opus/opus.h> include path for mediastreamer2\n"
        "target_include_directories(opus PUBLIC "
        "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include_compat>)\n"
    )
    if "include_compat" not in cmake_txt:
        cmake_txt += compat_snippet
        opus_cmake.write_text(cmake_txt, encoding="utf-8")
    print(f"[OK] Replaced {target_opus} with libopus 1.6.1")


def patch_external_dependencies_cmake(sdk_dir: Path) -> None:
    cmake_file = sdk_dir / "cmake" / "ExternalDependencies.cmake"
    txt = cmake_file.read_text(encoding="utf-8")
    if "set(OPUS_DRED ON)" in txt:
        print(f"[OK] {cmake_file} already patched")
        return

    anchor = 'add_subdirectory("external/opus")'
    replacement = (
        'set(OPUS_FIXED_POINT OFF)\n'
        '\t\tset(OPUS_ENABLE_FLOAT_API ON)\n'
        '\t\tset(OPUS_DRED ON)\n'
        '\t\tset(OPUS_DEEP_PLC ON)\n'
        '\t\tset(OPUS_BUILD_TESTING OFF)\n'
        '\t\tset(OPUS_BUILD_PROGRAMS OFF)\n'
        '\t\tset(OPUS_INSTALL_PKG_CONFIG_MODULE OFF)\n'
        '\t\tset(OPUS_INSTALL_CMAKE_CONFIG_MODULE ON)\n'
        '\t\tadd_subdirectory("external/opus")'
    )
    txt = replace_once(txt, anchor, replacement, "ExternalDependencies.cmake add_opus")
    cmake_file.write_text(txt, encoding="utf-8")
    print(f"[OK] Patched {cmake_file} with OPUS_FIXED_POINT=OFF, OPUS_DRED=ON, OPUS_DEEP_PLC=ON")


def patch_msopus_c(msopus_path: Path) -> None:
    txt = msopus_path.read_text(encoding="utf-8")
    if "ZPHONE_OPUS_DRED_PATCH" in txt:
        print(f"[OK] {msopus_path} already patched")
        return

    # 1. Add usedred, dred_duration, voip_mode & thread-safe live RTCP file state to OpusEncData
    txt = replace_once(
        txt,
        "\tint usedtx;\n\tbool_t ptime_set;\n",
        "\tint usedtx;\n\tint usedred;\n\tint dred_duration;\n\tint voip_mode;\n"
        "\tunsigned int rtcp_poll_cnt;\n\tint last_live_loss;\n\tint last_live_dred;\n"
        "\tchar live_rtcp_path[512];\n\tbool_t ptime_set;\n",
        "OpusEncData fields",
    )

    # 2. Declare ms_opus_enc_set_dred
    txt = replace_once(
        txt,
        "static int ms_opus_enc_set_dtx(MSFilter *f);\n",
        "static int ms_opus_enc_set_dtx(MSFilter *f);\n"
        "/* ZPHONE_OPUS_DRED_PATCH */\n"
        "static int ms_opus_enc_set_dred(MSFilter *f);\n",
        "ms_opus_enc_set_dred declaration",
    )

    # 3. Initialize usedred, dred_duration, voip_mode & snapshot ZPHONE_LIVE_RTCP_FILE once at init
    txt = replace_once(
        txt,
        "\td->usedtx = 0;\n",
        "\td->usedtx = 0;\n\td->usedred = 0;\n\td->dred_duration = 10;\n\td->voip_mode = 1;\n"
        "\td->rtcp_poll_cnt = 0;\n\td->last_live_loss = -1;\n\td->last_live_dred = -1;\n"
        "\td->live_rtcp_path[0] = '\\0';\n"
        "#ifndef MS2_WINDOWS_UNIVERSAL\n"
        "\t{\n"
        "\t\tconst char *rp = getenv(\"ZPHONE_LIVE_RTCP_FILE\");\n"
        "\t\tif (rp && rp[0]) snprintf(d->live_rtcp_path, sizeof(d->live_rtcp_path), \"%s\", rp);\n"
        "\t}\n"
        "#endif\n",
        "ms_opus_enc_init",
    )

    # 3b. Select OPUS_APPLICATION_VOIP (SILK voice) vs OPUS_APPLICATION_AUDIO before encoder_create
    txt = replace_once(
        txt,
        "\t/* create the encoder */\n"
        "\td->state = opus_encoder_create(d->samplerate, d->channels, d->application, &error);\n",
        "\t/* create the encoder (VOIP/SILK vs AUDIO) */\n"
        "\td->application = d->voip_mode ? OPUS_APPLICATION_VOIP : OPUS_APPLICATION_AUDIO;\n"
        "\td->state = opus_encoder_create(d->samplerate, d->channels, d->application, &error);\n",
        "ms_opus_enc_preprocess application",
    )

    # 4. Call ms_opus_enc_set_dred & OPUS_SIGNAL_VOICE in ms_opus_enc_preprocess
    txt = replace_once(
        txt,
        "\tms_opus_enc_set_dtx(f);\n",
        "\tms_opus_enc_set_dtx(f);\n\tms_opus_enc_set_dred(f);\n"
        "\tif (d->state && d->voip_mode) {\n"
        "\t\topus_encoder_ctl(d->state, OPUS_SET_SIGNAL(OPUS_SIGNAL_VOICE));\n"
        "\t}\n",
        "ms_opus_enc_preprocess",
    )

    # 5. Ensure output frame buffer has enough room for high CBR (up to 510 kbps) & DRED + thread-safe live RTCP (~1Hz)
    txt = replace_once(
        txt,
        "\tmax_frame_byte_size = MAX_BYTES_PER_MS * ptime / frame_count;\n",
        "\tmax_frame_byte_size = MAX_BYTES_PER_MS * ptime / frame_count;\n"
        "\tif (max_frame_byte_size < 1500) max_frame_byte_size = 1500;\n"
        "\tif (d->state && (++d->rtcp_poll_cnt % 50) == 0) {\n"
        "\t\tint lv = -1;\n"
        "\t\tint ld = -1;\n"
        "\t\tif (d->live_rtcp_path[0]) {\n"
        "\t\t\tFILE *rfp = fopen(d->live_rtcp_path, \"r\");\n"
        "\t\t\tif (rfp) {\n"
        "\t\t\t\tif (fscanf(rfp, \"%d %d\", &lv, &ld) < 1) { lv = -1; ld = -1; }\n"
        "\t\t\t\tfclose(rfp);\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t\tif (lv >= 0) {\n"
        "\t\t\tif (lv > 100) lv = 100;\n"
        "\t\t\tif (lv != d->last_live_loss) {\n"
        "\t\t\t\td->last_live_loss = lv;\n"
        "\t\t\t\td->packetlosspercentage = lv;\n"
        "\t\t\t\topus_encoder_ctl(d->state, OPUS_SET_PACKET_LOSS_PERC(lv));\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "#ifdef OPUS_SET_DRED_DURATION\n"
        "\t\tif (d->usedred && ld >= 0) {\n"
        "\t\t\tif (ld > 104) ld = 104;\n"
        "\t\t\tif (ld != d->last_live_dred) {\n"
        "\t\t\t\td->last_live_dred = ld;\n"
        "\t\t\t\td->dred_duration = ld;\n"
        "\t\t\t\topus_encoder_ctl(d->state, OPUS_SET_DRED_DURATION(ld));\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "#endif\n"
        "\t}\n",
        "ms_opus_enc_process buffer size and live RTCP",
    )

    # 6. Implement ms_opus_enc_set_dred right after ms_opus_enc_set_dtx
    dtx_fn_end = (
        "static int ms_opus_enc_set_dtx(MSFilter *f) {\n"
        "\tOpusEncData *d = (OpusEncData *)f->data;\n"
        "\tint error;\n\n"
        "\tif (d->state) {\n"
        "\t\terror = opus_encoder_ctl(d->state, OPUS_SET_DTX(d->usedtx));\n"
        "\t\tif (error != OPUS_OK) {\n"
        "\t\t\tms_error(\"could not set use DTX to opus encoder: %s\", opus_strerror(error));\n"
        "\t\t}\n"
        "\t}\n\n"
        "\treturn 0;\n"
        "}\n"
    )
    dred_fn = (
        "\nstatic int ms_opus_enc_set_dred(MSFilter *f) {\n"
        "\tOpusEncData *d = (OpusEncData *)f->data;\n"
        "#ifdef OPUS_SET_DRED_DURATION\n"
        "\tif (d->state) {\n"
        "\t\tint dur = d->usedred ? (d->dred_duration > 0 ? d->dred_duration : 10) : 0;\n"
        "\t\tint error = opus_encoder_ctl(d->state, OPUS_SET_DRED_DURATION(dur));\n"
        "\t\tif (error != OPUS_OK) {\n"
        "\t\t\tms_warning(\"could not set DRED duration (%d) to opus encoder: %s\", dur, opus_strerror(error));\n"
        "\t\t} else {\n"
        "\t\t\tms_message(\"Opus encoder DRED duration set to %d (x10ms)\", dur);\n"
        "\t\t}\n"
        "\t}\n"
        "#else\n"
        "\t(void)d;\n"
        "#endif\n"
        "\treturn 0;\n"
        "}\n"
    )
    txt = replace_once(txt, dtx_fn_end, dtx_fn_end + dred_fn, "ms_opus_enc_set_dred impl")

    # 7. Parse usedred and dred_duration in ms_opus_enc_add_fmtp
    txt = replace_once(
        txt,
        '\tif (fmtp_get_value(fmtp, "usedtx", buf, sizeof(buf))) {\n'
        '\t\td->usedtx = atoi(buf);\n'
        '\t}\n',
        '\tif (fmtp_get_value(fmtp, "usedtx", buf, sizeof(buf))) {\n'
        '\t\td->usedtx = atoi(buf);\n'
        '\t}\n'
        '\tif (fmtp_get_value(fmtp, "usedred", buf, sizeof(buf))) {\n'
        '\t\td->usedred = atoi(buf);\n'
        '\t}\n'
        '\tif (fmtp_get_value(fmtp, "dred_duration", buf, sizeof(buf))) {\n'
        '\t\tint dur = atoi(buf);\n'
        '\t\tif (dur >= 0 && dur <= 104) d->dred_duration = dur;\n'
        '\t}\n'
        '\tif (fmtp_get_value(fmtp, "opus_voip", buf, sizeof(buf))) {\n'
        '\t\td->voip_mode = atoi(buf) != 0 ? 1 : 0;\n'
        '\t}\n',
        "ms_opus_enc_add_fmtp",
    )

    # 8. Add DRED state to OpusDecData
    txt = replace_once(
        txt,
        "\tint statsfec;\n\tint statsplc;\n",
        "\tint statsfec;\n\tint statsplc;\n"
        "#ifdef OPUS_SET_DRED_DURATION\n"
        "\tOpusDREDDecoder *dred_dec;\n"
        "\tOpusDRED *dred;\n"
        "\tint statsdred;\n"
        "#endif\n",
        "OpusDecData fields",
    )

    # 9. Allocate DRED decoder & state in ms_opus_dec_preprocess
    txt = replace_once(
        txt,
        "\t/* initialise the concealer context */\n"
        "\td->concealer = ms_concealer_context_new(UINT32_MAX);\n",
        "\t/* initialise the concealer context */\n"
        "\td->concealer = ms_concealer_context_new(UINT32_MAX);\n"
        "#ifdef OPUS_SET_DRED_DURATION\n"
        "\td->dred_dec = opus_dred_decoder_create(&error);\n"
        "\tif (error != OPUS_OK) {\n"
        "\t\tms_warning(\"Opus DRED decoder creation failed: %s\", opus_strerror(error));\n"
        "\t\td->dred_dec = NULL;\n"
        "\t\td->dred = NULL;\n"
        "\t} else {\n"
        "\t\td->dred = opus_dred_alloc(&error);\n"
        "\t\tif (error != OPUS_OK) {\n"
        "\t\t\tms_warning(\"Opus DRED state allocation failed: %s\", opus_strerror(error));\n"
        "\t\t\topus_dred_decoder_destroy(d->dred_dec);\n"
        "\t\t\td->dred_dec = NULL;\n"
        "\t\t\td->dred = NULL;\n"
        "\t\t}\n"
        "\t}\n"
        "\td->statsdred = 0;\n"
        "#endif\n",
        "ms_opus_dec_preprocess",
    )

    # 10. Use DRED in ms_opus_dec_process concealment before falling back to FEC/PLC
    old_conceal = (
        "\t\t/* call to the decoder, we'll have either FEC or PLC, do it on the same length that last received packet */\n"
        "\t\tif (payload) { // found frame to try FEC\n"
        "\t\t\td->statsfec++;\n"
        "\t\t\tframes = opus_decode(d->state, payload, imLength, (opus_int16 *)om->b_wptr, d->lastPacketLength, 1);\n"
        "\t\t} else {"
    )
    new_conceal = (
        "\t\t/* Prefer in-band LBRR FEC on single-packet loss; use Opus DRED (lookahead up to 52 pkts = 1040ms) otherwise */\n"
        "\t\tframes = 0;\n"
        "#ifdef OPUS_SET_DRED_DURATION\n"
        "\t\t{\n"
        "\t\t\tint has_lbrr = (payload && imLength > 0 && opus_packet_has_lbrr(payload, (opus_int32)imLength) > 0);\n"
        "\t\t\tif (!has_lbrr && d->dred_dec && d->dred && d->rtp_picker_context.picker &&\n"
        "\t\t\t    d->rtp_picker_context.picker(&d->rtp_picker_context, d->sequence_number + 1) == NULL) {\n"
        "\t\t\t\tint lookahead;\n"
        "\t\t\t\tfor (lookahead = 2; lookahead <= 52; lookahead++) {\n"
        "\t\t\t\t\tmblk_t *fut = d->rtp_picker_context.picker(&d->rtp_picker_context, d->sequence_number + lookahead);\n"
        "\t\t\t\t\tif (fut) {\n"
        "\t\t\t\t\t\tuint8_t *fut_payload = NULL;\n"
        "\t\t\t\t\t\tint fut_len = rtp_get_payload(fut, &fut_payload);\n"
        "\t\t\t\t\t\tif (fut_payload && fut_len > 0) {\n"
        "\t\t\t\t\t\t\tint dred_end = 0;\n"
        "\t\t\t\t\t\t\topus_int32 offset = (opus_int32)((lookahead - 1) * d->lastPacketLength);\n"
        "\t\t\t\t\t\t\tint dred_amount = opus_dred_parse(\n"
        "\t\t\t\t\t\t\t    d->dred_dec, d->dred, fut_payload, fut_len, offset, d->samplerate, &dred_end, 0);\n"
        "\t\t\t\t\t\t\tif (dred_amount >= offset && offset > 0) {\n"
        "\t\t\t\t\t\t\t\tint dred_frames = opus_decoder_dred_decode(\n"
        "\t\t\t\t\t\t\t\t    d->state, d->dred, offset, (opus_int16 *)om->b_wptr, d->lastPacketLength);\n"
        "\t\t\t\t\t\t\t\tif (dred_frames > 0) {\n"
        "\t\t\t\t\t\t\t\t\tframes = dred_frames;\n"
        "\t\t\t\t\t\t\t\t\td->statsdred++;\n"
        "\t\t\t\t\t\t\t\t\tbreak;\n"
        "\t\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t\t}\n"
        "\t\t\t\t\t\t}\n"
        "\t\t\t\t\t}\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "#endif\n"
        "\t\t/* call to the decoder, we'll have either FEC or PLC if DRED didn't recover the frame */\n"
        "\t\tif (frames > 0) {\n"
        "\t\t\t/* recovered via Opus DRED */\n"
        "\t\t} else if (payload) { // found frame to try FEC\n"
        "\t\t\td->statsfec++;\n"
        "\t\t\tframes = opus_decode(d->state, payload, imLength, (opus_int16 *)om->b_wptr, d->lastPacketLength, 1);\n"
        "\t\t} else {"
    )
    txt = replace_once(txt, old_conceal, new_conceal, "ms_opus_dec_process concealment")

    # 11. Free DRED resources in ms_opus_dec_postprocess and ms_opus_dec_uninit
    txt = replace_once(
        txt,
        '\tms_message("opus decoder stats: fec %d packets - plc %d packets.", d->statsfec, d->statsplc);\n'
        '\topus_decoder_destroy(d->state);\n'
        '\td->state = NULL;\n',
        '#ifdef OPUS_SET_DRED_DURATION\n'
        '\tms_message("opus decoder stats: dred %d - fec %d - plc %d packets.", d->statsdred, d->statsfec, d->statsplc);\n'
        '\tif (d->dred) { opus_dred_free(d->dred); d->dred = NULL; }\n'
        '\tif (d->dred_dec) { opus_dred_decoder_destroy(d->dred_dec); d->dred_dec = NULL; }\n'
        '#else\n'
        '\tms_message("opus decoder stats: fec %d packets - plc %d packets.", d->statsfec, d->statsplc);\n'
        '#endif\n'
        '\topus_decoder_destroy(d->state);\n'
        '\td->state = NULL;\n',
        "ms_opus_dec_postprocess",
    )

    txt = replace_once(
        txt,
        "\tif (d->state) {\n"
        "\t\topus_decoder_destroy(d->state);\n"
        "\t\td->state = NULL;\n"
        "\t}\n"
        "\tms_free(d);\n",
        "#ifdef OPUS_SET_DRED_DURATION\n"
        "\tif (d->dred) { opus_dred_free(d->dred); d->dred = NULL; }\n"
        "\tif (d->dred_dec) { opus_dred_decoder_destroy(d->dred_dec); d->dred_dec = NULL; }\n"
        "#endif\n"
        "\tif (d->state) {\n"
        "\t\topus_decoder_destroy(d->state);\n"
        "\t\td->state = NULL;\n"
        "\t}\n"
        "\tms_free(d);\n",
        "ms_opus_dec_uninit",
    )

    msopus_path.write_text(txt, encoding="utf-8")
    print(f"[OK] Patched {msopus_path} with Opus DRED encoder + decoder support")


def patch_vp8_c(vp8_path: Path) -> None:
    if not vp8_path.exists():
        print(f"[SKIP] {vp8_path} not found")
        return
    txt = vp8_path.read_text(encoding="utf-8")
    if "ZPHONE_VP8_SINGLE_PARTITION" in txt:
        print(f"[OK] {vp8_path} already patched")
        return
    if "VPX_CODEC_USE_OUTPUT_PARTITION" not in txt:
        print(f"[SKIP] VPX_CODEC_USE_OUTPUT_PARTITION not present in {vp8_path}")
        return
    # Disable multi-partition VP8 output (PID > 0) for FreeSWITCH / Groundwire / WebRTC interop
    # while keeping AVPF / RTCP PLI+FIR+TMMBR fully enabled.
    new_txt = txt.replace(
        "VPX_CODEC_USE_OUTPUT_PARTITION",
        "0 /* ZPHONE_VP8_SINGLE_PARTITION (was VPX_CODEC_USE_OUTPUT_PARTITION) */",
    )
    vp8_path.write_text(new_txt, encoding="utf-8")
    print(f"[OK] Patched {vp8_path} to disable multi-partition VP8 output (FreeSWITCH/Groundwire interop)")


def main() -> int:
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <linphone-sdk-dir> <opus-1.6.1-src-dir>", file=sys.stderr)
        return 2
    sdk_dir = Path(sys.argv[1]).resolve()
    opus_src_dir = Path(sys.argv[2]).resolve()
    patch_external_opus(sdk_dir, opus_src_dir)
    patch_external_dependencies_cmake(sdk_dir)
    patch_msopus_c(sdk_dir / "mediastreamer2" / "src" / "audiofilters" / "msopus.c")
    patch_vp8_c(sdk_dir / "mediastreamer2" / "src" / "videofilters" / "vp8.c")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
