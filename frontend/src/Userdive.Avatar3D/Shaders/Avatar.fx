// How 澪汐 is drawn: flat colours with a soft edge between light and shade, like a painting, but with real shadows and baked depth.
// Compile after a change (see tools/avatar/README.md):  mgfxc Avatar.fx Avatar.mgfx /Profile:OpenGL
#define JOINTS 204                      // three rows for each of 68 joints: VrmModelLoader.MostJoints

float4 Joints[JOINTS];
float4x4 ViewProjection;
float4x4 LightViewProjection;
float3 Eye;
float3 Light;                           // towards the light; it stays where it is when she turns

float4 Color;
float3 Shade;
float3 TintMain, TintSecond, TintThird; // what the outfit makes of the painted colours
float3 Rim;
float3 LineColor;
float3 Glow;
float LineWidth;
float Shift, Toony, Cutoff, Occluded, Opacity, Ring, Warmth, Night, ShadowStep, Shadowed, HairMiddle, OwnShade;

texture Picture;   sampler PictureOf   = sampler_state { Texture = <Picture>;   MinFilter = Anisotropic; MagFilter = Linear; MipFilter = Linear; MaxAnisotropy = 8; AddressU = Wrap; AddressV = Wrap; };
texture ShadeOf;   sampler ShadeOfOf   = sampler_state { Texture = <ShadeOf>;   MinFilter = Linear; MagFilter = Linear; MipFilter = Linear; AddressU = Wrap; AddressV = Wrap; };
texture Occlusion; sampler OcclusionOf = sampler_state { Texture = <Occlusion>; MinFilter = Linear; MagFilter = Linear; MipFilter = Linear; AddressU = Wrap; AddressV = Wrap; };
texture Mask;      sampler MaskOf      = sampler_state { Texture = <Mask>;      MinFilter = Linear; MagFilter = Linear; MipFilter = Linear; AddressU = Wrap; AddressV = Wrap; };
texture Shadows;   sampler ShadowsOf   = sampler_state { Texture = <Shadows>;   MinFilter = Point; MagFilter = Point; MipFilter = None; AddressU = Clamp; AddressV = Clamp; };

struct Point_ { float4 At : POSITION0; float3 Normal : NORMAL0; float2 Uv : TEXCOORD0; float3 Line : TEXCOORD1; float4 Joint : BLENDINDICES0; float4 Weight : BLENDWEIGHT0; };
struct Seen { float4 At : POSITION0; float2 Uv : TEXCOORD0; float3 Normal : TEXCOORD1; float3 World : TEXCOORD2; float4 InLight : TEXCOORD3; };

void Pose(Point_ p, out float3 at, out float3 normal, out float3 line_)
{
    int4 j = int4(p.Joint) * 3;
    float4 a = Joints[j.x] * p.Weight.x + Joints[j.y] * p.Weight.y + Joints[j.z] * p.Weight.z + Joints[j.w] * p.Weight.w;
    float4 b = Joints[j.x + 1] * p.Weight.x + Joints[j.y + 1] * p.Weight.y + Joints[j.z + 1] * p.Weight.z + Joints[j.w + 1] * p.Weight.w;
    float4 c = Joints[j.x + 2] * p.Weight.x + Joints[j.y + 2] * p.Weight.y + Joints[j.z + 2] * p.Weight.z + Joints[j.w + 2] * p.Weight.w;
    float4 v = float4(p.At.xyz, 1);
    at = float3(dot(a, v), dot(b, v), dot(c, v));
    normal = float3(dot(a.xyz, p.Normal), dot(b.xyz, p.Normal), dot(c.xyz, p.Normal));
    line_ = float3(dot(a.xyz, p.Line), dot(b.xyz, p.Line), dot(c.xyz, p.Line));
}

Seen Figure(Point_ p)
{
    Seen o; float3 at, n, l;
    Pose(p, at, n, l);
    o.At = mul(float4(at, 1), ViewProjection); o.Uv = p.Uv; o.Normal = n; o.World = at;
    o.InLight = mul(float4(at + n * 0.004, 1), LightViewProjection);
    return o;
}

Seen Lines(Point_ p)
{
    Seen o; float3 at, n, l;
    Pose(p, at, n, l);
    l = normalize(l + float3(0, 0, 1e-5));
    at += l * LineWidth;
    o.At = mul(float4(at, 1), ViewProjection); o.Uv = p.Uv; o.Normal = n; o.World = at; o.InLight = 0;
    return o;
}

struct Cast { float4 At : POSITION0; float3 More : TEXCOORD0; };
Cast Caster(Point_ p)
{
    Cast o; float3 at, n, l;
    Pose(p, at, n, l);
    o.At = mul(float4(at, 1), LightViewProjection); o.More = float3(p.Uv, o.At.z);
    return o;
}
float4 CasterColour(Cast i) : COLOR0
{
    clip(tex2D(PictureOf, i.More.xy).a * Color.a - 0.35);
    return float4(i.More.z, 0, 0, 1);
}

float InShadow(float4 p)
{
    float2 uv = p.xy * float2(0.5, -0.5) + 0.5;
    float lit = 0;
    for (int y = -1; y <= 1; y++)
        for (int x = -1; x <= 1; x++)
            lit += step(p.z - 0.0035, tex2Dlod(ShadowsOf, float4(uv + float2(x, y) * ShadowStep, 0, 0)).r);
    return lit / 9;
}

float3 Painted(float2 uv, out float alpha)
{
    float4 c = tex2D(PictureOf, uv) * Color;
    float3 m = tex2D(MaskOf, uv).rgb;
    alpha = c.a;
    return c.rgb * lerp(1, TintMain, m.r) * lerp(1, TintSecond, m.g) * lerp(1, TintThird, m.b);
}

float4 FigureColour(Seen i) : COLOR0
{
    float alpha;
    float3 base = Painted(i.Uv, alpha);
    clip(alpha - Cutoff);
    float3 v = normalize(Eye - i.World), n = normalize(i.Normal);
    n = dot(n, v) < -0.05 ? -n : n;                                        // the inside of cloth and locks

    float open = lerp(1, tex2D(OcclusionOf, i.Uv).r, Occluded);
    float free = lerp(1, InShadow(i.InLight), Shadowed);
    float d = dot(n, Light) + Shift;
    d = min(d, free * 2 - 1) - (1 - open) * 1.15;
    float soft = max(1 - Toony, 0.03);
    float lit = smoothstep(-soft, soft, d);
    float deep = smoothstep(-0.95 - soft, -0.95 + soft * 2, d);            // a second, darker step in folds and under the hair
    // MToon: the colour in the shade is a picture of its own times a factor; without one it is the picture itself
    float3 shade = Shade * lerp(base, tex2D(ShadeOfOf, i.Uv).rgb * base / max(tex2D(PictureOf, i.Uv).rgb, 0.02), OwnShade);
    float3 c = lerp(shade * lerp(Shade, 1, 0.55), shade, deep);
    c = lerp(c, base, lit);
    c += base * float3(0.16, 0.02, 0.03) * Warmth * lit * (1 - lit) * 4;   // skin glows where light turns to shade

    // bright on top, a little cooler below: the air around her
    c *= lerp(float3(0.955, 0.960, 0.995), float3(1.02, 1.015, 1.0), saturate(n.y * 0.5 + 0.5));

    // the light that runs round hair: a band that stays where it is while she turns, torn along the strands
    float strand = sin(i.Uv.x * 61.0) * 0.5 + sin(i.Uv.x * 151.0 + 1.7) * 0.3 + sin(i.Uv.x * 337.0) * 0.2;
    float across = n.y * 0.86 + n.z * 0.18 + strand * 0.045;
    float band = smoothstep(0.50, 0.545, across) * (1 - smoothstep(0.62, 0.665, across)) * smoothstep(0.10, 0.45, n.z) * smoothstep(HairMiddle - 0.03, HairMiddle + 0.03, i.World.y);
    c = lerp(c, lerp(base, 1, 0.78), band * Ring * lit);

    float edge = pow(saturate(1 - saturate(dot(n, v))), 3.2);
    c += Rim * edge * (0.35 + 0.65 * lit) * smoothstep(-0.3, 0.6, n.y + 0.4 * n.x);
    c += Glow;
    c *= Night;
    return float4(saturate(c) * alpha, alpha) * Opacity;
}

float4 LineColour(Seen i) : COLOR0
{
    float alpha;
    float3 base = Painted(i.Uv, alpha);
    clip(alpha - max(Cutoff, 0.35));
    return float4(LineColor * lerp(1, base, 0.55) * Night, 1) * Opacity;
}

technique Figure_ { pass P { VertexShader = compile vs_3_0 Figure(); PixelShader = compile ps_3_0 FigureColour(); } }
technique Lines_ { pass P { VertexShader = compile vs_3_0 Lines(); PixelShader = compile ps_3_0 LineColour(); } }
technique Caster_ { pass P { VertexShader = compile vs_3_0 Caster(); PixelShader = compile ps_3_0 CasterColour(); } }
