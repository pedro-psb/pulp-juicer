"""Prepare scenario data inside the running Pulp container."""


def seed_repository(count: int, *, sql: bool = False):
    """
    Return a scenario setup that adds count units to the candidate's repository.

    The SQL seed is much faster, but skips Maven metadata and index pages.
    """

    def setup_fn(connection, fixtures, run_id: str, runtime) -> None:
        # Bulk seeding over HTTP would take hours, so run it inside the Pulp container
        runtime.command(
            runtime.files,
            runtime.environment,
            "exec",
            "--no-TTY",
            # Run as Pulp's user, so files the seed stores stay writable for Pulp
            "--user=pulp",
            "pulp",  # Compose service
            "python3",
            "/opt/seed_maven.py",
            f"loadtest-{run_id}",
            str(count),
            *(["--sql"] if sql else []),
            timeout=7200,
        )

    return setup_fn
