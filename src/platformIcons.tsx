import React from "react";
import icons from "./assets/platform-icons.json";

// Shared with the Qt player. The NetEase Cloud Music mark comes from Simple Icons.
const brands: Record<string, { color: string; shapes: { tag: string }[] }> = icons;

export function PlatformIcon({ platform, label }: { platform: string; label: string }) {
  const brand = brands[platform];
  if (!brand?.shapes) return null;
  return <svg className="np-platform-icon" role="img" aria-label={label} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"
    style={{ "--np-platform-brand": brand.color } as React.CSSProperties}>
    <title>{label}</title>{brand.shapes.map(({ tag, ...attrs }, index) => React.createElement(tag, { ...attrs, key: index }))}
  </svg>;
}
