import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { digestStringRecord, fileSha256, type FileRecord } from "./file-records";

export function createOwnedLifecycleFixture() {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "owned-process-unit-")));
  const token = "f".repeat(64);
  const lifecycleDirectory = path.join(root, "tmp", token, "lifecycle", "build");
  fs.mkdirSync(lifecycleDirectory, { recursive: true });
  const save = (filePath: string, bytes: string): FileRecord => {
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, bytes, { flag: "wx" });
    return { path: filePath, sha256: fileSha256(filePath), size: Buffer.byteLength(bytes) };
  };
  const stdout = save(path.join(lifecycleDirectory, "stdout.raw"), "unit owner output");
  const stderr = save(path.join(lifecycleDirectory, "stderr.raw"), "");
  const nativeFdStdout = save(path.join(lifecycleDirectory, "native-fd-stdout.raw"), "");
  const nativeFdStderr = save(path.join(lifecycleDirectory, "native-fd-stderr.raw"), "");
  const lsofPath = process.platform === "darwin" ? "/usr/sbin/lsof" : "/usr/bin/lsof";
  const lsof = fileRecord(lsofPath);
  const environment = { PATH: "/unit/bin" };
  const owner = {
    argv: ["/unit/rtk", "proxy", "just", "krr-build"],
    stdout,
    stderr,
    label: "probe-6-native-cli-build",
    cwd: root,
    attemptToken: token,
    environment,
    environmentSha256: digestStringRecord(environment),
    pid: 102,
    actualExit: 0 as const,
    startedNs: "30",
    endedNs: "50",
    reaped: true as const,
    errors: [] as [],
  };
  const stdoutStat = fs.statSync(stdout.path);
  const stderrStat = fs.statSync(stderr.path);
  const lifecycle = {
    schema: "krr-performance-command-lifecycle-v1",
    argv: owner.argv,
    role: "build",
    cwd: root,
    identity: {
      pid: owner.pid,
      parentPid: 99,
      sessionId: owner.pid,
      processGroupId: owner.pid,
      spawnObservedMonotonic: 1,
      observationLimit: "trusted dedicated session/group; non-atomic PID observations",
    },
    runLimitSeconds: 1800,
    cleanupLimitSeconds: 10,
    elapsedSeconds: 0.1,
    groupClosed: true,
    rawFdsClosed: true,
    descendantClosureProved: false,
    exitCode: 0,
    failure: null,
    cleanupFailure: null,
    exitedLeaderSignalObservations: [],
    raw: [stdout, stderr].map(({ path: filePath, sha256 }) => ({ path: filePath, sha256 })),
    nativeRawFdClosure: {
      schema: "krr-native-raw-fd-closure-v1",
      toolBefore: lsof,
      toolAfter: lsof,
      argv: [lsof.path, "-nP", "-FpgfatiD", "--", stdout.path, stderr.path],
      cwd: root,
      attemptToken: token,
      environment,
      environmentSha256: digestStringRecord(environment),
      identity: { pid: 100, parentPid: 99, sessionId: 100, processGroupId: 100 },
      actualExit: 1,
      startedNs: "31",
      endedNs: "32",
      reaped: true,
      groupClosed: true,
      rawFdsClosed: true,
      runLimitSeconds: 1,
      cleanupLimitSeconds: 10,
      stdout: nativeFdStdout,
      stderr: nativeFdStderr,
      rawIdentities: [
        { device: stdoutStat.dev, inode: stdoutStat.ino },
        { device: stderrStat.dev, inode: stderrStat.ino },
      ],
      holders: [],
      descendantClosureProved: false,
    },
  };
  const lifecyclePath = path.join(lifecycleDirectory, "lifecycle.json");
  fs.writeFileSync(lifecyclePath, JSON.stringify(lifecycle), { flag: "wx" });
  return { root, owner, lifecyclePath, lifecyclePin: fileRecord(lifecyclePath) };
}

function fileRecord(filePath: string): FileRecord {
  const canonicalPath = fs.realpathSync(filePath);
  const stat = fs.statSync(canonicalPath);
  return { path: canonicalPath, sha256: fileSha256(canonicalPath), size: stat.size };
}
