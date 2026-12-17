export const terrainVertexShader = /* glsl */ `
  uniform float uTime;
  varying vec3 vWorldPos;
  varying float vElevation;
  varying vec2 vUv;

  void main() {
    vUv = uv;
    vec3 pos = position;
    // Gentle oceanic swell below coastline (elevation <= 0.0)
    if (pos.z < 0.02) {
      pos.z += sin(pos.x * 0.9 + uTime * 0.6) * 0.035 + cos(pos.y * 1.1 - uTime * 0.45) * 0.025;
    }
    vElevation = pos.z;
    vec4 worldPosition = modelMatrix * vec4(pos, 1.0);
    vWorldPos = worldPosition.xyz;
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
  }
`;

export const terrainFragmentShader = /* glsl */ `
  uniform float uTime;
  uniform float uNetworkGlow;
  varying vec3 vWorldPos;
  varying float vElevation;
  varying vec2 vUv;

  void main() {
    // Deep ocean navy base vs land elevation gradient
    vec3 deepSea = vec3(0.016, 0.067, 0.122);
    vec3 shelfSea = vec3(0.028, 0.118, 0.195);
    vec3 coastalPlain = vec3(0.035, 0.145, 0.22);
    vec3 upland = vec3(0.055, 0.20, 0.27);

    float seaMask = smoothstep(-0.45, 0.05, vElevation);
    vec3 baseColor = mix(deepSea, shelfSea, smoothstep(-0.7, -0.02, vElevation));
    vec3 landColor = mix(coastalPlain, upland, smoothstep(0.0, 1.4, vElevation));
    vec3 color = mix(baseColor, landColor, seaMask);

    // Topographic contour isolines on land
    float contourFreq = 12.0;
    float contour = abs(fract(vElevation * contourFreq - 0.5) - 0.5) / max(fwidth(vElevation * contourFreq), 0.001);
    float contourLine = 1.0 - smoothstep(0.0, 1.35, contour);
    float landOnly = smoothstep(0.03, 0.12, vElevation);
    color += vec3(0.06, 0.55, 0.62) * contourLine * landOnly * 0.34;

    // Subtle precision coordinate grid across ocean & basin
    vec2 gridUv = vWorldPos.xz * 0.75;
    vec2 grid = abs(fract(gridUv - 0.5) - 0.5) / max(fwidth(gridUv), 0.001);
    float gridLine = 1.0 - min(min(grid.x, grid.y), 1.0);
    color += vec3(0.11, 0.48, 0.58) * gridLine * (0.09 + uNetworkGlow * 0.08);

    // Glowing Bay of Bengal coastline trace near elevation = 0
    float shore = 1.0 - smoothstep(0.0, 0.075, abs(vElevation - 0.01));
    float shorePulse = 0.75 + 0.25 * sin(uTime * 1.4 + vWorldPos.z * 0.8);
    color += vec3(0.176, 0.886, 0.902) * shore * 0.42 * shorePulse;

    // Edge radial fade into deep ocean #04121F
    float dist = length(vUv - 0.5) * 2.0;
    float alpha = 1.0 - smoothstep(0.68, 0.98, dist);

    gl_FragColor = vec4(color, alpha * 0.96);
  }
`;

export const riverVertexShader = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormal;

  void main() {
    vUv = uv;
    vNormal = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const riverFragmentShader = /* glsl */ `
  uniform float uTime;
  uniform float uFlowSpeed;
  uniform float uAttenuation;
  uniform float uPulseBoost;
  uniform vec3 uHeadColor;
  uniform vec3 uTailColor;
  uniform vec3 uDeficitColor;

  varying vec2 vUv;
  varying vec3 vNormal;

  void main() {
    float flowCoord = vUv.x * 16.0 - uTime * uFlowSpeed;
    float wave1 = sin(flowCoord * 3.14159) * 0.5 + 0.5;
    float wave2 = sin(vUv.x * 28.0 - uTime * (uFlowSpeed * 1.65) + vUv.y * 6.2831) * 0.5 + 0.5;
    float caustics = pow(wave1 * 0.6 + wave2 * 0.4, 2.2);

    // Cross-sectional ribbon glow
    float core = 1.0 - abs(vUv.y - 0.5) * 2.0;
    core = smoothstep(0.0, 0.75, core);

    // Tail-end attenuation for "The Problem" story beat
    float reachFactor = smoothstep(0.28, 0.92, vUv.x);
    float supplyMask = 1.0 - uAttenuation * reachFactor * 0.82;

    vec3 baseWater = mix(uHeadColor, uTailColor, vUv.x);
    // Warm amber stress glow at starved tail end when attenuation is active
    vec3 finalColor = mix(baseWater, uDeficitColor, uAttenuation * smoothstep(0.5, 0.95, vUv.x) * 0.85);
    finalColor += vec3(0.45, 0.96, 1.0) * caustics * (0.55 + uPulseBoost * 0.5);

    float alpha = core * supplyMask * (0.68 + caustics * 0.32);
    gl_FragColor = vec4(finalColor * (1.05 + uPulseBoost * 0.4), clamp(alpha, 0.0, 1.0));
  }
`;

export const basinVertexShader = /* glsl */ `
  varying vec2 vUv;

  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const basinFragmentShader = /* glsl */ `
  uniform float uTime;
  uniform vec3 uColor;
  uniform float uIntensity;
  varying vec2 vUv;

  void main() {
    float dist = length(vUv - 0.5) * 2.0;
    float radial = 1.0 - smoothstep(0.0, 1.0, dist);
    float ring = sin(dist * 18.0 - uTime * 2.4) * 0.5 + 0.5;
    float outerRing = 1.0 - smoothstep(0.0, 0.09, abs(dist - 0.74));

    vec3 col = uColor * (0.6 + ring * 0.45) * uIntensity;
    float alpha = radial * 0.55 + outerRing * 0.55;
    gl_FragColor = vec4(col, clamp(alpha, 0.0, 1.0) * (1.0 - smoothstep(0.86, 1.0, dist)));
  }
`;

export const qubitParticleVertexShader = /* glsl */ `
  uniform float uTime;
  uniform float uPixelRatio;
  uniform float uMouseX;
  uniform float uMouseY;
  uniform float uScrollProgress;

  attribute float aScale;
  attribute float aPhase;
  attribute float aKind;

  varying float vAlpha;
  varying float vKind;

  void main() {
    vKind = aKind;
    vec3 pos = position;

    // Gentle orbital buoyancy along river valleys
    pos.y += mod(uTime * 0.16 + aPhase * 2.2, 2.2) - 0.5;
    pos.x += sin(uTime * 0.45 + aPhase * 6.2831) * 0.18 + uMouseX * 0.25 * aScale;
    pos.z += cos(uTime * 0.38 + aPhase * 6.2831) * 0.18 + uMouseY * 0.22 * aScale;

    // Subtle compression toward quantum core during intelligence phase
    float corePull = smoothstep(0.42, 0.62, uScrollProgress) * (1.0 - smoothstep(0.68, 0.85, uScrollProgress));
    pos = mix(pos, pos * 0.68 + vec3(0.0, 1.2, 0.0), corePull * 0.45);

    vec4 mvPosition = modelViewMatrix * vec4(pos, 1.0);
    gl_Position = projectionMatrix * mvPosition;
    gl_PointSize = (24.0 * aScale * uPixelRatio) / max(-mvPosition.z, 1.0);

    float heightFade = smoothstep(-0.6, 0.3, pos.y) * (1.0 - smoothstep(1.8, 3.0, pos.y));
    vAlpha = (0.38 + 0.4 * sin(uTime * 1.7 + aPhase * 12.0)) * heightFade;
  }
`;

export const qubitParticleFragmentShader = /* glsl */ `
  varying float vAlpha;
  varying float vKind;

  void main() {
    float dist = length(gl_PointCoord - 0.5) * 2.0;
    if (dist > 1.0) discard;
    float soft = pow(1.0 - dist, 2.0);

    vec3 aqua = vec3(0.176, 0.886, 0.902);
    vec3 paddy = vec3(0.482, 0.827, 0.537);
    vec3 amber = vec3(1.0, 0.706, 0.329);

    vec3 color = mix(aqua, paddy, smoothstep(0.25, 0.75, vKind));
    color = mix(color, amber, smoothstep(0.84, 0.98, vKind));

    gl_FragColor = vec4(color * 1.25, soft * vAlpha);
  }
`;
