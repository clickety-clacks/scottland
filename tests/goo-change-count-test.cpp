// GO28: the backdrop change count through the renderer's actual change_shader reduction chain and
// copy_shader, sized and formatted as goo-renderer.cpp allocates them (grid (w+3)/4, levels halved
// with (n+1)/2 until 1x1; under/seen/mask RGBA8, reduction RGBA8 packed or RGBA16F on GLES 3).
// The fixture knows how many texels it changed; the count must equal it exactly, wherever they
// are, including grids that halve through odd sizes or are a single level. Pickup wakes above 16
// (goo.cpp). The energy_shader readback (wave, dye and their max, WK14 dye visibility, packed
// decoding) runs through the same reduction targets between change checks, with the fixed inputs
// bound once per measurement as goo-renderer.cpp does. This is a fixture of the renderer's GL
// sequence, not the renderer itself; the compositor journeys exercise that.
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
#include "goo-shaders.hpp"

static GLuint shader(GLenum kind, const std::string &source)
{
    GLuint result = glCreateShader(kind);
    const char *text = source.c_str();
    glShaderSource(result, 1, &text, nullptr);
    glCompileShader(result);
    GLint ok = 0; glGetShaderiv(result, GL_COMPILE_STATUS, &ok);
    if (!ok) { char log[8192]; glGetShaderInfoLog(result, sizeof(log), nullptr, log); throw std::runtime_error(log); }
    return result;
}
static GLuint program(const std::string *fragment, bool es3)
{
    scottland::goo::program_variant v{"test", fragment, ""};
    GLuint p = glCreateProgram();
    glAttachShader(p, shader(GL_VERTEX_SHADER, scottland::goo::vertex_source(es3)));
    glAttachShader(p, shader(GL_FRAGMENT_SHADER, scottland::goo::fragment_source(v, es3)));
    glLinkProgram(p);
    GLint ok = 0; glGetProgramiv(p, GL_LINK_STATUS, &ok);
    if (!ok) throw std::runtime_error("link failed");
    return p;
}
struct target { GLuint tex = 0, fb = 0; int w = 0, h = 0; };
static target make(int w, int h, bool packed, bool es3, const void *data = nullptr)
{
    target t; t.w = w; t.h = h;
    glGenTextures(1, &t.tex); glBindTexture(GL_TEXTURE_2D, t.tex);
    glTexImage2D(GL_TEXTURE_2D, 0, packed || !es3 ? GL_RGBA : GL_RGBA16F, w, h, 0, GL_RGBA,
                 packed ? GL_UNSIGNED_BYTE : GL_HALF_FLOAT, data);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glGenFramebuffers(1, &t.fb); glBindFramebuffer(GL_FRAMEBUFFER, t.fb);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, t.tex, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) throw std::runtime_error("framebuffer incomplete");
    return t;
}
static void release(target &t) { glDeleteTextures(1, &t.tex); glDeleteFramebuffers(1, &t.fb); }
static void ortho(GLuint p, float w, float h)
{
    float m[] = {2 / w, 0, 0, 0, 0, 2 / h, 0, 0, 0, 0, -1, 0, -1, -1, 0, 1};
    glUniformMatrix4fv(glGetUniformLocation(p, "MVP"), 1, GL_FALSE, m);
}
static void quad(GLuint p, float w, float h)
{
    float v[] = {0, 0, w, 0, 0, h, w, h};
    GLint pos = glGetAttribLocation(p, "position");
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glEnableVertexAttribArray(pos); glVertexAttribPointer(pos, 2, GL_FLOAT, GL_FALSE, 0, v);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}
// The reduction as goo-renderer.cpp drives it: the caller binds its fixed inputs to units 0-2
// once; each level then sets only its MVP, uFirst, uInputSize and uReduce (unit 3, texture 0 on
// the first level). Later levels read the preceding target at its actual, possibly odd, size.
static GLuint reduce(GLuint p, const target &first, std::vector<target> &reduction)
{
    const target *input = &first;
    for (auto &t : reduction)
    {
        glUseProgram(p);
        glBindFramebuffer(GL_FRAMEBUFFER, t.fb); glViewport(0, 0, t.w, t.h);
        ortho(p, t.w, t.h);
        glUniform1i(glGetUniformLocation(p, "uFirst"), input == &first);
        glUniform2f(glGetUniformLocation(p, "uInputSize"), input->w, input->h);
        glActiveTexture(GL_TEXTURE3); glBindTexture(GL_TEXTURE_2D, input == &first ? 0 : input->tex);
        glUniform1i(glGetUniformLocation(p, "uReduce"), 3);
        quad(p, t.w, t.h);
        input = &t;
    }
    return input->tex;
}
static void bind(GLuint p, const char *name, int unit, GLuint tex)
{
    glActiveTexture(GL_TEXTURE0 + unit); glBindTexture(GL_TEXTURE_2D, tex);
    glUniform1i(glGetUniformLocation(p, name), unit);
}
// The 1x1 RGBA8 readback the renderer takes after either reduction.
static void read_back(GLuint copy, GLuint input, bool es3, unsigned char px[4])
{
    target read = make(1, 1, true, es3);
    glUseProgram(copy); glBindFramebuffer(GL_FRAMEBUFFER, read.fb); glViewport(0, 0, 1, 1);
    ortho(copy, 1, 1);
    bind(copy, "image", 0, input);
    quad(copy, 1, 1);
    glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
    release(read);
}
// The count the renderer reads back for one under/seen pair, through reduction targets the caller
// keeps across checks as the renderer does.
static int count(GLuint change, GLuint copy, int W, int H, const std::vector<std::pair<int, int>> &changed,
                 std::vector<target> &reduction, bool es3)
{
    std::vector<unsigned char> under(size_t(W) * H * 4), mask(size_t(W) * H * 4, 255);
    for (size_t i = 0; i < under.size(); i += 4) { under[i] = 100; under[i + 1] = 120; under[i + 2] = 140; under[i + 3] = 255; }
    auto seen = under;
    for (auto [x, y] : changed) under[(size_t(y) * W + x) * 4] = 200;
    target tu = make(W, H, true, es3, under.data()), ts = make(W, H, true, es3, seen.data()),
           tm = make(W, H, true, es3, mask.data());
    glUseProgram(change);
    bind(change, "uUnder", 0, tu.tex); bind(change, "uSeen", 1, ts.tex); bind(change, "uMask", 2, tm.tex);
    unsigned char px[4];
    read_back(copy, reduce(change, tu, reduction), es3, px);
    for (auto *t : {&tu, &ts, &tm}) release(*t);
    return px[0];
}
// GO28/WK14 energy: the shader encoding of one wave texel (goo-shaders.hpp encode()).
static void encode(float hx, float hy, unsigned char *out)
{
    auto q = [](float v) { float a = std::floor(std::fabs(v) * 65535.f / 8.f + .00001f); return (v < 0 ? -a : a) + 32768.f; };
    float qx = q(hx), qy = q(hy);
    out[0] = (unsigned char)std::fmod(qx, 256.f); out[1] = (unsigned char)std::floor(qx / 256.f);
    out[2] = (unsigned char)std::fmod(qy, 256.f); out[3] = (unsigned char)std::floor(qy / 256.f);
}
static target field(int w, int h, bool packed, bool es3, const std::vector<float> &rgba)
{
    if (packed || !es3)
    {
        std::vector<unsigned char> bytes(rgba.size());
        for (size_t i = 0; i < rgba.size(); ++i) bytes[i] = (unsigned char)std::lround(std::clamp(rgba[i], 0.f, 1.f) * 255);
        return make(w, h, true, es3, bytes.data());
    }
    target t; t.w = w; t.h = h;
    glGenTextures(1, &t.tex); glBindTexture(GL_TEXTURE_2D, t.tex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA16F, w, h, 0, GL_RGBA, GL_FLOAT, rgba.data());
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    return t;
}
struct energy_t { int total, wave, dye; };
// One energy measurement: a wave peak and a dye change at given texels, wave and both dye states
// bound once with uPacked and uDyeVisible, then the shared reduction and the RGBA8 readback.
static energy_t energy(GLuint program, GLuint copy, int W, int H, std::pair<int, int> wave_at, float wave,
                       std::pair<int, int> dye_at, int dye_step, bool visible, std::vector<target> &reduction,
                       bool packed, bool es3)
{
    size_t n = size_t(W) * H * 4;
    std::vector<float> hv(n, 0.f), dye(n, 100 / 255.f), previous(n, 100 / 255.f);
    for (size_t i = 3; i < n; i += 4) dye[i] = previous[i] = 1;
    if (packed)
    {
        std::vector<unsigned char> b(4);
        for (size_t i = 0; i < n; i += 4) { encode(0, 0, b.data()); for (int k = 0; k < 4; ++k) hv[i + k] = b[k] / 255.f; }
        size_t i = (size_t(wave_at.second) * W + wave_at.first) * 4;
        encode(wave / 2, -wave, b.data()); for (int k = 0; k < 4; ++k) hv[i + k] = b[k] / 255.f;
    }
    else
    {
        size_t i = (size_t(wave_at.second) * W + wave_at.first) * 4;
        hv[i] = wave / 2; hv[i + 1] = -wave;
    }
    dye[(size_t(dye_at.second) * W + dye_at.first) * 4 + 1] = (100 + dye_step) / 255.f;
    target tw = field(W, H, packed, es3, hv), td = field(W, H, packed, es3, dye), tp = field(W, H, packed, es3, previous);
    glUseProgram(program);
    glUniform1f(glGetUniformLocation(program, "uPacked"), packed ? 1.f : 0.f);
    glUniform1f(glGetUniformLocation(program, "uDyeVisible"), visible ? 1.f : 0.f);
    bind(program, "uWave", 0, tw.tex); bind(program, "uDyeTex", 1, td.tex); bind(program, "uPrevious", 2, tp.tex);
    unsigned char px[4];
    read_back(copy, reduce(program, tw, reduction), es3, px);
    for (auto *t : {&tw, &td, &tp}) release(*t);
    return {px[0], px[1], px[2]};
}
int main(int argc, char **argv)
{
    bool es3 = argc > 1 && std::string(argv[1]) == "3";
    bool packed = !es3;  // the renderer packs on GLES 2 only
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglInitialize(display, nullptr, nullptr)) return 2;
    eglBindAPI(EGL_OPENGL_ES_API);
    EGLint attributes[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE};
    EGLConfig config; EGLint found = 0;
    if (!eglChooseConfig(display, attributes, &config, 1, &found) || !found) { eglTerminate(display); return 2; }
    EGLint context_attributes[] = {EGL_CONTEXT_CLIENT_VERSION, es3 ? 3 : 2, EGL_NONE};
    EGLint surface_attributes[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
    EGLContext context = eglCreateContext(display, config, EGL_NO_CONTEXT, context_attributes);
    EGLSurface surface = eglCreatePbufferSurface(display, config, surface_attributes);
    if (!eglMakeCurrent(display, surface, surface, context)) { eglTerminate(display); return 2; }
    int failures = 0, checks = 0;
    try
    {
        std::cout << "renderer=" << glGetString(GL_RENDERER) << " dialect=" << (es3 ? 3 : 2)
                  << (packed ? " packed" : " half-float") << '\n';
        GLuint change = program(&scottland::goo::change_shader, es3), copy = program(&scottland::goo::copy_shader, es3),
               energy_p = program(&scottland::goo::energy_shader, es3);
        // Outputs whose grids halve through odd sizes in either axis, one that stays even longer,
        // and tiny outputs whose grid is a single level (1x1) or a few odd texels.
        struct output_t { int w, h; } outputs[] = {{1280, 720}, {1920, 1080}, {2560, 1600}, {1366, 768}, {1001, 601},
                                                   {4, 4}, {20, 4}, {9, 23}};
        for (auto o : outputs)
        {
            int W = (o.w + 3) / 4, H = (o.h + 3) / 4;
            // One set of reduction targets per output, shared by every energy and change check
            // in turn, as the renderer allocates them.
            std::vector<target> reduction;
            int rw = W, rh = H;
            do { rw = (rw + 1) / 2; rh = (rh + 1) / 2; reduction.push_back(make(rw, rh, packed, es3)); } while (rw > 1 || rh > 1);
            // Distinct texels in reading order; a row wraps onto later lines on narrow grids and
            // stops at the grid's size on tiny ones.
            auto row = [&] (int n, int y) { std::vector<std::pair<int, int>> r; int texels = W * H;
                for (int i = 0; i < std::min(n, texels); ++i) { int k = (y * W + W / 4 + i) % texels; r.push_back({k % W, k / W}); } return r; };
            struct scenario_t { std::string name; std::vector<std::pair<int, int>> changed; };
            std::vector<scenario_t> scenarios = {
                {"one texel, top-left corner", {{0, 0}}},
                {"one texel, bottom-right corner", {{W - 1, H - 1}}},
                {"one texel, bottom row middle", {{W / 2, H - 1}}},
                {"one texel, right column middle", {{W - 1, H / 2}}},
                {"one texel, center", {{W / 2, H / 2}}},
                {"16 texels, bottom row (tolerated)", row(16, H - 1)},
                {"16 texels, center row (tolerated)", row(16, H / 2)},
                {"17 texels, bottom row (wakes pickup)", row(17, H - 1)},
                {"17 texels, center row (wakes pickup)", row(17, H / 2)},
                {"nothing changed after a change", {}},
            };
            for (auto &s : scenarios)
            {
                int expected = int(s.changed.size()), got = count(change, copy, W, H, s.changed, reduction, es3);
                bool ok = got == expected && (got > 16) == (expected > 16);
                ++checks; failures += !ok;
                std::printf("%s output %dx%d grid %dx%d %-38s expected=%2d counted=%3d\n", ok ? "PASS" : "FAIL",
                            o.w, o.h, W, H, s.name.c_str(), expected, got);
            }
            // Energy through the same targets, between and after change checks: the wave channel
            // is max |h| of the decoded wave, the dye channel 16x the largest dye step only while
            // dye is visible (WK14), the total their max; a quiet field reads zero.
            struct energy_case_t { std::string name; std::pair<int, int> wave_at; float wave; std::pair<int, int> dye_at; int step; bool visible; energy_t expected; };
            std::vector<energy_case_t> cases = {
                {"wave at bottom-right, dye visible", {W - 1, H - 1}, .5f, {0, 0}, 5, true, {128, 128, 80}},
                {"dye beats wave, top-left", {W / 2, H / 2}, .125f, {0, 0}, 10, true, {160, 32, 160}},
                {"dye hidden while hinted", {W / 2, H / 2}, .125f, {W - 1, H - 1}, 10, false, {32, 32, 0}},
                {"quiet after energy", {0, 0}, 0.f, {0, 0}, 0, true, {0, 0, 0}},
            };
            for (auto &c : cases)
            {
                auto got = energy(energy_p, copy, W, H, c.wave_at, c.wave, c.dye_at, c.step, c.visible, reduction, packed, es3);
                auto near = [](int a, int b) { return std::abs(a - b) <= 1; };
                bool ok = near(got.total, c.expected.total) && near(got.wave, c.expected.wave) && near(got.dye, c.expected.dye);
                ++checks; failures += !ok;
                std::printf("%s output %dx%d grid %dx%d energy %-34s expected=%3d/%3d/%3d read=%3d/%3d/%3d\n", ok ? "PASS" : "FAIL",
                            o.w, o.h, W, H, c.name.c_str(), c.expected.total, c.expected.wave, c.expected.dye,
                            got.total, got.wave, got.dye);
            }
            int after = count(change, copy, W, H, {{W - 1, H - 1}}, reduction, es3);
            ++checks; failures += after != 1;
            std::printf("%s output %dx%d grid %dx%d %-38s expected= 1 counted=%3d\n", after == 1 ? "PASS" : "FAIL",
                        o.w, o.h, W, H, "one texel, after energy", after);
            for (auto &t : reduction) release(t);
        }
        glDeleteProgram(change); glDeleteProgram(copy); glDeleteProgram(energy_p);
    }
    catch (const std::exception &error) { std::cerr << error.what() << '\n'; ++failures; }
    std::printf("%d passed, %d failed\n", checks - failures, failures);
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroySurface(display, surface); eglDestroyContext(display, context); eglTerminate(display);
    return failures ? 1 : 0;
}
