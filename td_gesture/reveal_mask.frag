uniform vec4 uHand0;
uniform vec4 uHand1;

layout(location = 0) out vec4 fragColor;

void main()
{
    vec2 size = uTD2DInfos[0].res.zw;
    vec2 pixel = vUV.st * size;
    float hand0 = uHand0.z * (1.0 - smoothstep(223.5, 226.5,
                     distance(pixel, uHand0.xy * size)));
    float hand1 = uHand1.z * (1.0 - smoothstep(223.5, 226.5,
                     distance(pixel, uHand1.xy * size)));
    float reveal = clamp(max(hand0, hand1), 0.0, 1.0);
    vec3 scene = texture(sTD2DInputs[0], vUV.st).rgb;
    fragColor = TDOutputSwizzle(vec4(scene * reveal, 1.0));
}
