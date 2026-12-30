// Your week in the browser's own files: SQLite, inside the browser's Python, reads and writes them where they are, so a
// change is on the disk before it's said to be done, however large the week has grown (one was 146 MB on 25 Dec: too
// much to copy at each change). Only the week itself is kept so; whatever else Python writes is in memory.
//
// SQLite says when what it wrote must be on the disk before it goes on, but the browser's Python drops that (its
// fdatasync does nothing), and a power cut then could leave a broken week. So the order is held here: before one file is
// written, what was written to the other is on the disk.

/** The week, and the changes SQLite hasn't put into it yet. (Its third file, -shm, is made again from these.) */
export const KEPT = ["friday.db", "friday.db-wal"]

/** An open file of the browser's (FileSystemSyncAccessHandle), as much of one as is used. */
export type Handle = {
  read: (into: ArrayBufferView, how?: { at?: number }) => number
  write: (from: ArrayBufferView, how?: { at?: number }) => number
  truncate: (size: number) => void
  getSize: () => number
  flush: () => void
}

// Emscripten's file system, as much of it as is used: Python's files in the browser.
type Attr = { size?: number }
type Node = { node_ops: Record<string, (...given: never[]) => unknown>; stream_ops: Record<string, unknown> }
type Stream = { position: number }
type Memory = {
  mount: (how: unknown) => Node
  createNode: (parent: Node, name: string, mode: number, dev: number) => Node
}
export type FileSystem = {
  filesystems: { MEMFS: Memory }
  mkdirTree: (at: string) => void
  mount: (type: { mount: (how: unknown) => Node }, options: object, at: string) => void
}

const A_FILE = 0o100600
const FROM_HERE = 1
const FROM_END = 2

/** A folder in memory at `at`, whose `files` are the browser's own. They're always there, empty until written: SQLite
 * takes an empty one as none, and deleting one empties it. Gives back what puts all that's written on the disk, for
 * before a change is said to be done. */
export function keepFiles(fs: FileSystem, at: string, files: Record<string, Handle>): () => void {
  const memory = fs.filesystems.MEMFS
  let unsettled: Handle | null = null // written since it was last put on the disk: one file at a time

  function settle(): void {
    unsettled?.flush()
    unsettled = null
  }

  function changing(file: Handle): Handle {
    if (unsettled !== file) settle()
    unsettled = file
    return file
  }

  function kept(folder: Node, name: string): Node {
    const file = files[name]
    const node = memory.createNode(folder, name, A_FILE, 0)
    const { getattr, setattr } = node.node_ops as Record<string, (node: Node, attr?: Attr) => Attr>
    node.node_ops = {
      ...node.node_ops,
      getattr: (n: Node) => ({ ...getattr(n), size: file.getSize() }),
      setattr: (n: Node, { size, ...rest }: Attr) => {
        if (size !== undefined) changing(file).truncate(size)
        setattr(n, rest)
      },
    }
    node.stream_ops = {
      read: (_: Stream, memory: Int8Array, from: number, length: number, at: number) => file.read(memory.subarray(from, from + length), { at }),
      write: (_: Stream, memory: Int8Array, from: number, length: number, at: number) => changing(file).write(memory.subarray(from, from + length), { at }),
      llseek: (stream: Stream, offset: number, whence: number) => offset + (whence === FROM_HERE ? stream.position : whence === FROM_END ? file.getSize() : 0),
    }
    return node
  }

  fs.mkdirTree(at)
  fs.mount(
    {
      mount: (how) => {
        const folder = memory.mount(how)
        const { lookup, unlink } = folder.node_ops as Record<string, (folder: Node, name: string) => unknown>
        folder.node_ops = {
          ...folder.node_ops,
          lookup: (f: Node, name: string) => (name in files ? kept(f, name) : lookup(f, name)),
          unlink: (f: Node, name: string) => {
            if (name in files) changing(files[name]).truncate(0)
            unlink(f, name)
          },
        }
        return folder
      },
    },
    {},
    at,
  )
  return settle
}
