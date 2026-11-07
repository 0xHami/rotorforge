"""List the open items of docs/TODO.md (any `- [ ] XXX-nnn` line under docs/). `python scripts/checklist.py [--open] [AREA]`"""
import glob
import re
import sys

items = {}
for f in sorted(glob.glob("docs/*.md")):
    for m in re.finditer(r"- \[( |x)\] ([A-Z]{3}-\d{3})\s+(.*)", open(f).read()):
        if m.group(2).startswith("XXX"):
            continue  # a format example, not an item
        items[m.group(2)] = (m.group(1) == "x", f, m.group(3).strip())
area = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
show_open = "--open" in sys.argv
by = {}
for k, (done, f, text) in items.items():
    by.setdefault(k[:3], [0, 0])[0 if done else 1] += 1
for a, (d, o) in sorted(by.items()):
    print(f"{a}: {d} done / {o} open")
print(f"total: {sum(v[0] for v in by.values())} done / {sum(v[1] for v in by.values())} open")
if show_open or area:
    for k, (done, f, text) in sorted(items.items()):
        if (area is None or k.startswith(area)) and (not done or not show_open):
            print(f"  [{'x' if done else ' '}] {k}  {text[:100]}  ({f})")
