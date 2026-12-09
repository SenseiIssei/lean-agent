//! errwatch: counts lines containing "ERROR" in the *.log files of one directory
//! and serves the counts as JSON at http://127.0.0.1:8787/stats.
//!
//! Design:
//! - Files are read incrementally from a stored offset in fixed 128 KB chunks
//!   (one reused buffer), so memory does not depend on file size.
//! - A watcher thread blocks on ReadDirectoryChangesW and catches up after each
//!   change notification (new files, appends, deletes). No polling, no timers.
//! - Windows may delay size/last-write notifications while a writer keeps a file
//!   open, so every /stats request also does a cheap catch-up (one open + size
//!   check per file). That makes appended data visible immediately on request.

use memchr::memmem::Finder;
use memchr::{memchr, memrchr};
use std::collections::BTreeMap;
use std::fs::File;
use std::io::{ErrorKind, Read, Seek, SeekFrom, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::Duration;

const NEEDLE: &[u8] = b"ERROR";
const CARRY: usize = NEEDLE.len() - 1;
const CHUNK: usize = 128 * 1024;
/// Publish partial progress while counting a big file every this many bytes.
const PUBLISH_EVERY: usize = 16 * 1024 * 1024;
const DEFAULT_PORT: u16 = 8787;

#[derive(Clone, Copy, Default)]
struct Entry {
    offset: u64,
    /// Completed lines (ending in '\n') that contain ERROR.
    lines: u64,
    /// The current, not yet terminated line contains ERROR.
    pending: bool,
    /// Last bytes of the current line, so a match split across reads is found.
    carry: [u8; CARRY],
    carry_len: u8,
    generation: u32,
}

impl Entry {
    fn count(&self) -> u64 {
        self.lines + self.pending as u64
    }
}

struct Scanner {
    buf: Vec<u8>,
    finder: Finder<'static>,
    generation: u32,
}

struct Shared {
    dir: PathBuf,
    counts: Mutex<BTreeMap<String, Entry>>,
    scanner: Mutex<Scanner>,
    requested: AtomicBool,
}

fn main() {
    let mut args = std::env::args_os().skip(1);
    let dir = match (args.next(), args.next()) {
        (Some(d), None) => PathBuf::from(d),
        _ => {
            eprintln!("usage: errwatch <directory>");
            std::process::exit(2);
        }
    };
    if !dir.is_dir() {
        eprintln!("errwatch: not a directory: {}", dir.display());
        std::process::exit(2);
    }
    // Port override only for testing; the service port is 8787.
    let port = std::env::var("ERRWATCH_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(DEFAULT_PORT);
    // Binding first also guarantees a single instance per port.
    let listener = match TcpListener::bind(("127.0.0.1", port)) {
        Ok(l) => l,
        Err(e) => {
            eprintln!("errwatch: cannot listen on 127.0.0.1:{port}: {e}");
            std::process::exit(1);
        }
    };

    let shared: &'static Shared = Box::leak(Box::new(Shared {
        dir,
        counts: Mutex::new(BTreeMap::new()),
        scanner: Mutex::new(Scanner {
            buf: vec![0u8; CARRY + CHUNK],
            finder: Finder::new(NEEDLE),
            generation: 0,
        }),
        requested: AtomicBool::new(false),
    }));

    std::thread::Builder::new()
        .name("watch".into())
        .stack_size(256 * 1024)
        .spawn(move || watch(shared))
        .expect("spawn watcher");

    eprintln!(
        "errwatch: watching {} on http://127.0.0.1:{port}/stats",
        shared.dir.display()
    );
    let mut body = String::with_capacity(256);
    for stream in listener.incoming() {
        if let Ok(s) = stream {
            handle(s, shared, &mut body);
        }
    }
}

// ---------------------------------------------------------------- scanning

/// Bring all counts up to date. Repeats if another catch-up was requested meanwhile.
fn scan(sh: &Shared, sc: &mut Scanner) {
    loop {
        sh.requested.store(false, Ordering::SeqCst);
        scan_once(sh, sc);
        if !sh.requested.load(Ordering::SeqCst) {
            break;
        }
    }
}

fn scan_once(sh: &Shared, sc: &mut Scanner) {
    let rd = match std::fs::read_dir(&sh.dir) {
        Ok(r) => r,
        Err(_) => return,
    };
    sc.generation = sc.generation.wrapping_add(1);
    let generation = sc.generation;
    for e in rd.flatten() {
        let name = e.file_name();
        let is_log = Path::new(&name)
            .extension()
            .is_some_and(|x| x.eq_ignore_ascii_case("log"));
        if !is_log || !e.file_type().is_ok_and(|t| t.is_file()) {
            continue;
        }
        let key = name.to_string_lossy();
        let mut ent = {
            let mut m = sh.counts.lock().unwrap();
            if !m.contains_key(key.as_ref()) {
                m.insert(key.clone().into_owned(), Entry::default());
            }
            let ent = m.get_mut(key.as_ref()).unwrap();
            ent.generation = generation;
            *ent
        };
        catch_up(sh, &key, &e.path(), &mut ent, sc);
    }
    // Forget files that were deleted or renamed away.
    sh.counts
        .lock()
        .unwrap()
        .retain(|_, e| e.generation == generation);
}

fn publish(sh: &Shared, key: &str, ent: &Entry) {
    if let Some(x) = sh.counts.lock().unwrap().get_mut(key) {
        *x = *ent;
    }
}

/// Read whatever was appended since the stored offset.
fn catch_up(sh: &Shared, key: &str, path: &Path, ent: &mut Entry, sc: &mut Scanner) {
    let Ok(mut f) = File::open(path) else { return };
    // Size from the open handle is current even while a writer holds the file.
    let Ok(len) = f.metadata().map(|m| m.len()) else { return };
    if len < ent.offset {
        // Truncated or replaced: count again from the start.
        *ent = Entry { generation: ent.generation, ..Entry::default() };
        publish(sh, key, ent);
    }
    if len == ent.offset || f.seek(SeekFrom::Start(ent.offset)).is_err() {
        return;
    }
    let mut since_publish = 0usize;
    loop {
        let cl = ent.carry_len as usize;
        sc.buf[..cl].copy_from_slice(&ent.carry[..cl]);
        let n = match f.read(&mut sc.buf[cl..]) {
            Ok(0) => break,
            Ok(n) => n,
            Err(e) if e.kind() == ErrorKind::Interrupted => continue,
            Err(_) => break,
        };
        ent.offset += n as u64;
        process(&sc.buf[..cl + n], ent, &sc.finder);
        since_publish += n;
        if since_publish >= PUBLISH_EVERY {
            publish(sh, key, ent);
            since_publish = 0;
        }
    }
    publish(sh, key, ent);
}

/// Count ERROR lines in `data`, which continues the current line of `ent`.
fn process(data: &[u8], ent: &mut Entry, finder: &Finder) {
    let mut pos = match memchr(b'\n', data) {
        None => {
            // Still inside the same line.
            if !ent.pending && finder.find(data).is_some() {
                ent.pending = true;
            }
            set_carry(data, ent);
            return;
        }
        Some(i) => {
            if ent.pending || finder.find(&data[..i]).is_some() {
                ent.lines += 1;
            }
            ent.pending = false;
            i + 1
        }
    };
    // Search the needle over the whole rest; skip to the end of each hit's line.
    while let Some(h) = finder.find(&data[pos..]) {
        let hit = pos + h;
        match memchr(b'\n', &data[hit..]) {
            Some(j) => {
                ent.lines += 1;
                pos = hit + j + 1;
            }
            None => {
                ent.pending = true;
                break;
            }
        }
    }
    let line_start = memrchr(b'\n', data).map_or(0, |i| i + 1);
    set_carry(&data[line_start..], ent);
}

fn set_carry(rest: &[u8], ent: &mut Entry) {
    if ent.pending {
        ent.carry_len = 0;
    } else {
        let k = rest.len().min(CARRY);
        ent.carry[..k].copy_from_slice(&rest[rest.len() - k..]);
        ent.carry_len = k as u8;
    }
}

// ---------------------------------------------------------------- watching

#[cfg(windows)]
fn watch(sh: &'static Shared) {
    use std::ffi::c_void;
    use std::os::windows::ffi::OsStrExt;
    type Handle = *mut c_void;
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateFileW(name: *const u16, access: u32, share: u32, sa: *mut c_void,
                       disposition: u32, flags: u32, template: Handle) -> Handle;
        fn ReadDirectoryChangesW(dir: Handle, buf: *mut c_void, len: u32, subtree: i32,
                                 filter: u32, returned: *mut u32, ov: *mut c_void,
                                 routine: *mut c_void) -> i32;
    }
    const FILE_LIST_DIRECTORY: u32 = 0x1;
    const SHARE_ALL: u32 = 0x7;
    const OPEN_EXISTING: u32 = 3;
    const FILE_FLAG_BACKUP_SEMANTICS: u32 = 0x0200_0000;
    // FILE_NAME | SIZE | LAST_WRITE
    const FILTER: u32 = 0x1 | 0x8 | 0x10;

    let wide: Vec<u16> = sh.dir.as_os_str().encode_wide().chain(Some(0)).collect();
    let h = unsafe {
        CreateFileW(wide.as_ptr(), FILE_LIST_DIRECTORY, SHARE_ALL, std::ptr::null_mut(),
                    OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, std::ptr::null_mut())
    };
    drop(wide);

    // Initial count of everything already in the directory.
    scan(sh, &mut sh.scanner.lock().unwrap());

    if h as isize == -1 {
        eprintln!("errwatch: cannot watch directory, counts update on request only");
        return;
    }
    // The event records are not parsed: any change triggers a cheap catch-up.
    // A small buffer is enough; on overflow the call still returns.
    let mut events = [0u32; 256];
    loop {
        let mut got = 0u32;
        let ok = unsafe {
            ReadDirectoryChangesW(h, events.as_mut_ptr().cast(), 1024, 0, FILTER, &mut got,
                                  std::ptr::null_mut(), std::ptr::null_mut())
        };
        if ok == 0 {
            eprintln!("errwatch: directory watch failed, counts update on request only");
            return;
        }
        scan(sh, &mut sh.scanner.lock().unwrap());
    }
}

#[cfg(not(windows))]
fn watch(sh: &'static Shared) {
    // No native watcher here: count once, then catch up on each request.
    scan(sh, &mut sh.scanner.lock().unwrap());
}

// ---------------------------------------------------------------- http

fn handle(mut s: TcpStream, sh: &Shared, body: &mut String) {
    let _ = s.set_read_timeout(Some(Duration::from_secs(2)));
    let _ = s.set_write_timeout(Some(Duration::from_secs(2)));
    let mut req = [0u8; 2048];
    let mut n = 0;
    // Read the request head so the socket closes cleanly after the reply.
    while n < req.len() {
        match s.read(&mut req[n..]) {
            Ok(0) => break,
            Ok(k) => n += k,
            Err(e) if e.kind() == ErrorKind::Interrupted => continue,
            Err(_) => return,
        }
        if memchr::memmem::find(&req[..n], b"\r\n\r\n").is_some() {
            break;
        }
    }
    let head = &req[..n];
    let line_end = memchr(b'\r', head).unwrap_or(head.len());
    let mut parts = head[..line_end].split(|&b| b == b' ');
    let method = parts.next().unwrap_or(b"");
    let target = parts.next().unwrap_or(b"");
    let path = target.split(|&b| b == b'?').next().unwrap_or(b"");

    if method == b"GET" && path == b"/stats" {
        refresh(sh);
        body.clear();
        body.push('{');
        for (i, (k, e)) in sh.counts.lock().unwrap().iter().enumerate() {
            if i > 0 {
                body.push_str(", ");
            }
            json_str(body, k);
            body.push_str(": ");
            body.push_str(&e.count().to_string());
        }
        body.push('}');
        let _ = write!(
            s,
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n{}",
            body.len(),
            body
        );
    } else {
        let _ = s.write_all(
            b"HTTP/1.1 404 Not Found\r\nContent-Type: text/plain\r\nContent-Length: 10\r\nConnection: close\r\n\r\nnot found\n",
        );
    }
    let _ = s.flush();
}

/// Catch up before answering, unless a catch-up is already running
/// (then it is asked to run once more and the current counts are served).
fn refresh(sh: &Shared) {
    sh.requested.store(true, Ordering::SeqCst);
    if let Ok(mut sc) = sh.scanner.try_lock() {
        scan(sh, &mut sc);
    }
}

fn json_str(out: &mut String, s: &str) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 => {
                use std::fmt::Write as _;
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::*;

    fn count_in_chunks(data: &[u8], chunk: usize) -> u64 {
        let finder = Finder::new(NEEDLE);
        let mut ent = Entry::default();
        let mut buf = Vec::new();
        for c in data.chunks(chunk) {
            buf.clear();
            buf.extend_from_slice(&ent.carry[..ent.carry_len as usize]);
            buf.extend_from_slice(c);
            process(&buf, &mut ent, &finder);
        }
        ent.count()
    }

    #[test]
    fn counts_match_naive_for_all_chunk_sizes() {
        let data = b"ok\nERROR one\nxx ERROR ERROR\n\nERR\nOR split\nfoo\nlast ERROR";
        let naive = data
            .split(|&b| b == b'\n')
            .filter(|l| memchr::memmem::find(l, NEEDLE).is_some())
            .count() as u64;
        assert_eq!(naive, 3);
        for chunk in 1..data.len() + 1 {
            assert_eq!(count_in_chunks(data, chunk), naive, "chunk {chunk}");
        }
    }
}
