import { readableFolders, resolveGuide } from "./resolve.js";

export default {
  id: "archive-paths",
  name: "Archive Paths",
  description: "Complete shortened archive guide paths before memory_get opens them.",
  register(api) {
    const archiveRoot = api.pluginConfig?.archiveRoot ?? "";
    const folders = readableFolders(api.config);
    api.on(
      "before_tool_call",
      (event) => {
        const file = resolveGuide(event.params?.path, archiveRoot, folders);
        if (file) return { params: { ...event.params, path: file } };
      },
      { matcher: ["memory_get"] },
    );
  },
};
