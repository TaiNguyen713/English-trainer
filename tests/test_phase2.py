import sqlite3
from datetime import date, timedelta

from backend.app import db as dbmod, srs
from .conftest import BAD, GOOD, audio

MON, TUE, WED, THU, FRI, SAT, SUN = ["2026-01-%02d" % d for d in range(5, 12)]


def lesson(client, day, **body):
    r = client.post(f"/api/lessons/today?date={day}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def run_question(client, q, spoken="The ECU did not respond."):
    """Complete the three mandatory tasks + evaluation for one question; returns attempt view."""
    assert client.post(f"/api/questions/{q['id']}/listening", json={"typed": "x"}).status_code == 200
    s = client.get(f"/api/sessions/{q['sid']}").json() if "sid" in q else None
    aid = [qq for qq in client.get(f"/api/sessions/{q['sid']}").json()["questions"] if qq["id"] == q["id"]][0]["attempts"][-1]["id"]
    assert audio(client, aid).status_code == 200
    client.put(f"/api/attempts/{aid}/written", json={"text": spoken})
    return client.post(f"/api/attempts/{aid}/evaluate").json()


def qs(sess):
    return [{**q, "sid": sess["id"]} for q in sess["questions"]]


def test_week_template(env):
    client, *_ = env
    w = client.get(f"/api/curriculum/week?date={WED}").json()
    assert [d["lesson_type"] for d in w["days"]] == ["conversation", "grammar", "conversation", "grammar", "conversation", "conversation", "review"]
    assert [d["label"] for d in w["days"]][0] == "Technical Conversation" and w["days"][2]["is_today"]
    assert w["profile"]["level"] == "B1+" and w["profile"]["cycle_day"] == 1


def test_daily_lessons_match_schedule_and_are_idempotent(env):
    client, *_ = env
    mon = lesson(client, MON)
    assert mon["lesson_type"] == "conversation" and len(mon["questions"]) == 6
    assert {q["category"] for q in mon["questions"]} == {"technical"}
    assert lesson(client, MON)["id"] == mon["id"]
    wed = lesson(client, WED)
    assert {q["category"] for q in wed["questions"]} == {"daily"} and len(wed["questions"]) == 4
    assert lesson(client, SUN)["lesson_type"] == "review"


def test_friday_mixes_technical_and_business(env):
    client, *_ = env
    fri = lesson(client, FRI)
    cats = [q["category"] for q in fri["questions"]]
    assert len(cats) == 6 and set(cats) == {"technical", "business"}


def test_ratio_50_10_40_over_four_weeks(env):
    client, *_ = env
    start = date.fromisoformat(MON)
    for week in range(4):
        for off in (0, 2, 4, 5):  # Mon, Wed, Fri, Sat
            lesson(client, (start + timedelta(days=7 * week + off)).isoformat())
    counts = client.get(f"/api/curriculum/today?date={(start + timedelta(days=28)).isoformat()}").json()["window_counts"]
    total = sum(counts.values())
    shares = {k: v / total for k, v in counts.items()}
    assert abs(shares["technical"] - 0.5) < 0.05 and abs(shares["business"] - 0.1) < 0.05 and abs(shares["daily"] - 0.4) < 0.05


def test_quota_self_adjusts_when_daily_over_target(env):
    from backend.app.curriculum import plan_conversation
    assert plan_conversation(2, {"technical": 5, "business": 1, "daily": 20}) == {"daily": 3}
    assert plan_conversation(2, {"technical": 20, "business": 2, "daily": 3}) == {"daily": 5}
    assert plan_conversation(2, {"technical": 1, "business": 0, "daily": 1}) == {"daily": 4}  # too little data to adjust


def test_grammar_topic_is_error_driven(env):
    client, ai, st = env
    assert client.get(f"/api/curriculum/today?date={TUE}").json()["grammar_topic"] == "past_vs_perfect"  # default order, nothing known
    with dbmod.connect(st.db_path) as c:
        c.execute("INSERT INTO sessions(category,scenario_json,scenario_source) VALUES ('technical','{}','bundled')")
        c.execute("INSERT INTO questions(session_id,idx,text) VALUES (1,0,'q')")
        c.execute("INSERT INTO attempts(question_id,attempt_number) VALUES (1,1)")
        for _ in range(4):
            c.execute("INSERT INTO mistakes(attempt_id,category,severity,original,correction,explanation) VALUES (1,'article','minor','a','b','c')")
            c.execute("INSERT INTO mistakes(attempt_id,category,severity,original,correction,explanation) VALUES (1,'preposition','minor','a','b','c')")
    today = date.today()
    # mistakes were created "now", so evaluate relative to today's real weekday
    tue = today + timedelta(days=(1 - today.weekday()) % 7)
    thu = today + timedelta(days=(3 - today.weekday()) % 7)
    assert client.get(f"/api/curriculum/today?date={tue}").json()["grammar_topic"] == "articles"
    assert client.get(f"/api/curriculum/today?date={thu}").json()["grammar_topic"] == "prepositions"


def test_grammar_day_full_flow(env):
    client, ai, st = env
    s = lesson(client, TUE)
    sid = s["id"]
    g = s["grammar"]
    assert s["lesson_type"] == "grammar" and s["stage"] == "review" and len(s["questions"]) == 2
    assert "answers" not in str(g["guided"][0])  # answer keys never sent to the browser
    ans = lambda ph, i, a: client.post(f"/api/sessions/{sid}/grammar/{ph}/{i}/answer", json={"answer": a})
    assert ans("guided", 0, "lost").status_code == 409          # wrong stage
    assert client.post(f"/api/sessions/{sid}/advance").json()["stage"] == "lesson"
    assert client.post(f"/api/sessions/{sid}/advance").json()["stage"] == "exercises"
    assert client.post(f"/api/sessions/{sid}/advance").status_code == 409   # exercises not done
    # item 0: correct; item 1: wrong twice -> revealed; others correct
    assert ans("guided", 0, "Lost.").json()["correct"] is True
    r = ans("guided", 1, "did not saw").json()
    assert r["correct"] is False and "expected" not in r
    r = ans("guided", 1, "still wrong").json()
    assert r["revealed"] is True and r["expected"]
    assert ans("guided", 1, "x").status_code == 409
    assert ans("guided", 2, "The ECU didn't respond to the request!").json()["correct"] is True  # contractions normalised
    assert ans("guided", 3, "Have").json()["correct"] is True
    assert client.post(f"/api/sessions/{sid}/advance").json()["stage"] == "speaking"
    assert client.post(f"/api/sessions/{sid}/advance").status_code == 409   # speaking not done
    for q in qs(client.get(f"/api/sessions/{sid}").json()):
        assert run_question(client, q)["passed"] is True
    assert client.post(f"/api/sessions/{sid}/advance").json()["stage"] == "test"
    assert ans("test", 0, "failed").json()["correct"] is True
    assert ans("test", 1, "I have worked here since 2022").json()["correct"] is True
    assert client.post(f"/api/sessions/{sid}/advance").json()["stage"] == "done"
    client.post(f"/api/sessions/{sid}/finish")
    m = {t["topic"]: t for t in client.get("/api/grammar/mastery").json()["topics"]}["past_vs_perfect"]
    assert m["sessions"] == 1 and 70 <= m["mastery"] <= 100 and m["next_review"]
    # a revealed exercise became a spaced-repetition card
    assert client.get("/api/reviews/stats").json()["total"] >= 1


def test_srs_cards_created_graded_and_rescheduled(env):
    client, ai, st = env
    s = lesson(client, MON)
    run_question(client, qs(s)[0])
    today = date.today()
    assert client.get(f"/api/reviews/due?date={today}").json()["total_due"] == 0     # due tomorrow
    tomorrow = today + timedelta(days=1)
    due = client.get(f"/api/reviews/due?date={tomorrow}").json()
    kinds = {i["kind"] for i in due["items"]}
    assert kinds == {"mistake", "vocab"} and all("hint" not in i for i in due["items"])
    card = [i for i in due["items"] if i["kind"] == "mistake"][0]
    ok = client.post(f"/api/reviews/{card['id']}/answer?date={tomorrow}", json={"answer": "the ECU did not respond"}).json()
    assert ok["correct"] and ok["next_due_in_days"] == 1
    again = client.post(f"/api/reviews/{card['id']}/answer?date={tomorrow + timedelta(days=1)}", json={"answer": "the ECU did not respond"}).json()
    assert again["next_due_in_days"] == 3
    bad = client.post(f"/api/reviews/{card['id']}/answer?date={tomorrow}", json={"answer": "totally different"}).json()
    assert bad["correct"] is False and bad["next_due_in_days"] == 1
    # the failed card is rescheduled for tomorrow+1, so it is no longer due tomorrow
    assert client.get(f"/api/reviews/due?date={tomorrow}").json()["total_due"] == due["total_due"] - 1


def test_srs_math():
    assert srs.next_state(0, 0, 2.3, True)[:2] == (1, 1)
    assert srs.next_state(1, 1, 2.3, True)[:2] == (2, 3)
    assert srs.next_state(2, 3, 2.3, True)[1] == 7
    assert srs.next_state(5, 30, 2.3, False)[:2] == (0, 1)
    assert srs.norm("Didn't") == srs.norm("did not")


def test_difficulty_adapts_up_after_strong_performance(env):
    client, ai, _ = env
    mon, wed = lesson(client, MON), lesson(client, WED)
    for q in qs(mon) + qs(wed)[:4]:
        assert run_question(client, q)["passed"]
    client.post(f"/api/sessions/{mon['id']}/finish")
    assert client.get("/api/profile").json()["difficulty"] == 3
    assert client.get("/api/profile").json()["level"] == "B1/B2"


def test_difficulty_adapts_down_after_failures(env):
    client, ai, _ = env
    ai.eval_payload = {**BAD, "grammar_score": 30}
    mon, wed = lesson(client, MON), lesson(client, WED)
    # exhaust all attempts on every question
    for sess in (mon, wed):
        for q in client.get(f"/api/sessions/{sess['id']}").json()["questions"]:
            client.post(f"/api/questions/{q['id']}/listening", json={"typed": "x"})
            for n in (1, 2, 3):
                att = [qq for qq in client.get(f"/api/sessions/{sess['id']}").json()["questions"] if qq["id"] == q["id"]][0]["attempts"][-1]
                audio(client, att["id"]); client.put(f"/api/attempts/{att['id']}/written", json={"text": "bad bad bad"})
                client.post(f"/api/attempts/{att['id']}/evaluate")
                if n < 3:
                    client.post(f"/api/questions/{q['id']}/retry")
    client.post(f"/api/sessions/{mon['id']}/finish")
    assert client.get("/api/profile").json()["difficulty"] == 1


def test_weekly_review_session_and_summary(env):
    client, *_ = env
    mon = lesson(client, MON); run_question(client, qs(mon)[0])
    sun = lesson(client, SUN)
    assert sun["lesson_type"] == "review" and "weekly" in sun and "cards_due" in sun["weekly"]
    assert client.get(f"/api/review/weekly?date={SUN}").status_code == 200


def test_phase1_database_is_migrated(tmp_path):
    p = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(p); conn.executescript(dbmod.SCHEMA)
    conn.execute("INSERT INTO sessions(category,scenario_json,scenario_source) VALUES ('technical','{}','bundled')"); conn.commit(); conn.close()
    dbmod.init_db(p); dbmod.init_db(p)  # idempotent
    with dbmod.connect(p) as c:
        assert {r["name"] for r in c.execute("PRAGMA table_info(sessions)")} >= {"lesson_type", "stage", "plan_json", "lesson_date"}
        assert c.execute("SELECT lesson_type FROM sessions").fetchone()[0] == "conversation"
