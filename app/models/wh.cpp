// Small C interface over whisper.cpp for voice.py
#include "whisper.h"
#include <cstring>
#include <string>
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif
static void quiet(enum ggml_log_level, const char *, void *) {}
API void *wh_load(const char *path_utf8) {
    whisper_log_set(quiet, nullptr);
    whisper_context_params p = whisper_context_default_params();
    p.use_gpu = false;
    return whisper_init_from_file_with_params(path_utf8, p);
}
// audio_ctx: 0 = the whole 30 s window; less is faster. Returns bytes written, or -1.
API int wh_transcribe(void *h, const float *pcm, int n, const char *lang, const char *prompt,
                      int threads, int beam, int audio_ctx, char *out, int out_len) {
    whisper_full_params p = whisper_full_default_params(beam > 1 ? WHISPER_SAMPLING_BEAM_SEARCH : WHISPER_SAMPLING_GREEDY);
    p.beam_search.beam_size = beam; p.greedy.best_of = 1;
    p.n_threads = threads; p.language = lang; p.translate = false;
    p.no_context = true; p.no_timestamps = true; p.single_segment = true;
    p.print_progress = p.print_realtime = p.print_timestamps = p.print_special = false;
    p.suppress_blank = true; p.suppress_nst = true; p.temperature_inc = 0.0f;
    p.audio_ctx = audio_ctx; p.max_tokens = 200;
    p.initial_prompt = prompt && *prompt ? prompt : nullptr;
    if (whisper_full((whisper_context *) h, p, pcm, n) != 0) return -1;
    std::string s;
    for (int i = 0; i < whisper_full_n_segments((whisper_context *) h); i++) s += whisper_full_get_segment_text((whisper_context *) h, i);
    if ((int) s.size() >= out_len) s.resize(out_len - 1);
    memcpy(out, s.c_str(), s.size() + 1);
    return (int) s.size();
}
API void wh_free(void *h) { whisper_free((whisper_context *) h); }
