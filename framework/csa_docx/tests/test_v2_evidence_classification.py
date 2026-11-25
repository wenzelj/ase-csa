from csa_docx.v2repo import Repo
from csa_docx.v2repo.evidence_classification import classify_store


def test_classifies_topic_environment_and_owned_host(tmp_path):
    repo = Repo(tmp_path / "csa.sqlite")
    with repo.tx():
        repo.hosts.create("ROKPRDSCA101", role="SCADA server")
        repo.application_scope.add("traction-scada", "ROKPRDSCA101", "owned", review_state="accepted")
        repo.evidence.create(
            "ROKPRDSCA101 has an established TCP connection",
            "Discovery/ROKPRDSCA101/21_established_connections.txt",
            area="Network Connectivity", question="", excerpt="production capture",
        )
    repo.close()

    result = classify_store(tmp_path / "csa.sqlite", "traction-scada")
    assert result["classified"] == 1
    repo = Repo(tmp_path / "csa.sqlite")
    row = repo.con.execute("SELECT environment, topic, host_scope, confidence FROM evidence_classification").fetchone()
    assert tuple(row) == ("production", "network", '["ROKPRDSCA101"]', "deterministic")
    repo.close()


def test_rebuild_is_idempotent_and_excludes_rejected(tmp_path):
    repo = Repo(tmp_path / "csa.sqlite")
    with repo.tx():
        repo.evidence.create("A database backup exists", "backup.txt", area="Storage")
        rejected = repo.evidence.create("rejected row", "old.txt", area="Storage")
        repo.evidence.reject(rejected, by="test")
    repo.close()

    first = classify_store(tmp_path / "csa.sqlite", "app")
    second = classify_store(tmp_path / "csa.sqlite", "app")
    assert first["classified"] == second["classified"] == 1
    repo = Repo(tmp_path / "csa.sqlite")
    assert repo.con.execute("SELECT COUNT(*) FROM evidence_classification").fetchone()[0] == 1
    assert repo.con.execute("SELECT evidence_id FROM evidence_classification").fetchone()[0] != rejected
    repo.close()


def test_dry_run_does_not_write(tmp_path):
    repo = Repo(tmp_path / "csa.sqlite")
    with repo.tx():
        repo.evidence.create("NTP is configured", "03_time_status.txt", area="Time")
    repo.close()
    result = classify_store(tmp_path / "csa.sqlite", "app", commit=False)
    assert result["classified"] == 1
    repo = Repo(tmp_path / "csa.sqlite")
    assert repo.con.execute("SELECT COUNT(*) FROM evidence_classification").fetchone()[0] == 0
    repo.close()
