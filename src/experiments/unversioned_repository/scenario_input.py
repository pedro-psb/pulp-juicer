"""Build Maven upload requests for standard and unversioned repositories."""

import hashlib
import json
from collections.abc import Mapping

from pulp_juicer import ServiceFixtureMetadata, StepFunctionLoad, UnitaryImpulseLoad


def build_upload(
    fixtures: Mapping[str, ServiceFixtureMetadata],
    candidate: dict,
    load: UnitaryImpulseLoad | StepFunctionLoad,
) -> dict:
    """
    Upload each generated JAR to the candidate's Maven repository.

    Each upload adds its content to the repository in the same request.
    """
    fixture = fixtures["maven"]
    manifest = json.loads((fixture.output_dir / "manifest.json").read_text())
    available = manifest["artifacts"]
    request_count = len(available) if load.request_count is None else load.request_count
    if request_count < 1 or request_count > len(available):
        raise ValueError(
            "request_count must be between 1 and the available fixture count"
        )
    artifacts = available[:request_count]
    if len({artifact["path"] for artifact in artifacts}) != request_count:
        raise ValueError("Selected fixture artifacts must have unique paths")
    unversioned = candidate.get("unversioned", False)
    return {
        "base_url": candidate["api_base_url"].rstrip("/"),
        # The driver can add all uploads in one final modify, like bucket-repository's
        # upload-impulse; every scenario here adds per upload instead
        "modify_repository": None,
        "requests": [
            {
                "path": (
                    "pulp/api/v3/content/maven/artifact/upload_sync/"
                    if unversioned
                    else "pulp/api/v3/content/maven/artifact/upload/"
                ),
                "name": "maven-upload",
                "expected_status": 201,
                "relative_path": artifact["path"],
                "file_path": str(fixture.output_dir / artifact["path"]),
                "repository": candidate["repository"],
            }
            for artifact in artifacts
        ],
        "wait_seconds": load.wait_seconds,
        "request_timeout_seconds": load.request_timeout_seconds,
    }


def build_read(
    fixtures: Mapping[str, ServiceFixtureMetadata],
    candidate: dict,
    load: StepFunctionLoad,
    *,
    size: int,
) -> dict:
    """
    Download seeded JARs from the candidate's distribution.

    The paths are spread evenly over the seeded units, so the reads touch the whole repository.
    """
    request_count = load.request_count
    if request_count is None or request_count < 1 or request_count > size:
        raise ValueError("request_count must be between 1 and the seeded unit count")
    paths = []
    for index in range(0, size, size // request_count)[:request_count]:
        # Same paths as seed_maven.py
        artifact_id, version = f"lib{index // 100}", f"1.{index % 100}"
        paths.append(f"org/seed/{artifact_id}/{version}/{artifact_id}-{version}.jar")
    return {
        "base_url": candidate["base_url"].rstrip("/"),
        "requests": [
            {
                "path": path,
                "name": "maven-read",
                "expected_status": 200,
                # All seeded units share one artifact
                "sha256": hashlib.sha256(b"seed").hexdigest(),
            }
            for path in paths
        ],
        "wait_seconds": load.wait_seconds,
        "request_timeout_seconds": load.request_timeout_seconds,
    }
