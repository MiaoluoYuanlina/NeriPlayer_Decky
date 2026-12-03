export const themes = {
  mint: { label: "薄荷绿", color: "#a1f7d5" },
  blue: { label: "湖蓝", color: "#9ed9ff" },
  lavender: { label: "薰衣草紫", color: "#d5bbff" },
  rose: { label: "玫瑰粉", color: "#ffb9d2" },
  amber: { label: "琥珀金", color: "#ffdb8f" },
  ruby: { label: "宝石红", color: "#ef5b73" },
  coral: { label: "珊瑚红", color: "#ff7b72" },
  orange: { label: "柑橘橙", color: "#ff9e42" },
  apricot: { label: "浅杏色", color: "#ffd3ae" },
  lemon: { label: "柠檬黄", color: "#fae65f" },
  lime: { label: "青柠绿", color: "#c2ed66" },
  grass: { label: "草木绿", color: "#83d76a" },
  emerald: { label: "翡翠绿", color: "#34d399" },
  teal: { label: "松石青", color: "#43d7be" },
  cyan: { label: "冰川青", color: "#62e3f7" },
  azure: { label: "晴空蓝", color: "#67b8ff" },
  cobalt: { label: "钴蓝", color: "#587cff" },
  indigo: { label: "靛蓝", color: "#8b91f8" },
  violet: { label: "鸢尾紫", color: "#b178fa" },
  magenta: { label: "洋红", color: "#ec62d1" },
  peach: { label: "蜜桃粉", color: "#ffc6c4" },
  sand: { label: "暖沙色", color: "#d3b78f" },
  mocha: { label: "摩卡棕", color: "#b58b77" },
  slate: { label: "岩灰", color: "#7d8da6" },
  silver: { label: "银灰", color: "#bec8d3" },
  ivory: { label: "象牙白", color: "#fff3db" },
};

export type Theme = keyof typeof themes | "custom";
export const isTheme = (value: unknown): value is Theme => value === "custom" ||
  (typeof value === "string" && Object.prototype.hasOwnProperty.call(themes, value));

export function normalizeHex(input: unknown) {
  if (typeof input !== "string") return null;
  const hex = input.trim().replace(/^#/, "").toLowerCase();
  if (/^[0-9a-f]{6}$/.test(hex)) return "#" + hex;
  if (/^[0-9a-f]{3}$/.test(hex)) return "#" + [...hex].map(digit => digit + digit).join("");
  return null;
}

export const themeColor = ({ theme, customAccent }: { theme: Theme; customAccent: string }) =>
  theme === "custom" ? customAccent : themes[theme].color;

export interface ArtColors {
  recordMode: "theme" | "custom";
  recordColor: string;
  platformMode: "default" | "theme" | "custom";
  platformColor: string;
}

export const defaultArtColors: ArtColors = {
  recordMode: "theme", recordColor: "#ffdb8f", platformMode: "default", platformColor: "#9ed9ff",
};

export function isDarkAccent(color: string) {
  const channels = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16) / 255);
  const [red, green, blue] = channels.map(s => s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4);
  return red * 0.2126 + green * 0.7152 + blue * 0.0722 < 0.19;
}
