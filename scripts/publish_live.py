#!/usr/bin/env python3
"""Публікує часто змінювані дані (графік, діючі відключення, щогодинна статистика) у гілку `live` одним комітом без історії,
щоб основна гілка не розросталась. Викликається з update_schedule.py."""
import os, shutil, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__)); root = os.path.dirname(here)
out = os.path.join(root, ".live"); os.makedirs(out, exist_ok=True)
def git(*a, **kw): return subprocess.run(["git", "-C", root, *a], capture_output=True, text=True, **kw)

# попередня версія outages.json як запасна, якщо сервіс зараз недоступний
import json
hist = {}
if git("fetch", "--depth=1", "origin", "live").returncode == 0:
    old = subprocess.run(["git", "-C", root, "show", "FETCH_HEAD:outages.json"], capture_output=True)
    if old.returncode == 0: open(os.path.join(out, "outages.json"), "wb").write(old.stdout)
    old = subprocess.run(["git", "-C", root, "show", "FETCH_HEAD:history.json"], capture_output=True)
    if old.returncode == 0:
        try: hist = json.loads(old.stdout)
        except ValueError: hist = {}
shutil.copy(os.path.join(root, "data", "schedule.json"), os.path.join(out, "schedule.json"))
# історія: скільки пів годин кожна підчерга без світла за графіком, по днях (останні 62 дні).
# Для дня береться останній опублікований варіант графіка.
try:
    sch = json.load(open(os.path.join(root, "data", "schedule.json"), encoding="utf-8"))
    days = hist.setdefault("days", {})
    try:   # стартові дні, зібрані з git-історії data/schedule.json
        for d, v in json.load(open(os.path.join(root, "data", "history_seed.json"), encoding="utf-8"))["days"].items(): days.setdefault(d, v)
    except (OSError, ValueError, KeyError): pass
    for d, grid in (sch.get("days") or {sch["date"]: sch["grid"]}).items():
        days[d] = {q: row.count("1") for q, row in grid.items()}
    for d in sorted(days)[:-62]: del days[d]
    json.dump(hist, open(os.path.join(out, "history.json"), "w", encoding="utf-8"), separators=(",", ":"))
except Exception as e:
    print("history: помилка", e)
r = subprocess.run([sys.executable, os.path.join(here, "update_outages.py"), os.path.join(root, "data"), os.path.join(out, "outages.json.new")])
if r.returncode == 0: os.replace(os.path.join(out, "outages.json.new"), os.path.join(out, "outages.json"))
else: print("update_outages: помилка, лишаю попередні дані")

# статистика для stats.html: перебудовується раз на годину і щоразу, коли змінився графік, інакше лишається попередня.
# Будь-яка помилка тут не повинна зупинити публікацію графіка й аварій.
try:
    stats_old, stats_age = None, None
    if git("rev-parse", "-q", "--verify", "FETCH_HEAD").returncode == 0:
        old = subprocess.run(["git", "-C", root, "show", "FETCH_HEAD:stats.json"], capture_output=True)
        if old.returncode == 0:
            stats_old = old.stdout
            try:
                so = json.loads(stats_old); stats_age = time.time() - so.get("generated", 0)
                # графік змінився: статистику перебудовуємо одразу, не чекаючи години
                sc = json.load(open(os.path.join(out, "schedule.json"), encoding="utf-8"))
                if so.get("grid") != (sc.get("days") or {sc.get("date"): sc.get("grid")}) or so.get("source_updated") != sc.get("source_updated"):
                    stats_age = None
            except ValueError: stats_age = None
    if stats_age is None or stats_age >= 55 * 60:
        r = subprocess.run([sys.executable, os.path.join(here, "build_stats.py"), os.path.join(root, "data"), out, os.path.join(out, "stats.json.new")])
        if r.returncode == 0: os.replace(os.path.join(out, "stats.json.new"), os.path.join(out, "stats.json"))
        else: print("build_stats: помилка, лишаю попередню статистику")
    if not os.path.exists(os.path.join(out, "stats.json")) and stats_old: open(os.path.join(out, "stats.json"), "wb").write(stats_old)
except Exception as e:
    print("stats: помилка", e)

entries = []
for name in sorted(os.listdir(out)):
    if name.endswith(".new"): continue
    sha = git("hash-object", "-w", os.path.join(out, name)).stdout.strip()
    entries.append(f"100644 blob {sha}\t{name}")
tree = git("mktree", input="\n".join(entries) + "\n").stdout.strip()
env = dict(os.environ, GIT_AUTHOR_NAME="live-bot", GIT_AUTHOR_EMAIL="live-bot@users.noreply.github.com",
           GIT_COMMITTER_NAME="live-bot", GIT_COMMITTER_EMAIL="live-bot@users.noreply.github.com")
commit = subprocess.run(["git", "-C", root, "commit-tree", tree, "-m", "live " + time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())],
                        capture_output=True, text=True, env=env).stdout.strip()
p = git("push", "-f", "origin", f"{commit}:refs/heads/live")
print("live:", commit[:8], "push", p.returncode, p.stderr.strip()[-200:])
shutil.rmtree(out, ignore_errors=True)
sys.exit(p.returncode)
