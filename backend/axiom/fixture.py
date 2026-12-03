"""Hand-authored controlled corpus for offline repeatability."""
FIXTURE_NAME = "archive-lighting-v1"
FIXTURE_TOPIC = "Compare lighting energy use in two fictional archive rooms"
PASSAGE = (
    "In this fictional benchmark, Archive Room A used 12 kWh during the measured week. "
    "Archive Room B used 20 kWh during the same week. Both rooms ran on identical schedules. "
    "The exercise did not control for differences in room size or daylight."
)
DATASET = {
    "objective": FIXTURE_TOPIC,
    "expected_sources": 1,
    "expected_support": ["12 kWh", "20 kWh"],
    "expected_contradicted": "Archive Room A used 25 kWh",
    "scope": "Controlled synthetic text. No live retrieval or model inference.",
}
URL = "https://example.org/axiom-fixture/archive-lighting"

