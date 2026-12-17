import fs from "node:fs";
import path from "node:path";

// memory_search returns "../../../../core/x.md". Models often send "core/x.md",
// "/archive/core/x.md" or "memory/../../../../core/x.md" to memory_get instead.
const PREFIX = /^(?:\/archive\/|(?:\.\/)?(?:memory\/)?(?:\.\.\/)+|\.\/)/;

// Return the full path of the guide meant, or undefined to leave the call alone.
// Only an existing Markdown file inside a folder memory_get may already read
// qualifies. memory_get still applies its own checks to the result.
export function resolveGuide(requested, archiveRoot, folders) {
  if (typeof requested !== "string" || !path.isAbsolute(archiveRoot)) return;
  const name = requested.trim().replace(PREFIX, "");
  if (!name.endsWith(".md") || path.isAbsolute(name)) return;
  if (name.split("/").some((part) => part === "" || part === "." || part === "..")) return;
  const file = path.join(archiveRoot, name);
  if (!folders.some((folder) => file.startsWith(folder.replace(/\/+$/, "") + path.sep))) return;
  try {
    if (!fs.lstatSync(file).isFile() || fs.realpathSync(file) !== fs.realpathSync(archiveRoot) + path.sep + path.normalize(name)) return;
  } catch {
    return;
  }
  return file;
}

export function readableFolders(config) {
  return (config?.memory?.search?.extraPaths ?? [])
    .map((entry) => (typeof entry === "string" ? entry : entry?.path))
    .filter((entry) => typeof entry === "string" && path.isAbsolute(entry))
    .map((entry) => path.normalize(entry));
}
