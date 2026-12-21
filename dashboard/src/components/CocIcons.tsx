import { useId } from 'react';

interface IconSizeProps {
  size?: number;
}

export function ClanEmblemIcon({ size = 36 }: IconSizeProps) {
  const uid = useId().replace(/:/g, '');
  const rimGradId = `${uid}-rim`;
  const innerTrimId = `${uid}-trim`;
  const leftFieldId = `${uid}-left`;
  const rightFieldId = `${uid}-right`;
  const starLightId = `${uid}-star-l`;
  const starDarkId = `${uid}-star-d`;
  const crownGradId = `${uid}-crown`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id={rimGradId} x1="8" y1="4" x2="56" y2="60" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#fce39d" />
          <stop offset="32%" stopColor="#e5b54f" />
          <stop offset="68%" stopColor="#9f7222" />
          <stop offset="100%" stopColor="#d49e38" />
        </linearGradient>
        <linearGradient id={innerTrimId} x1="14" y1="10" x2="50" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#ffeab0" stopOpacity="0.85" />
          <stop offset="50%" stopColor="#d4a03a" stopOpacity="0.5" />
          <stop offset="100%" stopColor="#7a5618" stopOpacity="0.7" />
        </linearGradient>
        <linearGradient id={leftFieldId} x1="12" y1="10" x2="32" y2="56" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#22314a" />
          <stop offset="100%" stopColor="#121a28" />
        </linearGradient>
        <linearGradient id={rightFieldId} x1="32" y1="10" x2="52" y2="56" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#151e30" />
          <stop offset="100%" stopColor="#0b101a" />
        </linearGradient>
        <linearGradient id={starLightId} x1="22" y1="22" x2="34" y2="44" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#fff1bd" />
          <stop offset="55%" stopColor="#f2c96b" />
          <stop offset="100%" stopColor="#c78e28" />
        </linearGradient>
        <linearGradient id={starDarkId} x1="32" y1="24" x2="45" y2="45" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#e5b54f" />
          <stop offset="100%" stopColor="#8c5f15" />
        </linearGradient>
        <linearGradient id={crownGradId} x1="24" y1="12" x2="40" y2="21" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#fff0b8" />
          <stop offset="55%" stopColor="#e5b54f" />
          <stop offset="100%" stopColor="#9c6f1f" />
        </linearGradient>
      </defs>

      {/* Outer beveled heraldic heater shield with notched upper flares */}
      <path
        d="M32 3.5L51 10.2C53 10.9 55 10.2 56.2 9.4C56.8 11.4 56 14 54.4 16V30.5C54.4 44.6 44.7 55.6 32 60.8C19.3 55.6 9.6 44.6 9.6 30.5V16C8 14 7.2 11.4 7.8 9.4C9 10.2 11 10.9 13 10.2L32 3.5Z"
        fill={`url(#${rimGradId})`}
        stroke="#52370c"
        strokeWidth="1.2"
        strokeLinejoin="round"
      />

      {/* Bevel edge step */}
      <path
        d="M32 7.2L50.4 13.7V30.2C50.4 42.1 42.3 51.6 32 56.2C21.7 51.6 13.6 42.1 13.6 30.2V13.7L32 7.2Z"
        fill="#2c200b"
      />

      {/* Dual-facet obsidian inner field */}
      <path
        d="M32 8.8L15.1 14.8V30C15.1 41.2 22.4 50.1 32 54.5V8.8Z"
        fill={`url(#${leftFieldId})`}
      />
      <path
        d="M32 8.8L48.9 14.8V30C48.9 41.2 41.6 50.1 32 54.5V8.8Z"
        fill={`url(#${rightFieldId})`}
      />

      {/* Inner gold hairline trim */}
      <path
        d="M32 10.2L47.3 15.6V29.8C47.3 40 40.7 48.2 32 52.3C23.3 48.2 16.7 40 16.7 29.8V15.6L32 10.2Z"
        stroke={`url(#${innerTrimId})`}
        strokeWidth="0.9"
        strokeLinejoin="round"
      />

      {/* Subtle metallic rivets */}
      <circle cx="19.5" cy="18.2" r="1.15" fill="#e8c068" />
      <circle cx="19.1" cy="17.9" r="0.4" fill="#fff4c8" />
      <circle cx="44.5" cy="18.2" r="1.15" fill="#c79538" />
      <circle cx="44.2" cy="17.9" r="0.4" fill="#fce49c" />

      {/* Center ridge subtle highlight */}
      <path d="M32 11.2V51.4" stroke="rgba(255, 238, 184, 0.14)" strokeWidth="0.9" />

      {/* Crisp miniature 3-point royal crown */}
      <path
        d="M24.2 20.6L23.4 15L27.9 17.6L32 12.6L36.1 17.6L40.6 15L39.8 20.6H24.2Z"
        fill={`url(#${crownGradId})`}
        stroke="#5c3e0d"
        strokeWidth="0.8"
        strokeLinejoin="round"
      />
      <rect x="24.2" y="20.2" width="15.6" height="1.6" rx="0.6" fill="#d4a03a" />

      {/* Sculpted faceted 5-point central gold star */}
      <path
        d="M32 23.4L35.4 31.2L43.8 32L37.4 37.6L39.3 45.9L32 41.5L24.7 45.9L26.6 37.6L20.2 32L28.6 31.2L32 23.4Z"
        fill={`url(#${starDarkId})`}
        stroke="#5c3e0d"
        strokeWidth="0.9"
        strokeLinejoin="round"
      />
      {/* Brighter star facets for metallic depth */}
      <path d="M32 23.4V34.8L28.6 31.2L32 23.4Z" fill={`url(#${starLightId})`} />
      <path d="M32 34.8L20.2 32L28.6 31.2L32 34.8Z" fill="#fae299" />
      <path d="M32 34.8L24.7 45.9L26.6 37.6L32 34.8Z" fill={`url(#${starLightId})`} />
      <path d="M32 34.8L43.8 32L35.4 31.2L32 34.8Z" fill="#f2ca6b" />
      <path d="M32 34.8L39.3 45.9L32 41.5V34.8Z" fill="#b37b1d" />
      <path d="M32 34.8L26.6 37.6L20.2 32L32 34.8Z" fill="#d49e38" />
    </svg>
  );
}

interface PodiumBadgeProps {
  rank: 1 | 2 | 3;
  size?: 'sm' | 'md';
}

const PODIUM_PALETTES = {
  1: {
    top: '#fce49c',
    mid: '#e5b54f',
    bot: '#9c6d1c',
    stroke: '#5e3f0b',
    inner: 'rgba(255, 245, 200, 0.45)',
  },
  2: {
    top: '#f0f4f9',
    mid: '#bfc9d8',
    bot: '#7a8799',
    stroke: '#3a4556',
    inner: 'rgba(255, 255, 255, 0.48)',
  },
  3: {
    top: '#ebb688',
    mid: '#c97e46',
    bot: '#7e4920',
    stroke: '#47260e',
    inner: 'rgba(255, 224, 194, 0.36)',
  },
} as const;

export function PodiumBadge({ rank, size = 'md' }: PodiumBadgeProps) {
  const uid = useId().replace(/:/g, '');
  const gradId = `${uid}-podium-${rank}`;
  const palette = PODIUM_PALETTES[rank];
  const svgSize = size === 'sm' ? 22 : 26;

  return (
    <span className={`podium-badge rank-${rank} podium-${size}`} aria-label={`${rank}º lugar`}>
      <svg
        width={svgSize}
        height={svgSize}
        viewBox="0 0 28 28"
        fill="none"
        aria-hidden="true"
        focusable="false"
        className="podium-shield-svg"
      >
        <defs>
          <linearGradient id={gradId} x1="4" y1="2" x2="24" y2="26" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor={palette.top} />
            <stop offset="52%" stopColor={palette.mid} />
            <stop offset="100%" stopColor={palette.bot} />
          </linearGradient>
        </defs>
        {rank === 1 && (
          <path
            d="M11 4.6L10.6 2.1L12.7 3.2L14 1.1L15.3 3.2L17.4 2.1L17 4.6H11Z"
            fill="#fce49c"
            stroke="#5e3f0b"
            strokeWidth="0.7"
            strokeLinejoin="round"
          />
        )}
        <path
          d={
            rank === 1
              ? 'M14 3.4L24.2 6.8V14.4C24.2 20.5 19.7 24.7 14 26.8C8.3 24.7 3.8 20.5 3.8 14.4V6.8L14 3.4Z'
              : 'M14 2.2L24.4 5.9V13.9C24.4 20.2 19.8 24.6 14 26.8C8.2 24.6 3.6 20.2 3.6 13.9V5.9L14 2.2Z'
          }
          fill={`url(#${gradId})`}
          stroke={palette.stroke}
          strokeWidth="1.25"
          strokeLinejoin="round"
        />
        <path
          d={
            rank === 1
              ? 'M14 5.4L22.3 8.2V14.2C22.3 19.3 18.6 22.8 14 24.6C9.4 22.8 5.7 19.3 5.7 14.2V8.2L14 5.4Z'
              : 'M14 4.3L22.4 7.3V13.8C22.4 19 18.7 22.6 14 24.5C9.3 22.6 5.6 19 5.6 13.8V7.3L14 4.3Z'
          }
          stroke={palette.inner}
          strokeWidth="0.85"
          strokeLinejoin="round"
        />
      </svg>
      <span className="podium-rank-num">{rank}</span>
    </span>
  );
}

export function TownHallIcon({ size = 12 }: IconSizeProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      focusable="false"
      className="coc-inline-icon"
    >
      <path
        d="M2 2.5H4.5V4.8H6.75V2.5H9.25V4.8H11.5V2.5H14V6.8L13 8V14H9.6V10.8C9.6 9.9 8.9 9.2 8 9.2C7.1 9.2 6.4 9.9 6.4 10.8V14H3V8L2 6.8V2.5Z"
        fill="currentColor"
      />
    </svg>
  );
}

interface TownHallBadgeProps {
  level: number;
  compact?: boolean;
}

function getTownHallTierClass(level: number): string {
  if (level >= 17) return 'th-tier-17';
  if (level >= 15) return 'th-tier-15';
  if (level >= 13) return 'th-tier-13';
  return 'th-tier-12';
}

export function TownHallBadge({ level, compact = false }: TownHallBadgeProps) {
  const tierClass = getTownHallTierClass(level);
  return (
    <span
      className={`th-badge ${tierClass}${compact ? ' th-badge-compact' : ''}`}
      title={`Centro da Vila nível ${level}`}
    >
      <TownHallIcon size={compact ? 11 : 12} />
      <span className="mono">CV {level}</span>
    </span>
  );
}

interface WarShieldIconProps extends IconSizeProps {
  status: 'in' | 'out' | 'none';
}

export function WarShieldIcon({ status, size = 13 }: WarShieldIconProps) {
  if (status === 'in') {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 16 16"
        fill="none"
        aria-hidden="true"
        focusable="false"
        className="coc-inline-icon"
      >
        <path
          d="M8 1.2L13.8 3.2V8C13.8 11.4 11.3 13.9 8 15.1C4.7 13.9 2.2 11.4 2.2 8V3.2L8 1.2Z"
          fill="#1c9965"
          stroke="#84e6bc"
          strokeWidth="1.1"
          strokeLinejoin="round"
        />
        <path
          d="M8 2.1L12.9 3.8V7.9C12.9 10.8 10.8 12.9 8 14V2.1Z"
          fill="#2ec486"
          fillOpacity="0.55"
        />
        <path
          d="M5.4 6.2L8 8.8L10.6 6.2M5.8 9.6L8 7.4L10.2 9.6"
          stroke="#ecfff6"
          strokeWidth="1.3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }

  if (status === 'out') {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 16 16"
        fill="none"
        aria-hidden="true"
        focusable="false"
        className="coc-inline-icon"
      >
        <path
          d="M8 1.2L13.8 3.2V8C13.8 11.4 11.3 13.9 8 15.1C4.7 13.9 2.2 11.4 2.2 8V3.2L8 1.2Z"
          fill="#b9373f"
          stroke="#f8a1a6"
          strokeWidth="1.1"
          strokeLinejoin="round"
        />
        <path
          d="M8 2.1L12.9 3.8V7.9C12.9 10.8 10.8 12.9 8 14V2.1Z"
          fill="#e5535b"
          fillOpacity="0.55"
        />
        <path
          d="M5.7 5.8L10.3 10.4M10.3 5.8L5.7 10.4"
          stroke="#fff1f2"
          strokeWidth="1.35"
          strokeLinecap="round"
        />
      </svg>
    );
  }

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      focusable="false"
      className="coc-inline-icon"
    >
      <path
        d="M8 1.2L13.8 3.2V8C13.8 11.4 11.3 13.9 8 15.1C4.7 13.9 2.2 11.4 2.2 8V3.2L8 1.2Z"
        fill="#4c586d"
        stroke="#92a0b8"
        strokeWidth="1.1"
        strokeLinejoin="round"
      />
      <path d="M5.6 8H10.4" stroke="#e2e8f0" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}

export function WarStarIcon({ size = 11 }: IconSizeProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      focusable="false"
      className="coc-inline-icon"
    >
      <path
        d="M8 1.4L10 5.6L14.6 6.2L11.2 9.4L12.1 14L8 11.7L3.9 14L4.8 9.4L1.4 6.2L6 5.6L8 1.4Z"
        fill="#f2c96b"
        stroke="#c58c24"
        strokeWidth="1"
        strokeLinejoin="round"
      />
      <path d="M8 2.2V8.2L6 5.6L8 2.2ZM8 8.2L2.4 6.4L6 5.6L8 8.2Z" fill="#fff0be" />
    </svg>
  );
}

export function CapitalGoldIcon({ size = 11 }: IconSizeProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      focusable="false"
      className="coc-inline-icon"
    >
      <path
        d="M8 1.5L13.6 4.75V11.25L8 14.5L2.4 11.25V4.75L8 1.5Z"
        fill="#f5cc66"
        stroke="#b37b1d"
        strokeWidth="1.05"
        strokeLinejoin="round"
      />
      <path d="M8 2.2L12.9 5L8 7.8L3.1 5L8 2.2Z" fill="#ffebad" />
      <path d="M8 5.2L10.3 8L8 10.8L5.7 8L8 5.2Z" fill="#b57917" />
      <path d="M8 6.4L9.2 8L8 9.6L6.8 8L8 6.4Z" fill="#ffd978" />
    </svg>
  );
}
