"""Seed a Maven repository with units that share one tiny artifact."""

import argparse
import hashlib
import os
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pulpcore.app.settings")
django.setup()

from django.db import connection, transaction
from django.db.models import F
from pulp_maven.app.models import MavenArtifact, MavenRepository
from pulp_maven.app.version_utils import bulk_create_content
from pulpcore.plugin.models import (
    Artifact,
    Content,
    ContentArtifact,
    RepositoryContent,
    RepositoryVersion,
)


def _shared_artifact() -> Artifact:
    data = b"seed"
    artifact = Artifact.objects.filter(sha256=hashlib.sha256(data).hexdigest()).first()
    if artifact is None:
        Path("/tmp/seed.jar").write_bytes(data)
        artifact = Artifact.init_and_validate("/tmp/seed.jar")
        artifact.save()
    return artifact


def seed(repository: MavenRepository, count: int) -> None:
    """Add count units through the plugin API, finalizing the change like a real add."""
    artifact = _shared_artifact()
    units = bulk_create_content(
        MavenArtifact(
            group_id="org.seed",
            artifact_id=f"lib{i // 100}",
            version=f"1.{i % 100}",
            filename=f"lib{i // 100}-1.{i % 100}.jar",
        )
        for i in range(count)
    )
    ContentArtifact.objects.bulk_create(
        [
            ContentArtifact(
                content=unit,
                artifact=artifact,
                relative_path=f"org/seed/{unit.artifact_id}/{unit.version}/{unit.filename}",
            )
            for unit in units
        ],
        batch_size=10000,
    )
    with repository.new_version() as version:
        version.add_content(MavenArtifact.objects.filter(group_id="org.seed"))


def seed_sql(repository: MavenRepository, count: int) -> None:
    """
    Add count units to the repository with a few INSERT ... SELECT statements.

    This writes the same rows as seed(), but skips the finalize step, so the seeded paths have no
    Maven metadata or index pages. Uploads under other paths regenerate only their own metadata
    and the index pages of their ancestor directories, so they cost the same as after seed().

    A versioned repository gets one new version with all seeded units. Its content counts
    (RepositoryVersionContentDetails) are not written, because uploads do not read them.
    """
    artifact = _shared_artifact()
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "CREATE TEMP TABLE seed_unit ON COMMIT DROP AS"
            " SELECT gen_random_uuid() AS pulp_id, 'lib' || (i / 100) AS artifact_id,"
            " '1.' || (i %% 100) AS version FROM generate_series(0, %s - 1) AS i",
            [count],
        )
        cursor.execute(
            f"INSERT INTO {Content._meta.db_table} (pulp_id, pulp_created, pulp_last_updated,"
            " pulp_type, pulp_labels, timestamp_of_interest, pulp_domain_id)"
            " SELECT pulp_id, now(), now(), %s, '', now(), %s FROM seed_unit",
            [MavenArtifact.get_pulp_type(), repository.pulp_domain_id],
        )
        cursor.execute(
            f"INSERT INTO {MavenArtifact._meta.db_table} (content_ptr_id, _pulp_domain_id,"
            " group_id, artifact_id, version, filename)"
            " SELECT pulp_id, %s, 'org.seed', artifact_id, version,"
            " artifact_id || '-' || version || '.jar' FROM seed_unit",
            [repository.pulp_domain_id],
        )
        cursor.execute(
            f"INSERT INTO {ContentArtifact._meta.db_table} (pulp_id, pulp_created,"
            " pulp_last_updated, artifact_id, content_id, relative_path)"
            " SELECT gen_random_uuid(), now(), now(), %s, pulp_id,"
            " 'org/seed/' || artifact_id || '/' || version || '/' || artifact_id || '-'"
            " || version || '.jar' FROM seed_unit",
            [artifact.pk],
        )
        # Released pulpcore has no versioned field; all its repositories are versioned
        if getattr(repository, "versioned", True):
            version = RepositoryVersion.objects.create(
                repository=repository, number=repository.next_version, complete=True
            )
            # Build the membership array in the database instead of loading all IDs into Python
            cursor.execute(
                f"UPDATE {RepositoryVersion._meta.db_table}"
                " SET content_ids = ARRAY(SELECT pulp_id FROM seed_unit) WHERE pulp_id = %s",
                [version.pk],
            )
            cursor.execute(
                f"INSERT INTO {RepositoryContent._meta.db_table} (pulp_id, pulp_created,"
                " pulp_last_updated, repository_id, content_id, version_added_id)"
                " SELECT gen_random_uuid(), now(), now(), %s, pulp_id, %s FROM seed_unit",
                [repository.pk, version.pk],
            )
            MavenRepository.objects.filter(pk=repository.pk).update(
                next_version=F("next_version") + 1
            )
        else:
            # nextval() is not rolled back, so take the sequence number inside the transaction
            cursor.execute("SELECT nextval(%s)", [RepositoryContent.SEQUENCE])
            (seq,) = cursor.fetchone()
            cursor.execute(
                f"INSERT INTO {RepositoryContent._meta.db_table} (pulp_id, pulp_created,"
                " pulp_last_updated, repository_id, content_id, added_seq)"
                " SELECT gen_random_uuid(), now(), now(), %s, pulp_id, %s FROM seed_unit",
                [repository.pk, seq],
            )
    # Fresh statistics, like a long-lived production database, so uploads get stable query plans
    with connection.cursor() as cursor:
        for model in (
            Content,
            MavenArtifact,
            ContentArtifact,
            RepositoryContent,
            RepositoryVersion,
        ):
            cursor.execute(f"ANALYZE {model._meta.db_table}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository")
    parser.add_argument("count", type=int)
    parser.add_argument("--sql", action="store_true", help="use the SQL seed")
    args = parser.parse_args()
    repository = MavenRepository.objects.get(name=args.repository)
    (seed_sql if args.sql else seed)(repository, args.count)
