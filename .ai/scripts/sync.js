#!/usr/bin/env node
/**
 * Cross-Platform AI Workspace Sync Engine
 *
 * Links (or copies) canonical sources in .ai/ to the locations
 * consumed by Claude Code, VS Code Copilot, Codex, and Antigravity CLI.
 *
 * Antigravity CLI shares Codex's `.agents/` layout (skills at
 * `.agents/skills/<name>/SKILL.md`, MCP at `.agents/mcp_config.json`), so it
 * inherits everything we already write for Codex — no separate target paths.
 *
 * Run: node .ai/scripts/sync.js
 * Watch: node .ai/scripts/sync.js --watch
 * Zero external dependencies. Works identically on macOS and Windows.
 */

let fs;
let path;
let crypto;
let ROOT;
let MANIFEST_PATH;
let WATCH_MODE;

/**
 * Load Node built-ins in a way that works in both CommonJS and ESM projects.
 * Also derives repo root from argv[1] so we don't rely on __dirname/import.meta.
 */
async function initRuntime() {
  fs = await import("node:fs");
  path = await import("node:path");
  crypto = await import("node:crypto");

  const scriptPath = path.resolve(process.argv[1] || ".");
  const scriptDir = path.dirname(scriptPath);

  // Always operate from the repo root (script lives at .ai/scripts/sync.js)
  ROOT = path.resolve(scriptDir, "../..");
  process.chdir(ROOT);

  MANIFEST_PATH = path.join(scriptDir, "..", ".sync-manifest.json");
  WATCH_MODE = process.argv.includes("--watch");
}

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

const dirsToCreate = [
  ".claude/skills",
  ".claude/commands", // deprecated — kept for backwards-compat with older Claude Code setups
  ".github/prompts",
  ".github/skills",
  ".agents/skills",
  ".agents/context",
  ".codex",
  ".pi",
];

// Single source -> single destination (MCP linking is handled separately via syncMcpTargets)
const fileLinks = [];

// Multiple sources concatenated -> every harness (project-specific first, base second).
// A generated skills + prompts index section is injected between the two sources.
const compositeLinks = {
  sources: [".ai/AGENTS.md", ".ai/_base.md"],
  dests: ["AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md", ".agents/context/AGENTS.md"],
};

// Skills: flat .ai/skills/<name>.md -> <target>/<name>/SKILL.md
// .claude/skills and .agents/skills also receive prompts (both use skills as the primary mechanism)
const skillTargets = [".claude/skills", ".github/skills", ".agents/skills"];

// Prompts: .ai/prompts/<name>.md -> .claude/skills/<name>/SKILL.md (Claude Code)
//          and .github/prompts/<name>.prompt.md (GitHub Copilot)
// Note: .claude/commands/ is deprecated — prompts now live in .claude/skills/
const githubPromptTarget = { root: ".github/prompts", suffix: ".prompt.md" };

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * Remove a file, a real directory, or a symlink (file- or directory-typed) —
 * whichever is at p. Empirically, on Windows, fs.rmSync silently no-ops on a
 * directory symlink (a reparse point) instead of removing it, while
 * fs.unlinkSync removes it correctly; fs.rmSync's recursive directory removal
 * is what's needed for a real (non-symlink) directory. Route to whichever
 * actually works for what's there instead of guessing.
 */
function removePath(p) {
  const stats = fs.lstatSync(p, { throwIfNoEntry: false });
  if (!stats) return;
  if (stats.isSymbolicLink() || !stats.isDirectory()) {
    fs.unlinkSync(p);
  } else {
    fs.rmSync(p, { recursive: true, force: true });
  }
}

function sha256(filePath) {
  return crypto.createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}

function loadManifest() {
  try {
    return JSON.parse(fs.readFileSync(MANIFEST_PATH, "utf8"));
  } catch {
    return {};
  }
}

let manifest = {};

/**
 * Link src -> dest. Symlink where permitted; verbatim copy fallback otherwise.
 *
 * Every destination handled here is a gitignored, sync-generated derivative of an
 * .ai source (skills and prompts). These are never hand-edited — you edit the
 * source instead — so we always regenerate them. We deliberately do NOT keep the
 * old manifest-hash "local override" guard: because the manifest is gitignored, a
 * lost or drifted manifest entry made genuine copies get misclassified as
 * hand-edits and frozen, silently serving stale skills/prompts (see syncSkillFile
 * for the same class of bug). A skill/prompt whose *name* has no .ai source is
 * never visited here, so genuine user-authored extras are still left untouched.
 *
 * Guardrails:
 *  - Existing symlinks and generated copies are replaced with a fresh symlink.
 *  - Without symlink permission, we copy the source verbatim — no header is
 *    injected, since a prepended comment would corrupt skill/prompt frontmatter
 *    that must start at byte 0.
 */
function syncAsset(src, dest) {
  const stats = fs.lstatSync(dest, { throwIfNoEntry: false });
  const alreadyCurrent = stats && !stats.isSymbolicLink() && fs.readFileSync(dest).equals(fs.readFileSync(src));

  try {
    const relTarget = path.relative(path.dirname(path.resolve(dest)), path.resolve(src));
    if (stats) fs.unlinkSync(dest); // replace whatever is there (symlink or generated copy)
    fs.symlinkSync(relTarget, path.resolve(dest), "file");
    delete manifest[dest];
    console.log(`  \x1b[32m✓\x1b[0m Linked: ${dest} -> ${src}`);
  } catch (err) {
    if (err.code === "EPERM" || err.code === "EACCES" || err.code === "EINVAL") {
      // Copy fallback (e.g. Windows without symlink permission). Copy verbatim.
      fs.copyFileSync(src, dest);
      manifest[dest] = sha256(dest);
      console.log(
        alreadyCurrent
          ? `  \x1b[90m–\x1b[0m Unchanged: ${dest}`
          : `  \x1b[32m→\x1b[0m Copied (no symlink permission): ${dest}`,
      );
    } else {
      console.error(`  \x1b[31m✕\x1b[0m Error linking ${dest}:`, err.message);
    }
  }
}

/**
 * Copy a markdown source into a generated SKILL.md without prepending any
 * header. Skill frontmatter must remain at the start of the file for scanners.
 *
 * Generated skill copies are pure derivatives of .ai/skills — the single source
 * of truth. They are never hand-edited (edit the source instead) and live in
 * gitignored, sync-owned directories, so we always regenerate them.
 *
 * This deliberately does NOT use the manifest-hash "local override" guard. That
 * guard froze any copy whose hash was missing from (or drifted out of) the
 * manifest — e.g. after a fresh clone, `git clean`, or a manifest reset — because
 * the manifest is gitignored while the copies are not committed either. A frozen
 * copy was silently misclassified as a hand-edit and served stale skills to
 * Codex/Antigravity indefinitely. Always overwriting self-heals those copies and
 * keeps every harness identical.
 */
function syncSkillFile(src, dest) {
  const stats = fs.lstatSync(dest, { throwIfNoEntry: false });
  if (stats?.isSymbolicLink()) {
    fs.unlinkSync(dest);
  } else if (stats && fs.readFileSync(dest).equals(fs.readFileSync(src))) {
    // Already identical to the source — skip the rewrite to keep watch mode quiet.
    manifest[dest] = sha256(dest);
    console.log(`  \x1b[90m–\x1b[0m Unchanged: ${dest}`);
    return;
  }

  fs.copyFileSync(src, dest);
  manifest[dest] = sha256(dest);
  console.log(`  \x1b[32m→\x1b[0m Copied skill: ${dest}`);
}

/**
 * List skill sources under root, accepting two shapes:
 *  - Flat file:   .ai/skills/<name>.md
 *  - Folder:      .ai/skills/<name>/SKILL.md (+ optional scripts/, references/, assets/)
 * A folder without a SKILL.md directly inside it is not a skill and is ignored.
 * If both shapes exist for the same name, the flat file wins (warned about
 * alongside the existing skill/prompt name-collision warning).
 */
function listSkillSources(root) {
  if (!fs.existsSync(root)) return [];
  const entries = fs.readdirSync(root, { withFileTypes: true });
  const bySrcName = new Map();
  for (const entry of entries) {
    if (entry.isFile() && entry.name.endsWith(".md")) {
      const name = path.basename(entry.name, ".md");
      bySrcName.set(name, { name, isDir: false, srcFile: path.join(root, entry.name) });
    }
  }
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const srcDir = path.join(root, entry.name);
    const srcFile = path.join(srcDir, "SKILL.md");
    if (!fs.existsSync(srcFile)) continue; // not a skill folder
    if (bySrcName.has(entry.name)) {
      console.warn(
        `  \x1b[33m!\x1b[0m Both ${root}/${entry.name}.md and ${root}/${entry.name}/SKILL.md exist — the flat file takes precedence.`,
      );
      continue;
    }
    bySrcName.set(entry.name, { name: entry.name, isDir: true, srcFile, srcDir });
  }
  return [...bySrcName.values()];
}

/**
 * Copy a directory tree file-by-file, recording each destination file's hash
 * in the manifest (mirrors syncSkillFile, generalized to many files). Skips
 * rewriting a file that's already byte-identical, to keep watch mode quiet.
 * Returns true if anything was actually written.
 */
function copyDirWithManifest(srcDir, destDir) {
  let changed = false;
  fs.mkdirSync(destDir, { recursive: true });
  for (const entry of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const src = path.join(srcDir, entry.name);
    const dest = path.join(destDir, entry.name);
    if (entry.isDirectory()) {
      changed = copyDirWithManifest(src, dest) || changed;
    } else if (entry.isFile()) {
      if (fs.existsSync(dest) && fs.readFileSync(dest).equals(fs.readFileSync(src))) {
        manifest[dest] = sha256(dest);
        continue;
      }
      fs.copyFileSync(src, dest);
      manifest[dest] = sha256(dest);
      changed = true;
    }
  }
  return changed;
}

/**
 * Remove anything under destDir that no longer has a counterpart in srcDir
 * (a file deleted from the skill folder, or a file/dir that changed kind),
 * so a real recursive copy doesn't accumulate stale leftovers between syncs.
 * If destDir itself is a stale symlink (e.g. symlink permission was revoked
 * since the last sync), it's removed wholesale so a fresh copy can replace it.
 */
function pruneExtraEntries(srcDir, destDir) {
  if (!fs.existsSync(destDir)) return false;
  if (fs.lstatSync(destDir).isSymbolicLink()) {
    removePath(destDir);
    return true;
  }
  let changed = false;
  for (const entry of fs.readdirSync(destDir, { withFileTypes: true })) {
    const srcPath = path.join(srcDir, entry.name);
    const destPath = path.join(destDir, entry.name);
    const srcIsDir = fs.existsSync(srcPath) && fs.statSync(srcPath).isDirectory();
    if (!fs.existsSync(srcPath) || entry.isDirectory() !== srcIsDir) {
      for (const f of entry.isDirectory() ? listFilesRecursive(destPath) : [destPath]) delete manifest[f];
      removePath(destPath);
      changed = true;
    } else if (entry.isDirectory()) {
      changed = pruneExtraEntries(srcPath, destPath) || changed;
    }
  }
  return changed;
}

/**
 * Sync a folder-based skill source directory into a target skill directory.
 * Symlink-preferred targets get the whole folder symlinked (one symlink,
 * not one per file); forceRealCopy targets (Codex/Antigravity — selectors
 * don't follow symlinks) always get a real recursive copy. Every sync
 * unconditionally tears down and rebuilds the destination: skills still
 * present in .ai/skills are always fully regenerated (source of truth always
 * wins), so no ownership check is needed here — only in stale cleanup.
 */
function syncSkillDirectory(srcDir, destDir, forceRealCopy) {
  const stats = fs.lstatSync(destDir, { throwIfNoEntry: false });

  if (!forceRealCopy) {
    if (stats?.isSymbolicLink()) {
      const currentTarget = path.resolve(path.dirname(destDir), fs.readlinkSync(destDir));
      if (currentTarget === path.resolve(srcDir)) {
        console.log(`  \x1b[90m–\x1b[0m Unchanged: ${destDir}`);
        return;
      }
    }
    try {
      const relTarget = path.relative(path.dirname(path.resolve(destDir)), path.resolve(srcDir));
      if (stats) removePath(destDir);
      fs.symlinkSync(relTarget, path.resolve(destDir), "dir");
      console.log(`  \x1b[32m✓\x1b[0m Linked: ${destDir} -> ${srcDir}`);
      return;
    } catch (err) {
      if (err.code !== "EPERM" && err.code !== "EACCES" && err.code !== "EINVAL") {
        console.error(`  \x1b[31m✕\x1b[0m Error linking ${destDir}:`, err.message);
        return;
      }
      // fall through to copy fallback
    }
  }

  const pruned = pruneExtraEntries(srcDir, destDir);
  const copied = copyDirWithManifest(srcDir, destDir);
  console.log(
    pruned || copied
      ? `  \x1b[32m→\x1b[0m Copied skill dir: ${destDir}`
      : `  \x1b[90m–\x1b[0m Unchanged: ${destDir}`,
  );
}

/**
 * Recursively list every regular file under dir (root-relative-to-dir paths
 * are not needed — full paths are returned directly).
 */
function listFilesRecursive(dir) {
  const results = [];
  const walk = (d) => {
    for (const entry of fs.readdirSync(d, { withFileTypes: true })) {
      const full = path.join(d, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.isFile()) results.push(full);
    }
  };
  walk(dir);
  return results;
}

/**
 * True if every file under dir is one we generated (manifest hash matches).
 * Used before deleting a stale folder-skill copy so a hand-authored extra
 * (or a folder with even one hand-edited file) is never destroyed.
 */
function isDirFullyManifestOwned(dir) {
  const files = listFilesRecursive(dir);
  if (files.length === 0) return false; // empty/unknown — be conservative
  return files.every((f) => manifest[f] && manifest[f] === sha256(f));
}

/**
 * Remove symlinks (or manifest-owned copies) in a directory that we no
 * longer generate. Uses removePath rather than a raw fs call for anything
 * that might be a directory symlink — see removePath's doc comment for why.
 */
function cleanStaleLinks(dir, expectedFiles) {
  if (!fs.existsSync(dir)) return;
  const expected = new Set(expectedFiles);
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isSymbolicLink() && !expected.has(entry.name)) {
      removePath(full);
      console.log(`  \x1b[90m✗\x1b[0m Removed stale: ${full}`);
    } else if (!entry.isSymbolicLink() && !entry.isDirectory() && !expected.has(entry.name)) {
      // Stale generated copy — only remove if we originally wrote it
      if (manifest[full] && manifest[full] === sha256(full)) {
        fs.unlinkSync(full);
        delete manifest[full];
        console.log(`  \x1b[90m✗\x1b[0m Removed stale copy: ${full}`);
      }
    } else if (entry.isDirectory() && !expected.has(entry.name)) {
      // Stale real (non-symlinked) skill folder — could be a single SKILL.md
      // copy or a multi-file folder-skill copy. Only remove if every file
      // inside is one we generated.
      if (isDirFullyManifestOwned(full)) {
        for (const f of listFilesRecursive(full)) delete manifest[f];
        removePath(full);
        console.log(`  \x1b[90m✗\x1b[0m Removed stale copy: ${full}/`);
      } else {
        console.log(`  \x1b[33m!\x1b[0m Possible local override at ${full}/ — preserving.`);
      }
    }
  }
}

const AI_SYNC_MARKER = "<!-- ai-sync-generated -->";

/**
 * Concatenate multiple source files (with an optional generated section
 * injected after the first source) and write to each destination.
 * Ownership is detected via an embedded marker comment at the end of each
 * generated file — no external manifest needed.
 * Guardrails:
 *  - Existing symlinks are always replaced (always ours).
 *  - Files containing the marker are our generated copies → refreshed.
 *  - Any other physical file is a human-made local override → preserved.
 */
function writeComposite(sources, dests, injectedSection) {
  const parts = sources
    .filter((src) => {
      if (!fs.existsSync(src)) {
        console.log(`  \x1b[33m!\x1b[0m Source missing: ${src} — skipping.`);
        return false;
      }
      return true;
    })
    .map((src) => fs.readFileSync(src, "utf8").trimEnd());

  if (parts.length === 0) return;

  if (injectedSection) {
    parts.splice(1, 0, injectedSection.trimEnd());
  }

  const content = parts.join("\n\n") + "\n\n" + AI_SYNC_MARKER + "\n";

  dests.forEach((dest) => {
    const stats = fs.lstatSync(dest, { throwIfNoEntry: false });
    if (stats) {
      if (stats.isSymbolicLink()) {
        fs.unlinkSync(dest);
      } else {
        const existing = fs.readFileSync(dest, "utf8");
        if (existing === content) {
          console.log(`  \x1b[90m–\x1b[0m Unchanged: ${dest}`);
          return;
        }
        if (!existing.includes(AI_SYNC_MARKER)) {
          console.log(`  \x1b[33m!\x1b[0m Local override at ${dest} — preserving.`);
          return;
        }
      }
    }
    fs.writeFileSync(dest, content, "utf8");
    console.log(`  \x1b[32m→\x1b[0m Composed: ${dest}`);
  });
}

const TOML_SYNC_MARKER = "# ai-sync-generated";

/**
 * Convert .ai/mcp-servers.json (MCP JSON format) to a Codex config.toml with
 * [mcp_servers.*] tables. Ownership is detected via a marker comment at the top.
 * Guardrails: if the file exists without our marker, it's a user-owned config — preserved.
 */
function writeCodexConfig(src, dest) {
  if (!fs.existsSync(src)) {
    console.log(`  \x1b[33m!\x1b[0m Source missing: ${src} — skipping.`);
    return;
  }

  let content;
  try {
    const raw = JSON.parse(fs.readFileSync(src, "utf8"));
    const servers = raw.mcpServers || raw.mcp_servers || {};
    const lines = [TOML_SYNC_MARKER, ""];
    for (const [name, cfg] of Object.entries(servers)) {
      lines.push(`[mcp_servers.${name}]`);
      if (cfg.command) lines.push(`command = ${tomlStr(cfg.command)}`);
      if (cfg.args?.length) lines.push(`args = [${cfg.args.map(tomlStr).join(", ")}]`);
      if (cfg.env && Object.keys(cfg.env).length) {
        const pairs = Object.entries(cfg.env)
          .map(([k, v]) => `${k} = ${tomlStr(v)}`)
          .join(", ");
        lines.push(`env = { ${pairs} }`);
      }
      lines.push("");
    }
    content = lines.join("\n");
  } catch (err) {
    console.error(`  \x1b[31m✕\x1b[0m Failed to convert ${src} to TOML:`, err.message);
    return;
  }

  const stats = fs.lstatSync(dest, { throwIfNoEntry: false });
  if (stats) {
    if (stats.isSymbolicLink()) {
      fs.unlinkSync(dest);
    } else {
      const existing = fs.readFileSync(dest, "utf8");
      if (existing === content) {
        console.log(`  \x1b[90m–\x1b[0m Unchanged: ${dest}`);
        return;
      }
      if (!existing.startsWith(TOML_SYNC_MARKER)) {
        console.log(`  \x1b[33m!\x1b[0m Local override at ${dest} — preserving.`);
        return;
      }
    }
  }
  fs.writeFileSync(dest, content, "utf8");
  console.log(`  \x1b[32m→\x1b[0m Generated: ${dest}`);
}

function tomlStr(s) {
  return JSON.stringify(String(s));
}

function readSkillDescription(skillPath) {
  const raw = fs.readFileSync(skillPath, "utf8");
  const fm = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!fm) return "No description provided.";
  const line = fm[1].split(/\r?\n/).find((l) => l.trim().toLowerCase().startsWith("description:"));
  if (!line) return "No description provided.";
  return line.replace(/^\s*description\s*:\s*/i, "").trim() || "No description provided.";
}

/**
 * Description for a project doc: frontmatter `description` if present,
 * otherwise the first `# ` heading (docs rarely carry frontmatter).
 */
function readDocDescription(docPath) {
  const raw = fs.readFileSync(docPath, "utf8");
  const fm = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (fm) {
    const line = fm[1].split(/\r?\n/).find((l) => l.trim().toLowerCase().startsWith("description:"));
    const desc = line && line.replace(/^\s*description\s*:\s*/i, "").trim();
    if (desc) return desc;
  }
  const h1 = raw.match(/^#\s+(.+)$/m);
  return h1 ? h1[1].trim() : "No description provided.";
}

/**
 * Recursively list markdown files under the project's docs/ folder
 * (root-relative, forward-slash paths). Returns [] if docs/ doesn't exist.
 */
function listDocSources(root = "docs") {
  if (!fs.existsSync(root)) return [];
  const results = [];
  const walk = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.isFile() && entry.name.endsWith(".md")) results.push(full.replace(/\\/g, "/"));
    }
  };
  walk(root);
  return results;
}

/**
 * List configured MCP servers from .ai/mcp-servers.json as index entries.
 * Informational only — harnesses load MCP from their own generated configs.
 * Uses an optional `description` key, falling back to the launch command or URL.
 */
function listMcpServers(srcPath = ".ai/mcp-servers.json") {
  if (!fs.existsSync(srcPath)) return [];
  let config;
  try {
    config = JSON.parse(fs.readFileSync(srcPath, "utf8"));
  } catch {
    return [];
  }
  return Object.entries(config.mcpServers || {}).map(([name, def]) => {
    const detail =
      def.description ||
      (def.command ? `\`${[def.command, ...(def.args || [])].join(" ")}\`` : null) ||
      def.serverUrl ||
      def.url ||
      def.httpUrl ||
      "No description provided.";
    return `- **${name}** — ${detail}`;
  });
}

/**
 * Build the generated skills + prompts + docs + MCP index section that gets
 * injected between .ai/AGENTS.md and .ai/_base.md at compose time. Source files
 * are never mutated — the index exists only in the generated outputs.
 */
function buildIndexSection(skillSources, promptSources, docSources) {
  const sorted = (lines) => lines.sort((a, b) => a.localeCompare(b, "en", { sensitivity: "base" }));
  const entries = (items, emptyMsg) => {
    if (!items.length) return [`- ${emptyMsg}`];
    return sorted(
      items.map((item) => {
        const p = item.srcFile.replace(/\\/g, "/");
        return `- [${p}](${p}) — ${readSkillDescription(p)}`;
      }),
    );
  };
  const docEntries = docSources.length
    ? sorted(docSources.map((p) => `- [${p}](${p}) — ${readDocDescription(p)}`))
    : ["- No docs found in `docs/`."];
  const mcpEntries = listMcpServers();

  return [
    "## Skills, Prompts & Docs Index (auto-generated)",
    "",
    "### Skills",
    "",
    ...entries(skillSources, "No skills found in `.ai/skills/`."),
    "",
    "### Prompts (slash commands)",
    "",
    ...entries(promptSources, "No prompts found in `.ai/prompts/`."),
    "",
    "### Project Docs",
    "",
    ...docEntries,
    "",
    "### MCP Servers",
    "",
    ...(mcpEntries.length
      ? sorted(mcpEntries)
      : ["- No MCP servers configured in [.ai/mcp-servers.json](.ai/mcp-servers.json)."]),
  ].join("\n");
}

/**
 * Convert .ai/mcp-servers.json into Antigravity CLI's workspace MCP profile at
 * .agents/mcp_config.json. Antigravity uses the standard `{ "mcpServers": ... }`
 * shape but renames remote-server URL fields:
 *   legacy `url` or `httpUrl` → modern `serverUrl`.
 * Ownership is detected by an `_ai_sync_generated` top-level key so a
 * hand-edited file (without the key) is preserved untouched.
 */
function writeAntigravityMCP(src, dest) {
  if (!fs.existsSync(src)) {
    console.log(`  \x1b[33m!\x1b[0m Source missing: ${src} — skipping.`);
    return;
  }

  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(src, "utf8"));
  } catch (err) {
    console.error(`  \x1b[31m✕\x1b[0m Failed to parse ${src}:`, err.message);
    return;
  }

  const servers = raw.mcpServers || raw.mcp_servers || {};
  const converted = {};
  for (const [name, cfg] of Object.entries(servers)) {
    const next = { ...cfg };
    if (next.url || next.httpUrl) {
      next.serverUrl = next.serverUrl || next.url || next.httpUrl;
      delete next.url;
      delete next.httpUrl;
    }
    converted[name] = next;
  }

  const payload = { _ai_sync_generated: true, mcpServers: converted };
  const content = JSON.stringify(payload, null, 2) + "\n";

  const existing = fs.existsSync(dest) ? fs.readFileSync(dest, "utf8") : null;
  if (existing === content) {
    console.log(`  \x1b[90m–\x1b[0m Unchanged: ${dest}`);
    return;
  }
  if (existing !== null) {
    try {
      const existingParsed = JSON.parse(existing);
      if (!existingParsed._ai_sync_generated) {
        console.log(`  \x1b[33m!\x1b[0m Local override at ${dest} — preserving.`);
        return;
      }
    } catch {
      console.log(`  \x1b[33m!\x1b[0m Unparseable JSON at ${dest} — preserving.`);
      return;
    }
  }
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.writeFileSync(dest, content, "utf8");
  console.log(`  \x1b[32m→\x1b[0m Generated: ${dest}`);
}

// ---------------------------------------------------------------------------
// Execution
// ---------------------------------------------------------------------------

/**
 * Sync `.ai/mcp-servers.json` to all MCP destinations:
 *   - .mcp.json (symlink — Claude Code + Copilot)
 *   - .pi/mcp.json (symlink — .pi agent harness)
 *   - .codex/config.toml (generated TOML — Codex)
 *   - .agents/mcp_config.json (generated JSON — Antigravity CLI)
 *
 * When the source is missing or has zero servers, this is a no-op for new
 * setups, and a *cleanup* for setups that previously had servers: any
 * generated targets that are still ours (marker / flag / symlink) are
 * removed so the repo doesn't carry empty stubs.
 */
function syncMcpTargets(src) {
  const codexDest = ".codex/config.toml";
  const antigravityDest = ".agents/mcp_config.json";
  const claudeDest = ".mcp.json";
  const piDest = ".pi/mcp.json";

  let servers = {};
  let sourceExists = fs.existsSync(src);
  if (sourceExists) {
    try {
      const raw = JSON.parse(fs.readFileSync(src, "utf8"));
      servers = raw.mcpServers || raw.mcp_servers || {};
    } catch (err) {
      console.error(`  \x1b[31m✕\x1b[0m Failed to parse ${src}:`, err.message);
      return;
    }
  }

  if (!sourceExists || Object.keys(servers).length === 0) {
    const reason = sourceExists ? "no servers defined" : "source missing";
    console.log(`  \x1b[90m–\x1b[0m MCP sync skipped (${reason}).`);
    removeGeneratedMcpTarget(codexDest, "toml");
    removeGeneratedMcpTarget(antigravityDest, "json");
    removeGeneratedMcpTarget(claudeDest, "symlink", src);
    removeGeneratedMcpTarget(piDest, "symlink", src);
    return;
  }

  syncAsset(src, claudeDest);
  syncAsset(src, piDest);
  writeCodexConfig(src, codexDest);
  writeAntigravityMCP(src, antigravityDest);
}

/**
 * Remove a previously-generated MCP target if we still own it. Ownership
 * checks per format:
 *   - toml: first line is `# ai-sync-generated`
 *   - json: top-level `_ai_sync_generated: true` flag
 *   - symlink: lstat reports a symlink whose target matches `src`
 * Anything else is a user-owned file and is preserved untouched.
 */
function removeGeneratedMcpTarget(dest, kind, src) {
  const stats = fs.lstatSync(dest, { throwIfNoEntry: false });
  if (!stats) return;
  let owned = false;
  if (kind === "symlink") {
    if (stats.isSymbolicLink()) {
      try {
        const linkTarget = fs.readlinkSync(dest);
        const resolved = path.resolve(path.dirname(dest), linkTarget);
        owned = resolved === path.resolve(src);
      } catch {
        owned = false;
      }
    }
  } else if (stats.isFile()) {
    const existing = fs.readFileSync(dest, "utf8");
    if (kind === "toml") {
      owned = existing.startsWith(TOML_SYNC_MARKER);
    } else if (kind === "json") {
      try {
        owned = !!JSON.parse(existing)._ai_sync_generated;
      } catch {
        owned = false;
      }
    }
  }
  if (owned) {
    fs.unlinkSync(dest);
    console.log(`  \x1b[33m✕\x1b[0m Removed empty MCP target: ${dest}`);
  } else {
    console.log(`  \x1b[33m!\x1b[0m Local override at ${dest} — preserving.`);
  }
}

function runSync() {
  console.log("\x1b[34m=== Syncing Cross-Platform AI Workspace ===\x1b[0m\n");

  const skillSources = listSkillSources(".ai/skills");

  const promptSources = fs.existsSync(".ai/prompts")
    ? fs
        .readdirSync(".ai/prompts", { withFileTypes: true })
        .filter((item) => item.isFile() && item.name.endsWith(".md"))
        .map((item) => {
          const name = path.basename(item.name, ".md");
          return { name, isDir: false, srcFile: path.join(".ai/prompts", item.name) };
        })
    : [];

  console.log("\x1b[34m[1/5] Ensuring directories exist...\x1b[0m");
  dirsToCreate.forEach((dir) => {
    if (!fs.existsSync(dir)) {
      fs.mkdirSync(dir, { recursive: true });
      console.log(`  ✓ Created: ${dir}`);
    }
  });

  console.log("\x1b[34m\n[2/5] Generating root + harness linkages...\x1b[0m");
  fileLinks.forEach((link) => {
    if (fs.existsSync(link.src)) {
      syncAsset(link.src, link.dest);
    } else {
      console.log(`  \x1b[33m!\x1b[0m Source missing: ${link.src} — skipping.`);
    }
  });
  syncMcpTargets(".ai/mcp-servers.json");
  writeComposite(
    compositeLinks.sources,
    compositeLinks.dests,
    buildIndexSection(skillSources, promptSources, listDocSources()),
  );

  console.log("\x1b[34m\n[3/5] Compiling skills + prompts for Claude Code + Codex + Copilot...\x1b[0m");
  const skillNames = skillSources.map((s) => s.name);
  const promptNames = promptSources.map((s) => s.name);

  // Warn about name collisions between skills and prompts
  const collisions = skillNames.filter((n) => promptNames.includes(n));
  if (collisions.length) {
    console.warn(
      `  \x1b[33m!\x1b[0m Name collision between skills and prompts: ${collisions.join(", ")} — skill takes precedence.`,
    );
  }

  // Targets that receive both skills and prompts (agents treat them as the same concept)
  const fullSkillTargets = new Set([".claude/skills", ".agents/skills"]);

  skillTargets.forEach((targetRoot) => {
    const expectedNames = fullSkillTargets.has(targetRoot) ? [...new Set([...skillNames, ...promptNames])] : skillNames;
    cleanStaleLinks(targetRoot, expectedNames);
    const forceRealCopy = targetRoot === ".agents/skills";
    skillSources.forEach((skill) => {
      const skillDir = path.join(targetRoot, skill.name);
      if (skill.isDir) {
        syncSkillDirectory(skill.srcDir, skillDir, forceRealCopy);
      } else {
        fs.mkdirSync(skillDir, { recursive: true });
        const dest = path.join(skillDir, "SKILL.md");
        forceRealCopy ? syncSkillFile(skill.srcFile, dest) : syncAsset(skill.srcFile, dest);
      }
    });
    // Prompts also land in full-skill targets as SKILL.md
    if (fullSkillTargets.has(targetRoot)) {
      promptSources.forEach((prompt) => {
        if (collisions.includes(prompt.name)) return; // skill takes precedence
        const skillDir = path.join(targetRoot, prompt.name);
        fs.mkdirSync(skillDir, { recursive: true });
        const dest = path.join(skillDir, "SKILL.md");
        forceRealCopy ? syncSkillFile(prompt.srcFile, dest) : syncAsset(prompt.srcFile, dest);
      });
    }
  });

  // Also write prompts to .claude/commands/ for backwards-compat with older Claude Code setups (deprecated)
  const expectedCommandNames = promptSources.map((prompt) => prompt.name + ".md");
  cleanStaleLinks(".claude/commands", expectedCommandNames);
  promptSources.forEach((prompt) => {
    syncAsset(prompt.srcFile, path.join(".claude/commands", prompt.name + ".md"));
  });

  console.log("\x1b[34m\n[4/5] Compiling GitHub Copilot prompts...\x1b[0m");
  const expectedGithubNames = promptSources.map((prompt) => prompt.name + githubPromptTarget.suffix);
  cleanStaleLinks(githubPromptTarget.root, expectedGithubNames);
  promptSources.forEach((prompt) => {
    syncAsset(prompt.srcFile, path.join(githubPromptTarget.root, prompt.name + githubPromptTarget.suffix));
  });

  console.log("\x1b[34m\n[5/5] Saving manifest...\x1b[0m");
  const newManifestJson = JSON.stringify(manifest, null, 2);
  const existingManifestJson = (() => {
    try {
      return fs.readFileSync(MANIFEST_PATH, "utf8");
    } catch {
      return null;
    }
  })();
  if (newManifestJson !== existingManifestJson) {
    fs.writeFileSync(MANIFEST_PATH, newManifestJson);
    console.log("  ✓ Manifest updated.");
  } else {
    console.log("  – Manifest unchanged.");
  }
  console.log("\x1b[32m\n=== Workspace Synchronized ===\x1b[0m");
}

// ---------------------------------------------------------------------------
// Watch Mode
// ---------------------------------------------------------------------------

function startWatch() {
  const DEBOUNCE_MS = 300;
  let timeout = null;

  const debouncedSync = () => {
    if (timeout) clearTimeout(timeout);
    timeout = setTimeout(() => {
      console.log(`\n\x1b[90m[${new Date().toLocaleTimeString()}] Change detected in .ai/ — re-syncing...\x1b[0m\n`);
      runSync();
    }, DEBOUNCE_MS);
  };

  // Watch .ai/ recursively (supported on macOS and Windows)
  fs.watch(path.join(ROOT, ".ai"), { recursive: true }, (eventType, filename) => {
    // Ignore manifest and hidden files
    if (!filename || filename.startsWith(".sync-manifest") || filename.startsWith(".")) return;
    debouncedSync();
  });

  console.log("\x1b[36m\n👁  Watching .ai/ for changes (Ctrl+C to stop)...\x1b[0m\n");
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

async function main() {
  await initRuntime();
  manifest = loadManifest();
  runSync();
  if (WATCH_MODE) {
    startWatch();
  }
}

main().catch((err) => {
  console.error("\x1b[31m✕\x1b[0m Sync failed:", err && err.stack ? err.stack : err);
  process.exitCode = 1;
});
