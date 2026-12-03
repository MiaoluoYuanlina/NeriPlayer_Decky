import React from "react";

const brands: Record<string, { color: string; shape: React.ReactNode }> = {
  qq: { color: "#ffdc45", shape: <><circle cx="12" cy="12" r="10" />
    <path d="M12 7v8c0 2-4 3-4 0 0-1.3 2-2 4-1.4m0-6.6c1.2 2 2.1 2.7 4 2.7" /></> },
  // NetEase Cloud Music mark from Simple Icons.
  netease: { color: "#ff5465", shape: <path fill="currentColor" stroke="none"
    d="M13.046 9.388a3.919 3.919 0 0 0-.66.19c-.809.312-1.447.991-1.666 1.775a2.269 2.269 0 0 0-.074.81c.048.546.333 1.05.764 1.35a1.483 1.483 0 0 0 2.01-.286c.406-.531.355-1.183.24-1.636-.098-.387-.22-.816-.345-1.249a64.76 64.76 0 0 1-.269-.954zm-.82 10.07c-3.984 0-7.224-3.24-7.224-7.223 0-.98.226-3.02 1.884-4.822A7.188 7.188 0 0 1 9.502 5.6a.792.792 0 1 1 .587 1.472 5.619 5.619 0 0 0-2.795 2.462 5.538 5.538 0 0 0-.707 2.7 5.645 5.645 0 0 0 5.638 5.638c1.844 0 3.627-.953 4.542-2.428 1.042-1.68.772-3.931-.627-5.238a3.299 3.299 0 0 0-1.437-.777c.172.589.334 1.18.494 1.772.284 1.12.1 2.181-.519 2.989-.39.51-.956.888-1.592 1.064a3.038 3.038 0 0 1-2.58-.44 3.45 3.45 0 0 1-1.44-2.514c-.04-.467.002-.93.128-1.376.35-1.256 1.356-2.339 2.622-2.826a5.5 5.5 0 0 1 .823-.246l-.134-.505c-.37-1.371.25-2.579 1.547-3.007.329-.109.68-.145 1.025-.105.792.09 1.476.592 1.709 1.023.258.507-.096 1.153-.706 1.153a.788.788 0 0 1-.54-.213c-.088-.08-.163-.174-.259-.247a.825.825 0 0 0-.632-.166.807.807 0 0 0-.634.551c-.056.191-.031.406.02.595.07.256.159.597.217.82 1.11.098 2.162.54 2.97 1.296 1.974 1.844 2.35 4.886.892 7.233-1.197 1.93-3.509 3.177-5.889 3.177zM0 12c0 6.627 5.373 12 12 12s12-5.373 12-12S18.627 0 12 0 0 5.373 0 12Z" /> },
  bilibili: { color: "#fb83aa", shape: <><path d="m7.5 3 3 3m6-3-3 3" />
    <rect x="2.5" y="6" width="19" height="14.5" rx="3" /><path d="m6.7 12.3 3-.9m4.6 0 3 .9M10 15c.8 1 1.3 1 2 0 .7 1 1.2 1 2 0" /></> },
  kugou: { color: "#52a8ff", shape: <><circle cx="12" cy="12" r="10" /><path d="M9 7v10m0-4.5L15.7 7m-4.5 3.8 4.7 6.2" /></> },
  // Kuwo's web mark has an open rounded ring, a pill-shaped K and a small note.
  kuwo: { color: "#ffcf4d", shape: <>
    <path strokeWidth="1.25" d="M8.3 3.9c2.6-.9 6.5-.8 8.9.3 3.1 1.5 4.4 4.5 4.4 8.8 0 6-3.1 9.2-9.4 9.2-6.2 0-9.4-3.2-9.4-9.2 0-1.7.3-3.4.9-4.7" />
    <path strokeWidth="4.1" d="M8.5 10.1v7.3m8-7.3-3.6 3.65 3.6 3.65" />
    <path strokeWidth="1.7" d="m6.4 2.1-1.7 1.7 1.9 1.9-1 2" />
    <circle cx="5.7" cy="7.8" r="1.45" fill="currentColor" stroke="none" />
  </> },
  qishui: { color: "#65ead2", shape: <><path d="M15.8 4.3A8 8 0 1 0 19 16m-2-3v5.8c0 2.7-4.8 3-4.8.7 0-1.1 2.2-2.1 4.8-1.7m0-4.8 3.6 1.5M18 7l2-2m-.3 5 2.5-.5" /></> },
  youtube: { color: "#ff4952", shape: <><circle cx="12" cy="12" r="10" /><circle cx="12" cy="12" r="6.7" />
    <path d="M10.6 9.6v4.8l4.2-2.4z" fill="currentColor" stroke="none" /></> },
  spotify: { color: "#1ed760", shape: <><circle cx="12" cy="12" r="10" />
    <path d="M6.4 9.3c3.8-1.1 8.4-.6 11.5 1.3m-10.8 2c3.2-.7 6.7-.4 9.3 1.2m-8.5 1.8c2.6-.5 5.1-.2 7.2 1.1" /></> },
};

export function PlatformIcon({ platform, label }: { platform: string; label: string }) {
  const brand = brands[platform];
  if (!brand) return null;
  return <svg className="np-platform-icon" role="img" aria-label={label} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"
    style={{ "--np-platform-brand": brand.color } as React.CSSProperties}>
    <title>{label}</title>{brand.shape}
  </svg>;
}
