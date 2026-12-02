import json
from backend.app import scoring
from .conftest import BAD, GOOD, audio, listen, start


def aid_of(client, sid, i=0):
    return client.get(f"/api/sessions/{sid}").json()["questions"][i]["attempts"][-1]["id"]


def test_tc01_start_loads_bundled_lesson_and_hides_question(env):
    client, *_ = env
    s = start(client)
    assert s["scenario_source"] == "bundled" and len(s["questions"]) == 5
    assert s["questions"][0]["text"] is None  # transcript hidden until Task 1 is submitted


def test_tc02_tts_audio_served_and_503_when_down(env):
    client, ai, _ = env
    s = start(client); q = s["questions"][0]
    r = client.get(f"/api/questions/{q['id']}/audio")
    assert r.status_code == 200 and r.content.startswith(b"ID3")
    ai.up = False
    q2 = s["questions"][1]
    r = client.get(f"/api/questions/{q2['id']}/audio")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_unavailable"


def test_tc03_listening_scored_and_question_revealed(env):
    client, *_ = env
    s = start(client); q = s["questions"][0]
    r = listen(client, q, "Could you explain why the test failed in the second validation cycle")
    assert r.status_code == 200 and 80 <= r.json()["listening"]["score"] < 100
    assert r.json()["listening"]["incorrect_words"] == ["during→in"]
    assert client.get(f"/api/sessions/{s['id']}").json()["questions"][0]["text"]
    assert listen(client, q).status_code == 409  # cannot redo Task 1


def test_task_order_enforced(env):
    client, *_ = env
    s = start(client); q = s["questions"][0]
    assert listen(client, q).status_code == 200
    aid = aid_of(client, s["id"])
    assert client.put(f"/api/attempts/{aid}/written", json={"text": "x y z"}).status_code == 409
    assert client.post(f"/api/attempts/{aid}/evaluate").status_code == 409


def test_tc04_05_06_audio_saved_transcribed_written_saved(env):
    client, ai, st = env
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"])
    r = audio(client, aid)
    assert r.json()["transcript"] == "The ECU did not respond."
    assert list(st.audio_dir.glob(f"a{aid}.*"))
    r = client.put(f"/api/attempts/{aid}/written", json={"text": "The ECU did not respond."})
    assert r.json()["spoken_written_similarity"] == 1.0


def test_tc07_08_evaluate_pass(env):
    client, ai, _ = env
    s = start(client); q = s["questions"][0]; listen(client, q); aid = aid_of(client, s["id"])
    audio(client, aid); client.put(f"/api/attempts/{aid}/written", json={"text": "The ECU did not respond"})
    r = client.post(f"/api/attempts/{aid}/evaluate").json()
    assert r["passed"] is True and r["evaluation"]["overall_score"] > 80
    assert r["evaluation"]["speaking"]["pronunciation_basis"] == "stt_confidence_proxy"
    assert r["correction"]["natural_answer"]
    assert client.get(f"/api/sessions/{s['id']}").json()["questions"][0]["status"] == "passed"
    assert client.get("/api/mistakes").json()["groups"][0]["category"] == "verb_tense"


def test_tc09_retry_flow_and_weakness_after_max_attempts(env):
    client, ai, _ = env
    ai.eval_payload = BAD
    s = start(client); q = s["questions"][0]; listen(client, q)
    for n in (1, 2, 3):
        aid = aid_of(client, s["id"])
        assert audio(client, aid).status_code == 200
        client.put(f"/api/attempts/{aid}/written", json={"text": "ECU not response"})
        r = client.post(f"/api/attempts/{aid}/evaluate").json()
        assert r["passed"] is False and r["attempt_number"] == n
        if n < 3:
            assert client.post(f"/api/questions/{q['id']}/retry").status_code == 200
    qq = client.get(f"/api/sessions/{s['id']}").json()["questions"][0]
    assert qq["status"] == "weak" and len(qq["attempts"]) == 3
    assert client.post(f"/api/questions/{q['id']}/retry").status_code == 409  # max attempts


def test_critical_error_blocks_pass_even_with_high_grammar(env):
    client, ai, _ = env
    ai.eval_payload = {**GOOD, "errors": [{**GOOD["errors"][0], "severity": "critical"}]}
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"])
    audio(client, aid); client.put(f"/api/attempts/{aid}/written", json={"text": "bad"})
    r = client.post(f"/api/attempts/{aid}/evaluate").json()
    assert r["passed"] is False and r["evaluation"]["pass_conditions"]["no_critical_errors"] is False


def test_tc10_state_survives_restart(env, tmp_path):
    client, ai, st = env
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"]); audio(client, aid)
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    c2 = TestClient(create_app(st, ai))  # new app instance, same DB
    got = c2.get("/api/sessions/active").json()
    assert got["id"] == s["id"] and got["questions"][0]["attempts"][0]["transcript"]


def test_tc15_transcription_failure_keeps_audio_and_recovers(env):
    client, ai, st = env
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"])
    ai.up = False
    r = audio(client, aid)
    assert r.status_code == 503 and r.json()["detail"]["audio_saved"] is True
    assert list(st.audio_dir.glob(f"a{aid}.*"))
    ai.up = True
    assert client.post(f"/api/attempts/{aid}/transcribe").json()["transcript"]


def test_evaluation_api_failure_is_reported_not_faked(env):
    client, ai, _ = env
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"])
    audio(client, aid); client.put(f"/api/attempts/{aid}/written", json={"text": "hello there friend"})
    ai.up = False
    assert client.post(f"/api/attempts/{aid}/evaluate").status_code == 503
    ai.up, ai.bad_json = True, True
    assert client.post(f"/api/attempts/{aid}/evaluate").status_code == 502
    assert client.get(f"/api/sessions/{s['id']}").json()["questions"][0]["attempts"][0]["evaluation"] is None


def test_empty_audio_rejected(env):
    client, *_ = env
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"])
    assert audio(client, aid, b"").status_code == 422


def test_retain_audio_false_deletes_file(env):
    client, ai, st = env
    st.retain_audio = False
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"]); audio(client, aid)
    assert not list(st.audio_dir.glob(f"a{aid}.*"))


def test_tc13_report_and_progress(env):
    client, *_ = env
    s = start(client, "business"); q = s["questions"][0]
    listen(client, q, "Where are we with the delivery, and are we still on schedule?"); aid = aid_of(client, s["id"])
    audio(client, aid); client.put(f"/api/attempts/{aid}/written", json={"text": "We are on schedule"}); client.post(f"/api/attempts/{aid}/evaluate")
    rep = client.post(f"/api/sessions/{s['id']}/finish").json()
    assert rep["passed"] == 1 and rep["avg_grammar"] == 92 and rep["new_vocabulary"]
    p = client.get("/api/progress").json()
    assert p["finished_sessions"] == 1 and p["avg_listening"] == 100


def test_status_when_no_key(tmp_path):
    from fastapi.testclient import TestClient
    from backend.app.ai import AIService
    from backend.app.config import Settings
    from backend.app.main import create_app
    s = Settings(data_dir=tmp_path)
    c = TestClient(create_app(s, AIService(s)))
    assert c.get("/api/status").json()["ai"]["llm"] is False
    sess = c.post("/api/sessions", json={"category": "daily"}).json()
    assert c.get(f"/api/questions/{sess['questions'][0]['id']}/audio").status_code == 503
    assert c.post("/api/sessions", json={"category": "technical", "generate": True}).status_code == 503


def test_scoring_units():
    assert scoring.overall({"grammar": 100, "vocabulary": 100, "relevance": 100, "pronunciation": None, "fluency": 100}) == 100
    assert scoring.overall({"grammar": 80, "vocabulary": 0, "relevance": 0, "pronunciation": 0, "fluency": 0}) == 20
    assert scoring.pronunciation_proxy(None) is None and scoring.pronunciation_proxy(-0.2) == 90
    assert scoring.listening_result("Hello there", "hello there")["score"] == 100
