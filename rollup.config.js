import deckyPlugin from "@decky/rollup";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const logoPath = fileURLToPath(new URL("./src/assets/neriplayer-logo.svg", import.meta.url));
const logoModule = "\0neriplayer-logo";

export default deckyPlugin({
    plugins: [{
        name: "inline-brand-logo",
        resolveId(source) {
            return source === "./assets/neriplayer-logo.svg" ? logoModule : null;
        },
        load(id) {
            if (id !== logoModule) return null;
            this.addWatchFile(logoPath);
            const svg = readFileSync(logoPath, "utf8");
            const inline = source => JSON.stringify(`data:image/svg+xml;base64,${Buffer.from(source).toString("base64")}`);
            const square = svg.replace("<svg ", '<svg width="512" height="512" ');
            return `export default ${inline(svg)}; export const squareCover = ${inline(square)};`;
        },
    }],
});
