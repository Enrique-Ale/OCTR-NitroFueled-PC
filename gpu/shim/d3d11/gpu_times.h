// What the GPU's time goes to, in the D3D11 renderer (a lab aid: off unless BB_D3D11_GPU_TIMES is set).
//
//   =1  by what is drawn to
//   =2  by pixel shader too, with the work behind the time: triangles into the pipeline, triangles out
//       of the geometry shader, and pixels shaded. They tell a draw dear for its geometry from one dear
//       for its pixels, which the time alone does not.
//
// Every 5 s it writes one line, "gfx: GPU per frame", dearest first. It never waits for the GPU: a frame
// whose answers are not back after kFrames frames is left out.
#pragma once
#include <d3d11_1.h>
#include <wrl/client.h>

#include <string>
#include <unordered_map>
#include <vector>

#include "common.h"

class GpuTimes {
public:
    static bool On();
    static bool ByShader();

    GpuTimes(ID3D11Device* device, ID3D11DeviceContext* context) : dev(device), ctx(context) {}

    void Target(const std::string& what);                   // what is drawn to from here on
    void Shader(const void* shader, const std::string& name);  // and with which pixel shader
    void Draw();
    void EndFrame();

private:
    template <class T>
    using ComPtr = Microsoft::WRL::ComPtr<T>;

    struct Mark {  // the draws between two changes of target or shader
        ComPtr<ID3D11Query> time, work;
        std::string what;
        u32 draws = 0;
    };
    struct Frame {
        ComPtr<ID3D11Query> clock;
        std::vector<Mark> marks;  // kept from frame to frame: `used` of them are this frame's
        size_t used = 0;
        bool open = false;
    };
    struct Sum {
        double ms = 0, passes = 0, draws = 0, triangles_in = 0, triangles_out = 0, pixels = 0;
    };

    ComPtr<ID3D11Query> Query(D3D11_QUERY kind);
    template <class T>
    bool Answer(ID3D11Query* query, T& value);
    void Begin(const std::string& what);
    void Read(Frame& frame);
    void Report();

    static constexpr int kFrames = 8;
    ID3D11Device* dev;
    ID3D11DeviceContext* ctx;
    Frame frames[kFrames];
    int at = 0;
    std::string target;
    const void* shader = nullptr;
    bool named = false;  // whether `shader` has its mark
    std::unordered_map<std::string, Sum> sums;
    u32 frames_read = 0, frames_left_out = 0;
    u64 reported = 0;
};
