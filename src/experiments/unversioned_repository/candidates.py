"""Set up the unversioned Maven repository candidate."""

from collections.abc import Mapping

from experiments.bucket_repository.candidates import _setup_maven
from pulp_juicer import FixtureMetadata, PulpConnection, PulpPreTestFn


class UnversionedCandidate:
    @staticmethod
    def setup() -> PulpPreTestFn:
        """Return a preparation callback for an unversioned Maven repository."""

        def pre_test_fn(
            connection: PulpConnection,
            fixtures: Mapping[str, FixtureMetadata],
            run_id: str,
        ) -> dict:
            return {
                **_setup_maven(connection, fixtures, run_id, {"versioned": False}),
                "unversioned": True,
            }

        return pre_test_fn
