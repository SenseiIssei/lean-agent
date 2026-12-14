#!/bin/sh
# Measure memory and CPU of a program on Linux or macOS. Part of the lean-agent skill.
#
# One-shot (default): run the command to completion, print wall time, CPU time
# and peak RSS.
# Idle (--idle N): wait --warmup seconds, then watch the program (and its
# children) for N seconds while it should be doing nothing. Prints RSS, private
# memory (Linux), CPU and wakeups per second (Linux; catches polling loops that
# CPU % rounds to zero). Then stops the program unless --keep is given.
# Attach (--pid PID): measure an already running process for --idle seconds.
#
#   sh measure.sh -- ./target/release/tool big.log
#   sh measure.sh --idle 10 --warmup 3 -- python3 -I server.py
#   sh measure.sh --pid 1234 --idle 10
set -u

idle=0 warmup=2 pid=0 keep=0 quiet=0
while [ $# -gt 0 ]; do
  case "$1" in
    --idle) idle=$2; shift 2 ;;
    --warmup) warmup=$2; shift 2 ;;
    --pid) pid=$2; shift 2 ;;
    --keep) keep=1; shift ;;
    --quiet) quiet=1; shift ;;
    --) shift; break ;;
    *) break ;;
  esac
done

os=$(uname -s)
now_ms() {
  if [ -r /proc/uptime ]; then
    read -r up _ < /proc/uptime; echo $(( ${up%.*} * 1000 + 1${up#*.} * 10 - 1000 ))
  else
    perl -MTime::HiRes=time -e 'printf "%d\n", time()*1000' 2>/dev/null || echo $(( $(date +%s) * 1000 ))
  fi
}

# all pids in the tree below $1 (including $1)
tree() {
  if [ -r "/proc/$1/task/$1/children" ]; then
    echo "$1"
    for t in /proc/$1/task/*/children; do
      for c in $(cat "$t" 2>/dev/null); do tree "$c"; done
    done
    return
  fi
  ps -A -o pid= -o ppid= 2>/dev/null | awk -v root="$1" '
    { kids[$2] = kids[$2] " " $1 }
    END { q[1] = root; n = 1; i = 1
      while (i <= n) { p = q[i++]; print p; split(kids[p], k, " ")
        for (j in k) if (k[j] != "") q[++n] = k[j] } }'
}

# prints: rss_kb private_kb cpu_ticks wakeups  (summed over the tree)
sample() {
  rss=0 priv=0 cpu=0 wake=0
  for p in $(tree "$1"); do
    if [ "$os" = Linux ]; then
      read -r line 2>/dev/null < /proc/$p/stat || continue
      rest=${line##*) }; set -- $rest; c=$((${12} + ${13}))
      r=$(awk '/^VmRSS:/ {print $2}' /proc/$p/status 2>/dev/null)
      v=$(awk '/^Private_(Clean|Dirty):/ {s += $2} END {print s+0}' /proc/$p/smaps_rollup 2>/dev/null)
      rss=$((rss + ${r:-0})); priv=$((priv + ${v:-0})); cpu=$((cpu + c))
      for t in /proc/$p/task/*/status; do
        w=$(awk '/^voluntary_ctxt_switches:/ {print $2}' "$t" 2>/dev/null); wake=$((wake + ${w:-0}))
      done
    else
      set -- $(ps -o rss= -o time= -p "$p" 2>/dev/null) || continue
      [ $# -ge 2 ] || continue
      rss=$((rss + $1))
      # time is [[dd-]hh:]mm:ss.cc ; convert to centiseconds
      cs=$(echo "$2" | awk -F'[-:.]' '{n = NF; c = $n; s = $(n-1); m = (n > 2) ? $(n-2) : 0; h = (n > 3) ? $(n-3) : 0; print ((h*60 + m)*60 + s)*100 + c}')
      cpu=$((cpu + cs))
    fi
  done
  echo "$rss $priv $cpu $wake"
}

ticks=100
[ "$os" = Linux ] && ticks=$(getconf CLK_TCK 2>/dev/null || echo 100)
mb() { awk -v k="$1" 'BEGIN { printf "%.1f MB", k / 1024 }'; }

if [ "$pid" -gt 0 ]; then
  mode=attach; [ "$idle" = 0 ] && idle=10
else
  [ $# -gt 0 ] || { echo "usage: measure.sh [--idle N] [--warmup N] -- command [args]" >&2; exit 2; }
  mode=one-shot; [ "$idle" != 0 ] && mode=idle
fi

if [ "$mode" = one-shot ]; then
  t0=$(now_ms)
  out=$(mktemp)
  if [ "$os" = Darwin ] && [ -x /usr/bin/time ]; then
    /usr/bin/time -l "$@" 2> "$out"; code=$?
    peak=$(awk '/maximum resident set size/ {printf "%d", $1 / 1024}' "$out")
    cpu=$(awk '$2 == "real" {print ($3 + $5) * 1000}' "$out")
    grep -v -E 'resident|real|page|swaps|block|messages|signals|context|instructions|cycles|footprint|^ *[0-9]+ +[a-z]' "$out" >&2
  elif [ -x /usr/bin/time ] && /usr/bin/time -f %M true >/dev/null 2>&1; then
    /usr/bin/time -o "$out" -f '%M %U %S' "$@"; code=$?
    # last line only: time writes a message before it when the command failed
    read -r peak u s <<EOF
$(tail -n 1 "$out")
EOF
    cpu=$(awk -v u="$u" -v s="$s" 'BEGIN { print (u + s) * 1000 }')
  else
    # no GNU time: sample the high water mark every 20 ms (can miss a very late peak)
    "$@" & child=$!; peak=0; cpu=0
    while kill -0 "$child" 2>/dev/null; do
      for p in $(tree "$child"); do
        h=$(awk '/^VmHWM:/ {print $2}' /proc/$p/status 2>/dev/null); [ "${h:-0}" -gt "$peak" ] && peak=$h
      done
      set -- $(sample "$child"); [ "$3" -gt "$cpu" ] && cpu=$3
      sleep 0.02
    done
    wait "$child"; code=$?; cpu=$((cpu * 1000 / ticks)); peak="$peak (sampled)"
  fi
  t1=$(now_ms); rm -f "$out"
  echo "lean-agent measure (one-shot, $os)"
  echo "  wall time        $((t1 - t0)) ms"
  echo "  cpu time         ${cpu%.*} ms"
  echo "  peak rss         $(mb "${peak%% *}")${peak#"${peak%% *}"}"
  echo "  exit code        $code"
  exit 0
fi

if [ "$mode" = idle ]; then
  if [ "$quiet" = 1 ]; then "$@" > /dev/null 2>&1 & else "$@" & fi
  pid=$!
  sleep "$warmup"
  kill -0 "$pid" 2>/dev/null || { echo "program exited during warmup, nothing to measure in idle mode" >&2; exit 1; }
fi

set -- $(sample "$pid"); c0=$3 w0=$4; t0=$(now_ms); maxrss=$1
end=$((t0 + ${idle%.*} * 1000))
while [ "$(now_ms)" -lt "$end" ] && kill -0 "$pid" 2>/dev/null; do
  sleep 0.25
  set -- $(sample "$pid"); [ "$1" -gt "$maxrss" ] && maxrss=$1
done
set -- $(sample "$pid"); t1=$(now_ms)
[ "$t1" -gt "$t0" ] || t1=$((t0 + 1))
secs=$(awk -v a="$t0" -v b="$t1" 'BEGIN { printf "%.2f", (b - a) / 1000 }')
cpupct=$(awk -v d="$(( $3 - c0 ))" -v t="$ticks" -v s="$secs" 'BEGIN { printf "%.2f", d / t / s * 100 }')
nproc=$(tree "$pid" | wc -l | tr -d ' ')

echo "lean-agent measure ($mode, $os)"
echo "  idle window      $secs s"
echo "  rss              $(mb "$1") (max $(mb "$maxrss") during window)"
[ "$2" -gt 0 ] && echo "  private          $(mb "$2") (not shared with other processes)"
echo "  cpu              $cpupct % of one core"
[ "$os" = Linux ] && echo "  wakeups          $(awk -v d="$(( $4 - w0 ))" -v s="$secs" 'BEGIN { printf "%.1f", d / s }') per second (near 0 = really asleep)"
echo "  processes        $nproc"

if [ "$mode" = idle ] && [ "$keep" = 0 ]; then
  for p in $(tree "$pid"); do kill "$p" 2>/dev/null; done
fi
exit 0
