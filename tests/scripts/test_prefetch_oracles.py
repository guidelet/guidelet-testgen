import io
import json
import tarfile
from pathlib import Path

import pytest
from scripts.prefetch_oracles import cached_count, safe_extract


def test_cached_count_handles_invalid_manifest_roots(tmp_path: Path):
    bundle = tmp_path / "oracle"
    bundle.mkdir()
    (bundle / "manifest.json").write_text(json.dumps({"label": "Accepted"}), encoding="utf-8")
    assert cached_count(bundle, "Accepted") == 0


def test_cached_count_counts_only_matching_rows(tmp_path: Path):
    bundle = tmp_path / "oracle"
    bundle.mkdir()
    (bundle / "manifest.json").write_text(
        json.dumps(
            [
                {"label": "Accepted"},
                {"label": "Accepted"},
                {"label": "Wrong Answer"},
                "invalid",
            ]
        ),
        encoding="utf-8",
    )
    assert cached_count(bundle, "Accepted") == 2
    assert cached_count(bundle, "Wrong Answer") == 1


def test_safe_extract_rejects_path_traversal(tmp_path: Path):
    archive = tmp_path / "bad.tar.gz"
    with tarfile.open(archive, "w:gz") as package:
        body = b"bad"
        info = tarfile.TarInfo("p00001/../escape.txt")
        info.size = len(body)
        package.addfile(info, io.BytesIO(body))
    with pytest.raises(ValueError, match="Unsafe oracle archive"):
        safe_extract(archive, tmp_path / "out", {"p00001"})
