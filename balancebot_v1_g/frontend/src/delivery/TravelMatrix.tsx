export type TravelMatrixData = {
  offices: { id: string; name: string }[];
  cells: {
    originId: string;
    destinationId: string;
    payload: "empty" | "loaded";
    seconds: number | null;
    status: "measured" | "estimated" | "same_office" | "unavailable";
    measuredAt: string | null;
  }[];
};

export function TravelMatrix({ matrix }: { matrix: TravelMatrixData }) {
  const cells = new Map(matrix.cells.map((cell) => [`${cell.originId}|${cell.destinationId}|${cell.payload}`, cell]));
  return (
    <section className="request-list" aria-label="Travel times">
      <h3>Travel times</h3>
      <p className="hint">Rows are origins and columns are destinations. Each cell lists the empty run, then the loaded run. M = measured, E = estimated. A dash means unavailable.</p>
      <div className="travel-scroll">
        <table className="travel-matrix">
          <thead>
            <tr>
              <th scope="col">From</th>
              {matrix.offices.map((office) => (
                <th key={office.id} scope="col" title={office.name}>
                  {officeNumber(office.name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.offices.map((origin) => (
              <tr key={origin.id}>
                <th scope="row" title={origin.name}>
                  {officeNumber(origin.name)}
                </th>
                {matrix.offices.map((destination) => {
                  const empty = cells.get(`${origin.id}|${destination.id}|empty`) ?? null;
                  const loaded = cells.get(`${origin.id}|${destination.id}|loaded`) ?? null;
                  return (
                    <td key={destination.id}>
                      <span>{formatSeconds(empty)}</span>
                      <span>{formatSeconds(loaded)}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function officeNumber(name: string): string {
  return name.startsWith("Office ") ? name.slice("Office ".length) : name;
}

function formatSeconds(cell: TravelMatrixData["cells"][number] | null): string {
  if (!cell || cell.seconds === null) {
    return "—";
  }
  const { seconds, status } = cell;
  const text = Number.isInteger(seconds) ? String(seconds) : seconds.toFixed(1);
  return `${text}s${status === "estimated" ? " E" : status === "measured" ? " M" : ""}`;
}
