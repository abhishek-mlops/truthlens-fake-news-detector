import { spawn, type ChildProcess } from "node:child_process";
import { fileURLToPath } from "node:url";
import app from "./app";
import { logger } from "./lib/logger";

const isWindows = process.platform === "win32";

const truthLensPort = Number(process.env.TRUTHLENS_PORT ?? 5187);
const truthLensDirectory = fileURLToPath(
  new URL("../../truthlens/backend/", import.meta.url),
);

function truthLensBackendCommand(): { executable: string; args: string[] } {
  const python = process.env.PYTHON ?? (isWindows ? "python" : "python3");
  if (isWindows) {
    // Gunicorn is not supported on native Windows; use Flask's built-in server.
    return { executable: python, args: ["app.py"] };
  }
  return {
    executable: python,
    args: [
      "-m",
      "gunicorn",
      "--bind",
      `127.0.0.1:${truthLensPort}`,
      "--workers",
      "1",
      "--threads",
      "4",
      "--timeout",
      "900",
      "app:app",
    ],
  };
}

async function startTruthLensBackend(): Promise<ChildProcess> {
  const { executable, args } = truthLensBackendCommand();
  const worker = spawn(executable, args, {
    cwd: truthLensDirectory,
    env: {
      ...process.env,
      TRUTHLENS_PORT: String(truthLensPort),
      TRUTHLENS_DB_PATH:
        process.env.TRUTHLENS_DB_PATH ??
        `${truthLensDirectory}/data/truthlens.sqlite3`,
      PYTHONUNBUFFERED: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });

  worker.stdout?.on("data", (chunk: Buffer) => {
    logger.info({ output: chunk.toString().trim() }, "TruthLens Flask");
  });
  worker.stderr?.on("data", (chunk: Buffer) => {
    logger.info({ output: chunk.toString().trim() }, "TruthLens Flask");
  });

  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (worker.exitCode !== null) {
      throw new Error("TruthLens Flask exited before becoming ready.");
    }
    try {
      const response = await fetch(
        `http://127.0.0.1:${truthLensPort}/api/truthlens/health`,
        { signal: AbortSignal.timeout(1000) },
      );
      if (response.ok) {
        logger.info({ port: truthLensPort }, "TruthLens Flask ready");
        return worker;
      }
    } catch {
      // The Flask worker may need a few seconds to import its dependencies.
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }

  worker.kill("SIGTERM");
  throw new Error("TruthLens Flask did not become ready within 30 seconds.");
}

const rawPort = process.env["PORT"];

if (!rawPort) {
  throw new Error(
    "PORT environment variable is required but was not provided.",
  );
}

const port = Number(rawPort);

if (Number.isNaN(port) || port <= 0) {
  throw new Error(`Invalid PORT value: "${rawPort}"`);
}

let truthLensWorker: ChildProcess | undefined;

try {
  truthLensWorker = await startTruthLensBackend();
  const server = app.listen(port, () => {
    logger.info({ port }, "Server listening");
  });

  const shutdown = () => {
    truthLensWorker?.kill("SIGTERM");
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(1), 5000).unref();
  };
  process.once("SIGTERM", shutdown);
  process.once("SIGINT", shutdown);
} catch (err) {
  truthLensWorker?.kill("SIGTERM");
  logger.error({ err }, "Unable to start TruthLens services");
  process.exit(1);
}
