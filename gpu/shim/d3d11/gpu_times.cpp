// What the GPU's time goes to (see gpu_times.h).
#include "gpu_times.h"

#include <algorithm>
#include <cstdlib>
#include <utility>

namespace {
constexpr u64 kReportEveryMs = 5000;

char Level() {
    static const char level = [] {
        const char* v = std::getenv("BB_D3D11_GPU_TIMES");
        return v ? v[0] : '\0';
    }();
    return level;
}
}  // namespace

bool GpuTimes::On() { return Level() != '\0'; }
bool GpuTimes::ByShader() { return Level() == '2'; }

void GpuTimes::Target(const std::string& what) {  // the next draw names its shader anew
    target = what;
    named = false;
    Begin(what);
}

void GpuTimes::Shader(const void* ps, const std::string& name) {
    if (named && ps == shader) return;
    shader = ps;
    named = true;
    Begin(target + " " + name);
}

void GpuTimes::Draw() {
    Frame& f = frames[at];
    if (f.open && f.used) f.marks[f.used - 1].draws++;
}

void GpuTimes::EndFrame() {
    Frame& f = frames[at];
    if (!f.open) return;
    Begin("");  // closes the last one
    if (f.marks[f.used - 1].work) ctx->End(f.marks[f.used - 1].work.Get());
    ctx->End(f.clock.Get());
    f.open = false;
    named = false;
    at = (at + 1) % kFrames;
    Read(frames[at]);  // the oldest, kFrames - 1 frames back
    Report();
}

GpuTimes::ComPtr<ID3D11Query> GpuTimes::Query(D3D11_QUERY kind) {
    const D3D11_QUERY_DESC desc{kind, 0};
    ComPtr<ID3D11Query> query;
    dev->CreateQuery(&desc, &query);
    return query;
}

template <class T>
bool GpuTimes::Answer(ID3D11Query* query, T& value) {
    return query && ctx->GetData(query, &value, sizeof value, 0) == S_OK;
}

void GpuTimes::Begin(const std::string& what) {
    Frame& f = frames[at];
    if (!f.open) {
        if (!f.clock) f.clock = Query(D3D11_QUERY_TIMESTAMP_DISJOINT);
        if (!f.clock) return;
        ctx->Begin(f.clock.Get());
        f.open = true;
        f.used = 0;
    }
    if (f.used && f.marks[f.used - 1].work) ctx->End(f.marks[f.used - 1].work.Get());
    if (f.used == f.marks.size()) {
        Mark mark;
        mark.time = Query(D3D11_QUERY_TIMESTAMP);
        if (ByShader()) mark.work = Query(D3D11_QUERY_PIPELINE_STATISTICS);
        f.marks.push_back(std::move(mark));
    }
    Mark& m = f.marks[f.used++];
    if (m.time) ctx->End(m.time.Get());
    if (m.work) ctx->Begin(m.work.Get());
    m.what = what;
    m.draws = 0;
}

void GpuTimes::Read(Frame& f) {
    if (f.used < 2) return;
    const size_t used = std::exchange(f.used, 0);
    D3D11_QUERY_DATA_TIMESTAMP_DISJOINT clock{};
    std::vector<UINT64> times(used);
    bool all = Answer(f.clock.Get(), clock) && !clock.Disjoint && clock.Frequency;
    for (size_t i = 0; all && i < used; i++) all = Answer(f.marks[i].time.Get(), times[i]);
    if (!all) {
        frames_left_out++;
        return;
    }
    frames_read++;
    for (size_t i = 0; i + 1 < used; i++) {  // the last mark only ends the one before it
        const Mark& m = f.marks[i];
        Sum& s = sums[m.what];
        s.ms += double(times[i + 1] - times[i]) * 1000.0 / double(clock.Frequency);
        s.passes++;
        s.draws += m.draws;
        D3D11_QUERY_DATA_PIPELINE_STATISTICS work{};
        if (!Answer(m.work.Get(), work)) continue;
        s.triangles_in += double(work.IAPrimitives);
        s.triangles_out += double(work.CInvocations);  // into the clipper: after the geometry shader
        s.pixels += double(work.PSInvocations);
    }
}

void GpuTimes::Report() {
    const u64 now = GetTickCount64();
    if (now - reported < kReportEveryMs || !frames_read) return;
    std::vector<std::pair<std::string, Sum>> dearest(sums.begin(), sums.end());
    std::sort(dearest.begin(), dearest.end(), [](const auto& a, const auto& b) { return a.second.ms > b.second.ms; });
    double all = 0;
    for (const auto& [what, s] : dearest) all += s.ms;
    dearest.resize(std::min<size_t>(dearest.size(), ByShader() ? 30 : 14));
    const double n = frames_read;
    std::string line;
    for (const auto& [what, s] : dearest) {
        char text[160];
        std::snprintf(text, sizeof text, " %.2f ms (%.1f passes, %.0f draws", s.ms / n, s.passes / n, s.draws / n);
        line += "; " + what + text;
        if (ByShader()) {
            std::snprintf(text, sizeof text, ", %.1fk triangles in, %.1fk out, %.0fk pixels", s.triangles_in / n / 1000,
                          s.triangles_out / n / 1000, s.pixels / n / 1000);
            line += text;
        }
        line += ")";
    }
    if (frames_left_out) line += "; " + std::to_string(frames_left_out) + " frames left out";
    LOG("gfx: GPU per frame %.2f ms%s", all / n, line.c_str());
    sums.clear();
    frames_read = frames_left_out = 0;
    reported = now;
}
