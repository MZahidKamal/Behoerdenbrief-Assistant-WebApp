import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";

const serverSideFolder = path.resolve(process.cwd(), "../server_side");

// Compose builds these names from the project and the services of
// docker-compose.full-stack-tests.yml. Both run the same image, but one of
// them can still be an older container.
const backendContainerNames = [
  "bbaw_full_stack_tests-server-1",
  "bbaw_full_stack_tests-worker-1",
];

// The folders with our code that server_side/Dockerfile copies.
const copiedFolders = ["app", "migrations", "seed"];

// Prints one line per file: the hash and the path.
const listFilesScript = `
import hashlib, pathlib
for folder in ${JSON.stringify(copiedFolders)}:
    for file in pathlib.Path("/app", folder).rglob("*"):
        if file.is_file() and "__pycache__" not in file.parts:
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            print(digest, file.relative_to("/app").as_posix())
`;

/** Give one line per code file of this computer, like the script above. */
function listWorkingTreeFiles(): string[] {
  return copiedFolders.flatMap((folder) =>
    readdirSync(path.join(serverSideFolder, folder), {
      recursive: true,
      withFileTypes: true,
    })
      .filter((entry) => entry.isFile())
      .map((entry) => path.join(entry.parentPath, entry.name))
      .filter((file) => !file.includes("__pycache__"))
      .map((file) => {
        const digest = createHash("sha256")
          .update(readFileSync(file))
          .digest("hex");
        const relativePath = path.relative(serverSideFolder, file);
        return `${digest} ${relativePath.split(path.sep).join("/")}`;
      }),
  );
}

/**
 * Stop the run when the API or the worker has other code than this computer.
 * The test command builds the web app each time, but not the backend image,
 * so an old image would be tested without a word. Changed packages
 * (`uv.lock`) are not in the image as a file, so they are not seen here.
 *
 * @throws When a container does not run or holds other code.
 */
export function expectCurrentBackendCode(): void {
  if (!existsSync(path.join(serverSideFolder, "app"))) {
    throw new Error("Run the full-stack tests with the folder client_side.");
  }
  const workingTreeFiles = new Set(listWorkingTreeFiles());
  for (const containerName of backendContainerNames) {
    const containerFiles = new Set(
      execFileSync(
        "docker",
        ["exec", containerName, "python", "-c", listFilesScript],
        { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 },
      )
        .trim()
        .split(/\r?\n/),
    );
    const differentLines = [
      ...[...workingTreeFiles].filter((line) => !containerFiles.has(line)),
      ...[...containerFiles].filter((line) => !workingTreeFiles.has(line)),
    ];
    if (differentLines.length > 0) {
      const differentPaths = new Set(
        differentLines.map((line) => line.slice(line.indexOf(" ") + 1)),
      );
      throw new Error(
        `${containerName} runs other code than this computer: ` +
          `${[...differentPaths].sort().slice(0, 5).join(", ")} ` +
          `(${differentPaths.size} files). Run "docker compose … up --build" ` +
          "again (README, Full-stack tests, step 2).",
      );
    }
  }
}
