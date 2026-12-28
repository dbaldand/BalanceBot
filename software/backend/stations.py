import json
from pathlib import Path

STATIONS_PATH = Path(__file__).resolve().parents[1] / "maps" / "stations.json"


def station_id(name: str) -> str:
    return f"recorded:{name}"


def load_stations(path: Path | None = None) -> dict:
    source = Path(path) if path is not None else STATIONS_PATH
    document = json.loads(source.read_text())
    stations = []
    for station in document["stations"]:
        stations.append(
            {
                "id": station_id(station["name"]),
                "name": station["name"],
                "x": station["position"]["x"],
                "y": station["position"]["y"],
                "yawRad": station["yaw_rad"],
            }
        )
    return {
        "map": document["map"],
        "frameId": document["frame_id"],
        "stations": stations,
    }
