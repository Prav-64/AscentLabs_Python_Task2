#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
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

void main() {
    vec2 size = vec2(area.x, area.y - 80.0);
    vec2 p = qt_TexCoord0 * area - vec2(0.0, 40.0);
    float slot = size.x / count;
    float reach = size.y - 4.0;

    if (mode == 3.0) {
        float u = p.x / slot - 0.5;
        int i = int(floor(u));
        float t = fract(u);
        // 6 unique ridge lookups instead of 36, with exact analytical Catmull-Rom derivative
        float r0 = ridge(i - 2), r1 = ridge(i - 1), r2 = ridge(i);
        float r3 = ridge(i + 1), r4 = ridge(i + 2), r5 = ridge(i + 3);
        float s = smoothW;
        float c = 1.0 - 2.0 * s;
        float p0 = s * r0 + c * r1 + s * r2;
        float p1 = s * r1 + c * r2 + s * r3;
        float p2 = s * r2 + c * r3 + s * r4;
        float p3 = s * r3 + c * r4 + s * r5;
        float a1 = p2 - p0;
        float a2 = 2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3;
        float a3 = 3.0 * (p1 - p2) + p3 - p0;
        float rawY = p1 + 0.5 * t * (a1 + t * (a2 + t * a3));
        float high = clamp(rawY, 0.0, area.y - 84.0);
        float dydt = (rawY >= 0.0 && rawY <= area.y - 84.0) ? 0.5 * (a1 + t * (2.0 * a2 + 3.0 * t * a3)) : 0.0;
        float base = size.y - 4.0;
        float y = base - high;
        float slope = dydt / slot;
        float dist = (y - p.y) / sqrt(1.0 + slope * slope);
        float body = clamp(0.5 - dist, 0.0, 1.0) * step(p.y, base) * 0.3;
        float line = clamp(1.5 - abs(dist), 0.0, 1.0);
        fragColor = vec4(mix(tint.rgb * body, tint.rgb, line), mix(body, 1.0, line)) * qt_Opacity;
        return;
    }

    int i = int(clamp(floor(p.x / slot), 0.0, count - 1.0));
    float space = gapPx < 0.0 ? min(3.0, slot * 0.3) : min(gapPx, slot * 0.5);
    float w = max(1.0, slot - space);
    float left = float(i) * slot;
    float tall = 4.0 + level(i) * reach;
    float top = size.y - tall;
    float radius = min(3.0, w * 0.5);
    if (mode == 1.0) { top = size.y - max(w, tall); tall = w; radius = w * 0.5; }
    else if (mode == 2.0) top = (size.y - tall) * 0.5;

    vec2 half_size = vec2(w, tall) * 0.5;
    vec2 q = abs(p - vec2(left, top) - half_size) - half_size + radius;
    float dist = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
    float alpha = clamp(0.5 - dist, 0.0, 1.0);
    fragColor = vec4(tint.rgb * alpha, alpha) * qt_Opacity;
}
