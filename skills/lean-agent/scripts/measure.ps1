<#
.SYNOPSIS
  Measure memory and CPU of a program on Windows. Part of the lean-agent skill.

.DESCRIPTION
  Starts the command inside a job object, so child processes are counted too.

  One-shot (default): runs the command to completion and prints wall time,
  CPU time and peak private bytes.

  Idle (-Idle N): waits -Warmup seconds, then watches the program for N seconds
  while it should be doing nothing. Prints private bytes, working set, CPU and
  CPU cycles per second (cycles catch polling loops that CPU % rounds to zero).
  Then it stops the program, unless -Keep is given.

  Attach (-Id PID): measures an already running process for -Idle seconds.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File measure.ps1 -- target\release\tool.exe big.log
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File measure.ps1 -Idle 10 -Warmup 3 -- python -I server.py
.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File measure.ps1 -Id 1234 -Idle 10
#>
# Arguments are parsed by hand so that the measured command may use any flags
# (python -I, node --inspect ...) without clashing with ours.
$Idle = 0.0; $Warmup = 2.0; $Id = 0; $ReadyUrl = ""; $Quiet = $false; $Keep = $false; $Json = $false
$Command = @()
for ($i = 0; $i -lt $args.Count; $i++) {
  $a = [string]$args[$i]
  if ($a -eq "--") { if ($i + 1 -lt $args.Count) { $Command = @($args[($i + 1)..($args.Count - 1)]) }; break }
  switch ($a) {
    "-Idle"     { $Idle = [double]$args[++$i]; continue }
    "-Warmup"   { $Warmup = [double]$args[++$i]; continue }
    "-Id"       { $Id = [int]$args[++$i]; continue }
    "-ReadyUrl" { $ReadyUrl = [string]$args[++$i]; continue }
    "-Quiet"    { $Quiet = $true; continue }
    "-Keep"     { $Keep = $true; continue }
    "-Json"     { $Json = $true; continue }
    default     { $Command = @($args[$i..($args.Count - 1)]); $i = $args.Count }
  }
}
$ErrorActionPreference = "Stop"

if (-not ("LeanMeasure.Job" -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
namespace LeanMeasure {
public static class Job {
  [StructLayout(LayoutKind.Sequential)] struct IO_COUNTERS { public ulong a, b, c, d, e, f; }
  [StructLayout(LayoutKind.Sequential)] struct BASIC_LIMIT {
    public long PerProcessUserTimeLimit, PerJobUserTimeLimit; public uint LimitFlags;
    public UIntPtr MinWS, MaxWS; public uint ActiveProcessLimit; public UIntPtr Affinity;
    public uint PriorityClass, SchedulingClass; }
  [StructLayout(LayoutKind.Sequential)] struct EXT_LIMIT {
    public BASIC_LIMIT Basic; public IO_COUNTERS Io;
    public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed; }
  [StructLayout(LayoutKind.Sequential)] struct BASIC_ACCT {
    public long TotalUserTime, TotalKernelTime, PeriodUser, PeriodKernel;
    public uint PageFaults, TotalProcesses, ActiveProcesses, Terminated; }
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] struct STARTUPINFO {
    public int cb; public string r, desk, title; public int x, y, w, h, cx, cy, fill, flags;
    public short show, r2; public IntPtr r3, hIn, hOut, hErr; }
  [StructLayout(LayoutKind.Sequential)] struct PROC_INFO { public IntPtr hProcess, hThread; public int pid, tid; }
  [StructLayout(LayoutKind.Sequential)] struct PMC {
    public uint cb, PageFaultCount; public UIntPtr PeakWS, WS, QPPeak, QP, QNPPeak, QNP, Pagefile, PeakPagefile, Private; }

  [DllImport("kernel32", SetLastError = true)] static extern IntPtr CreateJobObject(IntPtr a, string n);
  [DllImport("kernel32", SetLastError = true)] static extern bool SetInformationJobObject(IntPtr j, int c, ref EXT_LIMIT i, int l);
  [DllImport("kernel32", SetLastError = true)] static extern bool QueryInformationJobObject(IntPtr j, int c, ref EXT_LIMIT i, int l, IntPtr r);
  [DllImport("kernel32", SetLastError = true)] static extern bool QueryInformationJobObject(IntPtr j, int c, ref BASIC_ACCT i, int l, IntPtr r);
  [DllImport("kernel32", SetLastError = true)] static extern bool QueryInformationJobObject(IntPtr j, int c, IntPtr i, int l, IntPtr r);
  [DllImport("kernel32", SetLastError = true)] static extern bool AssignProcessToJobObject(IntPtr j, IntPtr p);
  [DllImport("kernel32", SetLastError = true)] static extern bool TerminateJobObject(IntPtr j, uint code);
  [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)] static extern bool CreateProcess(string app, System.Text.StringBuilder cmd, IntPtr pa, IntPtr ta, bool inherit, uint flags, IntPtr env, string dir, ref STARTUPINFO si, out PROC_INFO pi);
  [DllImport("kernel32")] static extern uint ResumeThread(IntPtr t);
  [DllImport("kernel32")] static extern uint WaitForSingleObject(IntPtr h, uint ms);
  [DllImport("kernel32")] static extern bool GetExitCodeProcess(IntPtr h, out uint c);
  [DllImport("kernel32")] static extern IntPtr GetStdHandle(int n);
  [DllImport("kernel32")] static extern bool CloseHandle(IntPtr h);
  [DllImport("kernel32")] static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
  [DllImport("kernel32")] static extern bool QueryProcessCycleTime(IntPtr h, out ulong cycles);
  [DllImport("kernel32")] static extern bool GetProcessTimes(IntPtr h, out long c, out long e, out long k, out long u);
  [DllImport("psapi")] static extern bool GetProcessMemoryInfo(IntPtr h, out PMC c, uint cb);
  [DllImport("kernel32", CharSet = CharSet.Unicode)] static extern IntPtr CreateFile(string n, uint a, uint s, IntPtr sa, uint d, uint f, IntPtr t);

  public static IntPtr Handle, Process; public static int Pid;

  public static void Start(string cmdline, bool quiet) {
    Handle = CreateJobObject(IntPtr.Zero, null);
    var lim = new EXT_LIMIT(); lim.Basic.LimitFlags = 0x2000; // kill on job close
    SetInformationJobObject(Handle, 9, ref lim, Marshal.SizeOf(typeof(EXT_LIMIT)));
    var si = new STARTUPINFO(); si.cb = Marshal.SizeOf(typeof(STARTUPINFO)); si.flags = 0x100;
    IntPtr nul = IntPtr.Zero;
    if (quiet) nul = CreateFile("NUL", 0x40000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
    si.hIn = GetStdHandle(-10); si.hOut = quiet ? nul : GetStdHandle(-11); si.hErr = quiet ? nul : GetStdHandle(-12);
    PROC_INFO pi;
    if (!CreateProcess(null, new System.Text.StringBuilder(cmdline), IntPtr.Zero, IntPtr.Zero, true, 0x4, IntPtr.Zero, null, ref si, out pi))
      throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error(), "CreateProcess failed: " + cmdline);
    AssignProcessToJobObject(Handle, pi.hProcess);
    ResumeThread(pi.hThread); CloseHandle(pi.hThread);
    if (nul != IntPtr.Zero) CloseHandle(nul);
    Process = pi.hProcess; Pid = pi.pid;
  }
  public static void Attach(int pid) {
    Process = OpenProcess(0x1000 | 0x0400 | 0x0010 | 0x00100000, false, pid); // limited query, query, vm read, synchronize
    if (Process == IntPtr.Zero) throw new Exception("cannot open process " + pid);
    Pid = pid;
  }
  public static bool Wait(uint ms) { return WaitForSingleObject(Process, ms) == 0; }
  public static int ExitCode() { uint c; GetExitCodeProcess(Process, out c); return (int)c; }
  public static void Kill() { if (Handle != IntPtr.Zero) TerminateJobObject(Handle, 1); }

  public static int[] Pids() {
    if (Handle == IntPtr.Zero) return new int[] { Pid };
    int size = 8 + 1024 * IntPtr.Size; IntPtr buf = Marshal.AllocHGlobal(size);
    try {
      if (!QueryInformationJobObject(Handle, 3, buf, size, IntPtr.Zero)) return new int[0];
      int n = Marshal.ReadInt32(buf, 4); var r = new int[n];
      for (int i = 0; i < n; i++) r[i] = (int)Marshal.ReadIntPtr(buf, 8 + i * IntPtr.Size).ToInt64();
      return r;
    } finally { Marshal.FreeHGlobal(buf); }
  }
  // returns {private bytes, working set, cycles, cpu 100ns, processes}
  public static double[] Sample() {
    double priv = 0, ws = 0, cyc = 0, cpu = 0; int n = 0;
    foreach (int p in Pids()) {
      IntPtr h = (p == Pid) ? Process : OpenProcess(0x1000 | 0x0400 | 0x0010, false, p);
      if (h == IntPtr.Zero) continue;
      PMC m; if (GetProcessMemoryInfo(h, out m, (uint)Marshal.SizeOf(typeof(PMC)))) { priv += (double)m.Private.ToUInt64(); ws += (double)m.WS.ToUInt64(); }
      ulong c; if (QueryProcessCycleTime(h, out c)) cyc += c;
      long a, b, k, u; if (GetProcessTimes(h, out a, out b, out k, out u)) cpu += k + u;
      n++;
      if (h != Process) CloseHandle(h);
    }
    return new double[] { priv, ws, cyc, cpu, n };
  }
  public static double PeakPrivate() { PMC m; return GetProcessMemoryInfo(Process, out m, (uint)Marshal.SizeOf(typeof(PMC))) ? (double)m.PeakPagefile.ToUInt64() : 0; }
  public static double[] Totals() { // {peak job commit, peak single process commit, cpu 100ns, processes ever}
    if (Handle == IntPtr.Zero) return new double[] { 0, 0, 0, 1 };
    var lim = new EXT_LIMIT(); QueryInformationJobObject(Handle, 9, ref lim, Marshal.SizeOf(typeof(EXT_LIMIT)), IntPtr.Zero);
    var acc = new BASIC_ACCT(); QueryInformationJobObject(Handle, 1, ref acc, Marshal.SizeOf(typeof(BASIC_ACCT)), IntPtr.Zero);
    return new double[] { (double)lim.PeakJobMemoryUsed.ToUInt64(), (double)lim.PeakProcessMemoryUsed.ToUInt64(), acc.TotalUserTime + acc.TotalKernelTime, acc.TotalProcesses };
  }
}
}
"@
}

function Get-CommandLine([string[]]$parts) {
  if (-not $parts -or $parts.Count -eq 0) { throw "no command given. Usage: measure.ps1 [-Idle N] -- <command> [args]" }
  $quoted = foreach ($p in $parts) { if ($p -match '[\s"]' -or $p -eq "") { '"' + ($p -replace '"', '\"') + '"' } else { $p } }
  # Prefer .exe/.cmd/.bat over .ps1 shims (npm ships npx.ps1 next to npx.cmd; the
  # .ps1 variant waits on piped stdin), and skip extension-less shell scripts.
  $found = @(Get-Command $parts[0] -CommandType Application, ExternalScript -All -ErrorAction SilentlyContinue)
  $exe = $found | Where-Object { [IO.Path]::GetExtension($_.Source) -match '^\.(exe|com|cmd|bat)$' } | Select-Object -First 1
  if (-not $exe) { $exe = $found | Where-Object { [IO.Path]::GetExtension($_.Source) -eq '.ps1' } | Select-Object -First 1 }
  $rest = if ($quoted.Count -gt 1) { " " + ($quoted[1..($quoted.Count - 1)] -join " ") } else { "" }
  if ($exe) {
    $path = $exe.Source
    switch -regex ([IO.Path]::GetExtension($path)) {
      '^\.(cmd|bat)$' { return "cmd.exe /d /s /c `"`"$path`"$rest`"" }
      '^\.ps1$' { return "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$path`"$rest" }
      default { return "`"$path`"$rest" }
    }
  }
  return ($quoted -join " ")
}

$result = [ordered]@{}
$cores = [Environment]::ProcessorCount

if ($Id -gt 0) {
  [LeanMeasure.Job]::Attach($Id)
  $result.mode = "attach"; $result.pid = $Id
  if ($Idle -le 0) { $Idle = 10 }
} else {
  $cmdline = Get-CommandLine $Command
  $result.mode = if ($Idle -gt 0) { "idle" } else { "one-shot" }
  $result.command = $cmdline
  $sw = [Diagnostics.Stopwatch]::StartNew()
  [LeanMeasure.Job]::Start($cmdline, [bool]$Quiet)
}

if ($ReadyUrl -and $Id -eq 0) {
  Add-Type -AssemblyName System.Net.Http
  $http = New-Object System.Net.Http.HttpClient; $http.Timeout = [TimeSpan]::FromSeconds(1)
  $ready = $false
  while (-not $ready -and $sw.Elapsed.TotalSeconds -lt 60) {
    try { $r = $http.GetAsync($ReadyUrl).GetAwaiter().GetResult(); $ready = $r.IsSuccessStatusCode } catch { }
    if (-not $ready) { if ([LeanMeasure.Job]::Wait(10)) { break } }
  }
  $result.ready_ms = if ($ready) { [math]::Round($sw.Elapsed.TotalMilliseconds) } else { $null }
}

if ($result.mode -eq "one-shot") {
  [void][LeanMeasure.Job]::Wait([uint32]::MaxValue)
  $wall = $sw.Elapsed.TotalMilliseconds
  $t = [LeanMeasure.Job]::Totals()
  $result.exit_code = [LeanMeasure.Job]::ExitCode()
  $result.wall_ms = [math]::Round($wall)
  $result.cpu_ms = [math]::Round($t[2] / 10000)
  $result.peak_private_mb = [math]::Round($t[0] / 1MB, 1)
  $result.peak_private_single_process_mb = [math]::Round($t[1] / 1MB, 1)
  $result.processes = [int]$t[3]
} else {
  if ($result.mode -eq "idle") {
    if ([LeanMeasure.Job]::Wait([uint32]($Warmup * 1000))) { throw "program exited during warmup (exit code $([LeanMeasure.Job]::ExitCode())), nothing to measure in idle mode" }
  }
  $a = [LeanMeasure.Job]::Sample(); $t0 = [Diagnostics.Stopwatch]::StartNew()
  $maxPriv = $a[0]; $sumPriv = 0.0; $samples = 0; $exited = $false
  while ($t0.Elapsed.TotalSeconds -lt $Idle) {
    if ([LeanMeasure.Job]::Wait(250)) { $exited = $true; break }
    $s = [LeanMeasure.Job]::Sample(); $samples++; $sumPriv += $s[0]; if ($s[0] -gt $maxPriv) { $maxPriv = $s[0] }
  }
  $b = [LeanMeasure.Job]::Sample(); $secs = $t0.Elapsed.TotalSeconds
  $result.idle_seconds = [math]::Round($secs, 1)
  $result.private_mb = [math]::Round($b[0] / 1MB, 1)
  $result.private_max_mb = [math]::Round($maxPriv / 1MB, 1)
  $result.working_set_mb = [math]::Round($b[1] / 1MB, 1)
  $result.cpu_percent_one_core = [math]::Round((($b[3] - $a[3]) / 1e7) / $secs * 100, 3)
  $result.cycles_per_sec = [math]::Round(($b[2] - $a[2]) / $secs)
  $result.processes = [int]$b[4]
  if ($result.mode -eq "attach") { $result.peak_private_mb = [math]::Round([LeanMeasure.Job]::PeakPrivate() / 1MB, 1) }
  if ($result.mode -eq "idle") {
    $t = [LeanMeasure.Job]::Totals()
    $result.peak_private_mb = [math]::Round($t[0] / 1MB, 1)
    if ($exited) { $result.note = "program exited before the idle window ended" }
    elseif (-not $Keep) { [LeanMeasure.Job]::Kill() }
  }
}

if ($Json) { $result | ConvertTo-Json -Compress; exit 0 }

$lines = switch ($result.mode) {
  "one-shot" {
    "wall time        $($result.wall_ms) ms"
    "cpu time         $($result.cpu_ms) ms"
    "peak private     $($result.peak_private_mb) MB (all processes)"
    if ($result.processes -gt 1) { "processes        $($result.processes) (largest alone peaked at $($result.peak_private_single_process_mb) MB)" }
    "exit code        $($result.exit_code)"
  }
  default {
    if ($result.Contains("ready_ms")) { "ready after      $($result.ready_ms) ms" }
    "idle window      $($result.idle_seconds) s"
    "private bytes    $($result.private_mb) MB (max $($result.private_max_mb) MB during window)"
    "working set      $($result.working_set_mb) MB"
    "cpu              $($result.cpu_percent_one_core) % of one core"
    "cpu cycles       $($result.cycles_per_sec.ToString('N0', [Globalization.CultureInfo]::InvariantCulture)) per second (near 0 = really asleep)"
    "processes        $($result.processes)"
    if ($result.Contains("peak_private_mb")) { "peak private     $($result.peak_private_mb) MB since start" + $(if ($result.mode -eq "attach") { " (this process only)" } else { "" }) }
    if ($result.Contains("note")) { "note             $($result.note)" }
  }
}
"lean-agent measure ($($result.mode), Windows, $cores cores)"
$lines | ForEach-Object { "  $_" }
