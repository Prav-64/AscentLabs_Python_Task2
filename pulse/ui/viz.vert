#version 440
layout(location = 0) in vec4 qt_Vertex;
layout(location = 1) in vec2 qt_MultiTexCoord0;
layout(location = 0) out vec2 qt_TexCoord0;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    mat4 a, b, c, d;
    vec2 area;
    float count, mode, gapPx, smoothW;
    vec4 tint;
};

float pick(mat4 m, int i) { int j = i % 16; return m[j % 4][j / 4]; }
float level(int i) { return pick(i < 16 ? a : i < 32 ? b : i < 48 ? c : d, i); }
// the outermost points ease down to the baseline, so the wave has no wall at either end
float taper(int i) { return smoothstep(0.0, 4.0, float(min(i, int(count) - 1 - i))); }
float ridge(int i) { return i < 0 || i >= int(count) ? 0.0 : level(i) * taper(i) * (area.y - 84.0); }

// Two columns of vertices per shape, pulled to the shape's own outline, so empty pixels are never shaded.
void main() {
    vec2 size = vec2(area.x, area.y - 80.0);
    float slot = size.x / count;
    float reach = size.y - 4.0;
    int column = int(qt_MultiTexCoord0.x * (count * 2.0 - 1.0) + 0.5);
    float x, top, bottom;

    if (mode == 3.0) {
        x = qt_MultiTexCoord0.x * size.x;
        int at_point = int(floor(x / slot));
        float high = 0.0;
        for (int j = at_point - 3; j <= at_point + 5; j++) high = max(high, ridge(j));
        top = size.y - 4.0 - high * 1.15 - 16.0;
        bottom = size.y;
    } else {
        int i = column / 2;
        float space = gapPx < 0.0 ? min(3.0, slot * 0.3) : min(gapPx, slot * 0.5);
        float w = max(1.0, slot - space);
        float left = float(i) * slot;
        float side = min(0.5, max(slot - w, 0.0) * 0.5);
        x = column == i * 2 ? left - side : left + w + side;
        float tall = 4.0 + level(i) * reach;
        top = size.y - tall;
        if (mode == 1.0) { top = size.y - max(w, tall); tall = w; }
        else if (mode == 2.0) top = (size.y - tall) * 0.5;
        bottom = top + tall + 1.0;
        top -= 1.0;
    }

    vec2 at = vec2(clamp(x, 0.0, area.x), clamp((qt_MultiTexCoord0.y < 0.5 ? top : bottom) + 40.0, 0.0, area.y));
    qt_TexCoord0 = at / area;
    gl_Position = qt_Matrix * vec4(at, qt_Vertex.zw);
}
