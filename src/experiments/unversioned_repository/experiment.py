"""Unversioned repository experiment definition."""

from functools import partial
from pathlib import Path

from experiments.bucket_repository import scenario_input as bucket_input
from experiments.bucket_repository.candidates import NormalCandidate
from experiments.bucket_repository.data_service.fixture import MavenServiceFixture
from experiments.bucket_repository.experiment import SELECTED_STATS
from pulp_juicer import (
    CandidateConfig,
    ExperimentConfig,
    LoadStep,
    PulpPrepare,
    RequireFixture,
    ScenarioConfig,
    StepFunctionLoad,
    UnitaryImpulseLoad,
    sample_sequence,
)

from . import scenario_input
from .candidates import UnversionedCandidate
from .scenario_setup import seed_repository

NORMAL = PulpPrepare(
    description="Create Maven remote, repository, and distribution",
    settings={},
    pre_test_fn=NormalCandidate.setup(),
)
UNVERSIONED = PulpPrepare(
    description="Create unversioned Maven repository",
    settings={},
    pre_test_fn=UnversionedCandidate.setup(),
)

# Repository sizes for the unversioned upload series, with their scenario ID suffixes
SEQUENTIAL_SIZES = (
    (0, "0"),
    (100_000, "100k"),
    (500_000, "500k"),
    (1_000_000, "1m"),
    (4_000_000, "4m"),
    (10_000_000, "10m"),
)

# Repository sizes for the read series, with their scenario ID suffixes
READ_SIZES = ((100_000, "100k"), (500_000, "500k"), (1_000_000, "1m"))


def _upload_sequential(size: int, label: str) -> ScenarioConfig:
    """Upload 100 JARs one at a time to an unversioned repository seeded with size units."""
    return ScenarioConfig(
        id=f"upload-sequential-{label}",
        description=(
            "Upload 100 unique Maven JARs one at a time "
            f"to an unversioned repository seeded with {size:,} units."
        ),
        driver="http_upload",
        requires=(RequireFixture(name="maven", args={"count": 1000, "size": 65536}),),
        input=scenario_input.build_upload,
        run_order=sample_sequence(n=3, candidates=(2,)),
        load=StepFunctionLoad(
            steps=(LoadStep(at_seconds=0, users=1),),
            request_count=100,
            max_duration="30m",
            request_timeout_seconds=900,
        ),
        setup_fn=seed_repository(size, sql=True) if size else None,
        selected_stats=SELECTED_STATS,
        # Only the unversioned candidate runs, but juicer prepares candidates by name
        candidate_config={"normal": NORMAL, "unversioned": UNVERSIONED},
    )


def _read_sequential(size: int, label: str) -> ScenarioConfig:
    """Download 100 seeded JARs one at a time from a repository seeded with size units."""
    return ScenarioConfig(
        id=f"read-sequential-{label}",
        description=(
            "Download 100 seeded Maven JARs one at a time "
            f"from a repository seeded with {size:,} units."
        ),
        driver="http_get",
        requires=(RequireFixture(name="maven", args={"count": 1000, "size": 65536}),),
        input=partial(scenario_input.build_read, size=size),
        run_order=sample_sequence(n=3, candidates=(2,)),
        load=StepFunctionLoad(
            steps=(LoadStep(at_seconds=0, users=1),),
            request_count=100,
        ),
        setup_fn=seed_repository(size, sql=True),
        selected_stats=SELECTED_STATS,
        candidate_config={"normal": NORMAL, "unversioned": UNVERSIONED},
    )


def _pull_through_sequential(size: int, label: str) -> ScenarioConfig:
    """Pull 100 uncached JARs one at a time into a repository seeded with size units."""
    return ScenarioConfig(
        id=f"pull-through-sequential-{label}",
        description=(
            "Pull 100 uncached Maven JARs through the remote one at a time "
            f"into a repository seeded with {size:,} units."
        ),
        driver="http_get",
        requires=(RequireFixture(name="maven", args={"count": 1000, "size": 65536}),),
        input=bucket_input.build_pull_through,
        run_order=sample_sequence(n=3, candidates=(2,)),
        load=StepFunctionLoad(
            steps=(LoadStep(at_seconds=0, users=1),),
            request_count=100,
        ),
        setup_fn=seed_repository(size, sql=True),
        selected_stats=SELECTED_STATS,
        candidate_config={"normal": NORMAL, "unversioned": UNVERSIONED},
    )


EXPERIMENT = ExperimentConfig(
    id="unversioned-repository",
    short_description="Measure Maven uploads to unversioned and standard repositories.",
    description=(
        "Measure Maven uploads to unversioned repositories seeded with "
        "0 to 1,000,000 units, and compare with standard repositories at 100,000 units."
    ),
    required_sources=("pulpcore", "pulp_maven"),
    fixtures=(
        MavenServiceFixture(
            name="maven",
            output_dir=Path("fixture/maven"),
        ),
    ),
    candidates=(
        CandidateConfig(
            id=1,
            name="normal",
            description="Released Pulp sources with standard Maven repository behavior.",
            sources={
                "pulpcore": "https://github.com/pulp/pulpcore.git#3.125.1",
                "pulp_maven": "https://github.com/pulp/pulp_maven.git#0.38.0",
            },
        ),
        CandidateConfig(
            id=2,
            name="unversioned",
            description="Unversioned repositories (seq-based PoC, pulpcore PR 8284).",
            sources={
                "pulpcore": "../pulpcore-unversioned",
                "pulp_maven": "../pulp_maven-unversioned",
            },
        ),
    ),
    scenarios=(
        # Sequential
        *(_upload_sequential(size, label) for size, label in SEQUENTIAL_SIZES),
        *(_read_sequential(size, label) for size, label in READ_SIZES),
        *(_pull_through_sequential(size, label) for size, label in READ_SIZES),
        # Parallel
        ScenarioConfig(
            id="upload-impulse-per-upload-100k",
            description=(
                "Upload 100 unique Maven JARs, adding each on upload, "
                "to a repository seeded with 100,000 units."
            ),
            driver="http_upload",
            requires=(
                RequireFixture(name="maven", args={"count": 1000, "size": 65536}),
            ),
            input=scenario_input.build_upload,
            run_order=sample_sequence(n=3, candidates=(1, 2)),
            # Versioned uploads take seconds each on a large repository
            load=UnitaryImpulseLoad(
                request_count=100, max_duration="20m", request_timeout_seconds=900
            ),
            setup_fn=seed_repository(100_000),
            selected_stats=SELECTED_STATS,
            candidate_config={"normal": NORMAL, "unversioned": UNVERSIONED},
        ),
    ),
)
