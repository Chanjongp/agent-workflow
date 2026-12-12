// Orca SDK의 Node 타입은 자주 쓰는 일부 파일 연산만 선언한다.
declare module 'node:fs/promises' {
  export function mkdir(path: string, options: { recursive: true; mode: number }): Promise<string | undefined>
  export function link(existingPath: string, newPath: string): Promise<void>
  export function unlink(path: string): Promise<void>
  export function rm(path: string, options: { recursive: true; force: true }): Promise<void>
  export function rename(oldPath: string, newPath: string): Promise<void>
  export function realpath(path: string): Promise<string>
}
