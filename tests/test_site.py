import json
import re
from datetime import date

from conftest import NOW, make_item

from radar.config import THEMES
from radar.hn import to_record
from radar.site import build_payload, render, write_site
from radar.storage import empty_posts, merge_posts, save_posts

TODAY = date(2026, 11, 13)  # 12 Nov is the only complete day (11 Nov is the first, partial)


def posts():
    specs = [  # (id, hours before 12 Nov 20:00, theme, score, comments, title)
        (1, 30, "models", 50, 5, "Day one"),
        (2, 2, "agents", 300, 100, "Agents </script><b>win</b>"),
        (3, 5, "agents", 10, 1, "Small agent news"),
        (4, 8, "business", 120, 80, "Funding round"),
    ]
    records = []
    for item_id, hours, theme, score, comments, title in specs:
        rec = to_record(make_item(item_id, title, hours_ago=hours, score=score, comments=comments),
                        ["AI"], NOW)
        rec.update(theme=theme)
        records.append(rec)
    return merge_posts(empty_posts(), records)


def test_payload_covers_complete_days_only():
    payload = build_payload(posts(), TODAY)
    assert payload["days"] == ["2026-11-12"]
    assert payload["total"] == 3  # story 1 was posted on the partial first day
    assert [t["slug"] for t in payload["themes"]] == list(THEMES)
    assert payload["share"]["volume"]["agents"] == [round(2 / 3, 4)]
    assert payload["stories"][0]["title"].startswith("Agents")
    assert payload["latest_digest"].endswith("/digests/2026-11-12.md")
    assert payload["evaluation"] is None


def test_payload_is_none_without_a_complete_day():
    assert build_payload(posts(), date(2026, 11, 12)) is None


def test_render_embeds_data_safely():
    html = render(build_payload(posts(), TODAY))
    assert "__RADAR_DATA__" not in html
    data = re.search(r'<script id="radar-data" type="application/json">(.*?)</script>', html, re.S)
    assert "</script><b>" not in data.group(1)  # a title cannot close the script tag
    assert json.loads(data.group(1))["total"] == 3


def test_write_site(tmp_path):
    data = tmp_path / "posts.csv"
    save_posts(posts(), data)
    path = write_site(data, tmp_path / "docs", TODAY)
    assert path.name == "index.html" and (tmp_path / "docs" / ".nojekyll").exists()
    assert write_site(data, tmp_path / "empty", date(2026, 11, 12)) is None


def test_single_theme_payload_renders_a_full_donut():
    df = posts()
    df = df[df["theme"] != "business"]  # day one (partial) + agents: one theme left on the complete day
    payload = build_payload(df, TODAY)
    assert {s["theme"] for s in payload["stories"]} == {"agents"}
    html = render(payload)
    # a lone theme must be drawn as a full circle: a full-turn arc is not drawn by browsers
    assert "rows.length === 1" in html and '<circle tabindex="0"' in html


def test_unclassified_stories_count_in_daily_volume():
    records = []
    for item_id, theme in [(10, "agents"), (11, ""), (12, "")]:
        rec = to_record(make_item(item_id, f"Story {item_id}", hours_ago=2), ["AI"], NOW)
        rec.update(theme=theme)
        records.append(rec)
    payload = build_payload(merge_posts(posts(), records), TODAY)
    assert payload["volume"] == [6]  # 4 classified + 2 not yet classified
    assert payload["total"] == 6
    assert payload["unclassified"] == 2
    assert build_payload(posts(), TODAY)["unclassified"] == 0


def test_payload_is_none_when_nothing_is_classified():
    rec = to_record(make_item(20, "Unlabelled", hours_ago=2), ["AI"], NOW)
    rec.update(theme="")
    assert build_payload(merge_posts(empty_posts(), [rec]), TODAY) is None


def test_each_story_carries_its_own_summary():
    df = posts()
    df.loc[df["id"] == 2, "summary"] = "Agents are winning."
    df.loc[df["id"] == 3, "summary"] = ""
    df.loc[df["id"] == 4, "summary"] = float("nan")
    payload = build_payload(df, TODAY)
    summaries = {s["title"]: s["summary"] for s in payload["stories"]}
    assert summaries == {"Agents </script><b>win</b>": "Agents are winning.",
                         "Small agent news": "", "Funding round": ""}
    json.dumps(payload["stories"], allow_nan=False)  # raises on NaN
