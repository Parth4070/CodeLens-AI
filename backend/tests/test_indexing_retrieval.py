from tests.conftest import REPO_METADATA


def stored_count(qdrant, repo_id):
    return qdrant.client.count(qdrant.collection_name, count_filter=qdrant.repo_filter(repo_id)).count


class TestIndexing:
    def test_indexes_supported_files_and_skips_the_rest(self, indexed_repo):
        files = sorted({d.metadata["file_path"] for d in indexed_repo.documents})
        assert files == ["README.md", "legacy.py", "pkg/billing.py", "web.js"]
        assert indexed_repo.files_indexed == 4
        assert indexed_repo.skipped_files == []

    def test_python2_file_falls_back_to_text(self, indexed_repo):
        legacy = [d for d in indexed_repo.documents if d.metadata["file_path"] == "legacy.py"]
        assert legacy and legacy[0].metadata["chunk_type"] == "document"

    def test_repo_metadata_on_every_chunk(self, indexed_repo):
        for doc in indexed_repo.documents:
            assert doc.metadata["repo_id"] == "acme__demo"
            for key, value in REPO_METADATA.items():
                assert doc.metadata[key] == value

    def test_points_stored(self, qdrant, indexed_repo):
        assert stored_count(qdrant, "acme__demo") == len(indexed_repo.documents)

    def test_reindex_removes_stale_chunks(self, qdrant, indexing_service, sample_repo, indexed_repo):
        before = stored_count(qdrant, "acme__demo")
        (sample_repo / "web.js").unlink()
        result = indexing_service.index_repository(sample_repo, "acme__demo")
        after = stored_count(qdrant, "acme__demo")
        assert after == len(result.documents) < before

    def test_repos_with_same_paths_do_not_collide(self, qdrant, indexing_service, tmp_path, indexed_repo):
        before = stored_count(qdrant, "acme__demo")
        other = tmp_path / "other"
        other.mkdir()
        (other / "web.js").write_text("function other() {}\n")
        indexing_service.index_repository(other, "other__demo")
        assert stored_count(qdrant, "acme__demo") == before
        assert stored_count(qdrant, "other__demo") == 1

    def test_one_bad_file_does_not_fail_the_repo(self, indexing_service, sample_repo, monkeypatch):
        from app.services.parser.text_parser import TextParser

        original = TextParser.parse

        def broken(self, file_path):
            if file_path.name == "web.js":
                raise OSError("disk on fire")
            return original(self, file_path)

        monkeypatch.setattr(TextParser, "parse", broken)
        result = indexing_service.index_repository(sample_repo, "acme__demo")
        assert [s["file"] for s in result.skipped_files] == ["web.js"]
        assert result.files_indexed == 3

    def test_embedding_failure_keeps_previous_index(self, qdrant, indexing_service, sample_repo, indexed_repo, embedding):
        before = stored_count(qdrant, "acme__demo")

        def boom(docs):
            raise RuntimeError("embedding down")

        embedding.embed_docs = boom
        try:
            indexing_service.index_repository(sample_repo, "acme__demo")
        except RuntimeError:
            pass
        assert stored_count(qdrant, "acme__demo") == before

    def test_progress_callback(self, indexing_service, sample_repo):
        events = []
        indexing_service.index_repository(
            sample_repo, "acme__demo", progress=lambda stage, cur, tot: events.append((stage, cur, tot))
        )
        stages = [e[0] for e in events]
        assert stages.index("parsing") < stages.index("embedding") < stages.index("storing")
        last_parse = [e for e in events if e[0] == "parsing"][-1]
        assert last_parse[1] == last_parse[2] == 4
        last_embed = [e for e in events if e[0] == "embedding"][-1]
        assert last_embed[1] == last_embed[2] > 0

    def test_empty_repo(self, qdrant, indexing_service, tmp_path):
        (tmp_path / "empty").mkdir()
        result = indexing_service.index_repository(tmp_path / "empty", "e__e")
        assert result.documents == []


class TestRetrieval:
    def test_finds_relevant_function(self, retrieval_service, indexed_repo):
        hits = retrieval_service.search("acme__demo", "how is the sha256 hash computed", limit=3)
        assert hits[0].function_name == "calculate_hash"
        assert hits[0].file_path == "pkg/billing.py"
        assert hits[0].rerank_score is not None and hits[0].retrieval_score is not None

    def test_results_carry_permalink(self, retrieval_service, indexed_repo):
        hit = retrieval_service.search("acme__demo", "calculate hash", limit=1)[0]
        assert hit.url == (
            f"https://github.com/acme/demo/blob/abc123/pkg/billing.py#L{hit.start_line}-L{hit.end_line}"
        )

    def test_repo_isolation(self, retrieval_service, indexing_service, tmp_path, indexed_repo):
        other = tmp_path / "other"
        other.mkdir()
        (other / "m.py").write_text("def beta():\n    return 2\n")
        indexing_service.index_repository(other, "b__x")
        hits = retrieval_service.search("b__x", "calculate hash invoice", limit=5)
        assert {h.file_path for h in hits} == {"m.py"}

    def test_unknown_repo_or_missing_collection(self, retrieval_service):
        assert retrieval_service.search("nobody__nothing", "anything") == []

    def test_limit(self, retrieval_service, indexed_repo):
        assert len(retrieval_service.search("acme__demo", "total", limit=2)) == 2
