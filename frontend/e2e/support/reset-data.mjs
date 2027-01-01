// Removes the previous run's database, uploads, and server log. Only ever touches backend/var/e2e.
import { mkdirSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

const dir = fileURLToPath(new URL("../../../backend/var/e2e", import.meta.url));
rmSync(dir, { recursive: true, force: true });
mkdirSync(dir, { recursive: true });
