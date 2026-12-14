"""Weekly check of Wikipedia's all-time top 25 lists for new fast times.

For each distance in EVENTS it reads the "All-time top 25" tables (men and women) on the
Wikipedia page, and compares the performances (time, athlete, date) with last week's copy in
state.json. Edits that don't change a performance (wording, links, references) are ignored.
New performances are written to report.md; the GitHub workflow turns that into an issue,
which GitHub emails to you.

To dodge vandalism, it reads each page as it was 24 hours ago.
Needs only Python 3 (no extra packages). Run: python3 check.py
"""
import datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from html.parser import HTMLParser

# Wikipedia page for each distance. Add or remove lines to change what's checked.
# Only the outdoor track lists are read (indoor and road lists are skipped), men's and women's.
EVENTS = {
    "100 m": "100_metres",
    "200 m": "200_metres",
    "400 m": "400_metres",
    "800 m": "800_metres",
    "1500 m": "1500_metres",
    "Mile": "Mile_run",
    "5000 m": "5000_metres",
    "10,000 m": "10,000_metres",
    "Half marathon": "Half_marathon",
    "Marathon": "Marathon",
}
RECENT_DAYS = 10            # a performance dated within this many days counts as "new this week"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
REPORT = os.path.join(HERE, "report.md")
API = "https://en.wikipedia.org/w/api.php"
UA = "running-times-weekly-check/1.0 (personal script; runs once a week)"


def api(**params):
    """One Wikipedia API call, politely spaced, retrying if Wikipedia says 'too many requests'."""
    params["format"] = "json"
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    for attempt in range(5):
        time.sleep(2 + attempt * 10)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 4: raise


def revision_a_day_ago(page):
    """The id of the page's revision as it stood 24 hours ago."""
    when = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    d = api(action="query", prop="revisions", titles=page, rvlimit=1, rvstart=when, rvdir="older", rvprop="ids|timestamp")
    p = next(iter(d["query"]["pages"].values()))
    return p["revisions"][0]["revid"]


class Tables(HTMLParser):
    """Collects every table as a grid of cell texts, with merged cells (rowspan/colspan) filled in."""
    def __init__(self):
        super().__init__()
        self.tables, self.stack = [], []        # stack of tables being read (they can nest)
        self.skip = 0                           # inside <sup> (footnote markers) or <style>

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("sup", "style"): self.skip += 1
        elif tag == "table": self.stack.append({"rows": [], "row": None, "cell": None})
        elif not self.stack: return
        elif tag == "tr": self.stack[-1]["row"] = []
        elif tag in ("td", "th") and self.stack[-1]["row"] is not None:
            self.stack[-1]["cell"] = {"text": "", "rs": int(re.sub(r"\D", "", a.get("rowspan") or "1") or 1),
                                      "cs": int(re.sub(r"\D", "", a.get("colspan") or "1") or 1)}
        elif tag == "br" and self.stack[-1]["cell"] is not None: self.stack[-1]["cell"]["text"] += " "

    def handle_endtag(self, tag):
        if tag in ("sup", "style"): self.skip = max(0, self.skip - 1); return
        if not self.stack: return
        t = self.stack[-1]
        if tag in ("td", "th") and t["cell"] is not None:
            t["row"].append(t["cell"]); t["cell"] = None
        elif tag == "tr" and t["row"] is not None:
            t["rows"].append(t["row"]); t["row"] = None
        elif tag == "table":
            self.tables.append(grid(self.stack.pop()["rows"]))

    def handle_data(self, data):
        if self.stack and not self.skip and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"]["text"] += data


def grid(rows):
    out, carry = [], {}                         # carry: column -> [cells left, text] from rowspans above
    for row in rows:
        line, col, cells = [], 0, list(row)
        while cells or any(c >= col for c in carry):
            if col in carry:
                left, text = carry[col]
                line.append(text)
                if left > 1: carry[col] = [left - 1, text]
                else: del carry[col]
                col += 1
            elif cells:
                c = cells.pop(0)
                text = " ".join(html.unescape(c["text"]).split())
                for _ in range(c["cs"]):
                    line.append(text)
                    if c["rs"] > 1: carry[col] = [c["rs"] - 1, text]
                    col += 1
            else:
                col += 1
                line.append("")
        out.append(line)
    return out


def top25_sections(page):
    """(section index, "Men"/"Women") for the outdoor top 25 lists. Pages lay these out either as
    "All-time top 25" with "Men (outdoor)", "Women (outdoor)"... under it, or as separate
    "All-time top 25 men" / "All-time top 25 women" sections."""
    secs = api(action="parse", page=page, prop="sections")["parse"]["sections"]
    found = []
    for top in (s for s in secs if s["line"].lower().startswith("all-time top 25")):
        m = re.search(r"\b(men|women)\b", top["line"].lower())
        if m:
            found.append((top["index"], m.group(1).capitalize()))
            continue
        for s in secs:                        # the top section's own subsections (one level down)
            if s["number"].rsplit(".", 1)[0] != top["number"]: continue
            line = s["line"].lower()
            m = re.match(r"(men|women)\b", line)
            if m and "indoor" not in line and "road" not in line:
                found.append((s["index"], m.group(1).capitalize()))
    return found


def read_section(page, revid, index):
    text = api(action="parse", oldid=revid, section=index, prop="text")["parse"]["text"]["*"]
    p = Tables(); p.feed(text)
    for t in p.tables:
        head = [h.lower() for h in t[0]] if t else []
        col = lambda *names: next((i for i, h in enumerate(head) if any(n in h for n in names)), None)
        ti, ai, di, pi = col("time", "mark"), col("athlete"), col("date"), col("place", "venue", "location")
        if None in (ti, ai, di): continue
        rows = []
        for r in t[1:]:
            if len(r) <= max(ti, ai, di): continue
            time, who, date = r[ti], r[ai], r[di]
            if not re.match(r"^\d+([.:]\d+)+", time): continue        # 9.58, 1:40.91, 2:01:09
            rows.append({"time": time.split(" ")[0], "athlete": who, "date": date,
                         "place": r[pi] if pi is not None and pi < len(r) else ""})
        if rows: return rows
    return []


def parse_date(s):
    for f in ("%d %B %Y", "%B %d, %Y", "%d %b %Y"):
        try: return dt.datetime.strptime(s.strip(), f).date()
        except ValueError: pass
    return None


def main():
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    first_run = not state
    today = dt.date.today()
    new, problems, fresh = [], [], {}
    for name, page in EVENTS.items():
        try:
            revid = revision_a_day_ago(page)
            for index, heading in top25_sections(page):
                key = f"{name} | {heading}"
                rows = read_section(page, revid, index)
                if not rows:
                    problems.append(f"{key}: couldn't read the table (the page layout may have changed)")
                    continue
                fresh[key] = rows
                seen = {(r["time"], r["athlete"], r["date"]) for r in state.get(key, [])}
                if key in state:
                    new += [(key, r) for r in rows if (r["time"], r["athlete"], r["date"]) not in seen]
        except Exception as e:                  # one bad page shouldn't stop the rest
            problems.append(f"{name}: {e}")
    state = {k: v for k, v in state.items() if k.split(" | ")[0] in EVENTS}   # forget distances no longer checked
    for key, rows in fresh.items():
        state[key] = rows
    json.dump(state, open(STATE, "w"), indent=1, ensure_ascii=False)

    lines = []
    recent = [(k, r) for k, r in new if (d := parse_date(r["date"])) and (today - d).days <= RECENT_DAYS]
    older = [x for x in new if x not in recent]
    def fmt(k, r):
        place = f", {r['place']}" if r["place"] else ""
        return f"- **{k}**: {r['time']}, {r['athlete']}, {r['date']}{place}"
    if recent:
        lines += ["## New fast times", ""] + [fmt(k, r) for k, r in recent] + [""]
    if older:
        lines += ["## Newly listed, but not from the last few days", "",
                  "Probably a correction, a late addition or a renamed athlete.", ""] + [fmt(k, r) for k, r in older] + [""]
    if problems:
        lines += ["## Problems", ""] + [f"- {p}" for p in problems] + [""]
    if first_run:
        lines = [f"First run: saved {sum(len(v) for v in fresh.values())} performances from {len(fresh)} lists. "
                 "From next week, new times will be reported here.", ""] + lines
    if lines:
        open(REPORT, "w").write("\n".join(lines))
        print("\n".join(lines))
    else:
        if os.path.exists(REPORT): os.remove(REPORT)
        print("Nothing new.")


if __name__ == "__main__":
    sys.exit(main())
