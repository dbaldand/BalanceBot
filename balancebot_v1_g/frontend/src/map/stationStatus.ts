import type { EditableStation } from "./editableStations";

export function stationNavigationLabel(station: EditableStation): string {
  return station.verified ? "Pending navigation validation" : "Unverified until physically tested";
}
