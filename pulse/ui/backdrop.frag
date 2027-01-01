#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 bgCol;
    vec4 tonalCol;
    vec4 c0, c1, c2, c3;
    vec4 pos01, pos23;
    vec4 coverRect;
    vec4 coverParams;
    vec4 area;
    vec4 fx;
    vec4 sides;
};
layout(binding = 1) uniform sampler2D bgTex;

float blob(vec2 at, float inv_r) {
    vec2 d = qt_TexCoord0 - at;
    return exp(-dot(d, d) * inv_r);
}

void main() {
    vec2 uv = qt_TexCoord0;
    vec3 base = bgCol.rgb;
    if (area.w > 0.5 && area.w < 1.5) {
        vec4 tex = texture(bgTex, uv);
        base = base * (1.0 - tex.a) + tex.rgb;
    } else if (area.w >= 1.5) {
        vec3 tg = mix(tonalCol.rgb, base, uv.y);
        base = mix(base, tg, 0.55);
    }

    float style = area.z;
    if (style > 0.5 && style < 1.5) {
        float inv_r = 1.0 / (0.07 + 0.11 * 0.5);
        float a = blob(pos01.xy, inv_r), b = blob(pos01.zw, inv_r);
        float c = blob(pos23.xy, inv_r), d = blob(pos23.zw, inv_r);
        float sum = a + b + c + d;
        vec3 ac = (c0.rgb * a + c1.rgb * b + c2.rgb * c + c3.rgb * d) / max(sum, 0.001);
        float aa = min(min(sum, 1.0) * (0.16 + fx.y * 0.36 + fx.z * 0.06), 0.6) * fx.x * sides.z;
        base = base * (1.0 - aa) + ac * aa;
    } else if (style >= 1.5 && style < 2.5) {
        vec2 c = uv - 0.5;
        float rim = smoothstep(0.18, 0.68, length(c * vec2(1.05, 1.15)));
        float lower = smoothstep(0.35, 1.05, uv.y);
        float upper = smoothstep(0.65, -0.05, uv.y);
        float inv_w = 1.0 / 0.16;
        float a = blob(pos01.xy, inv_w) * (0.9 + 0.35 * fx.w);
        float b = blob(pos01.zw, inv_w) * (1.0 + 0.45 * fx.y);
        float d1 = blob(pos23.xy, inv_w * 0.85) * (0.65 + 0.3 * fx.z);
        float d2 = blob(pos23.zw, inv_w) * (0.95 + 0.4 * fx.y);
        float sum = a + b + d1 + d2;
        vec3 ac = (c0.rgb * a + c1.rgb * b + c2.rgb * d1 + c3.rgb * d2) / max(sum, 0.001);
        float wash = (0.42 + 0.58 * rim) * min(sum, 1.15);
        float energy = 0.14 + lower * fx.y * 0.18 + upper * fx.w * 0.09 + fx.z * 0.04;
        float aa = min(wash * energy, 0.42) * fx.x * sides.z;
        base = base * (1.0 - aa) + ac * aa;
    } else if (style >= 2.5) {
        vec2 px = uv * area.xy;
        vec2 p = px - coverRect.xy;
        vec2 box = max(coverRect.zw, vec2(1.0));
        vec2 reach = max(coverParams.xy, vec2(1.0));
        float corner = coverParams.z;
        vec2 out_ = sign(p) * max(abs(p) - box + corner, 0.0);
        float len = length(out_);
        float d = len - corner;
        if (d > -1.0) {
            float u = max(d, 0.0) * length(out_ / reach) / max(len, 0.001);
            if (u < 1.0) {
                vec2 n = p / box;
                vec2 w = n * n * n;
                w *= w;
                w /= max(w.x + w.y, 0.000001);
                vec4 side = vec4(w.y * step(0.0, n.y), w.x * step(n.x, 0.0), w.x * step(0.0, n.x), w.y * step(n.y, 0.0));
                float level = dot(side, vec4(fx.y, sides.x, sides.y, fx.w));
                float lift = level * 0.8 + fx.z * 0.35;
                vec3 ac = c0.rgb * side.x + c1.rgb * side.y + c2.rgb * side.z + c3.rgb * side.w;
                float depth = u / (0.34 + lift * 0.3);
                float glow = exp(-depth * depth) * (0.16 + lift * 0.46);
                float aa = min(glow * sides.w, 0.8) * smoothstep(1.0, 0.6, u) * smoothstep(-1.0, 0.5, d) * fx.x * sides.z;
                base = base * (1.0 - aa) + ac * aa;
            }
        }
    }

    // Native-resolution IGN dither prevents 8-bit contour rings on dark smooth gradients.
    float g = (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0;
    fragColor = vec4(clamp(base + g, 0.0, 1.0), 1.0) * qt_Opacity;
}
