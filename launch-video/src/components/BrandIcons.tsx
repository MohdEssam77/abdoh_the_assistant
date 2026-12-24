import React from "react";

/**
 * Exact Abdoh & Codoh marks from src/abdoh/logo.py and src/codoh/logo.py,
 * plus authentic AI provider marks from src/abdoh_core/web/logos.js.
 */

export const AbdohLogo: React.FC<{
  size?: number;
  waveOpacity?: number;
  waveOffsetY?: number;
  tileOpacity?: number;
  legsOpacity?: number;
  idPrefix?: string;
}> = ({
  size = 120,
  waveOpacity = 1,
  waveOffsetY = 0,
  tileOpacity = 1,
  legsOpacity = 1,
  idPrefix = "abdoh",
}) => (
  <svg width={size} height={size} viewBox="0 0 32 32" style={{ overflow: "visible" }}>
    <defs>
      <linearGradient id={`${idPrefix}-g`} x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stopColor="#0d9668" />
        <stop offset="100%" stopColor="#13b2a3" />
      </linearGradient>
    </defs>
    <rect
      width="32"
      height="32"
      rx="8"
      fill={`url(#${idPrefix}-g)`}
      opacity={tileOpacity}
    />
    <g
      fill="none"
      stroke="#fff"
      strokeLinecap="round"
      strokeLinejoin="round"
      transform="translate(4.48 4.48) scale(0.96)"
    >
      <path d="M3.2 21.5 12 2.5l8.8 19" strokeWidth="3.7" opacity={legsOpacity} />
      <path
        d="M6.6 15.6q2.7-3.8 5.4 0t5.4 0"
        strokeWidth="2.3"
        opacity={waveOpacity}
        transform={`translate(0 ${waveOffsetY})`}
      />
    </g>
  </svg>
);

export const CodohLogo: React.FC<{
  size?: number;
  leftBraceOffset?: number;
  rightBraceOffset?: number;
  braceOpacity?: number;
  waveProgress?: number; // 0..1 draw-on
  wavePhase?: number; // subtle living wave animation
  glow?: number;
  idPrefix?: string;
  braceColors?: [string, string, string];
  waveColors?: [string, string, string];
}> = ({
  size = 120,
  leftBraceOffset = 0,
  rightBraceOffset = 0,
  braceOpacity = 1,
  waveProgress = 1,
  wavePhase = 0,
  glow = 0.7,
  idPrefix = "codoh",
  braceColors = ["#7a66fa", "#4f46e5", "#246bf0"],
  waveColors = ["#5c9eff", "#2ec7f5", "#1abdc7"],
}) => {
  // Subtle living modulation on wave control height
  const rise = 4.2 + Math.sin(wavePhase) * 0.45;
  const wavePath = `M7.4 12q2.3 ${(-rise).toFixed(2)} 4.6 0t4.6 0`;
  const waveLen = 14;
  const dashOffset = waveLen * (1 - Math.max(0, Math.min(1, waveProgress)));

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      strokeLinecap="round"
      strokeLinejoin="round"
      style={{
        overflow: "visible",
        filter:
          glow > 0
            ? `drop-shadow(0 0 ${Math.round(14 * glow)}px rgba(79, 70, 229, ${(0.45 * glow).toFixed(2)})) drop-shadow(0 0 ${Math.round(28 * glow)}px rgba(46, 199, 245, ${(0.28 * glow).toFixed(2)}))`
            : undefined,
      }}
    >
      <defs>
        <linearGradient
          id={`${idPrefix}-cb`}
          x1="2"
          y1="3"
          x2="22"
          y2="21"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor={braceColors[0]} />
          <stop offset="52%" stopColor={braceColors[1]} />
          <stop offset="100%" stopColor={braceColors[2]} />
        </linearGradient>
        <linearGradient
          id={`${idPrefix}-cw`}
          x1="7"
          y1="12"
          x2="17"
          y2="12"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor={waveColors[0]} />
          <stop offset="50%" stopColor={waveColors[1]} />
          <stop offset="100%" stopColor={waveColors[2]} />
        </linearGradient>
      </defs>
      <path
        stroke={`url(#${idPrefix}-cb)`}
        strokeWidth="2.6"
        opacity={braceOpacity}
        transform={`translate(${leftBraceOffset} 0)`}
        d="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"
      />
      <path
        stroke={`url(#${idPrefix}-cb)`}
        strokeWidth="2.6"
        opacity={braceOpacity}
        transform={`translate(${rightBraceOffset} 0)`}
        d="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"
      />
      <path
        stroke={`url(#${idPrefix}-cw)`}
        strokeWidth="2.75"
        d={wavePath}
        strokeDasharray={waveLen}
        strokeDashoffset={dashOffset}
      />
    </svg>
  );
};

export const ClaudeIcon: React.FC<{ size?: number }> = ({ size = 24 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24">
    <path
      d="M4.709 15.955l4.72-2.647.08-.23-.08-.128H9.2l-.79-.048-2.698-.073-2.339-.097-2.266-.122-.571-.121L0 11.784l.055-.352.48-.321.686.06 1.52.103 2.278.158 1.652.097 2.449.255h.389l.055-.157-.134-.098-.103-.097-2.358-1.596-2.552-1.688-1.336-.972-.724-.491-.364-.462-.158-1.008.656-.722.881.06.225.061.893.686 1.908 1.476 2.491 1.833.365.304.145-.103.019-.073-.164-.274-1.355-2.446-1.446-2.49-.644-1.032-.17-.619a2.97 2.97 0 01-.104-.729L6.283.134 6.696 0l.996.134.42.364.62 1.414 1.002 2.229 1.555 3.03.456.898.243.832.091.255h.158V9.01l.128-1.706.237-2.095.23-2.695.08-.76.376-.91.747-.492.584.28.48.685-.067.444-.286 1.851-.559 2.903-.364 1.942h.212l.243-.242.985-1.306 1.652-2.064.73-.82.85-.904.547-.431h1.033l.76 1.129-.34 1.166-1.064 1.347-.881 1.142-1.264 1.7-.79 1.36.073.11.188-.02 2.856-.606 1.543-.28 1.841-.315.833.388.091.395-.328.807-1.969.486-2.309.462-3.439.813-.042.03.049.061 1.549.146.662.036h1.622l3.02.225.79.522.474.638-.079.485-1.215.62-1.64-.389-3.829-.91-1.312-.329h-.182v.11l1.093 1.068 2.006 1.81 2.509 2.33.127.578-.322.455-.34-.049-2.205-1.657-.851-.747-1.926-1.62h-.128v.17l.444.649 2.345 3.521.122 1.08-.17.353-.608.213-.668-.122-1.374-1.925-1.415-2.167-1.143-1.943-.14.08-.674 7.254-.316.37-.729.28-.607-.461-.322-.747.322-1.476.389-1.924.315-1.53.286-1.9.17-.632-.012-.042-.14.018-1.434 1.967-2.18 2.945-1.726 1.845-.414.164-.717-.37.067-.662.401-.589 2.388-3.036 1.44-1.882.93-1.086-.006-.158h-.055L4.132 18.56l-1.13.146-.487-.456.061-.746.231-.243 1.908-1.312-.006.006z"
      fill="#D97757"
      fillRule="nonzero"
    />
  </svg>
);

export const OpenAIIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 24,
  color = "#eceef5",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={color} fillRule="evenodd">
    <path d="M9.205 8.658v-2.26c0-.19.072-.333.238-.428l4.543-2.616c.619-.357 1.356-.523 2.117-.523 2.854 0 4.662 2.212 4.662 4.566 0 .167 0 .357-.024.547l-4.71-2.759a.797.797 0 00-.856 0l-5.97 3.473zm10.609 8.8V12.06c0-.333-.143-.57-.429-.737l-5.97-3.473 1.95-1.118a.433.433 0 01.476 0l4.543 2.617c1.309.76 2.189 2.378 2.189 3.948 0 1.808-1.07 3.473-2.76 4.163zM7.802 12.703l-1.95-1.142c-.167-.095-.239-.238-.239-.428V5.899c0-2.545 1.95-4.472 4.591-4.472 1 0 1.927.333 2.712.928L8.23 5.067c-.285.166-.428.404-.428.737v6.898zM12 15.128l-2.795-1.57v-3.33L12 8.658l2.795 1.57v3.33L12 15.128zm1.796 7.23c-1 0-1.927-.332-2.712-.927l4.686-2.712c.285-.166.428-.404.428-.737v-6.898l1.974 1.142c.167.095.238.238.238.428v5.233c0 2.545-1.974 4.472-4.614 4.472zm-5.637-5.303l-4.544-2.617c-1.308-.761-2.188-2.378-2.188-3.948A4.482 4.482 0 014.21 6.327v5.423c0 .333.143.571.428.738l5.947 3.449-1.95 1.118a.432.432 0 01-.476 0zm-.262 3.9c-2.688 0-4.662-2.021-4.662-4.519 0-.19.024-.38.047-.57l4.686 2.71c.286.167.571.167.856 0l5.97-3.448v2.26c0 .19-.07.333-.237.428l-4.543 2.616c-.619.357-1.356.523-2.117.523zm5.899 2.83a5.947 5.947 0 005.827-4.756C22.287 18.339 24 15.84 24 13.296c0-1.665-.713-3.282-1.998-4.448.119-.5.19-.999.19-1.498 0-3.401-2.759-5.947-5.946-5.947-.642 0-1.26.095-1.88.31A5.962 5.962 0 0010.205 0a5.947 5.947 0 00-5.827 4.757C1.713 5.447 0 7.945 0 10.49c0 1.666.713 3.283 1.998 4.448-.119.5-.19 1-.19 1.499 0 3.401 2.759 5.946 5.946 5.946.642 0 1.26-.095 1.88-.309a5.96 5.96 0 004.162 1.713z" />
  </svg>
);

export const GeminiIcon: React.FC<{ size?: number; idPrefix?: string }> = ({
  size = 24,
  idPrefix = "gem",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24">
    <path
      d="M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z"
      fill="#3186FF"
    />
    <path
      d="M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z"
      fill={`url(#${idPrefix}-0)`}
    />
    <path
      d="M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z"
      fill={`url(#${idPrefix}-1)`}
    />
    <path
      d="M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z"
      fill={`url(#${idPrefix}-2)`}
    />
    <defs>
      <linearGradient gradientUnits="userSpaceOnUse" id={`${idPrefix}-0`} x1="7" x2="11" y1="15.5" y2="12">
        <stop stopColor="#08B962" />
        <stop offset="1" stopColor="#08B962" stopOpacity="0" />
      </linearGradient>
      <linearGradient gradientUnits="userSpaceOnUse" id={`${idPrefix}-1`} x1="8" x2="11.5" y1="5.5" y2="11">
        <stop stopColor="#F94543" />
        <stop offset="1" stopColor="#F94543" stopOpacity="0" />
      </linearGradient>
      <linearGradient gradientUnits="userSpaceOnUse" id={`${idPrefix}-2`} x1="3.5" x2="17.5" y1="13.5" y2="12">
        <stop stopColor="#FABC12" />
        <stop offset=".46" stopColor="#FABC12" stopOpacity="0" />
      </linearGradient>
    </defs>
  </svg>
);

export const OpenCodeIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 24,
  color = "#22d3ee",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={color} fillRule="evenodd">
    <path d="M16 6H8v12h8V6zm4 16H4V2h16v20z" />
  </svg>
);

export const OpenRouterIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 22,
  color = "#a5b4fc",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={color} fillRule="evenodd">
    <path d="M18.654 3.87a5.087 5.087 0 110 10.174L23.7 19.09c.64.641.187 1.737-.72 1.737H8.48a8.479 8.479 0 010-16.958h10.175zM8.479 7.26a5.087 5.087 0 100 10.176 5.087 5.087 0 000-10.175z" />
  </svg>
);

export const MicIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 20,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <rect x="9" y="3" width="6" height="12" rx="3" />
    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
  </svg>
);

export const PhoneHandsetIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 20,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z" />
  </svg>
);

export const CloudIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 20,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z" />
  </svg>
);

export const GitBranchIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 18,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="6" cy="5" r="2.5" />
    <circle cx="6" cy="19" r="2.5" />
    <circle cx="18" cy="9" r="2.5" />
    <path d="M6 7.5v9M18 11.5c0 3-4 3.5-12 5" />
  </svg>
);

export const TerminalIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 18,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <rect x="3" y="4" width="18" height="16" rx="2.5" />
    <path d="m7 9 3 3-3 3M13 15h4" />
  </svg>
);

export const ShieldIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 18,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 3 4.5 6v6c0 4.5 3.2 7.7 7.5 9 4.3-1.3 7.5-4.5 7.5-9V6L12 3z" />
    <path d="m9 12 2 2 4-4" />
  </svg>
);

export const SparklesIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 18,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z" />
    <path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15z" />
  </svg>
);

export const WindowsIcon: React.FC<{ size?: number; color?: string }> = ({
  size = 18,
  color = "currentColor",
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={color}>
    <path d="M3 5.5 10.5 4.4v7.1H3zM11.5 4.3 21 3v8.5h-9.5zM3 12.5h7.5v7.1L3 18.5zM11.5 12.5H21V21l-9.5-1.3z" />
  </svg>
);
