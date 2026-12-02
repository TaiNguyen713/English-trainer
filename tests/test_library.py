import io
import json
from pathlib import Path

from backend.app import kb_parse
from backend.app.kb import citation
from .conftest import FakeAI, make_pdf

GRAMMAR = [("Unit 1 Past simple", "The past simple tense describes finished actions. We use did not plus the base verb for negatives. "
            "Example: The test failed yesterday. " * 2),
           ("Unit 2 Articles", "Use a or an with singular countable nouns on first mention. Use the for specific known things. " * 3)]
TECH = [("Chapter 1 Diagnostics", "An ECU communication timeout happens when the scan tool sends a request and the ECU does not respond. "
         "Validation cycles confirm the fix. " * 3)]


def up(client, data, name="book.pdf", **form):
    return client.post("/api/library/documents", files={"file": (name, data, "application/pdf")}, data={"category": "grammar", **form})


def test_pdf_upload_parses_with_outline_pages_and_chunks(env):
    client, *_ = env
    r = up(client, make_pdf(GRAMMAR), title="Oxford Grammar Test", level="B1").json()
    assert r["duplicate"] is False
    d = client.get(f"/api/library/documents/{r['document']['id']}").json()
    assert d["status"] == "ready" and d["pages"] == 2 and d["chunk_count"] >= 2 and d["local_status"] == "indexed"
    assert d["quality"]["status"] == "ok" and d["level"] == "B1"


def test_duplicate_upload_is_not_indexed_twice(env):
    client, *_ = env
    pdf = make_pdf(GRAMMAR)
    first = up(client, pdf).json()
    second = up(client, pdf).json()
    assert second["duplicate"] is True and second["document"]["id"] == first["document"]["id"]
    assert len(client.get("/api/library/documents").json()["documents"]) == 1


def test_local_search_returns_real_page_and_chapter(env):
    client, *_ = env
    up(client, make_pdf(GRAMMAR), title="Oxford Grammar Test")
    r = client.get("/api/library/search", params={"q": "articles singular countable nouns", "mode": "local"}).json()
    top = r["results"][0]
    assert top["page"] == 2 and top["chapter"] == "Unit 2 Articles"
    assert top["citation"] == "Oxford Grammar Test, Unit 2 Articles, p. 2"
    assert len(top["snippet"]) <= 460 and r["backends_used"] == ["local"]


def test_search_filters_by_category(env):
    client, *_ = env
    up(client, make_pdf(GRAMMAR), title="Grammar")
    up(client, make_pdf(TECH), title="Tech", category="technical")
    q = {"q": "ECU timeout request", "mode": "local"}
    assert client.get("/api/library/search", params={**q, "category": "grammar"}).json()["results"] == []
    assert client.get("/api/library/search", params={**q, "category": "technical"}).json()["results"][0]["source"] == "Tech"


def test_scanned_pdf_is_flagged_needs_ocr_and_not_indexed(env):
    client, *_ = env
    d = up(client, make_pdf([("Scan 1", ""), ("Scan 2", "")], blank=True)).json()["document"]
    d = client.get(f"/api/library/documents/{d['id']}").json()
    assert d["status"] == "needs_ocr" and d["chunk_count"] == 0 and "OCR" in d["error"]
    assert client.get("/api/library/search", params={"q": "anything here"}).json()["results"] == []


def test_corrupt_and_unsupported_files_rejected(env):
    client, *_ = env
    bad = up(client, b"%PDF-1.4 not really a pdf").json()["document"]
    assert client.get(f"/api/library/documents/{bad['id']}").json()["status"] == "failed"
    r = client.post("/api/library/documents", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, data={"category": "grammar"})
    assert r.status_code == 415
    assert client.post("/api/library/documents", files={"file": ("a.pdf", b"x", "application/pdf")}, data={"category": "nope"}).status_code == 422


def test_upload_size_limit(env):
    client, ai, st = env
    st.max_upload_mb = 0
    assert up(client, b"%PDF-1.4 abc").status_code == 413


def test_docx_and_txt_parsing(tmp_path):
    import docx
    d = docx.Document(); d.add_heading("Unit 3 Modals", 1); d.add_paragraph("Modal verbs are followed by the base verb. " * 4)
    p = tmp_path / "m.docx"; d.save(p)
    parsed = kb_parse.parse_document(p)
    ch = kb_parse.chunk_pages(parsed.pages)
    assert ch and ch[0]["chapter"] == "Unit 3 Modals" and ch[0]["page"] is None   # no page numbers invented
    t = tmp_path / "n.txt"; t.write_text("Unit 1 Intro\nHello world, this is a sentence about English practice and more words here.\n")
    assert kb_parse.chunk_pages(kb_parse.parse_document(t).pages)[0]["chapter"] == "Unit 1 Intro"


def test_chunks_never_cross_pages_and_hyphens_rejoined():
    pages = [kb_parse.Page(7, "vii", "An exam-\nple of a long sentence that keeps going on and on for the chunker. " * 20, "Unit 1")]
    ch = kb_parse.chunk_pages(pages)
    assert all(c["page"] == 7 and c["page_label"] == "vii" for c in ch) and "example" in ch[0]["text"] and len(ch) > 1


def test_citation_format_uses_printed_label_without_inventing():
    assert citation("Book", "Unit 4", 47, "45") == "Book, Unit 4, p. 45 (PDF page 47)"
    assert citation("Book", None, None, None) == "Book"


def test_openai_backend_indexed_and_searchable_with_page_markers(env):
    client, ai, _ = env
    d = up(client, make_pdf(GRAMMAR), title="Oxford Grammar Test").json()["document"]
    d = client.get(f"/api/library/documents/{d['id']}").json()
    assert d["openai_status"] == "indexed" and d["embedded"] == 1
    name, text, attrs = list(ai.vs_files.values())[0]
    assert "[[p2|Unit 2 Articles]]" in text and attrs["category"] == "grammar"
    r = client.get("/api/library/search", params={"q": "articles singular nouns", "mode": "openai"}).json()
    assert r["backends_used"] == ["openai"] and r["results"][0]["page"] == 2
    assert r["results"][0]["citation"] == "Oxford Grammar Test, Unit 2 Articles, p. 2" and "[[" not in r["results"][0]["snippet"]


def test_hybrid_fuses_both_backends(env):
    client, *_ = env
    up(client, make_pdf(GRAMMAR), title="G")
    r = client.get("/api/library/search", params={"q": "articles singular nouns", "mode": "hybrid"}).json()
    assert set(r["backends_used"]) == {"local", "openai"}
    assert r["results"][0]["page"] == 2 and "openai" in r["results"][0]["backends"]


def test_without_api_key_local_still_works_and_openai_skipped_then_resynced(env):
    client, ai, _ = env
    ai.up = False
    d = up(client, make_pdf(GRAMMAR), title="G").json()["document"]
    d = client.get(f"/api/library/documents/{d['id']}").json()
    assert d["status"] == "ready" and d["local_status"] == "indexed" and d["embedded"] == 0
    assert d["openai_status"] == "skipped" and "OPENAI_API_KEY" in d["openai_note"]
    r = client.get("/api/library/search", params={"q": "articles singular nouns"}).json()
    assert r["results"] and r["backends_used"] == ["local"] and any("OpenAI search skipped" in n for n in r["notes"])
    ai.up = True   # key added later
    assert client.post(f"/api/library/documents/{d['id']}/reindex?backend=openai").json()["openai_status"] == "indexed"
    assert client.post(f"/api/library/documents/{d['id']}/reindex?backend=local").json()["embedded"] == 1


def test_openai_upload_failure_is_recorded_not_fatal(env):
    client, ai, _ = env
    ai.vs_fail = True
    d = up(client, make_pdf(GRAMMAR)).json()["document"]
    d = client.get(f"/api/library/documents/{d['id']}").json()
    assert d["status"] == "ready" and d["openai_status"] == "failed" and "simulated" in d["openai_note"]


def test_provider_local_only_never_calls_openai(env):
    client, ai, st = env
    st.kb_provider = "local"
    d = up(client, make_pdf(GRAMMAR)).json()["document"]
    assert not ai.vs_files and client.get(f"/api/library/documents/{d['id']}").json()["openai_status"] == "none"


def test_delete_removes_index_and_remote_file(env):
    client, ai, _ = env
    d = up(client, make_pdf(GRAMMAR), title="G").json()["document"]
    assert client.delete(f"/api/library/documents/{d['id']}").status_code == 200
    assert client.get("/api/library/search", params={"q": "articles singular nouns", "mode": "local"}).json()["results"] == []
    assert ai.vs_deleted == ["file_1"] and client.delete(f"/api/library/documents/{d['id']}").status_code == 404


def test_inbox_scan_indexes_dropped_pdfs(env):
    client, ai, st = env
    (st.inbox_dir).mkdir(parents=True, exist_ok=True)
    (st.inbox_dir / "Oxford_Grammar.pdf").write_bytes(make_pdf(GRAMMAR))
    r = client.post("/api/library/scan?category=grammar").json()
    assert r["files_found"] == ["Oxford_Grammar.pdf"]
    docs = client.get("/api/library/documents").json()["documents"]
    assert len(docs) == 1 and docs[0]["status"] == "ready" and docs[0]["title"] == "Oxford Grammar"
    assert not list(st.inbox_dir.iterdir())


def test_cli_ingest(env, tmp_path, monkeypatch, capsys):
    client, ai, st = env
    f = tmp_path / "b.pdf"; f.write_bytes(make_pdf(GRAMMAR))
    monkeypatch.setenv("DATA_DIR", str(st.data_dir)); monkeypatch.setenv("OPENAI_API_KEY", "")
    from backend.app import ingest
    ingest.main([str(f), "--category", "grammar", "--level", "B1"])
    out = capsys.readouterr().out
    assert "ready" in out and "openai=skipped" in out


def test_grammar_lesson_includes_cited_book_excerpts(env):
    client, *_ = env
    up(client, make_pdf(GRAMMAR), title="Oxford Grammar Test")
    s = client.post("/api/lessons/today?date=2026-01-06", json={}).json()
    refs = s["grammar"]["references"]
    assert refs and refs[0]["citation"].startswith("Oxford Grammar Test, Unit 1 Past simple, p. 1")
    assert all(len(r["snippet"]) <= 460 for r in refs)


def test_grammar_lesson_without_library_has_no_references(env):
    client, *_ = env
    assert client.post("/api/lessons/today?date=2026-01-06", json={}).json()["grammar"]["references"] == []


def test_ai_scenario_is_grounded_in_library_and_records_sources(env):
    client, ai, _ = env
    up(client, make_pdf(TECH), title="Tech Manual", category="technical")
    ai.eval_payload = {"scenario_id": "T", "category": "technical", "role": "Lead", "learner_role": "Eng", "topic": "ECU timeout",
                       "context": "meeting", "questions": [{"id": "Q1", "question": "What caused the ECU timeout failure?"}] * 5}
    s = client.post("/api/sessions", json={"category": "technical", "generate": True}).json()
    assert "Reference excerpts" in ai.last_prompt and "Tech Manual, Chapter 1 Diagnostics, p. 1" in ai.last_prompt
    assert s["grounded_on"] and s["grounded_on"][0].startswith("Tech Manual")


def test_vocabulary_library_lists_collected_terms(env):
    from .test_workflow import aid_of
    from .conftest import audio, listen, start
    client, *_ = env
    s = start(client); listen(client, s["questions"][0]); aid = aid_of(client, s["id"]); audio(client, aid)
    client.put(f"/api/attempts/{aid}/written", json={"text": "The ECU did not respond"}); client.post(f"/api/attempts/{aid}/evaluate")
    t = client.get("/api/vocabulary").json()["terms"]
    assert t[0]["term"] == "fail to respond" and t[0]["seen"] == 1
