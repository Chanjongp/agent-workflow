// Orca 가 주는 타입 루트에는 Node 타입이 없다. 워커가 쓰는 부분만 선언해 `tsc` 가 통과하게 한다.
declare module 'node:child_process' {
  export function execFile(
    file: string,
    args: readonly string[],
    options: {
      timeout?: number
      maxBuffer?: number
      env?: Record<string, string | undefined>
      signal?: AbortSignal
    },
    callback: (error: (Error & { code?: unknown }) | null, stdout: string, stderr: string) => void
  ): unknown
}

declare module 'node:fs/promises' {
  export function readFile(path: string, encoding: 'utf8'): Promise<string>
  export function writeFile(
    path: string,
    data: string,
    options: { encoding: 'utf8'; flag?: string; mode?: number }
  ): Promise<void>
  export function mkdtemp(prefix: string): Promise<string>
  export function mkdir(path: string, options: { recursive: true }): Promise<string | undefined>
  export function readdir(path: string): Promise<string[]>
  export function stat(path: string): Promise<{ mtimeMs: number; mode: number }>
}

declare module 'node:os' {
  export function homedir(): string
  export function tmpdir(): string
}

declare module 'node:path' {
  export function join(...parts: string[]): string
  export function dirname(path: string): string
  export function isAbsolute(path: string): boolean
}

declare const process: { env: Record<string, string | undefined> }
